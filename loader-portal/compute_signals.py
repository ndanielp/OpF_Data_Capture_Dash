"""Calcula os alertas por trecho de fonte. Não faz commit: roda dentro da transação da carga."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pandas as pd

import signals


def detect_all(con: sqlite3.Connection, cut: str, no_debut: frozenset[str] = frozenset()
               ) -> tuple[list[signals.Signal], list[signals.Watch], dict]:
    unique = signals.load_consent_series(con, "unique_consents")
    active = signals.load_consent_series(con, "active_consents")
    calls = signals.load_api_calls(con, cut)
    pivot, api_names = signals.load_api_pivot(con)
    volume_of = signals.volume_index(unique)

    # Idade pela série completa, contando também as semanas marcadas como lacuna.
    debut_of = signals.first_seen(unique)
    for uuid, first in con.execute(
            "SELECT conglomerate_uuid, MIN(date) FROM institution_consents "
            "WHERE role = 'client' AND (pf IS NOT NULL OR pj IS NOT NULL) GROUP BY 1"):
        debut_of[uuid] = min(debut_of.get(uuid, pd.Timestamp(first)), pd.Timestamp(first))
    start = unique["date"].min() if not unique.empty else cut
    # Quem aparece pela primeira vez no corte já existia: a fonte é que começou ali.
    not_new = {u for u, d in debut_of.items() if d <= pd.Timestamp(cut)} | set(no_debut)
    for uuid, d in debut_of.items():
        if d == pd.Timestamp(cut):
            debut_of[uuid] = min(pd.Timestamp(start), d - pd.Timedelta(weeks=signals.NEW_WINDOW_WEEKS + 1))

    found: list[signals.Signal] = []
    watch: list[signals.Watch] = []
    skipped: list[str] = []
    for portal in (False, True):
        def part(df: pd.DataFrame) -> pd.DataFrame:
            return df if df.empty else df[(df["date"] >= cut) == portal].reset_index(drop=True)
        u, a = part(unique), part(active)
        newcomers = u[~u["receptor_uuid"].isin(not_new)].reset_index(drop=True) if portal and not u.empty else u
        found += signals.detect_new_entrants(newcomers, series_start=start)
        found += signals.detect_consent_changes(u, "unique_consents", debut_of, volume_of)
        found += signals.detect_consent_changes(a, "active_consents", debut_of, volume_of)
        approved, blocked = signals.api_coverage(part(calls))
        skipped += blocked
        p = pivot if pivot.empty else pivot[(pivot.index >= cut) == portal]
        found += signals.detect_api_changes(p, approved, api_names, volume_of)
        if portal:
            watch = signals.detect_api_watch(p, approved, api_names)
    return found, watch, {
        "consents_through": unique["date"].max() if not unique.empty else None,
        "api_through": pivot.index.max() if not pivot.empty else None,
        "api_skipped_weeks": skipped,
    }


def write(con: sqlite3.Connection, found: list[signals.Signal], watch: list[signals.Watch], meta: dict) -> None:
    con.execute("DELETE FROM behavior_signals")
    con.executemany(f"INSERT INTO behavior_signals VALUES ({','.join('?' * 10)})", [tuple(s) for s in found])
    con.execute("DELETE FROM behavior_watch")
    con.executemany(f"INSERT INTO behavior_watch VALUES ({','.join('?' * 9)})", [tuple(w) for w in watch])
    con.execute("INSERT OR REPLACE INTO behavior_signals_run VALUES (1,?,?,?,?,?)",
                (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), meta["consents_through"],
                 meta["api_through"], json.dumps(meta["api_skipped_weeks"]), len(found)))


def compute(con: sqlite3.Connection, cut: str, no_debut: frozenset[str] = frozenset()) -> dict:
    found, watch, meta = detect_all(con, cut, no_debut)
    write(con, found, watch, meta)
    return {**meta, "total": len(found), "watch": len(watch),
            "portal": sum(s.week >= cut for s in found)}
