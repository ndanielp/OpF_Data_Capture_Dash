"""Cria opf_portal.db com o histórico da base atual, aberta somente para leitura.

O histórico entra como está: os conglomerados do portal novo valem só do corte em diante.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import config
import db

RESERVED_BALANCES = ("accounts", 1001, "Saldos reservados da Conta")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def copy_old(origin: Path, target: Path) -> None:
    """Cópia consistente (backup do SQLite); a origem é aberta em modo somente leitura."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(f"file:{origin}?mode=ro", uri=True)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode = DELETE")
    finally:
        dst.close()
        src.close()
    tmp.replace(target)


def migrate(origin: Path, target: Path, old_copy: Path, *, redo: bool = False,
            cut: str = config.SOURCE_CUT, old_through: str = config.OLD_THROUGH) -> dict[str, int]:
    origin, target, old_copy = Path(origin), Path(target), Path(old_copy)
    if not origin.exists():
        raise FileNotFoundError(f"banco atual não encontrado: {origin}")
    if target.exists() and not redo:
        raise FileExistsError(f"{target} já existe; use --refazer para recriar")
    if origin.resolve() in (target.resolve(), old_copy.resolve()):
        raise ValueError("a origem não pode ser o destino")

    copy_old(origin, old_copy)
    editions = []
    if target.exists():
        with sqlite3.connect(f"file:{target}?mode=ro", uri=True) as prev:
            editions = prev.execute("SELECT * FROM file_editions").fetchall()
        prev.close()

    tmp = target.with_suffix(".novo")
    tmp.unlink(missing_ok=True)
    con = db.open_db(tmp)
    try:
        con.execute("ATTACH DATABASE ? AS old", (str(old_copy),))
        with db.transaction(con):
            _fill(con, cut, old_through)
            con.executemany(f"INSERT INTO file_editions VALUES ({','.join('?' * 12)})", editions)
        con.execute("DETACH DATABASE old")
        con.execute("ANALYZE")
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in (
            "unique_consents", "active_totals_weekly", "api_requests", "api_status_weekly",
            "api_group_weekly", "api_endpoint_weekly", "payment_weekly", "institutions")}
    finally:
        con.close()
    tmp.replace(target)
    return counts


def _fill(con: sqlite3.Connection, cut: str, old_through: str) -> None:
    con.execute("INSERT INTO source_info (id, cut_week, cut_month, payments_through, cloned_at) VALUES (1,?,?,?,?)",
                (cut, cut[:7], old_through, _now()))
    con.execute("""INSERT INTO unique_consents
        SELECT date, receptor, receptor_uuid, cpf, cnpj, total, fetched_at, NULL, 'antigo', NULL
        FROM old.unique_consents WHERE date < ?""", (cut,))
    con.execute("""INSERT INTO api_requests
        SELECT date, receptor, receptor_uuid, transmitter, transmitter_uuid, api, endpoint, endpoint_id,
               status, total, fetched_at, 'antigo', NULL
        FROM old.api_requests WHERE date < ?""", (cut,))
    for role, uuid, name in (("client", "receptor_uuid", "receptor"), ("server", "transmitter_uuid", "transmitter")):
        con.execute(f"""INSERT INTO active_totals_weekly
            SELECT date, {uuid}, ?, MAX({name}), SUM(total), NULL, 'antigo', NULL
            FROM old.active_consents WHERE date < ? AND {uuid} <> '' GROUP BY date, {uuid}""", (role, cut))
    con.execute("""INSERT INTO api_group_weekly
        SELECT date, receptor_uuid, receptor, grp, req_week, consents_total, 'antigo'
        FROM old.api_group_weekly WHERE date < ?""", (cut,))
    con.execute("""INSERT INTO api_status_weekly
        SELECT date, receptor_uuid, receptor, transmitter_uuid, transmitter, status, total, 'antigo'
        FROM old.api_status_weekly WHERE date < ?""", (cut,))
    con.execute("""INSERT INTO api_endpoint_weekly
        SELECT date, receptor_uuid, receptor, api, endpoint_id, endpoint, total, 'antigo'
        FROM old.api_endpoint_weekly WHERE date < ?""", (cut,))
    con.execute("""INSERT INTO api_receptor_weekly
        SELECT date, receptor_uuid, MAX(receptor), status, SUM(total), 'antigo'
        FROM api_status_weekly GROUP BY date, receptor_uuid, status""")
    con.execute("""INSERT INTO endpoint_history
        SELECT fetched_at, api, endpoint_id, endpoint_label, source FROM old.endpoint_history""")
    con.execute("INSERT INTO endpoint_history VALUES (?,?,?,?,'portal')", (_now(), *RESERVED_BALANCES))
    # Congeladas: Pagamentos e ativos por par (só a exportação lê os ativos por par).
    con.execute("""INSERT INTO active_consents
        SELECT receptor_uuid, transmitter_uuid, date, total, fetched_at, receptor, transmitter
        FROM old.active_consents WHERE date <= ?""", (old_through,))
    con.execute("""INSERT INTO payment_api_requests
        SELECT date, receptor, receptor_uuid, transmitter, transmitter_uuid, api, endpoint, endpoint_id,
               status, total, fetched_at FROM old.payment_api_requests WHERE date <= ?""", (old_through,))
    con.execute("""INSERT INTO payment_weekly
        SELECT date, receptor_uuid, receptor, transmitter_uuid, transmitter, api, endpoint_id, status, total
        FROM old.payment_weekly WHERE date <= ?""", (old_through,))
    # Nome mais recente de cada identificador, na mesma regra usada pelos alertas.
    con.execute("""INSERT INTO institutions (uuid, name, first_week, is_receptor, source)
        SELECT uuid, name, MIN(first), MAX(rec), 'antigo' FROM (
            SELECT uuid, FIRST_VALUE(name) OVER (PARTITION BY uuid ORDER BY date DESC, rec DESC) AS name,
                   MIN(date) OVER (PARTITION BY uuid) AS first, rec
            FROM (SELECT date, receptor_uuid AS uuid, receptor AS name, 1 AS rec FROM unique_consents
                  UNION ALL SELECT date, receptor_uuid, receptor, 1 FROM api_receptor_weekly
                  UNION ALL SELECT date, uuid, name, role = 'client' FROM active_totals_weekly
                  UNION ALL SELECT DISTINCT date, transmitter_uuid, transmitter, 0 FROM api_status_weekly
                            WHERE transmitter_uuid <> '')
            WHERE uuid <> '' AND name <> '')
        GROUP BY uuid""")
