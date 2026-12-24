import pytest

import compute_signals
import load as loader
import portal_files as pf
import weekly as wk
from conftest import (BALANCES, BANK, FRESH, ITP, MEMBER, NEW_MEMBER, OLD_MEMBER, build_zip, call, consent, days,
                      october, pair)

WEEKS = ["2026-10-09", "2026-10-16", "2026-10-23", "2026-10-30"]
PAYMENTS = ("payment_weekly", "payment_api_requests", "active_consents")


def test_weeks_and_conglomerate_totals(env):
    r = env.load(october(env.inbox))
    assert r["weeks"] == WEEKS and r["partial"] == ["2026-11-06"]
    # Semana de sábado a sexta: 02/10 (só dois dias de chamadas) não é gravada.
    assert [w for (w,) in env.q("SELECT DISTINCT date FROM institution_requests")] == WEEKS
    # Dois membros somados numa linha, com o nome da base antiga.
    assert env.q("SELECT receptor, cpf, cnpj, total FROM unique_consents WHERE date='2026-10-09' AND receptor_uuid=?", BANK) \
        == [("BANCO ANTIGO", 120_000, 2_000, 122_000)]
    assert env.q("SELECT total FROM api_receptor_weekly WHERE date='2026-10-09' AND receptor_uuid=?", BANK) == [(14_000_000,)]
    assert env.q("SELECT COUNT(*) FROM unique_consents WHERE receptor_uuid=?", MEMBER) == [(0,)]
    assert env.q("SELECT COUNT(*) FROM institution_consents WHERE institution_uuid=? AND role='client'", MEMBER) == [(4,)]
    # Pares: os dois lados por conglomerado.
    assert env.q("SELECT total FROM api_status_weekly WHERE date='2026-10-09' AND receptor_uuid=? AND transmitter_uuid=?", BANK, BANK) == [(14_000_000,)]
    assert env.q("SELECT DISTINCT edition FROM institution_requests") == [("2026-10:1",)]


def test_history_and_payments_do_not_change(env):
    keep = ("unique_consents", "active_totals_weekly", "api_requests", "api_group_weekly", "api_status_weekly",
            "api_endpoint_weekly", "api_receptor_weekly")
    hist = {t: env.q(f"SELECT * FROM {t} WHERE date < '2026-10-09'") for t in keep}
    frozen = {t: env.q(f"SELECT * FROM {t}") for t in PAYMENTS}
    env.load(october(env.inbox))
    assert hist == {t: env.q(f"SELECT * FROM {t} WHERE date < '2026-10-09'") for t in keep}
    assert frozen == {t: env.q(f"SELECT * FROM {t}") for t in PAYMENTS}


def test_second_load_changes_nothing(env):
    env.load(october(env.inbox))
    before = env.dump()
    assert env.load(october(env.inbox))["weeks"] == []
    assert env.dump() == before
    env.load(everything=True)
    assert env.dump() == before


def test_new_edition_replaces_the_month(env):
    env.load(october(env.inbox))
    calls = [call(d, i, n=2_000_000) for d in days("2026-10-01", "2026-10-31") for i in (BANK, ITP)]
    r = env.load(october(env.inbox, edition=2, calls=calls))
    assert r["weeks"] == WEEKS
    assert env.q("SELECT SUM(total) FROM api_receptor_weekly WHERE date='2026-10-09'") == [(28_000_000,)]
    assert env.q("SELECT COUNT(*) FROM institution_requests WHERE institution_uuid=?", MEMBER) == [(0,)]


def test_week_across_months_needs_both(env):
    env.load(october(env.inbox))
    cdays, adays = days("2026-10-31", "2026-11-27"), days("2026-11-01", "2026-11-30")
    nov = {
        pf.CONSENTS: build_zip(env.inbox / "nc.zip", pf.CONSENTS, "2026-11", [consent(d, ITP) for d in cdays], window=(cdays[0], cdays[-1])),
        pf.CALLS: build_zip(env.inbox / "na.zip", pf.CALLS, "2026-11", [call(d, ITP) for d in adays]),
        pf.PAIRS: build_zip(env.inbox / "np.zip", pf.PAIRS, "2026-11", [pair(d, ITP, BANK) for d in adays]),
    }
    r = env.load(nov, month="2026-11")
    assert r["weeks"][0] == "2026-11-06" and r["weeks"][-1] == "2026-11-27" and r["partial"] == ["2026-12-04"]
    assert env.q("SELECT SUM(total) FROM api_receptor_weekly WHERE date='2026-11-06' AND receptor_uuid=?", ITP) == [(7_000_000,)]
    assert env.q("SELECT DISTINCT edition FROM institution_requests WHERE date='2026-11-06'") == [("2026-10:1+2026-11:1",)]


def test_invalid_package_keeps_the_previous_edition(env):
    env.load(october(env.inbox))
    before = {k: v for k, v in env.dump().items() if k != "file_editions"}
    bad = october(env.inbox, edition=2, calls=[call("2026-10-05", BANK, n=-1)])
    bad[pf.CALLS] = build_zip(env.inbox / "x.zip", pf.CALLS, "2026-10", [call("2026-10-05", BANK)], declared=5)
    with pytest.raises(loader.LoadError, match="recusado"):
        env.load(bad)
    assert {k: v for k, v in env.dump().items() if k != "file_editions"} == before
    assert env.q("SELECT COUNT(*) FROM file_editions WHERE status='rejected'") == [(3,)]
    assert len(list((env.paths.files / "recusados").iterdir())) == 3


def test_missing_dataset_is_rejected(env):
    pk = october(env.inbox)
    del pk[pf.PAIRS]
    with pytest.raises(loader.LoadError, match="faltam conjuntos"):
        env.load(pk)


def test_failure_in_the_middle_changes_nothing(env, monkeypatch):
    env.load(october(env.inbox))
    before = env.dump()

    def boom(*a, **k):
        raise RuntimeError("queda")
    monkeypatch.setattr(compute_signals, "compute", boom)   # depois de regravar todas as tabelas de dados
    with pytest.raises(RuntimeError):
        env.load(october(env.inbox, edition=2, calls=[call(d, ITP) for d in days("2026-10-01", "2026-10-31")]))
    assert env.dump() == before


def test_success_error_and_endpoint_levels(env):
    ds = days("2026-10-01", "2026-10-31")
    calls = ([call(d, ITP, code=c, n=10) for d in ds for c in (200, 204, 404, 422, 500)]
             + [call(d, ITP, path="/accounts/v2/accounts/{accountid}/novidade", n=5) for d in ds]
             + [call(d, ITP, path="/api-nova/v1/x", n=7) for d in ds]
             + [call(d, ITP, path="/consents/v3/consents", n=9) for d in ds]
             + [call(d, ITP, base="pcm_reports_payments", n=99) for d in ds]
             + [call(d, ITP, role="server", n=3) for d in ds])
    r = env.load(october(env.inbox, calls=calls))
    assert dict(env.q("SELECT status, total FROM api_receptor_weekly WHERE date='2026-10-09'")) == {200: 7 * 25, 500: 7 * 30}
    assert dict(env.q("SELECT endpoint_id, total FROM api_endpoint_weekly WHERE date='2026-10-09'")) == {39: 140, 0: 35}
    assert set(r["aggregated"].unknown_paths) == {"/accounts/v2/accounts/{accountid}/novidade", "/api-nova/v1/x"}


def test_last_available_day_within_the_week(env):
    rows = [consent(d, ITP, pf_=60_000 + n) for n, d in enumerate(days("2026-09-26", "2026-10-30")) if d not in ("2026-10-09", "2026-10-08")]
    env.load(october(env.inbox, consents=rows))
    assert env.q("SELECT day_used FROM unique_consents WHERE date='2026-10-09' AND receptor_uuid=?", ITP) == [("2026-10-07",)]
    rows = [r for r in rows if not "2026-10-10" <= r[0] <= "2026-10-16"]
    env.load(october(env.inbox, edition=2, consents=rows))
    assert env.q("SELECT 1 FROM unique_consents WHERE date='2026-10-16' AND receptor_uuid=?", ITP) == []


def test_empty_cells_are_missing(env):
    rows = [consent(d, ITP, active="", pf_="", pj="") for d in days("2026-09-26", "2026-10-30")]
    env.load(october(env.inbox, consents=rows))
    assert env.q("SELECT COUNT(*) FROM unique_consents WHERE source='portal'") == [(0,)]
    # As chamadas continuam no mix mesmo sem consentimentos.
    assert env.q("SELECT req_week, consents_total FROM api_group_weekly WHERE date='2026-10-09' AND receptor_uuid=?", ITP) == [(7_000_000, None)]


def test_reporting_institution_swap_counts_once(env):
    old_days, new_days = days("2026-09-26", "2026-10-13"), days("2026-10-14", "2026-10-30")
    rows = [consent(d, OLD_MEMBER) for d in old_days] + [consent(d, NEW_MEMBER) for d in new_days]
    env.load(october(env.inbox, consents=rows))
    assert env.q("SELECT cpf FROM unique_consents WHERE receptor_uuid=? AND source='portal' ORDER BY date", BANK) == [(60_000,)] * 4


def test_suspect_level_is_flagged_every_week_and_gap_keeps_calls(env):
    rows = [consent(d, ITP, active=5, pf_=3, pj=0) if "2026-10-10" <= d <= "2026-10-23" else
            consent(d, ITP, active=200_000, pf_=120_000) for d in days("2026-09-26", "2026-10-30")]
    r = env.load(october(env.inbox, consents=rows))
    assert {(s.week, s.metric) for s in r["suspects"]} == {(w, m) for w in WEEKS[1:3] for m in ("unicos", "ativos")}
    assert [c.weeks for c in wk.group_suspects(r["suspects"])] == [WEEKS[1:3]]

    env.gap(ITP, "client", "2026-10-16", "2026-10-23", "lacuna")
    r = env.load()                       # a mudança na lista refaz tudo, sem arquivo novo
    assert {s.decision for s in r["suspects"]} == {"lacuna"}
    assert [w for (w,) in env.q("SELECT date FROM unique_consents WHERE receptor_uuid=? AND source='portal' ORDER BY date", ITP)] == [WEEKS[0], WEEKS[3]]
    assert env.q("SELECT COUNT(*) FROM api_group_weekly WHERE receptor_uuid=? AND source='portal'", ITP) == [(4,)]
    assert env.q("SELECT pf FROM institution_consents WHERE institution_uuid=? AND date='2026-10-16'", ITP) == [(3,)]
    assert env.q("SELECT 1 FROM behavior_signals WHERE receptor_uuid=? AND week >= '2026-10-09'", ITP) == []


def test_accepted_level_becomes_the_reference():
    series = {("a", "client", "unicos"): {"2026-10-02": 100_000, "2026-10-09": 300_000, "2026-10-16": 310_000}}
    find = lambda gaps: [s.week for s in wk.find_suspects(series, gaps, "2026-10-09")]
    assert find({}) == ["2026-10-09", "2026-10-16"]
    assert find({("a", "client", "2026-10-09"): ("manter", "")}) == ["2026-10-09"]


def test_portal_link_changes(env):
    cfg = env.paths.config()
    assert wk.portal_conglomerate_changes({MEMBER: BANK, NEW_MEMBER: NEW_MEMBER, BANK: BANK}, {}, cfg) == []
    assert wk.portal_conglomerate_changes({}, {FRESH: "Nova", MEMBER: "Membro"}, cfg) == ["Nova (só nos arquivos de chamadas)"]
    assert len(wk.portal_conglomerate_changes({MEMBER: MEMBER, FRESH: BANK}, {}, cfg)) == 2
