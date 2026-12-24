import reconcile
from conftest import BANK, ITP, consent, days, october


def test_report_compares_by_conglomerate_and_proposes(env, tmp_path):
    rows = ([consent(d, BANK, pf_=120_000, active=200_000, cg=BANK) for d in days("2026-09-26", "2026-10-30")]
            + [consent(d, ITP, active=5 if d > "2026-10-16" else 200_000, pf_=3 if d > "2026-10-16" else 120_000)
               for d in days("2026-09-26", "2026-10-30")])
    env.load(october(env.inbox, consents=rows))
    cfg = env.paths.config()
    lines = reconcile.compare(env.con, env.old_copy, cfg)
    by = {(ln.metric, ln.uuid, ln.week): ln for ln in lines if not ln.api}
    assert by[("unicos_pf", BANK, "2026-10-09")].status == "ok"
    assert by[("chamadas_sucesso", BANK, "2026-10-09")].status == "ok"      # dois membros = valor antigo
    assert by[("unicos_pf", ITP, "2026-10-23")].status == "acima de 10%"
    assert by[("unicos_pf", BANK, "2026-11-27")].status == "só no antigo"
    [p], _ = reconcile.propose(env.con, lines, cfg)
    assert (p.case.conglomerate, p.case.weeks, p.decision) == (ITP, ["2026-10-23", "2026-10-30"], "lacuna")

    # A conferência mostra o valor publicado mesmo depois de a semana virar lacuna.
    env.gap(ITP, "client", "2026-10-23", "2026-10-30", "lacuna")
    env.load()
    out = reconcile.report(env.con, env.old_copy, tmp_path / "conf", cfg := env.paths.config())
    text = out.read_text()
    assert "| ITP ANTIGO | receptor | 23/10 a 30/10 |" in text and "| lacuna | lacuna |" in text
    assert (tmp_path / "conf" / "detalhe.csv").read_text(encoding="utf-8-sig").startswith("metrica;")


def test_low_level_that_recovers_is_the_gap(env):
    """−40% não passa do limite de 50%; o salto de volta é que aparece. A lacuna é o trecho baixo."""
    low = lambda d: d <= "2026-10-16"
    rows = [consent(d, BANK, "server", active=230_000 if low(d) else 410_000) for d in days("2026-09-26", "2026-10-30")]
    env.load(october(env.inbox, consents=rows))
    cfg = env.paths.config()
    proposals, breaks = reconcile.propose(env.con, reconcile.compare(env.con, env.old_copy, cfg), cfg)
    assert [(p.case.weeks, p.decision) for p in proposals] == [(["2026-10-09", "2026-10-16"], "lacuna")]
    [b] = breaks
    assert (b.moved, b.after[0].week) == ("portal novo", "2026-10-23")


def test_small_step_is_reported_without_a_gap(env):
    rows = [consent(d, BANK, "server", active=400_000 if d <= "2026-10-16" else 330_000) for d in days("2026-09-26", "2026-10-30")]
    env.load(october(env.inbox, consents=rows))
    cfg = env.paths.config()
    proposals, [b] = reconcile.propose(env.con, reconcile.compare(env.con, env.old_copy, cfg), cfg)
    assert proposals == [] and b.gap == [] and b.moved == "portal novo"
