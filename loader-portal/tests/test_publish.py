"""Publicação: o que recusa, o que copia e para onde nunca envia."""

import os
import sqlite3
import time

import pytest

import config
import load as loader
import publish
from conftest import ITP, consent, days, october

DAY = "2026-12-22"


def _report(tmp_path, age_s=-60):
    path = tmp_path / "conferencia" / DAY / "resumo.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("ok")
    os.utime(path, (time.time() - age_s,) * 2)
    return tmp_path / "conferencia"


def test_requires_a_report_newer_than_the_load(env, tmp_path):
    cfg = env.paths.config()
    with pytest.raises(loader.LoadError, match="carregar"):
        publish.check_ready(env.con, cfg, DAY, _report(tmp_path))
    env.load(october(env.inbox))
    publish.check_ready(env.con, cfg, DAY, _report(tmp_path))
    with pytest.raises(loader.LoadError, match="anterior à última carga"):
        publish.check_ready(env.con, cfg, DAY, _report(tmp_path, age_s=86400))
    with pytest.raises(loader.LoadError, match="não há conferência"):
        publish.check_ready(env.con, cfg, "2026-12-01", _report(tmp_path))


def test_refuses_undecided_suspects_and_lists_changed_after_the_load(env, tmp_path):
    rows = [consent(d, ITP, active=5, pf_=3, pj=0) if "2026-10-10" <= d <= "2026-10-23" else
            consent(d, ITP, active=200_000, pf_=120_000) for d in days("2026-09-26", "2026-10-30")]
    env.load(october(env.inbox, consents=rows))
    with pytest.raises(loader.LoadError, match="sem decisão.*receptor, 2026-10-16 a 2026-10-23"):
        publish.check_ready(env.con, env.paths.config(), DAY, _report(tmp_path))
    env.gap(ITP, "client", "2026-10-16", "2026-10-23", "lacuna")
    with pytest.raises(loader.LoadError, match="mudaram depois da carga"):
        publish.check_ready(env.con, env.paths.config(), DAY, _report(tmp_path))
    env.load()
    publish.check_ready(env.con, env.paths.config(), DAY, _report(tmp_path))


def test_published_file_has_only_the_panel_tables(env, tmp_path):
    env.load(october(env.inbox))
    target = tmp_path / "pub.db"
    have = lambda: {r[0] for r in sqlite3.connect(target).execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    counts = publish.build(tmp_path / "novo.db", target, with_export=False)
    assert have() == set(publish.TABLES)
    assert counts["api_receptor_weekly"] == env.q("SELECT COUNT(*) FROM api_receptor_weekly")[0][0] > 0
    publish.build(tmp_path / "novo.db", target, with_export=True)
    assert have() == set(publish.TABLES + publish.RAW_TABLES)
    assert not target.with_suffix(".tmp").exists()


def test_failed_build_keeps_the_previous_file(env, tmp_path):
    target = tmp_path / "pub.db"
    target.write_text("anterior")
    env.con.execute("DROP TABLE payment_weekly")
    env.con.commit()
    with pytest.raises(loader.LoadError, match="payment_weekly"):
        publish.build(tmp_path / "novo.db", target, with_export=False)
    assert target.read_text() == "anterior" and not target.with_suffix(".tmp").exists()


@pytest.mark.parametrize("bucket", ["", *config.CURRENT_VERSION_BUCKETS])
def test_never_uploads_to_the_current_version(bucket, tmp_path):
    with pytest.raises(loader.LoadError, match="versão 2.0"):
        publish.upload(tmp_path / "x.db", bucket, "p")
