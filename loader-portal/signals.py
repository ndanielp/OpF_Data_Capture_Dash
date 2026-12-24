"""
signals.py — Regras de detecção de mudanças de comportamento (feature 010; clone para a versão 2.0).

As regras são as da versão atual. Muda só a entrada: cada fonte forma um trecho próprio
(antes do corte; do corte em diante), então nenhuma comparação cruza a troca de fonte.

As funções detect_* são puras: recebem séries semanais já carregadas e devolvem
alertas. Só as funções load_* e api_coverage tocam o banco.

Todos os limites vivem nas constantes abaixo e foram calibrados contra o histórico
de consents.db (jan/2024 – ago/2026) — ver specs/010-deteccao-mudancas-comportamento/.
"""

from __future__ import annotations

import math
import sqlite3
from typing import NamedTuple

import numpy as np
import pandas as pd

# ── Novo entrante (FR-002) ────────────────────────────────────────────────────
NEW_ENTRANT_FLOOR    = 30_000   # consentimentos únicos
NEW_ENTRANT_GROWTH   = 1.5      # ≥ +50% sobre a base
NEW_ENTRANT_LOOKBACK = 4        # observações da própria série
NEW_WINDOW_WEEKS     = 26       # "novo" = até 26 semanas desde a estreia

# ── Variação de consentimentos (FR-003, FR-004) ───────────────────────────────
CONSENT_FLOOR = 30_000
CONSENT_UP    = 0.20
CONSENT_DOWN  = -0.10

# ── Variação de uso de API (FR-005, FR-006) ───────────────────────────────────
API_WINDOW        = 4            # semanas de cada janela (recente e base)
API_FLOOR         = 500_000      # média da base, chamadas/semana (era 1 mi sobre totais que contavam cada chamada duas vezes)
API_UP            = 2.0          # razão relativa ao ecossistema
API_DOWN          = 0.6
API_CONFIRM_WEEKS = 2
API_COVERAGE_MIN  = 0.70         # total da semana vs. mediana das 8 anteriores
API_COVERAGE_LOOKBACK = 8

API_EXCLUDED_GROUPS = ("Resource",)


class Signal(NamedTuple):
    week: str
    signal_type: str          # 'new_entrant' | 'increase' | 'decrease'
    metric: str               # 'unique_consents' | 'active_consents' | 'api_group'
    api_group: str            # '' quando metric não é 'api_group'
    receptor_uuid: str
    receptor: str
    value_prev: float | None
    value_curr: float
    change_pct: float | None
    volume: int


# ── Carga ─────────────────────────────────────────────────────────────────────

def load_consent_series(con: sqlite3.Connection, table: str) -> pd.DataFrame:
    """Série semanal por receptor: colunas date, receptor_uuid, receptor, total.
    `receptor` é o nome mais recente do identificador."""
    queries = {
        "unique_consents": "SELECT date, receptor_uuid, receptor, total FROM unique_consents",
        "active_consents": "SELECT date, uuid AS receptor_uuid, name AS receptor, total "
                           "FROM active_totals_weekly WHERE role = 'client'",
    }
    df = pd.read_sql(queries[table], con)
    if df.empty:
        return df
    df = df.sort_values(["receptor_uuid", "date"]).reset_index(drop=True)
    df["receptor"] = df["receptor_uuid"].map(df.groupby("receptor_uuid")["receptor"].last())
    return df


def load_api_pivot(con: sqlite3.Connection) -> tuple[pd.DataFrame, dict[str, str]]:
    """Pivô de api_group_weekly: índice = todas as semanas da tabela (eixo de
    calendário), colunas = (receptor_uuid, grp), valores = req_week.
    Devolve também o nome mais recente de cada receptor."""
    placeholders = ",".join("?" for _ in API_EXCLUDED_GROUPS)
    df = pd.read_sql(
        f"SELECT date, receptor_uuid, receptor, grp, req_week FROM api_group_weekly "
        f"WHERE grp NOT IN ({placeholders})",
        con, params=list(API_EXCLUDED_GROUPS),
    )
    if df.empty:
        return pd.DataFrame(), {}
    df = df.sort_values("date")
    names = df.groupby("receptor_uuid")["receptor"].last().to_dict()
    pivot = df.pivot_table(index="date", columns=["receptor_uuid", "grp"],
                           values="req_week", aggfunc="sum").sort_index()
    return pivot, names


def load_api_calls(con: sqlite3.Connection, cut: str) -> pd.DataFrame:
    """Total semanal usado pela trava de cobertura. No histórico, a mesma soma da versão atual
    (que inclui os dois níveis de api_requests), para os alertas antigos saírem iguais."""
    return pd.read_sql(
        "SELECT date, SUM(total) AS calls FROM api_requests "
        "WHERE status = 200 AND api <> 'consents' AND date < ? GROUP BY date "
        "UNION ALL SELECT date, SUM(total) FROM api_receptor_weekly "
        "WHERE status = 200 AND date >= ? GROUP BY date ORDER BY date", con, params=[cut, cut])


def api_coverage(df: pd.DataFrame) -> tuple[set[str], list[str]]:
    """Trava de coleta incompleta: só tem alerta de API a semana cujo total for
    ≥ API_COVERAGE_MIN × mediana das semanas anteriores do mesmo trecho."""
    if df.empty:
        return set(), []
    median_prev = (df["calls"]
                   .rolling(API_COVERAGE_LOOKBACK, min_periods=API_WINDOW)
                   .median().shift(1))
    ok = median_prev.isna() | (df["calls"] >= API_COVERAGE_MIN * median_prev)
    return set(df.loc[ok, "date"]), df.loc[~ok, "date"].tolist()


def first_seen(series: pd.DataFrame) -> dict[str, pd.Timestamp]:
    """Semana de estreia de cada receptor."""
    if series.empty:
        return {}
    return pd.to_datetime(series.groupby("receptor_uuid")["date"].min()).to_dict()


def volume_index(unique: pd.DataFrame) -> dict[tuple[str, str], int]:
    """(receptor_uuid, semana) → consentimentos únicos — usado para ordenar o card."""
    if unique.empty:
        return {}
    return {(u, d): int(t) for u, d, t in
            zip(unique["receptor_uuid"], unique["date"], unique["total"])}


def _num(x: float | None) -> float | None:
    """NaN/None → None, para gravar NULL no SQLite."""
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) else x


def _age_weeks(week: str, debut: pd.Timestamp) -> int:
    return (pd.Timestamp(week) - debut).days // 7


# ── Regras ────────────────────────────────────────────────────────────────────

def detect_new_entrants(unique: pd.DataFrame, series_start: str | None = None) -> list[Signal]:
    """FR-002 — receptor recente que estreia ≥ piso, ou cruza o piso crescendo
    ≥ NEW_ENTRANT_GROWTH sobre a observação de NEW_ENTRANT_LOOKBACK posições atrás.

    A janela é por posição na série do próprio receptor (como na calibração): nas
    primeiras semanas a base é a estreia. Quem já estava na primeira semana da
    série não é novo — a coleta começou ali, não a operação.
    """
    if unique.empty:
        return []
    series_start = series_start or unique["date"].min()
    out: list[Signal] = []
    for uuid, g in unique.groupby("receptor_uuid", sort=False):
        dates = g["date"].tolist()
        vals = g["total"].tolist()
        if dates[0] == series_start:
            continue
        debut = pd.Timestamp(dates[0])
        for i, (week, v) in enumerate(zip(dates, vals)):
            if _age_weeks(week, debut) > NEW_WINDOW_WEEKS:
                break
            if v < NEW_ENTRANT_FLOOR:
                continue
            base = None if i == 0 else vals[max(0, i - NEW_ENTRANT_LOOKBACK)]
            if base is None or base == 0 or v >= NEW_ENTRANT_GROWTH * base:
                pct = None if not base else v / base - 1
                out.append(Signal(week, "new_entrant", "unique_consents", "", uuid,
                                  g["receptor"].iat[0], _num(base), float(v), _num(pct), int(v)))
                break  # uma vez por receptor
    return out


def detect_consent_changes(
    series: pd.DataFrame,
    metric: str,
    debut_of: dict[str, pd.Timestamp],
    volume_of: dict[tuple[str, str], int],
) -> list[Signal]:
    """FR-003/FR-004 — semana contra a observação anterior do próprio receptor,
    alerta imediato. Só receptores estabelecidos: mais de NEW_WINDOW_WEEKS de vida
    (antes disso ele só pode ser novo entrante) e ≥ CONSENT_FLOOR consentimentos
    únicos na semana-base. O piso é sempre medido em únicos, também para ativos
    (feature 011, FR-032): ativos são ~1,7× os únicos e um piso próprio deixaria
    passar instituições pequenas.

    A idade vem da estreia em consentimentos únicos (`debut_of`), a mesma para as
    duas métricas; na falta dela, da própria série. Semana ausente não vira queda:
    compara-se com a última observação existente, nunca com zero.
    """
    out: list[Signal] = []
    if series.empty:
        return out
    for uuid, g in series.groupby("receptor_uuid", sort=False):
        dates = g["date"].tolist()
        vals = g["total"].tolist()
        debut = debut_of.get(uuid, pd.Timestamp(dates[0]))
        name = g["receptor"].iat[0]
        for i in range(1, len(vals)):
            prev, cur = vals[i - 1], vals[i]
            if (volume_of.get((uuid, dates[i - 1]), 0) < CONSENT_FLOOR
                    or _age_weeks(dates[i], debut) <= NEW_WINDOW_WEEKS):
                continue
            if not prev:
                continue
            pct = cur / prev - 1
            if pct > CONSENT_UP:
                kind = "increase"
            elif pct < CONSENT_DOWN:
                kind = "decrease"
            else:
                continue
            out.append(Signal(dates[i], kind, metric, "", uuid, name, float(prev),
                              float(cur), pct, volume_of.get((uuid, dates[i]), 0)))
    return out


def detect_api_changes(
    pivot: pd.DataFrame,
    approved_weeks: set[str],
    names: dict[str, str],
    volume_of: dict[tuple[str, str], int],
) -> list[Signal]:
    """FR-005/FR-006 — média das API_WINDOW semanas recentes contra as API_WINDOW
    anteriores, dividida pela mesma razão do ecossistema no grupo de API.

    Dividir pelo ecossistema neutraliza feriados e efeitos gerais (Sexta-feira
    Santa derrubou 26% das chamadas de todo mundo). Exigir API_CONFIRM_WEEKS
    semanas seguidas descarta picos isolados; o alerta sai na semana que confirma,
    uma vez por evento. Receptor × semana ausente é NaN, a média móvel também —
    dado faltante nunca vira queda.
    """
    if pivot.empty:
        return []
    cond = _api_conditions(pivot, approved_weeks)
    weeks, cols = pivot.index.tolist(), pivot.columns.tolist()

    out: list[Signal] = []
    for kind, hit in cond.hits.items():
        confirmed = hit.astype(int).rolling(API_CONFIRM_WEEKS).sum() == API_CONFIRM_WEEKS
        first = (confirmed & ~confirmed.shift(1, fill_value=False)).to_numpy()
        for r, c in zip(*first.nonzero()):
            uuid, grp = cols[c]
            week = weeks[r]
            out.append(Signal(week, kind, "api_group", grp, uuid, names.get(uuid, ""),
                              float(cond.base.iat[r, c]), float(cond.recent.iat[r, c]),
                              float(cond.rel[r, c] - 1), volume_of.get((uuid, week), 0)))
    return out


class _ApiConditions(NamedTuple):
    recent: pd.DataFrame
    base: pd.DataFrame
    rel: np.ndarray
    hits: dict[str, pd.DataFrame]   # 'increase' | 'decrease' → semana × (receptor, grupo)


def _api_conditions(pivot: pd.DataFrame, approved_weeks: set[str]) -> _ApiConditions:
    """Regra 4v4 ajustada pelo ecossistema, comum aos alertas e ao 'em observação'."""
    w = API_WINDOW
    recent = pivot.rolling(w).mean()
    base = pivot.shift(w).rolling(w).mean()

    grp_total = pivot.T.groupby(level="grp").sum().T
    eco = grp_total.rolling(w).mean() / grp_total.shift(w).rolling(w).mean()
    grps = pivot.columns.get_level_values("grp")
    with np.errstate(divide="ignore", invalid="ignore"):  # base 0/NaN — barrada por `eligible`
        rel = (recent / base).to_numpy() / eco[grps].to_numpy()

    eligible = base.to_numpy() >= API_FLOOR
    approved = pivot.index.isin(list(approved_weeks))[:, None]
    hits = {kind: pd.DataFrame(c & eligible & approved)
            for kind, c in (("increase", rel > API_UP), ("decrease", rel < API_DOWN))}
    return _ApiConditions(recent, base, rel, hits)


class Watch(NamedTuple):
    week: str
    confirm_week: str
    direction: str            # 'increase' | 'decrease'
    receptor_uuid: str
    receptor: str
    api_group: str
    value_prev: float
    value_curr: float
    change_pct: float


def detect_api_watch(
    pivot: pd.DataFrame,
    approved_weeks: set[str],
    names: dict[str, str],
) -> list[Watch]:
    """Feature 011, FR-030 — condições de API vistas na semana mais recente que
    ainda não completaram API_CONFIRM_WEEKS semanas seguidas ("em observação").
    Na semana seguinte viram alerta (se mantidas) ou somem (se não)."""
    if pivot.empty:
        return []
    cond = _api_conditions(pivot, approved_weeks)
    last = len(pivot.index) - 1
    week = pivot.index[last]
    confirm_week = (pd.Timestamp(week) + pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    cols = pivot.columns.tolist()

    out: list[Watch] = []
    for kind, hit in cond.hits.items():
        h = hit.to_numpy()
        for c in np.nonzero(h[last])[0]:
            streak = 0
            while last - streak >= 0 and h[last - streak, c]:
                streak += 1
            if streak >= API_CONFIRM_WEEKS:
                continue        # já é alerta confirmado
            uuid, grp = cols[c]
            out.append(Watch(week, confirm_week, kind, uuid, names.get(uuid, ""), grp,
                             float(cond.base.iat[last, c]), float(cond.recent.iat[last, c]),
                             float(cond.rel[last, c] - 1)))
    return out
