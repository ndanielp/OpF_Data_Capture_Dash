"""Base antiga e pacotes do portal em miniatura. SQLite e ZIP reais em disco, sem mock."""

import csv
import io
import sqlite3
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import db  # noqa: E402
import load as loader  # noqa: E402
import migrate  # noqa: E402
import portal_files as pf  # noqa: E402

BANK, MEMBER, OLD_MEMBER, NEW_MEMBER, ITP, FRESH = "bank", "member", "swap-old", "swap-new", "itp", "fresh"
NAMES = {BANK: "Banco Portal", MEMBER: "Membro", OLD_MEMBER: "Troca A", NEW_MEMBER: "Troca B",
         ITP: "Itp Portal", FRESH: "Recem Chegada"}
BALANCES = "/accounts/v2/accounts/{accountid}/balances"
HIST = [(date(2026, 3, 6) + timedelta(weeks=n)).isoformat() for n in range(31)]   # até 02/10/2026


def days(first: str, last: str) -> list[str]:
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    return [(a + timedelta(days=n)).isoformat() for n in range((b - a).days + 1)]


def build_zip(path: Path, dataset: str, month: str, rows: list[list], *, edition=1, through=None,
              declared=None, header=None, window=None) -> Path:
    buf = io.StringIO()
    buf.write("# Portal de Dados\n# base\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header or pf.COLUMNS[dataset])
    w.writerows(rows)
    last = through or max((r[0] for r in rows), default=f"{month}-28")
    win = f", janela de {window[0]} a {window[1]}" if window else ""
    readme = (f"PORTAL DE DADOS — OPEN FINANCE BRASIL\n{pf.TITLES[dataset]} · {month}\n\n"
              f"  Mês de referência {month} (31 dias{win})\n  Dados até         {last}\n"
              f"  Versão do arquivo {edition}\n  Apuração do mês   2026-12-17T16:12:30Z\n"
              f"  Linhas  {len(rows) if declared is None else declared}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{month}_{dataset}.csv", buf.getvalue())
        z.writestr("LEIA-ME.txt", readme)
    return path


def consent(day, inst, role="client", active=100_000, pf_=60_000, pj=1_000, cg=None):
    return [day, inst, NAMES[inst], cg or inst, NAMES.get(cg or inst, ""), "Cadeira 1", role, active, pf_, pj, 1, day[:7]]


def call(day, inst, role="client", path=BALANCES, code=200, n=1_000_000, base="pcm_reports_clients"):
    return [day, base, inst, NAMES[inst], role, path, "Contas", "GET", code, n]


def pair(day, cli, srv, path=BALANCES, outcome="success", n=1_000_000, base="pcm_reports_clients"):
    return [day, base, cli, NAMES[cli], srv, NAMES[srv], path, outcome, "", n]


def october(dest: Path, *, edition=1, consents=None, calls=None, pairs=None) -> dict[str, Path]:
    """Outubro: chamadas de 01 a 31/10; consentimentos na janela de 26/09 a 30/10."""
    ds, dc = days("2026-10-01", "2026-10-31"), days("2026-09-26", "2026-10-30")
    c = consents if consents is not None else [consent(d, i, r) for d in dc for i in (BANK, MEMBER, ITP) for r in ("client", "server")]
    a = calls if calls is not None else [call(d, i) for d in ds for i in (BANK, MEMBER, ITP)]
    p = pairs if pairs is not None else [pair(d, i, BANK) for d in ds for i in (BANK, MEMBER, ITP)]
    return {
        pf.CONSENTS: build_zip(dest / f"o{edition}c.zip", pf.CONSENTS, "2026-10", c, edition=edition, through="2026-10-30", window=("2026-09-26", "2026-10-30")),
        pf.CALLS: build_zip(dest / f"o{edition}a.zip", pf.CALLS, "2026-10", a, edition=edition, through="2026-10-31"),
        pf.PAIRS: build_zip(dest / f"o{edition}p.zip", pf.PAIRS, "2026-10", p, edition=edition, through="2026-10-31"),
    }


@pytest.fixture
def old_db(tmp_path):
    """Base antiga: BANK e ITP estáveis até 27/11/2026, com pagamentos."""
    path = tmp_path / "antiga.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE unique_consents (date, receptor, receptor_uuid, cpf, cnpj, total, fetched_at);
        CREATE TABLE active_consents (receptor_uuid, transmitter_uuid, date, total, fetched_at, receptor, transmitter);
        CREATE TABLE api_requests (date, receptor, receptor_uuid, transmitter, transmitter_uuid, api, endpoint, endpoint_id, status, total, fetched_at);
        CREATE TABLE payment_api_requests (date, receptor, receptor_uuid, transmitter, transmitter_uuid, api, endpoint, endpoint_id, status, total, fetched_at);
        CREATE TABLE api_group_weekly (date, receptor_uuid, receptor, grp, req_week, consents_total);
        CREATE TABLE api_status_weekly (date, receptor_uuid, receptor, transmitter_uuid, transmitter, status, total);
        CREATE TABLE api_endpoint_weekly (date, receptor_uuid, receptor, api, endpoint_id, endpoint, total);
        CREATE TABLE endpoint_history (fetched_at, api, endpoint_id, endpoint_label, source);
        CREATE TABLE payment_weekly (date, receptor_uuid, receptor, transmitter_uuid, transmitter, api, endpoint_id, status, total);
    """)
    n = 14_000_000
    for w in HIST + [(date(2026, 10, 2) + timedelta(weeks=k)).isoformat() for k in range(1, 9)]:
        for u, name in ((BANK, "BANCO ANTIGO"), (ITP, "ITP ANTIGO")):
            con.execute("INSERT INTO unique_consents VALUES (?,?,?,120000,2000,122000,'x')", (w, name, u))
            con.execute("INSERT INTO active_consents VALUES (?,?,?,200000,'x',?,'BANCO ANTIGO')", (u, BANK, w, name))
            for ep, label in ((0, ""), (39, "Saldos da Conta")):
                con.execute("INSERT INTO api_requests VALUES (?,?,?,'BANCO ANTIGO',?,'accounts',?,?,200,?,'x')", (w, name, u, BANK, label, ep, n))
            con.execute("INSERT INTO api_group_weekly VALUES (?,?,?,'Conta',?,122000)", (w, u, name, n))
            con.execute("INSERT INTO api_status_weekly VALUES (?,?,?,?,'BANCO ANTIGO',200,?)", (w, u, name, BANK, n))
            con.execute("INSERT INTO api_endpoint_weekly VALUES (?,?,?,'accounts',39,'Saldos da Conta',?)", (w, u, name, n))
        con.execute("INSERT INTO payment_weekly VALUES (?,?,'ITP ANTIGO',?,'BANCO ANTIGO','payments',65,200,5)", (w, ITP, BANK))
        con.execute("INSERT INTO payment_api_requests VALUES (?,'ITP ANTIGO',?,'BANCO ANTIGO',?,'payments','x',65,200,5,'x')", (w, ITP, BANK))
    con.execute("INSERT INTO endpoint_history VALUES ('x','accounts',39,'Saldos da Conta','live')")
    con.commit()
    con.close()
    return path


@pytest.fixture
def env(tmp_path, old_db):
    """Banco migrado + listas versionadas mínimas."""
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "endpoints.csv").write_text("caminho,api,endpoint_id,endpoint\n"
                                       "/accounts/accounts,accounts,37,Lista de Contas\n"
                                       "/accounts/accounts/{accountid}/balances,accounts,39,Saldos da Conta\n")
    (cfg / "conglomerates.csv").write_text(
        "uuid,nome,conglomerado_uuid,conglomerado,origem,substituida_por\n"
        f"{MEMBER},Membro,{BANK},Banco,portal,\n{OLD_MEMBER},Troca A,{BANK},Banco,portal,{NEW_MEMBER}\n"
        f"{NEW_MEMBER},Troca B,{BANK},Banco,base antiga,\n")
    (cfg / "names.csv").write_text("uuid,nome,sem_estreia\n")
    (cfg / "gaps.csv").write_text("conglomerado_uuid,conglomerado,papel,semana_inicial,semana_final,decisao,motivo\n")
    target = tmp_path / "novo.db"
    migrate.migrate(old_db, target, tmp_path / "copia.db")
    con = db.open_db(target)

    class Env:
        paths = loader.Paths(tmp_path / "arquivos", cfg / "endpoints.csv", cfg / "conglomerates.csv",
                             cfg / "names.csv", cfg / "gaps.csv")
        inbox = tmp_path / "entrada"
        old_copy = tmp_path / "copia.db"

        def __init__(self):
            self.con = con

        def q(self, sql, *args):
            return con.execute(sql, args).fetchall()

        def load(self, packages=None, month="2026-10", **kw):
            new = loader.receive(con, month, packages, self.paths.files) if packages else []
            return loader.load(con, new, self.paths, **kw)

        def gap(self, cg, role, first, last, decision):
            with open(cfg / "gaps.csv", "a") as f:
                f.write(f"{cg},x,{role},{first},{last},{decision},teste\n")

        def dump(self):
            """Todo o conteúdo, sem os carimbos de hora."""
            out = {}
            for (t,) in self.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'"):
                cols = [c[1] for c in self.q(f"PRAGMA table_info({t})")
                        if c[1] not in ("fetched_at", "loaded_at", "computed_at", "cloned_at", "downloaded_at")]
                out[t] = sorted(map(repr, self.q(f"SELECT {','.join(cols)} FROM {t}")))
            return out

    yield Env()
    con.close()
