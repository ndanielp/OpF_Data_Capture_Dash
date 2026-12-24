import hashlib

import pytest

import migrate
from conftest import BANK, HIST


def test_history_stops_at_the_cut_and_origin_is_untouched(old_db, tmp_path):
    before = hashlib.sha256(old_db.read_bytes()).hexdigest()
    migrate.migrate(old_db, tmp_path / "n.db", tmp_path / "c.db")
    assert hashlib.sha256(old_db.read_bytes()).hexdigest() == before


def test_tables(env):
    for t in ("unique_consents", "api_requests", "api_group_weekly", "api_status_weekly", "api_endpoint_weekly",
              "api_receptor_weekly", "active_totals_weekly"):
        assert env.q(f"SELECT MIN(date), MAX(date), MIN(source), MAX(source) FROM {t}") == [(HIST[0], "2026-10-02", "antigo", "antigo")], t
    # Pagamentos e ativos por par seguem até a última semana da base antiga.
    assert env.q("SELECT MAX(date) FROM payment_weekly") == [("2026-11-27",)]
    assert env.q("SELECT MAX(date) FROM active_consents") == [("2026-11-27",)]
    assert env.q("SELECT total FROM active_totals_weekly WHERE uuid=? AND role='server' AND date='2026-10-02'", BANK) == [(400_000,)]
    assert env.q("SELECT endpoint_label FROM endpoint_history WHERE endpoint_id=1001") == [("Saldos reservados da Conta",)]


def test_refuses_existing_target(old_db, tmp_path):
    migrate.migrate(old_db, tmp_path / "n.db", tmp_path / "c.db")
    with pytest.raises(FileExistsError):
        migrate.migrate(old_db, tmp_path / "n.db", tmp_path / "c.db")
    migrate.migrate(old_db, tmp_path / "n.db", tmp_path / "c.db", redo=True)
    with pytest.raises(ValueError):
        migrate.migrate(old_db, tmp_path / "x.db", old_db)
