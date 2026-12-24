"""Conferência das semanas que existem nas duas fontes, por conglomerado."""

from __future__ import annotations

import csv
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

import config
import load as loader
import weekly as wk

LIMIT = 0.10
FLOORS = {"unicos_pf": 50_000, "unicos_pj": 2_000, "ativos_receptor": 50_000, "ativos_transmissor": 50_000,
          "chamadas_sucesso": 1_000_000, "chamadas_erro": 1_000_000}
LABELS = {"unicos_pf": "Únicos PF", "unicos_pj": "Únicos PJ", "ativos_receptor": "Ativos por receptor",
          "ativos_transmissor": "Ativos por transmissor", "chamadas_sucesso": "Chamadas com sucesso",
          "chamadas_erro": "Chamadas com erro", "chamadas_api": "Chamadas por API"}
ROLE = {"client": "receptor", "server": "transmissor"}


class Line(NamedTuple):
    metric: str
    uuid: str
    api: str
    week: str
    old: int | None
    new: int | None

    @property
    def diff(self) -> float | None:
        return self.new / self.old - 1 if self.old and self.new is not None else None

    @property
    def status(self) -> str:
        if not self.old:
            return "só no novo"
        if self.new is None:
            return "só no antigo"
        return "ok" if abs(self.diff) <= LIMIT else "acima de 10%"


def _old_values(old: sqlite3.Connection, first: str, last: str) -> dict[tuple[str, str, str, str], int]:
    out = {}
    span = (first, last)
    for w, u, pf, pj in old.execute(
            "SELECT date, receptor_uuid, cpf, cnpj FROM unique_consents WHERE date BETWEEN ? AND ?", span):
        out[("unicos_pf", u, "", w)], out[("unicos_pj", u, "", w)] = pf, pj
    for metric, col in (("ativos_receptor", "receptor_uuid"), ("ativos_transmissor", "transmitter_uuid")):
        for w, u, v in old.execute(f"SELECT date, {col}, SUM(total) FROM active_consents "
                                   f"WHERE date BETWEEN ? AND ? GROUP BY 1, 2", span):
            out[(metric, u, "", w)] = v
    for w, u, st, v in old.execute("SELECT date, receptor_uuid, status, SUM(total) FROM api_status_weekly "
                                   "WHERE date BETWEEN ? AND ? GROUP BY 1, 2, 3", span):
        out[("chamadas_sucesso" if st == 200 else "chamadas_erro", u, "", w)] = v
    for w, u, api, v in old.execute("SELECT date, receptor_uuid, api, SUM(total) FROM api_endpoint_weekly "
                                    "WHERE date BETWEEN ? AND ? GROUP BY 1, 2, 3", span):
        out[("chamadas_api", u, api, w)] = v
    return out


def _new_values(con: sqlite3.Connection, cfg: wk.Config, last: str) -> dict[tuple[str, str, str, str], int]:
    """Valores do portal antes de aplicar lacunas: a conferência mostra o que a fonte publicou."""
    out = {}
    for (w, cg, role), r in loader.consent_rows(con, cfg).items():
        if w > last:
            continue
        if role == "client":
            for metric, v in (("unicos_pf", r.pf), ("unicos_pj", r.pj)):
                if v is not None:
                    out[(metric, cg, "", w)] = v
        if r.active is not None:
            out[(f"ativos_{ROLE[role]}", cg, "", w)] = r.active
    for w, u, st, v in con.execute("SELECT date, receptor_uuid, status, total FROM api_receptor_weekly "
                                   "WHERE source = 'portal' AND date <= ?", (last,)):
        out[("chamadas_sucesso" if st == 200 else "chamadas_erro", u, "", w)] = v
    for w, u, api, v in con.execute("SELECT date, receptor_uuid, api, SUM(total) FROM api_endpoint_weekly "
                                    "WHERE source = 'portal' AND date <= ? GROUP BY 1, 2, 3", (last,)):
        out[("chamadas_api", u, api, w)] = v
    return out


def compare(con: sqlite3.Connection, old_path: Path, cfg: wk.Config,
            cut: str = config.SOURCE_CUT, last: str = config.OLD_THROUGH) -> list[Line]:
    old = sqlite3.connect(f"file:{old_path}?mode=ro", uri=True)
    try:
        a = _old_values(old, cut, last)
    finally:
        old.close()
    b = _new_values(con, cfg, last)
    return [Line(m, u, api, w, a.get((m, u, api, w)), b.get((m, u, api, w)))
            for m, u, api, w in sorted(set(a) | set(b)) if u]


class Proposal(NamedTuple):
    case: wk.Case
    decision: str
    reason: str
    old: list[int | None]
    new: list[int]
    metric: str


class Break(NamedTuple):
    """A razão novo ÷ antigo muda de patamar entre duas semanas seguidas."""
    metric: str
    uuid: str
    before: list[Line]
    after: list[Line]
    moved: str              # 'portal novo' | 'base antiga'
    gap: list[str]          # semanas com sugestão de lacuna


def level_breaks(lines: list[Line], ignore: set[tuple[str, str, str]]) -> list[Break]:
    """Degraus que a regra de 50% não pega. `ignore` traz (conglomerado, papel, semana) já resolvidos.

    Só sugere lacuna quando o portal novo se moveu e um dos lados fica a mais de 25% da base antiga,
    com o outro lado próximo dela.
    """
    series: dict[tuple[str, str], list[Line]] = defaultdict(list)
    for ln in lines:
        role = "server" if ln.metric == "ativos_transmissor" else "client"
        if ln.metric.startswith("chamadas") or (ln.uuid, role, ln.week) in ignore:
            continue
        if ln.old and ln.new and min(ln.old, ln.new) >= FLOORS[ln.metric]:
            series[(ln.metric, ln.uuid)].append(ln)
    out = []
    far = lambda side: abs(sum(ln.new for ln in side) / sum(ln.old for ln in side) - 1)
    for (metric, uuid), ls in sorted(series.items()):
        for i in range(1, len(ls)):
            a, b = ls[i - 1], ls[i]
            if abs((b.new / b.old) / (a.new / a.old) - 1) <= LIMIT:
                continue
            portal = abs(b.new / a.new - 1) > abs(b.old / a.old - 1)
            before, after = ls[:i], ls[i:]
            bad = []
            if portal and max(far(before), far(after)) > 0.25 and min(far(before), far(after)) <= 0.20:
                bad = [ln.week for ln in (before if far(before) > far(after) else after)]
            out.append(Break(metric, uuid, before, after, "portal novo" if portal else "base antiga", bad))
    return out


def propose(con: sqlite3.Connection, lines: list[Line], cfg: wk.Config, cut: str = config.SOURCE_CUT
            ) -> tuple[list[Proposal], list[Break]]:
    """Sugestão para cada caso suspeito, comparando com a base antiga nas mesmas semanas. Só sugere.

    Um degrau menor que 50% pode ser o nível errado, e o salto de volta é que aparece como suspeito.
    Por isso as lacunas sugeridas pelos degraus entram antes de recalcular os casos.
    """
    rows = loader.consent_rows(con, cfg)
    first = _propose(con, rows, lines, cfg, cut)
    ignore = {(p.case.conglomerate, p.case.role, w) for p in first if p.decision == "lacuna" for w in p.case.weeks}
    breaks = level_breaks(lines, ignore)
    extra: dict[tuple[str, str], set[str]] = defaultdict(set)
    for b in breaks:
        if b.gap:
            extra[(b.uuid, "server" if b.metric == "ativos_transmissor" else "client")].update(b.gap)
    if not extra:
        return first, breaks
    gaps = {(u, role, w): ("lacuna", "") for (u, role), weeks in extra.items() for w in weeks}
    out = _propose(con, rows, lines, cfg._replace(gaps={**gaps, **cfg.gaps}), cut)
    olds = {(ln.metric, ln.uuid, ln.week): ln.old for ln in lines}
    for (u, role), weeks in extra.items():
        metric, ws = f"ativos_{ROLE[role]}", sorted(weeks)
        out.append(Proposal(wk.Case(u, role, ws, cfg.gaps.get((u, role, ws[0]), ("",))[0], []), "lacuna",
                            "nível abaixo da base antiga, corrigido depois pelo próprio portal novo",
                            [olds.get((metric, u, w)) for w in ws], [rows[(w, u, role)].active or 0 for w in ws], metric))
    return out, breaks


def _propose(con, rows, lines: list[Line], cfg: wk.Config, cut: str) -> list[Proposal]:
    olds = {(ln.metric, ln.uuid, ln.week): ln.old for ln in lines}
    out = []
    for case in wk.group_suspects(loader.suspects(con, rows, cfg, cut)):
        metric = f"ativos_{ROLE[case.role]}"
        new = [rows[(w, case.conglomerate, case.role)].active or 0 for w in case.weeks]
        old = [olds.get((metric, case.conglomerate, w)) for w in case.weeks]
        pairs = [(o, n) for o, n in zip(old, new) if o]
        if not pairs:
            up = all(s.change > 0 for s in case.items)
            verdict = ("manter", "sem valor na base antiga; subida") if up else ("lacuna", "sem valor na base antiga; queda")
        elif all(abs(n / o - 1) <= wk.SUSPECT_CHANGE for o, n in pairs):
            verdict = ("manter", "a base antiga mostra o mesmo nível")
        elif all(n < o for o, n in pairs):
            share = max(n / o for o, n in pairs)
            verdict = ("lacuna", "valor residual no portal novo; a base antiga segue normal" if share < 0.01 else
                       f"muito abaixo da base antiga, subindo aos poucos (chega a {share:.0%})" if new[-1] > 3 * new[0] else
                       f"muito abaixo da base antiga (no máximo {share:.0%})")
        else:
            verdict = ("manter", "o portal novo traz mais dados que a base antiga; degrau no corte")
        out.append(Proposal(case, *verdict, old, new, metric))
    return out


def _n(v: float | None) -> str:
    if v is None:
        return "—"
    if abs(v) >= 1e6:
        return f"{v / 1e6:,.1f} mi".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{v / 1e3:,.1f} mil".replace(".", ",") if abs(v) >= 1e3 else str(int(v))


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:+.1%}".replace(".", ",")


def _span(weeks: list[str]) -> str:
    f = lambda w: f"{w[8:]}/{w[5:7]}"
    return f(weeks[0]) if len(weeks) == 1 else f"{f(weeks[0])} a {f(weeks[-1])}"


def report(con: sqlite3.Connection, old_path: Path, out_dir: Path, cfg: wk.Config,
           cut: str = config.SOURCE_CUT, last: str = config.OLD_THROUGH) -> Path:
    lines = compare(con, old_path, cfg, cut, last)
    name = dict(con.execute("SELECT uuid, name FROM institutions"))
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "detalhe.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\n")
        w.writerow(["metrica", "conglomerado_uuid", "conglomerado", "api", "semana", "antigo", "novo", "diferenca_pct", "situacao"])
        for ln in lines:
            w.writerow([ln.metric, ln.uuid, name.get(ln.uuid, ""), ln.api, ln.week, ln.old, ln.new,
                        "" if ln.diff is None else f"{ln.diff * 100:.1f}".replace(".", ","), ln.status])

    proposals, breaks = propose(con, lines, cfg, cut)
    skip = {(p.case.conglomerate, p.case.role, w) for p in proposals for w in p.case.weeks}
    md = [f"# Conferência das duas fontes: {_span([cut, last])}/2026", "",
          "Valores por conglomerado. \"Antigo\" é a base atual; \"novo\" é o portal novo, como publicado, antes de aplicar lacunas.",
          "", "## 1. Para decidir: variação suspeita em consentimentos", "",
          "A sugestão só vale depois de registrada em `loader-portal/ajustes.csv`. `lacuna` tira a semana do painel; `manter` aceita o valor.", "",
          "| Conglomerado | Papel | Semanas | Ativos na base antiga | Ativos no portal novo | Decisão registrada | Sugestão | Motivo |",
          "|---|---|---|---|---|---|---|---|"]
    rng = lambda vs: "—" if not (vs := [v for v in vs if v is not None]) else (
        _n(vs[0]) if len(vs) == 1 else f"{_n(vs[0])} → {_n(vs[-1])}")
    for p in sorted(proposals, key=lambda p: -max([v or 0 for v in p.old] + p.new)):
        md.append(f"| {name.get(p.case.conglomerate)} | {ROLE[p.case.role]} | {_span(p.case.weeks)} | {rng(p.old)} | "
                  f"{rng(p.new)} | {p.case.decision or 'nenhuma'} | {p.decision} | {p.reason} |")

    avg = lambda side, k: sum(getattr(ln, k) for ln in side) / len(side)
    md += ["", "### Mudanças de nível menores que 50%", "",
           "Casos em que a distância entre as duas fontes muda mais de 10% de uma semana para a outra. Informativo, salvo os que já estão na tabela acima.", "",
           "| Métrica | Conglomerado | Semana da mudança | Quem mudou | Portal novo ÷ base antiga: antes → depois | Portal novo na semana |", "|---|---|---|---|---|---|"]
    ratio = lambda side: f"{avg(side, 'new') / avg(side, 'old'):.0%}"
    md += [f"| {LABELS[b.metric]} | {name.get(b.uuid)} | {_span([b.after[0].week])} | {b.moved} | "
           f"{ratio(b.before[-1:])} → {ratio(b.after[:1])} | {_n(b.before[-1].new)} → {_n(b.after[0].new)} |" for b in breaks
           ] or ["| nenhuma | | | | | |"]

    receptors = con.execute("""
        SELECT i.name, SUM(r.total), MIN(r.date) FROM api_receptor_weekly r JOIN institutions i ON i.uuid = r.receptor_uuid
        WHERE r.source = 'portal' AND NOT EXISTS (SELECT 1 FROM api_receptor_weekly a
              WHERE a.receptor_uuid = r.receptor_uuid AND a.source = 'antigo')
        GROUP BY 1 ORDER BY 2 DESC""").fetchall()
    md += ["", "## 2. Para decidir: receptores que não tinham chamadas na base antiga", "",
           "Decidir o grupo (Neobancos, ITPs, Incumbentes ou Outros) de cada um. O grupo é definido no painel.", "",
           "| Receptor | Chamadas nas semanas do portal | Desde |", "|---|---|---|"]
    md += [f"| {n} | {_n(v)} | {_span([w])} |" for n, v, w in receptors]

    md += ["", "## 3. Total por semana", ""]
    totals: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for ln in lines:
        if ln.metric == "chamadas_api":
            continue
        role = "server" if ln.metric == "ativos_transmissor" else "client"
        if not ln.metric.startswith("chamadas") and (ln.uuid, role, ln.week) in skip:
            continue
        t = totals[ln.metric][ln.week]
        t[0] += ln.old or 0
        t[1] += ln.new or 0
    weeks = sorted({ln.week for ln in lines})
    md += ["Consentimentos sem os casos da seção 1.", "",
           "| Métrica | " + " | ".join(_span([w]) for w in weeks) + " |", "|---" * (len(weeks) + 1) + "|"]
    for m in FLOORS:
        md.append(f"| {LABELS[m]} | " + " | ".join(
            _pct(totals[m][w][1] / totals[m][w][0] - 1 if totals[m][w][0] else None) for w in weeks) + " |")

    md += ["", "## 4. Diferenças acima de 10% no conjunto das semanas", "",
           "Informativo. Consentimentos: mediana da diferença nas semanas fora da seção 1. Chamadas: soma das semanas.", "",
           "| Métrica | Conglomerado | Antigo | Novo | Diferença |", "|---|---|---|---|---|"]
    grouped: dict[tuple[str, str], list[Line]] = defaultdict(list)
    for ln in lines:
        role = "server" if ln.metric == "ativos_transmissor" else "client"
        if ln.metric == "chamadas_api" or (not ln.metric.startswith("chamadas") and (ln.uuid, role, ln.week) in skip):
            continue
        grouped[(ln.metric, ln.uuid)].append(ln)
    found = []
    for (m, u), ls in grouped.items():
        both = [ln for ln in ls if ln.old and ln.new is not None]
        if m.startswith("chamadas"):
            a, b = sum(ln.old or 0 for ln in ls), sum(ln.new or 0 for ln in ls)
            d = b / a - 1 if a else None
        elif both:
            mid = sorted(both, key=lambda ln: ln.diff)[len(both) // 2]
            a, b, d = mid.old, mid.new, mid.diff
        else:
            a, b, d = max((ln.old or 0 for ln in ls)), max((ln.new or 0 for ln in ls)), None
        if max(a, b) >= FLOORS[m] and (d is None or abs(d) > LIMIT):
            found.append((list(FLOORS).index(m), -max(a, b), f"| {LABELS[m]} | {name.get(u, u)} | {_n(a or None)} | {_n(b or None)} | {_pct(d)} |"))
    md += [x[2] for x in sorted(found)] or ["| nenhuma | | | | |"]

    ep: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for ln in lines:
        if ln.metric == "chamadas_api":
            ep[ln.api][0] += ln.old or 0
            ep[ln.api][1] += ln.new or 0
    md += ["", "## 5. Chamadas com sucesso por API", "", "| API | Antigo | Novo | Diferença |", "|---|---|---|---|"]
    md += [f"| {api} | {_n(a)} | {_n(b)} | {_pct(b / a - 1 if a else None)} |" for api, (a, b) in sorted(ep.items(), key=lambda t: -t[1][1])]

    md += ["", "## 6. Composição dos conglomerados", "", "| Conglomerado | Instituição somada | Origem do vínculo |", "|---|---|---|"]
    md += [f"| {name.get(m.conglomerate, m.conglomerate)} | {m.name} | {m.origin} |"
           for m in sorted(cfg.members.values(), key=lambda m: (name.get(m.conglomerate, ""), m.name))]
    (out_dir / "resumo.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return out_dir / "resumo.md"
