"""Carga dos arquivos do portal: calcula em memória e grava em uma única transação (R14)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

import compute_signals
import config
import db
import portal_files as pf
import weekly as wk

PAIR_GAP_WARN = 0.005


class LoadError(Exception):
    """A carga parou e nenhum dado publicado mudou."""


class Paths(NamedTuple):
    files: Path = config.FILES_DIR
    endpoints: Path = config.ENDPOINTS_CSV
    conglomerates: Path = config.CONGLOMERATES_CSV
    names: Path = config.NAMES_CSV
    gaps: Path = config.GAPS_CSV

    def config(self) -> wk.Config:
        return wk.load_config(self.endpoints, self.conglomerates, self.names, self.gaps)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def months_back(today: date) -> list[str]:
    """Do mês corrente até o primeiro mês do portal, do mais novo ao mais antigo."""
    out, d = [], today.replace(day=1)
    while d.strftime("%Y-%m") >= config.FIRST_MONTH:
        out.append(d.strftime("%Y-%m"))
        d = (d - timedelta(days=1)).replace(day=1)
    return out


# ── Acervo ───────────────────────────────────────────────────────────────────

def current_editions(con: sqlite3.Connection, files_dir: Path) -> list[pf.Edition]:
    """Edição válida mais recente de cada conjunto e mês."""
    rows = con.execute("""
        SELECT dataset, month, edition, sha256, data_from, data_through, computed_at, rows, path FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY dataset, month ORDER BY downloaded_at DESC, edition DESC) AS n
            FROM file_editions WHERE status = 'valid') WHERE n = 1 ORDER BY month, dataset""").fetchall()
    return [pf.Edition(*r[:8], files_dir / r[8]) for r in rows]


def _register(con: sqlite3.Connection, ed: pf.Edition, files_dir: Path, status: str, reason: str = "") -> None:
    con.execute("INSERT OR REPLACE INTO file_editions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (ed.dataset, ed.month, ed.edition, ed.sha256, ed.data_from, ed.data_through, ed.computed_at,
                 ed.rows, str(ed.path.relative_to(files_dir)), _now(), status, reason))


def receive(con: sqlite3.Connection, month: str, packages: dict[str, Path], files_dir: Path) -> list[pf.Edition]:
    """Confere os três pacotes de um mês. Devolve as edições novas, já no acervo e ainda não registradas.

    Se um falhar, os pacotes novos do mês vão para `recusados/` e a edição anterior continua em uso.
    """
    missing = [d for d in pf.DATASETS if d not in packages]
    known = {(d, s) for d, s in con.execute(
        "SELECT dataset, sha256 FROM file_editions WHERE month = ? AND status = 'valid'", (month,))}
    fresh: list[pf.Edition] = []
    try:
        if missing:
            raise pf.InvalidFile(f"faltam conjuntos no mês: {', '.join(missing)}")
        for ds in pf.DATASETS:
            ed = pf.inspect(packages[ds], ds, month)
            if (ds, ed.sha256) in known:
                continue
            for _ in pf.read_rows(ed):
                pass
            fresh.append(ed)
    except pf.InvalidFile as e:
        for ds, path in packages.items():
            if not path.exists():
                continue
            dest = pf.reject(path, ds, month, files_dir)
            con.execute("INSERT OR REPLACE INTO file_editions VALUES (?,?,0,?,NULL,NULL,NULL,NULL,?,?,'rejected',?)",
                        (ds, month, f"recusado:{dest.stem}", str(dest.relative_to(files_dir)), _now(), str(e)))
        raise LoadError(f"{month} recusado: {e}") from e
    stored = [pf.store(ed.path, ed, files_dir) for ed in fresh]
    for ds, path in packages.items():
        path.unlink(missing_ok=True)      # iguais às já guardadas
    return stored


# ── Carga ────────────────────────────────────────────────────────────────────

def load(con: sqlite3.Connection, new: list[pf.Edition], paths: Paths, *, everything: bool = False,
         cut: str = config.SOURCE_CUT) -> dict:
    """Recalcula as semanas afetadas pelas edições novas (ou todas) e grava tudo de uma vez."""
    cfg = paths.config()
    stored_sha = con.execute("SELECT config_sha FROM source_info").fetchone()[0]
    current = {(e.dataset, e.month): e for e in current_editions(con, paths.files)}
    current.update({(e.dataset, e.month): e for e in new})
    editions = list(current.values())
    if not editions:
        raise LoadError("nenhum arquivo guardado; rode `carregar` sem --sem-baixar")
    done, partial = wk.complete_weeks(editions, cut)
    loaded = {w for (w,) in con.execute("SELECT DISTINCT date FROM institution_requests")}
    if everything or cfg.sha != stored_sha:
        weeks = done
    else:
        weeks = [w for w in done if w not in loaded or any(
            e.data_from <= wk.week_days(w)[-1] and e.data_through >= wk.week_days(w)[0] for e in new)]
    if not weeks and not new:
        return {"weeks": [], "partial": partial, "editions": editions, "new": []}

    needed = [e for e in editions if any(
        e.data_from <= wk.week_days(w)[-1] and e.data_through >= wk.week_days(w)[0] for w in weeks)]
    agg = wk.aggregate(needed, weeks, cfg)
    tags = {ds: wk.edition_tags(needed, ds, weeks) for ds in pf.DATASETS}

    with db.transaction(con):
        for ed in new:
            _register(con, ed, paths.files, "valid")
        _write(con, agg, tags, weeks, cfg, cut)
        summary = _publish_consents(con, cfg, cut)
        db.refresh_derived(con, cut)
        signals = compute_signals.compute(con, cut, cfg.no_debut)
        con.execute("UPDATE source_info SET loaded_at = ?, config_sha = ?", (_now(), cfg.sha))
        _check(con, cut)
    return {"weeks": weeks, "partial": partial, "editions": editions, "new": new, "signals": signals,
            "aggregated": agg, "links": wk.portal_conglomerate_changes(agg.portal_conglomerate, agg.names, cfg),
            **summary, **_quality(con, cfg, cut, weeks)}


def _write(con, agg: wk.Aggregated, tags: dict, weeks: list[str], cfg: wk.Config, cut: str) -> None:
    now = _now()
    marks = ",".join("?" * len(weeks))
    for table in ("institution_consents", "institution_requests", "api_requests"):
        con.execute(f"DELETE FROM {table} WHERE date IN ({marks}) AND date >= ?", (*weeks, cut))

    con.execute("DELETE FROM conglomerate_members")
    con.executemany("INSERT INTO conglomerate_members VALUES (?,?,?,?,?)", [tuple(m) for m in cfg.members.values()])
    con.execute("DELETE FROM reviewed_gaps")
    con.executemany("INSERT INTO reviewed_gaps VALUES (?,?,?,?,?)", [(*k, *v) for k, v in cfg.gaps.items()])

    con.executemany("INSERT INTO institution_consents VALUES (?,?,?,?,?,?,?,?,?)", [
        (w, i, role, cfg.conglomerate(i), r.active, r.pf, r.pj, r.day_used, tags[pf.CONSENTS][w])
        for (w, i, role), r in agg.consents.items()])
    labels = {(api, ep): label for api, ep, label in cfg.endpoints.values()}
    con.executemany("INSERT INTO institution_requests VALUES (?,?,?,?,?,?,?,?,?,'portal',?)", [
        (w, i, role, cfg.conglomerate(i), api, ep, labels.get((api, ep), ""), status, n, tags[pf.CALLS][w])
        for (w, i, role, api, ep, status), n in agg.requests.items()])

    _write_institutions(con, agg, cfg)
    name = dict(con.execute("SELECT uuid, name FROM institutions"))
    con.executemany("INSERT INTO api_requests VALUES (?,?,?,?,?,?,?,?,?,?,?,'portal',?)", [
        (w, name[r], r, name[t], t, api, labels.get((api, ep), ""), ep, status, n, now, tags[pf.PAIRS][w])
        for (w, r, t, api, ep, status), n in agg.pairs.items()])


def _write_institutions(con, agg: wk.Aggregated, cfg: wk.Config) -> None:
    """Conglomerado conhecido mantém o nome; novo recebe o da lista ou o do portal."""
    first: dict[str, str] = {}
    receptors: set[str] = set()
    for w, cg, is_rec in (
            [(w, cfg.conglomerate(i), role == "client") for (w, i, role) in agg.consents]
            + [(w, cfg.conglomerate(i), role == "client") for (w, i, role, *_), n in agg.requests.items() if n]
            + [(k[0], u, u == k[1]) for k, n in agg.pairs.items() if n for u in k[1:3]]):
        first[cg] = min(first.get(cg, w), w)
        if is_rec:
            receptors.add(cg)
    known = dict(con.execute("SELECT uuid, source FROM institutions"))
    for uuid, w in sorted(first.items()):
        portal_name = agg.names.get(uuid, "")
        if uuid in known:
            con.execute("""UPDATE institutions SET portal_name = COALESCE(NULLIF(?, ''), portal_name),
                           first_week = MIN(first_week, ?), is_receptor = MAX(is_receptor, ?) WHERE uuid = ?""",
                        (portal_name, w, uuid in receptors, uuid))
            if known[uuid] == "portal" and uuid in cfg.names:
                con.execute("UPDATE institutions SET name = ? WHERE uuid = ?", (cfg.names[uuid], uuid))
        else:
            con.execute("INSERT INTO institutions VALUES (?,?,?,?,?,'portal')",
                        (uuid, cfg.names.get(uuid) or portal_name or uuid, portal_name, w, uuid in receptors))


def consent_rows(con, cfg: wk.Config) -> dict[tuple[str, str, str], wk.Consents]:
    """institution_consents somada por conglomerado (sem aplicar lacunas)."""
    return wk.by_conglomerate({(w, i, role): wk.ConsentRow(a, f, j, d) for w, i, role, a, f, j, d in con.execute(
        "SELECT date, institution_uuid, role, active, pf, pj, day_used FROM institution_consents")}, cfg)


def suspects(con, rows: dict[tuple[str, str, str], wk.Consents], cfg: wk.Config, cut: str) -> list[wk.Suspect]:
    series: dict[tuple[str, str, str], dict[str, int]] = defaultdict(dict)
    since = (date.fromisoformat(cut) - timedelta(weeks=wk.SUSPECT_LOOKBACK)).isoformat()
    for w, u, v in con.execute("SELECT date, receptor_uuid, total FROM unique_consents "
                               "WHERE date >= ? AND date < ?", (since, cut)):
        series[(u, "client", "unicos")][w] = v
    for w, u, role, v in con.execute("SELECT date, uuid, role, total FROM active_totals_weekly "
                                     "WHERE date >= ? AND date < ?", (since, cut)):
        series[(u, role, "ativos")][w] = v
    for (w, cg, role), r in rows.items():
        if role == "client" and r.unique is not None:
            series[(cg, role, "unicos")][w] = r.unique
        if r.active is not None:
            series[(cg, role, "ativos")][w] = r.active
    return wk.find_suspects(series, cfg.gaps, cut)


def _publish_consents(con, cfg: wk.Config, cut: str) -> dict:
    """unique_consents e active_totals_weekly do corte em diante, sem as semanas marcadas como lacuna."""
    rows = consent_rows(con, cfg)
    flagged = suspects(con, rows, cfg, cut)
    name = dict(con.execute("SELECT uuid, name FROM institutions"))
    tag = dict(con.execute("SELECT DISTINCT date, edition FROM institution_consents"))
    con.execute("DELETE FROM unique_consents WHERE date >= ?", (cut,))
    con.execute("DELETE FROM active_totals_weekly WHERE date >= ?", (cut,))
    now = _now()
    for (w, cg, role), r in sorted(rows.items()):
        if cfg.gaps.get((cg, role, w), ("",))[0] == "lacuna":
            continue
        if role == "client" and r.unique is not None:
            con.execute("INSERT INTO unique_consents VALUES (?,?,?,?,?,?,?,?,'portal',?)",
                        (w, name[cg], cg, r.pf or 0, r.pj or 0, r.unique, now, r.day_used, tag[w]))
        if r.active is not None:
            con.execute("INSERT INTO active_totals_weekly VALUES (?,?,?,?,?,?,'portal',?)",
                        (w, cg, role, name[cg], r.active, r.day_used, tag[w]))
    return {"suspects": flagged}


def _check(con, cut: str) -> None:
    """Regras do data-model; qualquer violação desfaz a carga."""
    checks = {
        "histórico com semana do portal": "SELECT COUNT(*) FROM {t} WHERE (date < ?) <> (source = 'antigo')",
    }
    for t in ("unique_consents", "active_totals_weekly", "api_requests", "api_receptor_weekly",
              "api_group_weekly", "api_status_weekly", "api_endpoint_weekly"):
        if con.execute(checks["histórico com semana do portal"].format(t=t), (cut,)).fetchone()[0]:
            raise LoadError(f"{t}: fontes misturadas na mesma semana")
    if con.execute("""SELECT 1 FROM institution_requests GROUP BY date, institution_uuid, role, api, status
                      HAVING SUM(CASE WHEN endpoint_id = 0 THEN total ELSE -total END) < 0 LIMIT 1""").fetchone():
        raise LoadError("soma dos endpoints maior que o total da API")
    totals = con.execute("""SELECT
        (SELECT SUM(total) FROM institution_requests WHERE role='client' AND endpoint_id=0 AND status=200),
        (SELECT SUM(req_week) FROM api_group_weekly WHERE date >= ?),
        (SELECT SUM(total) FROM api_endpoint_weekly WHERE date >= ?),
        (SELECT SUM(total) FROM api_receptor_weekly WHERE date >= ? AND status=200)""", (cut, cut, cut)).fetchone()
    if len(set(totals)) != 1:
        raise LoadError(f"tabelas de chamadas não fecham entre si: {totals}")


def _quality(con, cfg: wk.Config, cut: str, weeks: list[str]) -> dict:
    earlier = con.execute("""SELECT i.name, c.date, c.day_used, c.institution_uuid, c.role
        FROM institution_consents c JOIN institutions i ON i.uuid = c.conglomerate_uuid
        WHERE c.day_used < c.date ORDER BY c.date, i.name""").fetchall()
    present: dict[tuple[str, str], set[str]] = defaultdict(set)
    for w, i, role in con.execute("SELECT date, institution_uuid, role FROM institution_consents"):
        present[(i, role)].add(w)
    all_weeks = sorted({w for ws in present.values() for w in ws})
    absent = [(i, role, w) for (i, role), ws in sorted(present.items())
              for w in all_weeks if min(ws) < w and w not in ws
              and not (cfg.members.get(i) and w in present.get((cfg.members[i].replaced_by, role), ()))]
    ratio = con.execute("""SELECT r.date, 1.0 * p.total / r.total FROM
        (SELECT date, SUM(total) AS total FROM api_receptor_weekly WHERE date >= ? GROUP BY date) r JOIN
        (SELECT date, SUM(total) AS total FROM api_status_weekly  WHERE date >= ? GROUP BY date) p
        ON p.date = r.date ORDER BY 1""", (cut, cut)).fetchall()
    fresh = con.execute("SELECT uuid, name, first_week, is_receptor FROM institutions WHERE source = 'portal' "
                        "ORDER BY first_week, name").fetchall()
    debuts = con.execute("""SELECT i.name, MIN(c.date) FROM institution_consents c
        JOIN institutions i ON i.uuid = c.conglomerate_uuid
        WHERE c.role = 'client' AND NOT EXISTS (SELECT 1 FROM unique_consents u
            WHERE u.receptor_uuid = c.conglomerate_uuid AND u.date < ?)
        GROUP BY c.conglomerate_uuid HAVING MIN(c.date) > ?""", (cut, cut)).fetchall()
    return {"earlier": earlier, "absent": absent, "pair_ratio": ratio, "new_institutions": fresh, "debuts": debuts}
