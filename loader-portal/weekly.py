"""Do arquivo diário para a semana (sábado a sexta) e da instituição para o conglomerado."""

from __future__ import annotations

import csv
import hashlib
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import NamedTuple

from portal_files import CALLS, CONSENTS, PAIRS, Edition, InvalidFile, count, read_rows

CLIENT_BASE = "pcm_reports_clients"
ROLES = ("client", "server")
SUSPECT_FLOOR = 50_000      # consentimentos
SUSPECT_CHANGE = 0.5
SUSPECT_LOOKBACK = 4        # semanas válidas usadas como referência


@lru_cache(maxsize=None)
def week_of(day: str) -> str:
    d = date.fromisoformat(day)
    return (d + timedelta(days=(4 - d.weekday()) % 7)).isoformat()


def week_days(week: str) -> list[str]:
    end = date.fromisoformat(week)
    return [(end - timedelta(days=n)).isoformat() for n in range(6, -1, -1)]


def next_week(week: str) -> str:
    return (date.fromisoformat(week) + timedelta(days=7)).isoformat()


# ── Listas versionadas ───────────────────────────────────────────────────────

class Member(NamedTuple):
    uuid: str
    name: str
    conglomerate: str
    origin: str
    replaced_by: str


class Config(NamedTuple):
    endpoints: dict[str, tuple[str, int, str]]      # caminho sem versão → (api, id, nome)
    members: dict[str, Member]
    names: dict[str, str]
    no_debut: frozenset[str]
    gaps: dict[tuple[str, str, str], tuple[str, str]]  # (conglomerado, papel, semana) → (decisão, motivo)
    sha: str

    def conglomerate(self, uuid: str) -> str:
        m = self.members.get(uuid)
        return m.conglomerate if m else uuid


def _read(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_config(endpoints: Path, conglomerates: Path, names: Path, gaps: Path) -> Config:
    paths = (endpoints, conglomerates, names, gaps)
    members = {r["uuid"]: Member(r["uuid"], r["nome"], r["conglomerado_uuid"], r["origem"], r["substituida_por"])
               for r in _read(conglomerates)}
    for m in members.values():
        if m.conglomerate in members:
            raise ValueError(f"conglomerates.csv: {m.name} aponta para uma instituição que é membro de outra")
    decided: dict[tuple[str, str, str], tuple[str, str]] = {}
    for r in _read(gaps):
        if r["decisao"] not in ("lacuna", "manter") or r["papel"] not in ROLES:
            raise ValueError(f"ajustes.csv: decisão ou papel inválido em {r}")
        w, last = week_of(r["semana_inicial"]), week_of(r["semana_final"] or r["semana_inicial"])
        while w <= last:
            decided[(r["conglomerado_uuid"], r["papel"], w)] = (r["decisao"], r["motivo"])
            w = next_week(w)
    listed = _read(names)
    return Config({r["caminho"]: (r["api"], int(r["endpoint_id"]), r["endpoint"]) for r in _read(endpoints)},
                  members, {r["uuid"]: r["nome"] for r in listed if r["nome"]},
                  frozenset(r["uuid"] for r in listed if r["sem_estreia"]), decided,
                  hashlib.sha256(b"\0".join(p.read_bytes() for p in paths)).hexdigest())


# ── Semanas ──────────────────────────────────────────────────────────────────

def complete_weeks(editions: list[Edition], cut: str) -> tuple[list[str], list[str]]:
    """Semanas do corte em diante com os 7 dias cobertos nos três conjuntos; e as iniciadas e incompletas.

    Chamadas seguem o mês civil; consentimentos seguem a janela que fecha na última sexta-feira do mês.
    """
    covered: dict[str, set[str]] = {ds: set() for ds in (CONSENTS, CALLS, PAIRS)}
    for ed in editions:
        d, last = date.fromisoformat(ed.data_from), date.fromisoformat(ed.data_through)
        while d <= last:
            covered[ed.dataset].add(d.isoformat())
            d += timedelta(days=1)
    seen = sorted({week_of(d) for days in covered.values() for d in days} - {""})
    done, partial = [], []
    for w in (w for w in seen if w >= cut):
        days = set(week_days(w))
        (done if all(days <= covered[ds] for ds in covered) else partial).append(w)
    return done, partial


def edition_tags(editions: list[Edition], dataset: str, weeks: list[str]) -> dict[str, str]:
    """Semana → 'mês:edição', com as duas edições quando a semana cruza meses."""
    out = {}
    for w in weeks:
        days = week_days(w)
        out[w] = "+".join(e.tag for e in sorted(editions, key=lambda e: e.month)
                          if e.dataset == dataset and e.data_from <= days[-1] and e.data_through >= days[0])
    return out


# ── Agregação ────────────────────────────────────────────────────────────────

class ConsentRow(NamedTuple):
    active: int | None
    pf: int | None
    pj: int | None
    day_used: str


class Aggregated(NamedTuple):
    consents: dict[tuple[str, str, str], ConsentRow]                 # (semana, instituição, papel)
    requests: Counter                                                # (semana, inst., papel, api, ep, status)
    pairs: Counter                                                   # (semana, receptor, transm., api, ep, status), conglomerado
    names: dict[str, str]
    portal_conglomerate: dict[str, str]
    unknown_paths: Counter                                           # caminho → chamadas
    empty_days: list[str]


_VERSION = re.compile(r"/v\d+(?=/|$)")


def _path_resolver(cfg: Config):
    """caminho → (api, endpoint_id) | None quando está fora das métricas de Dados."""
    apis = {api for api, _, _ in cfg.endpoints.values()}
    unknown: set[str] = set()

    @lru_cache(maxsize=None)
    def resolve(path: str) -> tuple[str, int] | None:
        clean = _VERSION.sub("", path)
        if clean in cfg.endpoints:
            return cfg.endpoints[clean][:2]
        api = clean.split("/")[1] if clean.startswith("/") else ""
        if api == "consents":
            return None
        unknown.add(path)
        return (api, 0) if api in apis else None
    return resolve, unknown


def aggregate(editions: list[Edition], weeks: list[str], cfg: Config) -> Aggregated:
    """Lê cada arquivo por inteiro (a leitura também confere o arquivo) e soma só as semanas pedidas."""
    wanted = set(weeks)
    resolve, unknown = _path_resolver(cfg)
    names: dict[str, str] = {}
    portal_cg: dict[str, str] = {}
    unknown_calls: Counter = Counter()
    last_day: dict[tuple[str, str, str], ConsentRow] = {}
    requests: Counter = Counter()
    pairs: Counter = Counter()
    day_calls: Counter = Counter()

    for ed in sorted(editions, key=lambda e: (e.dataset, e.month)):
        if ed.dataset == CONSENTS:
            seen = set()
            for day, inst, name, cg, _, _, role, active, pf, pj, _, _ in read_rows(ed):
                if role not in ROLES:
                    raise InvalidFile(f"papel desconhecido: {role!r}")
                if (day, inst, role) in seen:
                    raise InvalidFile(f"linha repetida: {day} {name} {role}")
                seen.add((day, inst, role))
                row = ConsentRow(count(active, empty_ok=True), count(pf, empty_ok=True), count(pj, empty_ok=True), day)
                names[inst], portal_cg[inst] = name, cg
                key = (week_of(day), inst, role)
                if key[0] in wanted and row[:3] != (None, None, None) \
                        and (key not in last_day or last_day[key].day_used < day):
                    last_day[key] = row
        elif ed.dataset == CALLS:
            for day, base, inst, name, role, path, _, _, code, calls in read_rows(ed):
                n = count(calls)
                if base != CLIENT_BASE:
                    continue
                if role not in ROLES:
                    raise InvalidFile(f"papel desconhecido: {role!r}")
                w = week_of(day)
                if w not in wanted:
                    continue
                target = resolve(path)
                if path in unknown and role == "client":
                    unknown_calls[path] += n
                if target is None:
                    continue
                names.setdefault(inst, name)
                day_calls[day] += n
                status = 200 if code.startswith("2") else 500
                requests[(w, inst, role, target[0], 0, status)] += n
                if target[1]:
                    requests[(w, inst, role, *target, status)] += n
        else:
            for day, base, cli, cli_name, srv, srv_name, path, outcome, _, calls in read_rows(ed):
                n = count(calls)
                if base != CLIENT_BASE:
                    continue
                if outcome not in ("success", "error"):
                    raise InvalidFile(f"desfecho desconhecido: {outcome!r}")
                w = week_of(day)
                target = resolve(path) if w in wanted else None
                if target is None or not cli or not srv:
                    continue
                names.setdefault(cli, cli_name)
                names.setdefault(srv, srv_name)
                key = (w, cfg.conglomerate(cli), cfg.conglomerate(srv))
                status = 200 if outcome == "success" else 500
                pairs[(*key, target[0], 0, status)] += n
                if target[1]:
                    pairs[(*key, *target, status)] += n

    _drop_replaced(last_day, cfg)
    empty = [d for w in weeks for d in week_days(w) if not day_calls[d]]
    return Aggregated(last_day, requests, pairs, names, portal_cg, unknown_calls, empty)


def _drop_replaced(rows: dict[tuple[str, str, str], ConsentRow], cfg: Config) -> None:
    """Troca de instituição informante: na semana da troca, vale só a substituta."""
    for (w, inst, role) in list(rows):
        m = cfg.members.get(inst)
        new = rows.get((w, m.replaced_by, role)) if m and m.replaced_by else None
        if new and new.day_used > rows[(w, inst, role)].day_used:
            del rows[(w, inst, role)]


class Consents(NamedTuple):
    active: int | None
    pf: int | None
    pj: int | None
    day_used: str      # o dia mais antigo entre os membros

    @property
    def unique(self) -> int | None:
        return None if self.pf is None and self.pj is None else (self.pf or 0) + (self.pj or 0)


def _add(a: int | None, b: int | None) -> int | None:
    return b if a is None else a if b is None else a + b


def by_conglomerate(rows: dict[tuple[str, str, str], ConsentRow], cfg: Config) -> dict[tuple[str, str, str], Consents]:
    out: dict[tuple[str, str, str], Consents] = {}
    for (w, inst, role), r in rows.items():
        key = (w, cfg.conglomerate(inst), role)
        prev = out.get(key)
        out[key] = Consents(*r) if prev is None else Consents(
            _add(prev.active, r.active), _add(prev.pf, r.pf), _add(prev.pj, r.pj), min(prev.day_used, r.day_used))
    return out


# ── Variação suspeita ────────────────────────────────────────────────────────

class Suspect(NamedTuple):
    conglomerate: str
    role: str
    week: str
    metric: str        # 'unicos' | 'ativos'
    reference: int
    value: int
    decision: str      # '' enquanto não houver decisão

    @property
    def change(self) -> float:
        return self.value / self.reference - 1 if self.reference else float("inf")


def find_suspects(series: dict[tuple[str, str, str], dict[str, int]],
                  gaps: dict[tuple[str, str, str], tuple[str, str]], cut: str) -> list[Suspect]:
    """Compara cada semana com a mediana das últimas semanas válidas, inclusive as anteriores ao corte.

    Um valor suspeito não entra na referência; por isso todas as semanas de um nível errado aparecem,
    e não só a primeira. Com a decisão 'manter', o novo nível passa a ser a referência.
    """
    out = []
    for (cg, role, metric), weeks in sorted(series.items()):
        valid: list[int] = []
        for w in sorted(weeks):
            v = weeks[w]
            decision = gaps.get((cg, role, w), ("", ""))[0]
            if w >= cut and valid:
                ref = int(median(valid[-SUSPECT_LOOKBACK:]))
                if max(ref, v) >= SUSPECT_FLOOR and abs(v - ref) > SUSPECT_CHANGE * ref:
                    out.append(Suspect(cg, role, w, metric, ref, v, decision))
                    if decision != "manter":
                        continue
                    valid = []
            if decision != "lacuna":
                valid.append(v)
    return out


class Case(NamedTuple):
    """Semanas seguidas de um conglomerado e papel com variação suspeita e a mesma decisão."""
    conglomerate: str
    role: str
    weeks: list[str]
    decision: str
    items: list[Suspect]


def group_suspects(suspects: list[Suspect]) -> list[Case]:
    by_key: dict[tuple[str, str], dict[str, list[Suspect]]] = defaultdict(lambda: defaultdict(list))
    for s in suspects:
        by_key[(s.conglomerate, s.role)][s.week].append(s)
    out: list[Case] = []
    for (cg, role), weeks in sorted(by_key.items()):
        for w in sorted(weeks):
            last = out[-1] if out else None
            decision = weeks[w][0].decision
            if last and last[:2] == (cg, role) and next_week(last.weeks[-1]) == w and last.decision == decision:
                last.weeks.append(w)
                last.items.extend(weeks[w])
            else:
                out.append(Case(cg, role, [w], decision, list(weeks[w])))
    return out


def portal_conglomerate_changes(portal: dict[str, str], names: dict[str, str], cfg: Config) -> list[str]:
    """Vínculos do portal que a nossa lista não tem ou que mudaram; os ligados só pelo nome; e as
    instituições que só aparecem nos arquivos de chamadas, onde o portal não informa o conglomerado."""
    out = [f"{m.name} → {names.get(m.conglomerate, m.conglomerate)} (ligado só pelo nome)"
           for m in cfg.members.values() if m.origin == "nome"]
    out += [f"{n} (só nos arquivos de chamadas)" for i, n in sorted(names.items(), key=lambda t: t[1])
            if i not in portal and i not in cfg.members]
    for inst, cg in sorted(portal.items(), key=lambda t: names.get(t[0], "")):
        m = cfg.members.get(inst)
        ours = m.conglomerate if m else inst
        if cg != ours and not (m and m.origin != "portal" and cg == inst):
            out.append(f"{names.get(inst, inst)}: portal diz {names.get(cg, cg)}")
    return out
