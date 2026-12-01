"""
test_v2_base100.py — Crescimento base 100 (feature 020): GET /api/v2/evolution/base100.

Constitution II: HTTP-level tests against the real FastAPI app with the synthetic DB of
tests/v2_fixtures.py; caminho feliz, os dois modos, piso da instituição avulsa e erros.
"""

import sys
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_DASHBOARD_ROOT = Path(__file__).parent.parent
if str(_DASHBOARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD_ROOT))

from tests import v2_fixtures as F  # noqa: E402

LAST, BASE = "2026-08", "2025-08"     # último mês da base sintética e a data-base padrão (12 meses antes)
GROUP_OF = {u: g for u, (_n, g) in F.INSTITUTIONS.items()}


def month_value(uuid: str, ym: str, fn=F.cpf) -> int | None:
    """Valor do mês = última semana do mês com dado (mesma regra da aba)."""
    vals = [fn(uuid, i) for i, w in enumerate(F.WEEKS) if w[:7] == ym and fn(uuid, i) is not None]
    return vals[-1] if vals else None


def group_value(group: str, ym: str, members=None) -> int:
    uuids = members or [u for u in F.INSTITUTIONS if group == "eco" or GROUP_OF[u] == group]
    return sum(v for v in (month_value(u, ym) for u in uuids) if v is not None)


@pytest.fixture(scope="module")
def monkeypatch_module():
    from _pytest.monkeypatch import MonkeyPatch
    mp = MonkeyPatch()
    yield mp
    mp.undo()


@pytest_asyncio.fixture(scope="module")
async def client(tmp_path_factory, monkeypatch_module):
    import config
    monkeypatch_module.setattr(config, "DB_PATH", F.build_db(tmp_path_factory.mktemp("b100") / "b100.db"))
    import importlib
    import server
    importlib.reload(server)
    async with AsyncClient(transport=ASGITransport(app=server.app), base_url="http://test") as c:
        yield c


async def _get(client, status=200, **params):
    r = await client.get("/api/v2/evolution/base100", params=params)
    assert r.status_code == status, r.text
    return r.json()


def by_key(d):
    return {g["key"]: g for g in d["groups"]}


@pytest.mark.asyncio
async def test_default_base_groups_and_index(client):
    d = await _get(client)
    assert d["base"] == BASE and d["last"] == LAST and d["mode"] == "all" and d["floor"] == 30_000
    g = by_key(d)
    assert list(g) == ["eco", "neo_banks", "itps", "incumbentes", "outros"]
    for key in ("eco", "neo_banks", "itps", "incumbentes"):
        expected = group_value(key, LAST) / group_value(key, BASE) * 100
        assert g[key]["index"][-1] == pytest.approx(expected), key
        assert g[key]["index"][d["points"].index(BASE)] == pytest.approx(100.0)
        assert g[key]["index"][d["points"].index(BASE) - 1] is None
    assert g["itps"]["index"][-1] > 100            # Belvo cresce; Klavi fica parada
    assert g["eco"]["n_base"] == 5 and g["eco"]["n_last"] == 6   # Shopee estreou depois
    assert g["outros"]["base_value"] is None and g["outros"]["index"][-1] is None


@pytest.mark.asyncio
async def test_cohort_keeps_only_institutions_present_at_base(client):
    d = await _get(client, mode="cohort")
    g = by_key(d)
    members = [u for u in F.INSTITUTIONS if u != "rec-shop"]
    expected = group_value("eco", LAST, members) / group_value("eco", BASE, members) * 100
    assert g["eco"]["index"][-1] == pytest.approx(expected)
    assert g["eco"]["n_last"] == 5
    everyone = by_key(await _get(client))["eco"]["index"][-1]
    assert everyone > g["eco"]["index"][-1]        # a estreante só entra em "Todas"


@pytest.mark.asyncio
async def test_chosen_base_and_institutions(client):
    d = await _get(client, base="2026-01", institutions="rec-nu,rec-klavi,nao-existe")
    assert d["base"] == "2026-01"
    inst = {i["uuid"]: i for i in d["institutions"]}
    assert list(inst) == ["rec-nu", "rec-klavi"]
    assert inst["rec-nu"]["index"][-1] == pytest.approx(month_value("rec-nu", LAST) / month_value("rec-nu", "2026-01") * 100)
    assert inst["rec-nu"]["group"] == "neo_banks" and inst["rec-nu"]["below_floor"] is False
    assert inst["rec-klavi"]["index"][-1] == pytest.approx(100.0)   # PF constante


@pytest.mark.asyncio
async def test_institution_below_floor_has_no_index(client, monkeypatch):
    d = await _get(client, metric="unique_pj", base="2024-09", institutions="rec-klavi,rec-nu")
    assert d["floor"] == 1_000                     # PJ tem piso próprio, bem abaixo dos 30 mil do PF
    assert all(not i["below_floor"] for i in d["institutions"])   # Klavi tem 1.200 em set/24
    # A base sintética não tem PJ abaixo de 1 mil num fim de mês: sobe o piso para exercitar a regra.
    from services import v2_metrics as M
    monkeypatch.setitem(M.BASE100_FLOOR, "unique_pj", 2_000)
    k, nu = (await _get(client, metric="unique_pj", base="2024-09", institutions="rec-klavi,rec-nu"))["institutions"]
    assert k["below_floor"] is True and all(v is None for v in k["index"])
    assert k["base_value"] == month_value("rec-klavi", "2024-09", F.cnpj)
    assert nu["below_floor"] is False and nu["index"][-1] is not None


@pytest.mark.asyncio
async def test_pf_floor_is_30_mil(client):
    d = await _get(client, base="2024-09", institutions="rec-nu")
    assert d["floor"] == 30_000 and d["institutions"][0]["below_floor"] is False


@pytest.mark.asyncio
async def test_api_metric_uses_calls_in_30_days(client):
    d = await _get(client, metric="api")
    assert d["groups"][0]["index"][-1] is not None and d["groups"][0]["last_value"] > 0


@pytest.mark.asyncio
async def test_errors(client):
    await _get(client, status=422, base=LAST)
    await _get(client, status=422, base="2019-01")
    await _get(client, status=422, base="agosto")
    await _get(client, status=422, mode="x")
    await _get(client, status=422, metric="x")
    await _get(client, status=422, institutions=",".join(f"u{i}" for i in range(6)))
