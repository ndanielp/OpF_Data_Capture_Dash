"""Esquema de opf_portal.db e tabelas derivadas. Todo o DDL da versão 2.0 vive aqui.

`source` vale 'antigo' (histórico migrado) ou 'portal' (arquivos do portal novo).
Nenhuma função deste módulo faz commit: quem abre a transação decide (research.md, R14).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_info (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    cut_week TEXT NOT NULL, cut_month TEXT NOT NULL, payments_through TEXT,
    cloned_at TEXT NOT NULL, loaded_at TEXT, config_sha TEXT
);
CREATE TABLE IF NOT EXISTS file_editions (
    dataset TEXT NOT NULL, month TEXT NOT NULL, edition INTEGER NOT NULL, sha256 TEXT NOT NULL,
    data_from TEXT, data_through TEXT, computed_at TEXT, rows INTEGER, path TEXT NOT NULL,
    downloaded_at TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('valid','rejected')),
    reason TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (dataset, month, sha256)
);
CREATE TABLE IF NOT EXISTS institutions (
    uuid TEXT PRIMARY KEY, name TEXT NOT NULL, portal_name TEXT NOT NULL DEFAULT '',
    first_week TEXT NOT NULL, is_receptor INTEGER NOT NULL, source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conglomerate_members (
    institution_uuid TEXT PRIMARY KEY, institution_name TEXT NOT NULL,
    conglomerate_uuid TEXT NOT NULL, origin TEXT NOT NULL, replaced_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS institution_consents (
    date TEXT NOT NULL, institution_uuid TEXT NOT NULL, role TEXT NOT NULL,
    conglomerate_uuid TEXT NOT NULL, active INTEGER, pf INTEGER, pj INTEGER,
    day_used TEXT NOT NULL, edition TEXT NOT NULL,
    PRIMARY KEY (date, institution_uuid, role)
);
CREATE TABLE IF NOT EXISTS reviewed_gaps (
    conglomerate_uuid TEXT NOT NULL, role TEXT NOT NULL, week TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('lacuna','manter')), reason TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (conglomerate_uuid, role, week)
);
CREATE TABLE IF NOT EXISTS institution_requests (
    date TEXT NOT NULL, institution_uuid TEXT NOT NULL, role TEXT NOT NULL,
    conglomerate_uuid TEXT NOT NULL, api TEXT NOT NULL, endpoint_id INTEGER NOT NULL,
    endpoint TEXT NOT NULL DEFAULT '', status INTEGER NOT NULL, total INTEGER NOT NULL,
    source TEXT NOT NULL, edition TEXT NOT NULL,
    PRIMARY KEY (date, institution_uuid, role, api, endpoint_id, status)
);
CREATE TABLE IF NOT EXISTS unique_consents (
    date TEXT NOT NULL, receptor TEXT NOT NULL, receptor_uuid TEXT NOT NULL,
    cpf INTEGER NOT NULL DEFAULT 0, cnpj INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL, day_used TEXT, source TEXT NOT NULL, edition TEXT,
    PRIMARY KEY (date, receptor_uuid)
);
CREATE TABLE IF NOT EXISTS active_totals_weekly (
    date TEXT NOT NULL, uuid TEXT NOT NULL, role TEXT NOT NULL, name TEXT NOT NULL,
    total INTEGER NOT NULL, day_used TEXT, source TEXT NOT NULL, edition TEXT,
    PRIMARY KEY (date, uuid, role)
);
CREATE TABLE IF NOT EXISTS api_requests (
    date TEXT NOT NULL, receptor TEXT NOT NULL, receptor_uuid TEXT NOT NULL,
    transmitter TEXT NOT NULL DEFAULT '', transmitter_uuid TEXT NOT NULL DEFAULT '',
    api TEXT NOT NULL, endpoint TEXT NOT NULL DEFAULT '', endpoint_id INTEGER NOT NULL DEFAULT 0,
    status INTEGER NOT NULL, total INTEGER NOT NULL DEFAULT 0, fetched_at TEXT NOT NULL,
    source TEXT NOT NULL, edition TEXT,
    PRIMARY KEY (date, receptor_uuid, transmitter_uuid, api, endpoint_id, status)
);
CREATE TABLE IF NOT EXISTS api_receptor_weekly (
    date TEXT NOT NULL, receptor_uuid TEXT NOT NULL, receptor TEXT NOT NULL,
    status INTEGER NOT NULL, total INTEGER NOT NULL, source TEXT NOT NULL,
    PRIMARY KEY (date, receptor_uuid, status)
);
-- consents_total nulo = sem consentimentos na semana (lacuna); as chamadas continuam contadas.
CREATE TABLE IF NOT EXISTS api_group_weekly (
    date TEXT NOT NULL, receptor_uuid TEXT NOT NULL, receptor TEXT NOT NULL DEFAULT '',
    grp TEXT NOT NULL, req_week INTEGER NOT NULL DEFAULT 0, consents_total INTEGER,
    source TEXT NOT NULL,
    PRIMARY KEY (date, receptor_uuid, grp)
);
CREATE TABLE IF NOT EXISTS api_status_weekly (
    date TEXT NOT NULL, receptor_uuid TEXT NOT NULL, receptor TEXT NOT NULL DEFAULT '',
    transmitter_uuid TEXT NOT NULL DEFAULT '', transmitter TEXT NOT NULL DEFAULT '',
    status INTEGER NOT NULL, total INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL,
    PRIMARY KEY (date, receptor_uuid, transmitter_uuid, status)
);
-- endpoint_id = 0 aqui é o resto da API sem endpoint conhecido (em institution_requests é o total).
CREATE TABLE IF NOT EXISTS api_endpoint_weekly (
    date TEXT NOT NULL, receptor_uuid TEXT NOT NULL, receptor TEXT NOT NULL DEFAULT '',
    api TEXT NOT NULL, endpoint_id INTEGER NOT NULL, endpoint TEXT NOT NULL DEFAULT '',
    total INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL,
    PRIMARY KEY (date, receptor_uuid, api, endpoint_id)
);
CREATE TABLE IF NOT EXISTS endpoint_history (
    fetched_at TEXT NOT NULL, api TEXT NOT NULL, endpoint_id INTEGER NOT NULL,
    endpoint_label TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'fallback',
    PRIMARY KEY (fetched_at, api, endpoint_id)
);
CREATE TABLE IF NOT EXISTS active_consents (
    receptor_uuid TEXT NOT NULL, transmitter_uuid TEXT NOT NULL, date TEXT NOT NULL,
    total INTEGER NOT NULL, fetched_at TEXT NOT NULL,
    receptor TEXT NOT NULL DEFAULT '', transmitter TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (receptor_uuid, transmitter_uuid, date)
);
CREATE TABLE IF NOT EXISTS payment_api_requests (
    date TEXT NOT NULL, receptor TEXT NOT NULL, receptor_uuid TEXT NOT NULL,
    transmitter TEXT NOT NULL DEFAULT '', transmitter_uuid TEXT NOT NULL DEFAULT '',
    api TEXT NOT NULL, endpoint TEXT NOT NULL DEFAULT '', endpoint_id INTEGER NOT NULL DEFAULT 0,
    status INTEGER NOT NULL, total INTEGER NOT NULL DEFAULT 0, fetched_at TEXT NOT NULL,
    PRIMARY KEY (date, receptor_uuid, transmitter_uuid, api, endpoint_id, status)
);
CREATE TABLE IF NOT EXISTS payment_weekly (
    date TEXT NOT NULL, receptor_uuid TEXT NOT NULL, receptor TEXT NOT NULL DEFAULT '',
    transmitter_uuid TEXT NOT NULL, transmitter TEXT NOT NULL DEFAULT '', api TEXT NOT NULL,
    endpoint_id INTEGER NOT NULL, status INTEGER NOT NULL, total INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (date, receptor_uuid, transmitter_uuid, endpoint_id, status)
);
CREATE TABLE IF NOT EXISTS behavior_signals (
    week TEXT NOT NULL, signal_type TEXT NOT NULL, metric TEXT NOT NULL,
    api_group TEXT NOT NULL DEFAULT '', receptor_uuid TEXT NOT NULL, receptor TEXT NOT NULL DEFAULT '',
    value_prev REAL, value_curr REAL NOT NULL, change_pct REAL, volume INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (week, signal_type, metric, api_group, receptor_uuid)
);
CREATE TABLE IF NOT EXISTS behavior_watch (
    week TEXT NOT NULL, confirm_week TEXT NOT NULL, direction TEXT NOT NULL,
    receptor_uuid TEXT NOT NULL, receptor TEXT NOT NULL DEFAULT '', api_group TEXT NOT NULL,
    value_prev REAL, value_curr REAL, change_pct REAL,
    PRIMARY KEY (week, receptor_uuid, api_group)
);
CREATE TABLE IF NOT EXISTS behavior_signals_run (
    id INTEGER PRIMARY KEY CHECK (id = 1), computed_at TEXT NOT NULL, consents_through TEXT,
    api_through TEXT, api_skipped_weeks TEXT NOT NULL DEFAULT '[]', signals_total INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_consents_by_receptor ON unique_consents(receptor_uuid, date, total);
CREATE INDEX IF NOT EXISTS idx_atw_uuid     ON active_totals_weekly(uuid, role, date);
CREATE INDEX IF NOT EXISTS idx_agw_receptor ON api_group_weekly(receptor_uuid, date);
CREATE INDEX IF NOT EXISTS idx_asw_receptor ON api_status_weekly(receptor_uuid, date);
CREATE INDEX IF NOT EXISTS idx_aew_receptor ON api_endpoint_weekly(receptor_uuid, date);
CREATE INDEX IF NOT EXISTS idx_payment_weekly_ep_date ON payment_weekly(endpoint_id, date);
"""

GROUP_CASE = """CASE
    WHEN api = 'accounts' THEN 'Conta'
    WHEN api = 'credit-cards-accounts' THEN 'Cartao'
    WHEN api IN ('bank-fixed-incomes','credit-fixed-incomes','variable-incomes','funds','treasure-titles') THEN 'Investimento'
    WHEN api IN ('loans','financings','invoice-financings','unarranged-accounts-overdraft') THEN 'Credito'
    WHEN api = 'exchanges' THEN 'Cambio'
    WHEN api = 'customers' THEN 'Identidade'
    WHEN api = 'resources' THEN 'Resource'
END"""


def open_db(path: Path | str) -> sqlite3.Connection:
    """Abre (e cria, se preciso) o banco. Sem transação implícita: use `transaction`."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, isolation_level=None)
    con.executescript(SCHEMA)
    return con


class transaction:
    """`BEGIN IMMEDIATE … COMMIT`; qualquer exceção desfaz tudo."""

    def __init__(self, con: sqlite3.Connection):
        self.con = con

    def __enter__(self) -> sqlite3.Connection:
        self.con.execute("BEGIN IMMEDIATE")
        return self.con

    def __exit__(self, exc_type, exc, tb) -> None:
        self.con.execute("ROLLBACK" if exc_type else "COMMIT")


def refresh_derived(con: sqlite3.Connection, cut: str) -> None:
    """Refaz as tabelas derivadas do corte em diante. O histórico migrado não é tocado."""
    for table in ("api_receptor_weekly", "api_group_weekly", "api_endpoint_weekly", "api_status_weekly"):
        con.execute(f"DELETE FROM {table} WHERE date >= ?", (cut,))
    con.execute("""
        INSERT INTO api_receptor_weekly (date, receptor_uuid, receptor, status, total, source)
        SELECT r.date, r.conglomerate_uuid, i.name, r.status, SUM(r.total), 'portal'
        FROM institution_requests r JOIN institutions i ON i.uuid = r.conglomerate_uuid
        WHERE r.role = 'client' AND r.endpoint_id = 0 AND r.date >= ?
        GROUP BY r.date, r.conglomerate_uuid, r.status""", (cut,))
    con.execute(f"""
        INSERT INTO api_group_weekly (date, receptor_uuid, receptor, grp, req_week, consents_total, source)
        SELECT r.date, r.uuid, i.name, r.grp, r.total, c.total, 'portal'
        FROM (SELECT date, conglomerate_uuid AS uuid, {GROUP_CASE} AS grp, SUM(total) AS total
              FROM institution_requests
              WHERE role = 'client' AND endpoint_id = 0 AND status = 200 AND date >= ?
              GROUP BY 1, 2, 3 HAVING grp IS NOT NULL) r
        JOIN institutions i ON i.uuid = r.uuid
        LEFT JOIN unique_consents c ON c.date = r.date AND c.receptor_uuid = r.uuid""", (cut,))
    con.execute("""
        INSERT INTO api_endpoint_weekly (date, receptor_uuid, receptor, api, endpoint_id, endpoint, total, source)
        SELECT r.date, r.conglomerate_uuid, i.name, r.api, r.endpoint_id, MAX(r.endpoint), SUM(r.total), 'portal'
        FROM institution_requests r JOIN institutions i ON i.uuid = r.conglomerate_uuid
        WHERE r.role = 'client' AND r.endpoint_id > 0 AND r.status = 200 AND r.date >= ?
        GROUP BY r.date, r.conglomerate_uuid, r.api, r.endpoint_id""", (cut,))
    con.execute("""
        INSERT INTO api_endpoint_weekly (date, receptor_uuid, receptor, api, endpoint_id, endpoint, total, source)
        SELECT r.date, r.conglomerate_uuid, i.name, r.api, 0, '',
               SUM(CASE WHEN r.endpoint_id = 0 THEN r.total ELSE -r.total END) AS rest, 'portal'
        FROM institution_requests r JOIN institutions i ON i.uuid = r.conglomerate_uuid
        WHERE r.role = 'client' AND r.status = 200 AND r.date >= ?
        GROUP BY r.date, r.conglomerate_uuid, r.api HAVING rest > 0""", (cut,))
    con.execute("""
        INSERT INTO api_status_weekly
            (date, receptor_uuid, receptor, transmitter_uuid, transmitter, status, total, source)
        SELECT date, receptor_uuid, MAX(receptor), transmitter_uuid, MAX(transmitter), status, SUM(total), 'portal'
        FROM api_requests WHERE endpoint_id = 0 AND api <> 'consents' AND date >= ?
        GROUP BY date, receptor_uuid, transmitter_uuid, status""", (cut,))
