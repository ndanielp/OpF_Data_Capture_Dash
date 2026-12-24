from datetime import date, timedelta

import compute_signals
import signals as S
from conftest import BANK, FRESH, HIST, ITP

CUT = "2026-10-09"
PORTAL = [(date(2026, 10, 9) + timedelta(weeks=n)).isoformat() for n in range(9)]


def add(env, uuid, values, start=0):
    for n, v in enumerate(values):
        if v is not None:
            env.con.execute("INSERT INTO unique_consents VALUES (?,?,?,?,0,?,'x',NULL,'portal','e')", (PORTAL[start + n], uuid, uuid, v, v))
            env.con.execute("INSERT INTO institution_consents VALUES (?,?,'client',?,?,?,0,?,'e')", (PORTAL[start + n], uuid, uuid, v, v, PORTAL[start + n]))


def run(env, **kw):
    found, watch, _ = compute_signals.detect_all(env.con, CUT, **kw)
    return [(s.week, s.signal_type, s.metric, s.receptor_uuid) for s in found if s.week >= CUT], watch


def test_no_comparison_across_the_cut(env):
    add(env, BANK, [300_000, 300_000])     # +146% sobre 02/10, mas são fontes diferentes
    assert run(env)[0] == []


def test_change_inside_the_portal_segment(env):
    add(env, BANK, [300_000, 200_000])
    assert run(env)[0] == [(PORTAL[1], "decrease", "unique_consents", BANK)]


def test_first_seen_at_the_cut_is_established_not_new(env):
    add(env, FRESH, [100_000, 50_000])
    assert run(env)[0] == [(PORTAL[1], "decrease", "unique_consents", FRESH)]


def test_debut_after_the_cut(env):
    add(env, FRESH, [100_000, 50_000], start=1)
    assert run(env)[0] == [(PORTAL[1], "new_entrant", "unique_consents", FRESH)]
    assert run(env, no_debut=frozenset({FRESH}))[0] == []


def test_api_rules_need_eight_portal_weeks(env):
    for n, w in enumerate(PORTAL):
        for u in (BANK, ITP):
            v = 1_000_000 if u == BANK and n >= 4 else 14_000_000
            env.con.execute("INSERT INTO api_group_weekly VALUES (?,?,?,'Conta',?,1,'portal')", (w, u, u, v))
            env.con.execute("INSERT INTO api_receptor_weekly VALUES (?,?,?,200,?,'portal')", (w, u, u, 14_000_000))
    found, watch = run(env)
    # Oito semanas para a primeira condição; o alerta sai na nona, que confirma.
    assert found == [(PORTAL[8], "decrease", "api_group", BANK)] and watch == []
    env.con.execute("DELETE FROM api_group_weekly WHERE date = ?", (PORTAL[8],))
    found, watch = run(env)
    assert found == [] and [(w.week, w.receptor_uuid) for w in watch] == [(PORTAL[7], BANK)]


def test_active_zero_does_not_divide(env):
    env.con.execute("INSERT INTO active_totals_weekly VALUES (?,?,'client','b',0,NULL,'portal','e')", (PORTAL[0], BANK))
    env.con.execute("INSERT INTO active_totals_weekly VALUES (?,?,'client','b',9,NULL,'portal','e')", (PORTAL[1], BANK))
    add(env, BANK, [300_000, 300_000])
    assert run(env)[0] == []


def test_thresholds_are_the_current_ones():
    assert (S.CONSENT_FLOOR, S.CONSENT_UP, S.CONSENT_DOWN, S.API_FLOOR) == (30_000, 0.20, -0.10, 500_000)
    assert HIST[-1] == "2026-10-02"
