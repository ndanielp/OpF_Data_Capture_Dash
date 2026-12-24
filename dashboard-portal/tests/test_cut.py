"""test_cut.py — regras do corte entre as fontes (feature 021), na base que o atravessa."""

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_ROOT = Path(__file__).parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tests import cut_fixtures as C  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def db(tmp_path_factory):
    import config
    mp = pytest.MonkeyPatch()
    path = C.build_db(tmp_path_factory.mktemp("cut") / "cut.db")
    mp.setattr(config, "DB_PATH", path)
    yield path
    mp.undo()


@pytest_asyncio.fixture
async def get(db):
    import server

    async def _get(url: str) -> dict:
        async with AsyncClient(transport=ASGITransport(app=server.app), base_url="http://test") as c:
            r = await c.get("/api/v2" + url)
        assert r.status_code == 200, r.text
        return r.json()
    return _get


def rows(d):
    return {r["name"]: r for r in d["rows"]}


# ── Banco ────────────────────────────────────────────────────────────────────

def test_startup_stops_without_the_portal_database(tmp_path, monkeypatch):
    import config
    missing = tmp_path / "nada.db"
    monkeypatch.setattr(config, "DB_PATH", missing)
    with pytest.raises(config.DatabaseUnavailable, match="não encontrado"):
        config.check_database()
    assert not missing.exists()                       # nunca cria um banco vazio
    sqlite3.connect(tmp_path / "antigo.db").execute("CREATE TABLE unique_consents (date TEXT)").connection.close()
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "antigo.db")
    with pytest.raises(config.DatabaseUnavailable, match="versão 2.0"):
        config.check_database()


def test_startup_accepts_the_portal_database_and_opens_read_only(db):
    import config
    config.check_database()
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        config.connect().execute("DELETE FROM unique_consents")


def test_current_version_variable_is_ignored(tmp_path):
    import config
    loader = tmp_path / "opf_portal.db"
    loader.touch()
    assert config.resolve_db_path({"OPF_DB_PATH": "/x/consents.db"}, loader, tmp_path / "l.db") == loader
    assert config.resolve_db_path({"OPF_DB_PATH": "/x/consents.db"}, tmp_path / "no.db", tmp_path / "l.db") == tmp_path / "l.db"
    assert config.resolve_db_path({"OPF_PORTAL_DB_PATH": "/y.db"}, loader, tmp_path / "l.db") == Path("/y.db")


# ── Cálculos ─────────────────────────────────────────────────────────────────

def test_four_week_average_restarts_at_the_cut():
    from services import v2_metrics as M
    r = M.rolling4(M.load_metric("api")["nu"])
    assert r[pd.Timestamp("2026-10-02")] == 10_000_000
    assert r[pd.Timestamp("2026-10-09")] == 20_000_000      # misturando fontes daria 12,5 mi


def test_october_point_never_comes_from_the_old_source():
    from services import v2_metrics as M
    wide = M.load_active_by_transmitter()
    first, last = wide.index.min(), wide.index.max()
    month = M.by_point(wide, first, last, "month")["t-brad"]
    assert pd.isna(month["2026-10"]) and month["2026-09"] == 3_000_000      # 02/10 tem dado, mas é da fonte antiga
    assert "2026-10" not in M.monthly_last(wide["t-brad"], first, last)["month"].tolist()


def test_flow_pace_uses_one_source_and_flags_the_cut():
    from services import v2_metrics as M
    s = M.load_metric("api")["nu"]
    clean = M.pace_flow(s, pd.Timestamp("2026-11-27"))
    assert clean["crosses_cut"] is False and clean["change_pct"] == pytest.approx(0)
    mixed = M.pace_flow(s, pd.Timestamp("2026-10-30"))
    assert mixed["crosses_cut"] is True and mixed["trend"] == "flat"
    assert mixed["change_pct"] == pytest.approx(1)          # 4 semanas novas contra 4 antigas, sem mistura


@pytest.mark.asyncio
async def test_ecosystem_pace_ignores_who_returns_from_a_gap(get):
    e = (await get("/ranking?metric=unique_pf&end=2026-11-27"))["ecosystem"]
    # Só a Nubank cresce (10 mil por semana). A volta da Shopee (2 mi) e a falta da Pluggy não contam.
    assert e["pace"]["per_day"] == pytest.approx(10_000 / 7)
    assert e["pace"]["crosses_cut"] is True and e["pace"]["trend"] == "flat"


@pytest.mark.asyncio
async def test_ranking_growth_flags_and_gaps(get):
    d = await get("/ranking?metric=unique_pf")
    r = rows(d)
    assert "Pluggy" not in r and d["gaps"] == ["Pluggy"]
    assert r["Nubank"]["growth"]["crosses_cut"] is True
    assert r["Pagueveloz"]["growth"]["kind"] == "no_old_source"
    old = await get("/ranking?metric=unique_pf&end=2026-09-25")
    assert old["gaps"] == [] and rows(old)["Nubank"]["growth"]["crosses_cut"] is False


@pytest.mark.asyncio
async def test_per_consent_leaves_out_calls_without_consents(get):
    d = await get("/ranking?metric=api")
    assert rows(d)["Pluggy"]["per_consent_month"] is None and rows(d)["Pluggy"]["value"] == 8_000_000
    c = [sum(C.calls(u, w)[0] for u in ("nu", "sh", "pv")) for w in C.WEEKS[-4:]]
    # Shopee está em lacuna em 30/10, fora desta janela (06/11 a 27/11).
    k = [sum(C.consents(u, w) for u in ("nu", "sh", "pv")) for w in C.WEEKS[-4:]]
    assert d["ecosystem"]["per_consent_month"] == pytest.approx(sum(c) / 4 * 30 / 7 / (sum(k) / 4))
    inst = await get("/institution/nu")
    assert inst["api_mix"][0]["ref_per_consent"] == pytest.approx(d["ecosystem"]["per_consent_month"])
    ep = await get("/institution/nu/endpoints?api=accounts")
    assert ep["total"]["ref_per_consent"] == pytest.approx(d["ecosystem"]["per_consent_month"])


@pytest.mark.asyncio
async def test_evolution_cut_point_and_gap_is_not_a_loss(get):
    d = await get("/evolution?metric=unique_pf")
    assert d["cut_point"] == "2026-10" and d["headline"]["crosses_cut"] is True and d["gaps"] == ["Pluggy"]
    names = {r["name"]: r for r in d["share_changes"]}
    assert "Pluggy" not in names
    assert names["Pagueveloz"]["no_old_source"] is True and names["Pagueveloz"]["debut_month"] is None
    assert all(r["crosses_cut"] for r in d["share_changes"] + d["quarterly_pace"])
    assert (await get("/evolution?metric=unique_pf&granularity=week"))["cut_point"] == C.CUT
    assert (await get("/evolution?metric=unique_pf&start=2026-10-16"))["cut_point"] is None      # só fonte nova


@pytest.mark.asyncio
async def test_transmitter_totals_and_server_gap(get):
    d = await get("/evolution?metric=active&by=transmitter")
    brad = next(s for s in d["series"] if s["name"] == "Bradesco")
    assert brad["values"][d["points"].index("2026-10")] is None and brad["last"] == 3_000_000


@pytest.mark.asyncio
async def test_base100_flags(get):
    d = await get("/evolution/base100?metric=unique_pf")
    assert (d["crosses_cut"], d["cut_point"], d["gaps"]) == (True, "2026-10", ["Pluggy"])
    after = await get("/evolution/base100?metric=unique_pf&base=2026-10")
    assert after["crosses_cut"] is False


@pytest.mark.asyncio
async def test_institution_share_is_not_inflated_by_a_gap_in_october(get):
    ev = (await get("/institution/nu"))["evolution"]["unique_pf"]
    i = ev["points"].index("2026-10")
    nu = C.consents("nu", "2026-10-30")
    # Pluggy e Shopee em lacuna curta entram no total com o último valor da mesma fonte.
    assert ev["shares"][i] == pytest.approx(nu / (nu + 1_000_000 + 2_000_000 + 500_000))
    assert ev["cut_point"] == "2026-10"


@pytest.mark.asyncio
async def test_transmitters_are_calls_and_show_the_unidentified_part(get):
    d = await get("/institution/nu")
    assert d["transmitters_info"] == {"metric": "api", "week": "2026-11-27"}
    t = d["transmitters"]
    assert [x["name"] for x in t] == ["Itaú", "Bradesco", "Sem transmissor identificado"] and t[-1]["unidentified"] is True
    own = 22_000_000 * 30 / 7                                # sucesso + erro informados pela instituição
    assert sum(x["value"] for x in t) == pytest.approx(own) and sum(x["share"] for x in t) == pytest.approx(1)
    assert t[0]["growth"]["crosses_cut"] is True


@pytest.mark.asyncio
async def test_error_rate_comes_from_the_institution_report(get):
    e = (await get("/institution/nu"))["error_rate"]
    assert e["current"] == pytest.approx(2 / 22)
    assert e["by_transmitter"][0]["value"] == pytest.approx(0.7 / 14.7)      # pares: o 422 não é erro
    october = next(s for s in e["series"] if s["point"] == "2026-10")
    assert october["value"] == pytest.approx(2 / 22)                          # sem a semana antiga de 02/10


@pytest.mark.asyncio
async def test_changes_notice_and_meta(get):
    assert (await get("/changes?month=2026-09"))["notice"] is None
    n = (await get("/changes?month=2026-11"))["notice"]
    assert n == "A fonte mudou em 09/10/2026. Alertas de API voltam na semana de 04/12/2026."
    m = await get("/meta")
    assert m["source"]["cut_week"] == C.CUT and m["source"]["api_alerts_from"] == "2026-12-04" and m["updated_at"] == "2026-12-22"


@pytest.mark.asyncio
async def test_institution_says_when_consents_are_a_reviewed_gap(get):
    pluggy = next(i["uuid"] for i in (await get("/meta"))["institutions"] if i["name"] == "Pluggy" or i["short"] == "Pluggy")
    d = await get(f"/institution/{pluggy}")
    assert d["consents_gap"] is True and d["kpis"]["unique_pf"] is None and d["kpis"]["api"]["value"] > 0
    assert (await get("/institution/nu"))["consents_gap"] is False
