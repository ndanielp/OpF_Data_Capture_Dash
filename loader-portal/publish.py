"""Banco publicado: só as tabelas que o painel lê, em um arquivo próprio, enviado ao bucket próprio.

Nada é gerado enquanto houver variação suspeita sem decisão ou conferência mais velha que a carga."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import config
import load as loader
import weekly as wk

# O que as telas leem. A partida do painel confere as principais (dashboard-portal/config.py).
TABLES = ("source_info", "institutions", "reviewed_gaps", "unique_consents", "active_totals_weekly",
          "api_receptor_weekly", "api_group_weekly", "api_status_weekly", "api_endpoint_weekly", "endpoint_history",
          "behavior_signals", "behavior_signals_run", "behavior_watch", "payment_weekly")
# Só a exportação lê estas; sem elas o painel responde 404 na exportação.
RAW_TABLES = ("active_consents", "api_requests", "institution_requests", "payment_api_requests", "conglomerate_members")


def check_ready(con: sqlite3.Connection, cfg: wk.Config, reviewed_on: str, report_dir: Path) -> None:
    """Recusa publicar o que não foi conferido, com o motivo."""
    cut, loaded_at, sha = con.execute("SELECT cut_week, loaded_at, config_sha FROM source_info WHERE id = 1").fetchone()
    if not loaded_at:
        raise loader.LoadError("nenhum arquivo do portal foi carregado ainda; rode `carregar`")
    if sha != cfg.sha:
        raise loader.LoadError("as listas (ajustes, conglomerados, nomes ou endpoints) mudaram depois da carga; "
                               "rode `carregar --sem-baixar`")
    report = report_dir / reviewed_on / "resumo.md"
    if not report.is_file():
        raise loader.LoadError(f"não há conferência de {reviewed_on}; rode `conferir` e leia {report_dir}")
    made = datetime.fromtimestamp(report.stat().st_mtime, timezone.utc)
    if made < datetime.fromisoformat(loaded_at.replace("Z", "+00:00")):
        raise loader.LoadError(f"a conferência de {reviewed_on} é anterior à última carga; rode `conferir` de novo")
    flagged = loader.suspects(con, loader.consent_rows(con, cfg), cfg, cut)
    open_cases = [c for c in wk.group_suspects(flagged) if not c.decision]
    if open_cases:
        name = dict(con.execute("SELECT uuid, name FROM institutions"))
        raise loader.LoadError("há variação suspeita sem decisão em ajustes.csv: " + "; ".join(
            f"{name.get(c.conglomerate, c.conglomerate)} ({'receptor' if c.role == 'client' else 'transmissor'}, "
            f"{c.weeks[0]} a {c.weeks[-1]})" for c in open_cases))


def build(source: Path, target: Path, with_export: bool) -> dict[str, int]:
    """Copia as tabelas (com índices) para um arquivo novo e só então troca o anterior."""
    names = TABLES + (RAW_TABLES if with_export else ())
    tmp = target.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        con.execute("PRAGMA journal_mode = OFF")
        con.execute("PRAGMA synchronous = OFF")
        con.execute("ATTACH DATABASE ? AS src", (str(source),))
        ddl = {(kind, name): (table, sql) for kind, name, table, sql in con.execute(
            "SELECT type, name, tbl_name, sql FROM src.sqlite_master WHERE sql IS NOT NULL")}
        missing = [t for t in names if ("table", t) not in ddl]
        if missing:
            raise loader.LoadError(f"faltam tabelas no banco: {', '.join(missing)}")
        counts = {}
        for t in names:
            con.execute(ddl[("table", t)][1])
            counts[t] = con.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t}").rowcount
        for (kind, _), (table, sql) in ddl.items():
            if kind == "index" and table in names:
                con.execute(sql)
        con.commit()
        for t, n in counts.items():
            if con.execute(f"SELECT COUNT(*) FROM src.{t}").fetchone()[0] != n:
                raise loader.LoadError(f"a cópia de {t} ficou incompleta")
        con.execute("DETACH DATABASE src")
        con.execute("ANALYZE")
        con.commit()
        if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise loader.LoadError("o banco gerado não passou na verificação de integridade")
    except BaseException:
        con.close()
        tmp.unlink(missing_ok=True)
        raise
    con.close()
    os.replace(tmp, target)
    return counts


def check_destination(bucket: str) -> None:
    if not bucket or bucket in config.CURRENT_VERSION_BUCKETS:
        raise loader.LoadError(f"o bucket '{bucket}' não é o da versão 2.0; nada foi enviado")


def upload(path: Path, bucket: str, project: str) -> None:
    check_destination(bucket)
    from google.cloud import storage       # só quem publica precisa do pacote
    try:
        storage.Client(project=project).bucket(bucket).blob(config.PUBLISHED_BLOB).upload_from_filename(str(path))
    except Exception as e:                 # rede, credencial ou bucket inexistente
        raise loader.LoadError(f"falha no envio para gs://{bucket}: {e}") from e
