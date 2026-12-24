"""
config.py — caminho do banco da versão 2.0 (portal novo)
========================================================
Ordem de resolução do DB_PATH:
  1. OPF_PORTAL_DB_PATH (escolha explícita)
  2. ../loader-portal/data/opf_portal.db   (dev local: banco gerado pelo loader-portal)
  3. ./data/opf_portal.db                  (contêiner: baixado pelo entrypoint)

A variável OPF_DB_PATH e o banco da versão atual são ignorados de propósito: sem o banco da
versão 2.0 o painel não sobe (FR-003).
"""

import os
import sqlite3
from pathlib import Path

_BASE_DIR = Path(__file__).parent

LOG_DIR = _BASE_DIR / "logs"

_LOADER_DB = _BASE_DIR.parent / "loader-portal" / "data" / "opf_portal.db"
_LOCAL_DB = _BASE_DIR / "data" / "opf_portal.db"


def resolve_db_path(env=os.environ, loader_db: Path = _LOADER_DB, local_db: Path = _LOCAL_DB) -> Path:
    if env.get("OPF_PORTAL_DB_PATH"):
        return Path(env["OPF_PORTAL_DB_PATH"])
    return loader_db if loader_db.exists() else local_db


DB_PATH = resolve_db_path()


class DatabaseUnavailable(RuntimeError):
    """Banco da versão 2.0 ausente ou de outra versão."""


def connect(**kwargs) -> sqlite3.Connection:
    """Conexão somente leitura. Um caminho inexistente é erro, nunca um banco vazio novo."""
    path = Path(DB_PATH)
    if not path.is_file():
        raise DatabaseUnavailable(f"Banco da versão 2.0 não encontrado: {path}")
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, **kwargs)
    con.execute("PRAGMA busy_timeout = 3000")
    con.execute("PRAGMA cache_size = -4096")
    con.execute("PRAGMA mmap_size = 268435456")
    con.execute("PRAGMA temp_store = MEMORY")
    return con


REQUIRED_TABLES = ("source_info", "institutions", "reviewed_gaps", "unique_consents", "active_totals_weekly",
                   "api_receptor_weekly", "api_group_weekly", "api_status_weekly", "api_endpoint_weekly", "payment_weekly")


def check_database() -> None:
    """Chamada na partida: para com mensagem clara se o banco faltar ou não for o da versão 2.0."""
    hint = "Gere o banco com `python main.py carregar` em loader-portal/ ou defina OPF_PORTAL_DB_PATH."
    try:
        con = connect()
    except DatabaseUnavailable as e:
        raise DatabaseUnavailable(f"{e}. {hint}") from None
    missing = list(REQUIRED_TABLES)
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        missing = [t for t in REQUIRED_TABLES if t not in have]
        if not missing and not con.execute("SELECT 1 FROM source_info WHERE id = 1").fetchone():
            missing = ["source_info (vazia)"]
    except sqlite3.DatabaseError:
        pass
    finally:
        con.close()
    if missing:
        raise DatabaseUnavailable(f"O arquivo {DB_PATH} não é um banco completo da versão 2.0 (falta: {', '.join(missing)}). {hint}")
