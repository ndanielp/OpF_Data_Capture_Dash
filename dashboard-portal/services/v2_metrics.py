"""
v2_metrics.py — Cálculos do Dashboard 2.0 (feature 011), adaptados às duas fontes (feature 021).

Funções puras sobre séries semanais em formato largo (índice = semana, colunas =
receptor_uuid). Regras de ritmo, crescimento e Top N: specs/011-dashboard-v2/
research.md (Decisões 5–7) e data-model.md. Só leitura do banco.
"""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from cachetools import TTLCache

import config
from services.constants import GROUP_LABELS_V2, SHORT_NAMES
from services.constants import resolve_institution_group

PACE_WINDOW_DAYS = 28        # ritmo: 4 semanas
TREND_TOLERANCE = 0.10       # ↑/↓ quando o ritmo difere mais de 10% do anterior
MULTIPLIER_ABOVE = 3.0       # crescimento acima de +300% vira multiplicador
DEFAULT_PERIOD_DAYS = 364    # período padrão do crescimento: 52 semanas

METRICS: tuple[str, ...] = ("unique_pf", "unique_pj", "active", "api")
_UNIQUE_COLUMN = {"unique_pf": "cpf", "unique_pj": "cnpj"}

# A chave inclui o mtime da base: dado novo invalida sozinho. O TTL longo evita que a
# leitura agregada das tabelas grandes (até ~1 s) volte a cada 10 minutos (Princípio IV).
_frames: TTLCache = TTLCache(maxsize=64, ttl=24 * 3600)


class TableMissing(Exception):
    """Tabela da base ainda não gerada (ex.: api_status_weekly antes do compute)."""


# ── Base ──────────────────────────────────────────────────────────────────────

def _db_key() -> tuple[str, float]:
    p = Path(config.DB_PATH)
    return str(p), (p.stat().st_mtime if p.exists() else 0.0)


def connect() -> sqlite3.Connection:
    return config.connect()


def _query(sql: str, params: tuple = ()) -> pd.DataFrame:
    key = (_db_key(), sql, params)
    if key in _frames:
        return _frames[key]
    con = connect()
    try:
        df = pd.read_sql(sql, con, params=params)
    except (sqlite3.OperationalError, pd.errors.DatabaseError) as e:
        if "no such table" in str(e):
            raise TableMissing(str(e)) from e
        raise
    finally:
        con.close()
    _frames[key] = df
    return df


# ── Corte entre as fontes (feature 021; specs/021-portal-novo-v2/research.md, R10 e R10-A) ──
#
# Até a semana anterior ao corte vale a fonte antiga; do corte em diante, o portal novo. Toda
# regra que depende disso fica aqui: janelas de 4 semanas nunca misturam fontes, a semana antiga
# do mês do corte não vira ponto mensal e lacuna revisada nunca é tratada como queda.

def source_info() -> dict:
    df = _query("SELECT * FROM source_info WHERE id = 1")
    if df.empty:
        raise config.DatabaseUnavailable("Banco sem source_info.")
    return df.iloc[0].to_dict()


def cut_week() -> pd.Timestamp:
    return pd.Timestamp(source_info()["cut_week"])


def cut_month() -> str:
    return str(source_info()["cut_month"])


def crosses(*weeks) -> bool:
    """As semanas informadas vêm de fontes diferentes?"""
    sides = {pd.Timestamp(w) >= cut_week() for w in weeks if w is not None}
    return len(sides) > 1


def crosses_months(a: str | None, b: str | None) -> bool:
    return bool(a and b and a < cut_month() <= b)


def _by_source(data, fn):
    """Aplica fn a cada trecho de uma só fonte e junta de novo."""
    old = data.index < cut_week()
    if old.all() or not old.any():
        return fn(data)
    return pd.concat([fn(data[old]), fn(data[~old])])


def rolling4(data):
    """Média das últimas 4 semanas, reiniciada no corte."""
    return _by_source(data, lambda d: d.rolling(4, min_periods=1).mean())


def window_mask(index: pd.Index, until: pd.Timestamp) -> np.ndarray:
    """4 semanas até `until`, só da fonte de `until`."""
    m = (index > until - pd.Timedelta(days=PACE_WINDOW_DAYS)) & (index <= until)
    return np.asarray(m & ((index >= cut_week()) == (until >= cut_week())))


def month_mask(index: pd.Index, end: pd.Timestamp) -> np.ndarray:
    """Semanas que podem representar o seu mês. A semana antiga do mês do corte fica de fora:
    esse mês é inteiro da fonte nova (sem isso, uma lacuna em outubro mostraria 02/10)."""
    if end < cut_week():
        return np.ones(len(index), dtype=bool)
    return np.asarray(~((index < cut_week()) & (index.strftime("%Y-%m") == cut_month())))


def gaps(role: str | None) -> pd.DataFrame:
    """Lacunas revisadas de consentimento: uuid, week. role = client (receptor) ou server."""
    if role is None:
        return pd.DataFrame({"uuid": [], "week": pd.to_datetime([])})
    df = _query("SELECT conglomerate_uuid AS uuid, week FROM reviewed_gaps "
                "WHERE decision = 'lacuna' AND role = ?", (role,)).copy()
    df["week"] = pd.to_datetime(df["week"])
    return df


def gaps_at(role: str | None, week: pd.Timestamp) -> set[str]:
    g = gaps(role)
    return set(g.loc[g["week"] == week, "uuid"])


def fill_gaps(wide: pd.DataFrame, role: str | None) -> pd.DataFrame:
    """Repete a última observação nas lacunas revisadas de até 3 semanas, dentro da mesma fonte.
    Serve só a totais e denominadores; a linha da própria instituição continua com a lacuna."""
    g = gaps(role)
    g = g[g["uuid"].isin(wide.columns) & g["week"].isin(wide.index)]
    if g.empty:
        return wide
    filled = _by_source(wide, lambda d: d.ffill(limit=SNAPSHOT_FILL_WEEKS))
    out = wide.copy()
    for uuid, weeks in g.groupby("uuid")["week"]:
        out.loc[list(weeks), uuid] = filled.loc[list(weeks), uuid]
    return out


def consent_mask(uniq: pd.DataFrame, index: pd.Index, columns) -> pd.DataFrame:
    """Chamadas que podem entrar numa razão por consentimento. Do corte em diante, só as de quem
    tem consentimentos na semana; antes, todas (regra da versão atual, histórico inalterado)."""
    ok = uniq.reindex(index=index, columns=columns)
    ok = ok.notna() & (ok > 0)
    ok.loc[index < cut_week()] = True
    return ok


def short_name(name: str) -> str:
    low = (name or "").lower()
    for key, short in SHORT_NAMES:
        if key in low:
            return short
    return (name or "").title()


def _wide(df: pd.DataFrame) -> pd.DataFrame:
    """(date, uuid, value) → índice Timestamp, colunas uuid, NaN onde não há dado."""
    if df.empty:
        return pd.DataFrame()
    w = df.pivot_table(index="date", columns="uuid", values="value", aggfunc="sum")
    w.index = pd.to_datetime(w.index)
    return w.sort_index().astype(float)


def institutions() -> pd.DataFrame:
    """Receptores (com consentimentos ou chamadas), com nome curto e grupo."""
    df = _query("SELECT uuid, name FROM institutions WHERE is_receptor = 1 ORDER BY uuid")
    if df.empty:
        return pd.DataFrame(columns=["uuid", "name", "short", "group"])
    df = df.copy()
    df["short"] = df["name"].map(short_name)
    df["group"] = df["name"].map(resolve_institution_group)
    return df[["uuid", "name", "short", "group"]]


def load_metric(metric: str, status: str = "200") -> pd.DataFrame:
    """Série semanal larga da métrica, sempre pelo que o próprio receptor informou."""
    if metric in _UNIQUE_COLUMN:
        col = _UNIQUE_COLUMN[metric]   # whitelist — nunca vem do usuário
        return _wide(_query(
            f"SELECT date, receptor_uuid AS uuid, SUM({col}) AS value FROM unique_consents "
            "WHERE receptor_uuid <> '' GROUP BY date, receptor_uuid"))
    if metric == "unique_total":
        return _wide(_query(
            "SELECT date, receptor_uuid AS uuid, SUM(total) AS value FROM unique_consents "
            "WHERE receptor_uuid <> '' GROUP BY date, receptor_uuid"))
    if metric == "active":
        return _wide(_query(
            "SELECT date, uuid, total AS value FROM active_totals_weekly WHERE role = 'client'"))
    if metric == "api":
        statuses = {"200": (200,), "500": (500,), "all": (200, 500)}[status]
        ph = ",".join("?" * len(statuses))
        return _wide(_query(
            f"SELECT date, receptor_uuid AS uuid, SUM(total) AS value FROM api_receptor_weekly "
            f"WHERE status IN ({ph}) GROUP BY date, receptor_uuid", statuses))
    raise ValueError(f"métrica desconhecida: {metric}")


def warm() -> None:
    """Pré-carrega as séries compartilhadas pelas abas (chamado em background no startup)."""
    for metric in ("unique_pf", "unique_pj", "unique_total", "active"):
        load_metric(metric)
    for job in (lambda: [load_metric("api", s) for s in ("200", "500", "all")], load_api_groups,
                load_active_by_transmitter, transmitters, institutions, load_signals, load_watch,
                load_endpoint_weekly, load_endpoint_catalog):
        try:
            job()
        except TableMissing:
            pass


def computed_at() -> str | None:
    try:
        df = _query("SELECT computed_at FROM behavior_signals_run WHERE id = 1")
    except TableMissing:
        return None
    return None if df.empty else str(df.iloc[0, 0])


def collected_at() -> str | None:
    """Data da última carga dos arquivos do portal novo (para o cabeçalho)."""
    return str(source_info().get("loaded_at") or "")[:10] or None


# ── Ritmo e crescimento ───────────────────────────────────────────────────────

def _last_obs(s: pd.Series, at: pd.Timestamp) -> tuple[pd.Timestamp, float] | None:
    s = s[s.index <= at].dropna()
    return (s.index[-1], float(s.iloc[-1])) if len(s) else None


def _trend(cur: float | None, prev: float | None) -> str:
    if cur is None or prev is None or prev == 0:
        return "flat"
    rel = (cur - prev) / abs(prev)
    if rel > TREND_TOLERANCE:
        return "up"
    if rel < -TREND_TOLERANCE:
        return "down"
    return "flat"


def pace_stock(s: pd.Series, week: pd.Timestamp) -> dict | None:
    """Consentimentos (estoque): ganho por dia entre a semana e 4 semanas antes,
    contra o mesmo cálculo 4 semanas antes. Semana ausente → observação anterior
    mais próxima, dividindo pelos dias reais (nunca compara com zero)."""
    cur = _last_obs(s, week)
    if cur is None or cur[0] != week:
        return None
    base = _last_obs(s, week - pd.Timedelta(days=PACE_WINDOW_DAYS))
    if base is None:
        return None
    days = (week - base[0]).days
    per_day = (cur[1] - base[1]) / days
    pct = (cur[1] / base[1] - 1) / days if base[1] > 0 else None
    prev_base = _last_obs(s, base[0] - pd.Timedelta(days=PACE_WINDOW_DAYS))
    prev = (base[1] - prev_base[1]) / (base[0] - prev_base[0]).days if prev_base else None
    cross = crosses(week, base[0], prev_base[0] if prev_base else None)
    return {"per_day": per_day, "pct_per_day": pct, "prev_per_day": prev, "crosses_cut": cross,
            "trend": "flat" if cross else _trend(per_day, prev)}


def pace_stock_total(wide: pd.DataFrame, week: pd.Timestamp, role: str) -> dict | None:
    """Ritmo de uma soma de instituições. Do corte em diante, compara as mesmas instituições nas
    duas pontas: quem está em lacuna numa delas sai das duas, para a volta do dado não virar ganho."""
    if week < cut_week():
        return pace_stock(wide.sum(axis=1, min_count=1), week)
    if week not in wide.index:
        return None
    w = fill_gaps(wide, role)

    def at(day: pd.Timestamp) -> pd.Timestamp | None:
        ok = w.index[w.index <= day]
        return ok[-1] if len(ok) else None

    def sums(a: pd.Timestamp, b: pd.Timestamp) -> tuple[float, float]:
        out = {u for d in (a, b) for u in gaps_at(role, d) if u in w.columns and pd.isna(w.at[d, u])}
        cols = [c for c in w.columns if c not in out]
        return float(w.loc[a, cols].sum()), float(w.loc[b, cols].sum())

    win = pd.Timedelta(days=PACE_WINDOW_DAYS)
    base = at(week - win)
    if base is None:
        return None
    end, start = sums(week, base)
    days = (week - base).days
    per_day = (end - start) / days
    prev_base = at(base - win)
    prev = None
    if prev_base is not None:
        b1, b0 = sums(base, prev_base)
        prev = (b1 - b0) / (base - prev_base).days
    cross = crosses(week, base, prev_base)
    return {"per_day": per_day, "pct_per_day": (end / start - 1) / days if start > 0 else None,
            "prev_per_day": prev, "crosses_cut": cross, "trend": "flat" if cross else _trend(per_day, prev)}


def pace_flow(s: pd.Series, week: pd.Timestamp) -> dict | None:
    """Chamadas (fluxo): média diária nas 4 semanas até a semana, contra as 4 anteriores."""
    win = pd.Timedelta(days=PACE_WINDOW_DAYS)
    recent = s[window_mask(s.index, week)].dropna()
    prior = s[window_mask(s.index, week - win)].dropna()
    if recent.empty:
        return None
    per_day = float(recent.mean()) / 7
    prev = float(prior.mean()) / 7 if not prior.empty else None
    pct = per_day / prev - 1 if prev else None
    cross = not prior.empty and crosses(recent.index[-1], prior.index[-1])
    return {"per_day": per_day, "pct_per_day": None, "prev_per_day": prev, "crosses_cut": cross,
            "change_pct": pct, "trend": "flat" if cross else _trend(per_day, prev)}


def _debut(s: pd.Series) -> pd.Timestamp | None:
    pos = s[s > 0].dropna()
    return pos.index[0] if len(pos) else None


def format_growth(ratio: float | None, debut: pd.Timestamp | None, start: pd.Timestamp,
                  crosses_cut: bool = False) -> dict:
    """`crosses_cut`: as duas pontas vêm de fontes diferentes. Quem aparece pela primeira vez na
    semana do corte não estreou: só não existia na fonte anterior (no_old_source)."""
    out = {"kind": "no_base", "value": None, "debut_month": None, "crosses_cut": False}
    if debut is not None and debut > start:
        if debut == cut_week():
            return {**out, "kind": "no_old_source"}
        return {**out, "kind": "debut", "debut_month": debut.strftime("%Y-%m")}
    if ratio is None or math.isnan(ratio) or math.isinf(ratio):
        return out
    if ratio - 1 > MULTIPLIER_ABOVE:
        return {**out, "kind": "multiplier", "value": ratio, "crosses_cut": bool(crosses_cut)}
    return {**out, "kind": "pct", "value": ratio - 1, "crosses_cut": bool(crosses_cut)}


def _period_start(s: pd.Series, start: pd.Timestamp) -> pd.Timestamp:
    """Início efetivo: estar presente na primeira semana da base não é estreia — a
    coleta começou ali, não a operação (mesma regra da feature 010)."""
    return max(start, s.index.min()) if len(s.index) else start


def growth_stock(s: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> dict:
    """Valor na semana final contra a primeira semana do período."""
    start = _period_start(s, start)
    debut = _debut(s)
    first = s[(s.index >= start)].dropna()
    last = _last_obs(s, end)
    if first.empty or last is None or first.iloc[0] <= 0:
        return format_growth(None, debut, start)
    return format_growth(last[1] / float(first.iloc[0]), debut, start, crosses(first.index[0], last[0]))


def _flow_ends(s: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> tuple[pd.Series, pd.Series]:
    start = _period_start(s, start)
    head = s[window_mask(s.index, start)].dropna()
    if head.empty:   # período começa na primeira semana da base
        win = pd.Timedelta(days=PACE_WINDOW_DAYS)
        head = s[(s.index >= start) & (s.index < start + win) & ((s.index >= cut_week()) == (start >= cut_week()))].dropna()
    return head, s[window_mask(s.index, end)].dropna()


def flow_means(s: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> tuple[float | None, float | None]:
    """Médias semanais das 4 semanas até o início e das 4 até o fim (base do crescimento
    de fluxos: uma semana isolada não vira base), cada uma dentro de uma só fonte."""
    head, tail = _flow_ends(s, start, end)
    return (float(head.mean()) if len(head) else None, float(tail.mean()) if len(tail) else None)


def growth_flow(s: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> dict:
    """Média das 4 semanas até o fim contra a média das 4 semanas até o início."""
    head, tail = _flow_ends(s, start, end)
    start = _period_start(s, start)
    debut = _debut(s)
    if head.empty or tail.empty or head.mean() <= 0:
        return format_growth(None, debut, start)
    return format_growth(float(tail.mean()) / float(head.mean()), debut, start, crosses(head.index[-1], tail.index[-1]))


def _growth_sort_key(g: dict) -> float:
    if g["kind"] == "pct":
        return g["value"]
    if g["kind"] == "multiplier":
        return g["value"] - 1
    return float("-inf")   # estreia / sem base: fim da lista


# ── Ranking ───────────────────────────────────────────────────────────────────

def build_ranking(
    rows: list[dict],
    *,
    sort: str,
    limit: int,
    pinned: Iterable[str],
    excluded: Iterable[str],
    groups: list[str] | None,
) -> tuple[list[dict], list[dict]]:
    """Top N com fixadas e excluídas (data-model.md, "Linha de ranking").

    rows: uma por instituição, com uuid, group, value, pace, growth e
    per_consent_month. `rank` é a posição no ecossistema inteiro pelo critério
    de ordenação, antes de exclusões e filtro de grupos; fixadas ignoram o filtro
    de grupos; fixadas fora do corte voltam ao fim com below_cut=True.
    """
    pinned, excluded = set(pinned), set(excluded)
    keyf = {
        "total": lambda r: r["value"],
        "pace": lambda r: (r["pace"] or {}).get("per_day") if r["pace"] else float("-inf"),
        "growth": lambda r: _growth_sort_key(r["growth"]),
        "per_consent": lambda r: r["per_consent_month"] if r["per_consent_month"] is not None else float("-inf"),
    }[sort]
    ordered = sorted(rows, key=lambda r: (-(keyf(r) if keyf(r) is not None else float("-inf")), r["name"]))
    for i, r in enumerate(ordered, start=1):
        r["rank"] = i
        r["pinned"] = r["uuid"] in pinned
        r["below_cut"] = False

    candidates = [r for r in ordered if r["uuid"] not in excluded
                  and (groups is None or r["group"] in groups or r["pinned"])]
    top = candidates[:limit]
    in_top = {r["uuid"] for r in top}
    below = [dict(r, below_cut=True) for r in ordered
             if r["pinned"] and r["uuid"] not in in_top and r["uuid"] not in excluded]
    # Só as exclusões que mudam o corte: as que estariam no Top N sem a exclusão.
    excl = [{"uuid": r["uuid"], "name": r["name"], "rank": r["rank"]}
            for r in ordered if r["uuid"] in excluded and r["rank"] <= limit]
    return top + below, excl


def filters_label(groups: list[str] | None, excluded: list[dict]) -> str:
    parts = []
    if groups and set(groups) != set(GROUP_LABELS_V2):
        parts.append("só " + " e ".join(GROUP_LABELS_V2[g] for g in GROUP_LABELS_V2 if g in groups))
    if excluded:
        parts.append("sem " + ", ".join(e["name"] for e in excluded))
    return " · ".join(parts)


# ── Alertas (aba "O que mudou?") ─────────────────────────────────────────────

CONSENT_METRICS = ("unique_consents", "active_consents")
_KIND_ORDER = {"decrease": 0, "increase": 0, "mixed": 0, "oscillation": 1, "new_entrant": 2}


def load_signals() -> pd.DataFrame:
    """behavior_signals com mês, grupo e nome curto. TableMissing se ainda não gerada."""
    df = _query("SELECT week, signal_type, metric, api_group, receptor_uuid, receptor, "
                "value_prev, value_curr, change_pct FROM behavior_signals")
    df = df.copy()
    df["month"] = df["week"].str[:7]
    df["group"] = df["receptor"].map(resolve_institution_group)
    df["short"] = df["receptor"].map(short_name)
    return df


def load_watch() -> pd.DataFrame:
    try:
        df = _query("SELECT week, confirm_week, direction, receptor_uuid, receptor, api_group, "
                    "value_prev, value_curr, change_pct FROM behavior_watch")
    except TableMissing:
        return pd.DataFrame(columns=["week", "confirm_week", "direction", "receptor_uuid", "receptor",
                                     "api_group", "value_prev", "value_curr", "change_pct", "group", "short"])
    df = df.copy()
    df["group"] = df["receptor"].map(resolve_institution_group)
    df["short"] = df["receptor"].map(short_name)
    return df


def month_range(last: str, n: int = 12) -> list[str]:
    end = pd.Period(last, freq="M")
    return [str(end - i) for i in range(n - 1, -1, -1)]


def _oscillation_flags(items: list[dict]) -> list[bool]:
    """Queda seguida de alta (ou o contrário) na mesma métrica de consentimento, em
    semanas consecutivas: os dois alertas formam uma oscilação (research.md, Decisão 9)."""
    flags = [False] * len(items)
    for i, a in enumerate(items):
        for j, b in enumerate(items):
            if (j > i and a["metric"] in CONSENT_METRICS and a["metric"] == b["metric"]
                    and {a["signal_type"], b["signal_type"]} == {"increase", "decrease"}
                    and abs((pd.Timestamp(b["week"]) - pd.Timestamp(a["week"])).days) == 7):
                flags[i] = flags[j] = True
    return flags


def _event_kind(items: list[dict]) -> str:
    rest = {i["signal_type"] for i in items if not i["oscillation"]}
    if not rest:
        return "oscillation"
    if rest == {"new_entrant"}:
        return "new_entrant"
    rest.discard("new_entrant")
    return rest.pop() if len(rest) == 1 else "mixed"


def streak(months_with_alert: set[str], month: str) -> int:
    n, p = 0, pd.Period(month, freq="M")
    while str(p) in months_with_alert:
        n, p = n + 1, p - 1
    return n


def group_events(month_rows: pd.DataFrame, all_rows: pd.DataFrame, month: str,
                 item_fmt) -> list[dict]:
    """Uma entrada por instituição no mês: itens, tipo do evento, maior variação e
    reincidência (meses seguidos com alerta até o mês, com resumo do anterior)."""
    events = []
    prev_month = str(pd.Period(month, freq="M") - 1)
    for uuid, g in month_rows.groupby("receptor_uuid", sort=False):
        g = g.sort_values(["week", "metric", "api_group"])
        items = [item_fmt(r) for r in g.to_dict(orient="records")]
        for it, flag in zip(items, _oscillation_flags(items)):
            it["oscillation"] = flag
        mine = all_rows[all_rows["receptor_uuid"] == uuid]
        n = streak(set(mine["month"]), month)
        prev = mine[mine["month"] == prev_month].sort_values("week")
        changes = [abs(i["change_pct"]) for i in items if i["change_pct"] is not None]
        first = g.iloc[0]
        events.append({
            "uuid": uuid, "name": first["short"], "group": first["group"],
            "kind": _event_kind(items),
            "max_abs_change": max(changes) if changes else None,
            "streak_months": n,
            "items": items,
            "previous_month_summary": [item_fmt(r) for r in prev.to_dict(orient="records")] if n >= 2 else None,
        })
    events.sort(key=lambda e: (_KIND_ORDER.get(e["kind"], 0), -(e["max_abs_change"] or 0), e["name"]))
    return events


# ── Instituição (aba "Como opera uma instituição?") ──────────────────────────

def ref_members(compare: str, uuid: str, group_of: dict[str, str], universe: Iterable[str]) -> list[str] | None:
    """Quem entra na referência: None = ecossistema inteiro; 'group' = instituições
    do mesmo grupo (soma do grupo); outro UUID = só ela."""
    if compare == "ecosystem":
        return None
    if compare == "group":
        g = group_of.get(uuid, "outros")
        return [u for u in universe if group_of.get(u, "outros") == g]
    return [compare]


def series_of(wide: pd.DataFrame, members: list[str] | None) -> pd.Series:
    """Soma semanal dos membros (None = todos). Semana sem nenhum dado → NaN."""
    if wide.empty:
        return pd.Series(dtype=float)
    cols = wide.columns if members is None else [c for c in members if c in wide.columns]
    if not len(cols):
        return pd.Series(np.nan, index=wide.index)
    return wide[cols].sum(axis=1, min_count=1)


def per_30_days(weekly: pd.Series) -> pd.Series:
    """Fluxo semanal → equivalente a 30 dias pelas últimas 4 semanas (soma ÷ 28 × 30;
    revisão da aba 4 em 2026-10-05). Semana sem dado não entra na média."""
    return rolling4(weekly) * 30 / 7


def per_consent_30d(calls_weekly: pd.Series, unique_weekly: pd.Series) -> pd.Series:
    """Chamadas em 30 dias ÷ média de consentimentos únicos (PF + PJ) das mesmas 4 semanas."""
    u = rolling4(unique_weekly.reindex(calls_weekly.index))
    return (per_30_days(calls_weekly) / u).where(u > 0)


def paired_sums(calls_wide: pd.DataFrame, unique_wide: pd.DataFrame,
                members: list[str] | None) -> tuple[pd.Series, pd.Series]:
    """Somas de chamadas e de consentimentos únicos de um conjunto (None = todos),
    contando, em cada semana, só os consentimentos de quem teve chamadas naquela
    semana — senão quem não usa API infla o denominador do "por consentimento". Do corte em
    diante vale também o contrário: chamadas de quem está sem consentimentos ficam de fora."""
    cols = [c for c in (calls_wide.columns if members is None else members)
            if c in calls_wide.columns and c in unique_wide.columns]
    if not cols:
        empty = pd.Series(np.nan, index=calls_wide.index)
        return empty, empty
    c = calls_wide[cols]
    c = c.where(consent_mask(unique_wide, c.index, cols))
    u = unique_wide.reindex(calls_wide.index)[cols].where(c.notna() & (c > 0))
    return c.sum(axis=1, min_count=1), u.sum(axis=1, min_count=1)


def monthly_last(s: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Último valor de cada mês do período (research.md, Decisão 8): colunas month,
    week, value. Mês sem nenhum dado fica de fora — nunca vira zero."""
    s = s[(s.index >= start) & (s.index <= end)]
    s = s[month_mask(s.index, end)].dropna()
    if s.empty:
        return pd.DataFrame(columns=["month", "week", "value"])
    df = pd.DataFrame({"week": s.index, "value": s.to_numpy()})
    df["month"] = df["week"].dt.strftime("%Y-%m")
    return df.groupby("month", as_index=False).last()[["month", "week", "value"]]


def load_api_groups() -> pd.DataFrame:
    """api_group_weekly longa (status 200): date (Timestamp), uuid, grp, value."""
    df = _query("SELECT date, receptor_uuid AS uuid, grp, SUM(req_week) AS value "
                "FROM api_group_weekly GROUP BY date, receptor_uuid, grp").copy()
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_status_by_transmitter(uuid: str) -> pd.DataFrame:
    """Chamadas da instituição por transmissor e status. TableMissing sem api_status_weekly."""
    df = _query("SELECT date, transmitter_uuid, MAX(transmitter) AS transmitter, status, SUM(total) AS value "
                "FROM api_status_weekly WHERE receptor_uuid = ? GROUP BY date, transmitter_uuid, status",
                (uuid,)).copy()
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_endpoint_weekly() -> pd.DataFrame:
    """api_endpoint_weekly longa (status 200): date (Timestamp), uuid, api, endpoint_id,
    endpoint, value. endpoint_id = 0 é a parcela sem endpoint identificado. TableMissing
    antes de compute_signals.py criar a tabela (feature 012)."""
    df = _query("SELECT date, receptor_uuid AS uuid, api, endpoint_id, endpoint, total AS value "
                "FROM api_endpoint_weekly").copy()
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_endpoint_catalog() -> pd.DataFrame:
    """Endpoints conhecidos de cada API (api, endpoint_id, endpoint), com o rótulo mais
    recente. Sem endpoint_history, vazio: a lista usa só os endpoints vistos nos dados."""
    try:
        df = _query("SELECT api, endpoint_id, endpoint_label AS endpoint, MAX(fetched_at) AS seen "
                    "FROM endpoint_history GROUP BY api, endpoint_id")
    except TableMissing:
        return pd.DataFrame(columns=["api", "endpoint_id", "endpoint"])
    return df[["api", "endpoint_id", "endpoint"]]


# ── Evolução (aba "Como evolui?") ────────────────────────────────────────────

QUARTER_STABLE = 0.03   # ritmo trimestral "estável" quando a diferença é de até 3 pontos
SNAPSHOT_FILL_WEEKS = 3  # foto de uma semana: lacuna de até 3 semanas usa a observação anterior


def transmitters() -> pd.DataFrame:
    """Transmissores com o nome mais recente, nome curto e grupo (mesmas colunas de institutions)."""
    df = _query("SELECT uuid, name, MAX(date) AS last_date FROM active_totals_weekly "
                "WHERE role = 'server' GROUP BY uuid")
    if df.empty:
        return pd.DataFrame(columns=["uuid", "name", "short", "group"])
    df = df.copy()
    df["short"] = df["name"].map(short_name)
    df["group"] = df["name"].map(resolve_institution_group)
    return df[["uuid", "name", "short", "group"]]


def load_active_by_transmitter() -> pd.DataFrame:
    """Consentimentos ativos por transmissor (o total que cada um informou), formato largo."""
    return _wide(_query("SELECT date, uuid, total AS value FROM active_totals_weekly WHERE role = 'server'"))


def flow_30d(wide: pd.DataFrame) -> pd.DataFrame:
    """Fluxo semanal → equivalente a 30 dias pelas últimas 4 semanas (mesma regra da aba 4),
    mantendo a semana sem coleta como lacuna."""
    return (rolling4(wide) * 30 / 7).where(wide.notna())


def by_point(wide: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, granularity: str) -> pd.DataFrame:
    """Matriz ponto × entidade (research.md, Decisão 8). Mensal = último valor de cada
    entidade dentro do mês; semanal = valor da semana. Sem dado → NaN, nunca zero."""
    w = wide[(wide.index >= start) & (wide.index <= end)]
    if granularity == "week":
        out = w.copy()
        out.index = out.index.strftime("%Y-%m-%d")
        return out
    w = w[month_mask(w.index, end)]
    return w.groupby(w.index.strftime("%Y-%m")).last()


def cut_point(points: list[str]) -> str | None:
    """Primeiro ponto da fonte nova (mês ou semana), se o período tiver pontos das duas."""
    if not points:
        return None
    cut = cut_month() if len(points[0]) == 7 else cut_week().strftime("%Y-%m-%d")
    new = [p for p in points if p >= cut]
    return new[0] if new and points[0] < cut else None


def snapshot(wide: pd.DataFrame, at: pd.Timestamp) -> pd.Series:
    """Valores de cada entidade numa semana; lacuna curta usa a observação anterior,
    para a falta de coleta de uma instituição não mexer na participação das outras. A
    observação repetida é sempre da mesma fonte da semana pedida."""
    w = wide[(wide.index <= at) & ((wide.index >= cut_week()) == (at >= cut_week()))]
    if w.empty:
        return pd.Series(dtype=float)
    return w.ffill(limit=SNAPSHOT_FILL_WEEKS).iloc[-1]


def gap_ends(wide: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, role: str | None) -> set[str]:
    """Quem está em lacuna revisada (longa demais para preencher) no início ou no fim do período."""
    first = wide.index[wide.index >= max(start, wide.index.min())].min()
    out = set()
    for week in (first, end):
        snap = snapshot(wide, week)
        out |= {u for u in gaps_at(role, week) if u in snap.index and pd.isna(snap[u])}
    return out


def share_changes(wide: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, role: str | None = None) -> pd.DataFrame:
    """Participação no início e no fim do período e variação em pontos percentuais.
    Quem estreou depois do início parte de zero e leva o mês de estreia. Quem está em lacuna
    numa das pontas sai das duas: falta de dado não é perda de espaço."""
    start = max(start, wide.index.min())
    wide = wide.drop(columns=list(gap_ends(wide, start, end, role)))
    first = wide.index[wide.index >= start].min()
    a, b = snapshot(wide, first).fillna(0), snapshot(wide, end).fillna(0)
    ta, tb = float(a.sum()), float(b.sum())
    df = pd.DataFrame({"share_start": a / ta if ta else np.nan, "share_end": b / tb if tb else np.nan})
    df["pp"] = df["share_end"] - df["share_start"]
    debut = {u: _debut(wide[u]) for u in wide.columns}
    late = {u: d for u, d in debut.items() if d is not None and d > start}
    df["no_old_source"] = [late.get(u) == cut_week() for u in df.index]
    df["debut_month"] = [late[u].strftime("%Y-%m") if u in late and late[u] != cut_week() else None for u in df.index]
    df["crosses_cut"] = crosses(first, end)
    return df


def quarterly_pace(monthly: pd.Series, end_month: str) -> dict | None:
    """Crescimento dos últimos 3 meses contra os 3 anteriores, sobre o valor de fim de mês.
    Sem base em algum dos três pontos → None (quem estreou há menos de 6 meses)."""
    end = pd.Period(end_month, freq="M")
    pts = [str(end - 6), str(end - 3), str(end)]
    v0, v3, v6 = (monthly.get(p) for p in pts)
    if any(v is None or pd.isna(v) for v in (v0, v3, v6)) or v0 <= 0 or v3 <= 0:
        return None
    prev, last = float(v3 / v0 - 1), float(v6 / v3 - 1)
    diff = last - prev
    status = "stable" if abs(diff) <= QUARTER_STABLE + 1e-12 else ("accelerating" if diff > 0 else "decelerating")
    return {"prev_quarter": prev, "last_quarter": last, "status": status, "months": pts,
            "crosses_cut": crosses_months(pts[0], pts[2])}


def ecosystem_by_group(values: pd.Series, group_of: dict[str, str]) -> list[dict]:
    total = float(values.sum())
    out = []
    for g in GROUP_LABELS_V2:
        v = float(values[[u for u in values.index if group_of.get(u, "outros") == g]].sum())
        out.append({"group": g, "value": v, "share": v / total if total else None})
    return out


# ── Crescimento base 100 (feature 020; specs/020-evolucao-base100/research.md) ─────────

# Instituição avulsa abaixo do piso na data-base não tem índice (base minúscula dá índice sem sentido).
# PJ tem volumes ~20× menores que PF: com 30 mil, até Itaú e Bradesco ficavam de fora em datas antigas.
BASE100_FLOOR: dict[str, int] = {"unique_pf": 30_000, "unique_pj": 1_000, "active": 30_000, "api": 30_000}
BASE100_MAX_INSTITUTIONS = 5
BASE100_DEFAULT_MONTHS = 12


def base100(metric: str, base: str | None, mode: str, picks: list[str]) -> dict:
    """Índice base 100 por grupo e por instituição. ValueError com a mensagem para o usuário
    quando `base` não serve. Valor mensal = último valor de cada receptor no mês (como a aba);
    chamadas de API em 30 dias."""
    raw = load_metric(metric)
    if raw.empty:
        return {"points": [], "base": None, "last": None, "groups": [], "institutions": [],
                "crosses_cut": False, "cut_point": None, "gaps": []}
    vals = flow_30d(raw) if metric == "api" else raw
    mat = by_point(vals, raw.index.min(), raw.index.max(), "month")
    points = list(mat.index)
    last = len(points) - 1
    if base is None:
        b = max(0, last - BASE100_DEFAULT_MONTHS)
    elif base in points[:last]:
        b = points.index(base)
    else:
        raise ValueError("'base' precisa ser um mês da base anterior ao último (" + points[-1] + ").")

    inst = institutions().set_index("uuid")
    group_of, short_of = inst["group"].to_dict(), inst["short"].to_dict()
    present = set(mat.columns[mat.iloc[b] > 0])

    def index_of(s: pd.Series) -> list:
        v0 = s.iloc[b]
        return [None if i < b or pd.isna(x) or not v0 or pd.isna(v0) else float(x) / float(v0) * 100
                for i, x in enumerate(s)]

    def num(x) -> float | None:
        return None if pd.isna(x) else float(x)

    groups = []
    for key in ("eco",) + tuple(GROUP_LABELS_V2):
        members = [u for u in mat.columns if key == "eco" or group_of.get(u, "outros") == key]
        if mode == "cohort":
            members = [u for u in members if u in present]
        s = mat[members].sum(axis=1, min_count=1) if members else pd.Series(float("nan"), index=mat.index)
        row_b, row_l = mat[members].iloc[b] if members else pd.Series(dtype=float), mat[members].iloc[last] if members else pd.Series(dtype=float)
        groups.append({
            "key": key, "label": "Ecossistema" if key == "eco" else GROUP_LABELS_V2[key],
            "values": [num(x) for x in s], "index": index_of(s),
            "base_value": num(s.iloc[b]), "last_value": num(s.iloc[last]),
            "n_base": int((row_b > 0).sum()), "n_last": int((row_l > 0).sum()),
        })

    out_inst = []
    for u in dict.fromkeys(picks):
        if u not in mat.columns:
            continue
        s = mat[u]
        below = not (num(s.iloc[b]) or 0) >= BASE100_FLOOR[metric]
        out_inst.append({
            "uuid": u, "name": short_of.get(u, u), "group": group_of.get(u, "outros"),
            "values": [num(x) for x in s], "index": [None] * len(points) if below else index_of(s),
            "base_value": num(s.iloc[b]), "last_value": num(s.iloc[last]), "below_floor": below,
        })
    # Quem existia na data-base e está em lacuna no último mês reduz a soma do grupo: a tela avisa.
    missing = gaps_at(None if metric == "api" else "client", raw.index.max())
    return {"points": points, "base": points[b], "last": points[last], "groups": groups, "institutions": out_inst,
            "crosses_cut": crosses_months(points[b], points[last]), "cut_point": cut_point(points),
            "gaps": [short_of.get(u, u) for u in mat.columns if u in missing and pd.isna(mat.iloc[last][u])]}
