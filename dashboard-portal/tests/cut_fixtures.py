"""
cut_fixtures.py — base sintética que atravessa o corte entre as fontes (feature 021).

52 semanas até 27/11/2026, corte em 09/10/2026. As chamadas dobram no corte, de propósito: uma
janela que misturasse as fontes daria um valor intermediário e o teste falharia.

- Nubank: estável; 10 mil consentimentos a mais por semana.
- Pluggy: tem chamadas sempre, mas consentimentos em lacuna de 23/10 até o fim.
- Shopee: em lacuna em 23/10 e 30/10 (o mês de outubro termina numa lacuna).
- Pagueveloz: aparece pela primeira vez na semana do corte.
- Transmissores: Itaú sempre; Bradesco em lacuna no papel de transmissor de 09/10 a 30/10.
- Do corte em diante a instituição informa mais erros que os pares (o 422 é erro só no relato dela)
  e, na Nubank, 10% das chamadas não têm transmissor identificado.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

from tests.v2_fixtures import DDL, DDL_ENDPOINTS, DDL_STATUS

CUT = "2026-10-09"
END = date(2026, 11, 27)
WEEKS = [(END - timedelta(days=7 * (52 - i))).isoformat() for i in range(53)]
NEW = [w for w in WEEKS if w >= CUT]

NAMES = {"nu": "NUBANK", "pl": "PLUGGY BRASIL", "sh": "SHOPEE", "pv": "PAGUEVELOZ"}
TX = {"t-itau": "ITAÚ UNIBANCO", "t-brad": "BRADESCO"}
CLIENT_GAPS = {"pl": [w for w in NEW if w >= "2026-10-23"], "sh": ["2026-10-23", "2026-10-30"]}
SERVER_GAPS = {"t-brad": [w for w in NEW if w <= "2026-10-30"]}


def consents(u: str, w: str) -> int | None:
    if w in CLIENT_GAPS.get(u, []) or (u == "pv" and w < CUT):
        return None
    return {"nu": 5_000_000 + 10_000 * WEEKS.index(w), "pl": 1_000_000, "sh": 2_000_000, "pv": 500_000}[u]


def calls(u: str, w: str) -> tuple[int, int, int] | None:
    """(sucesso, erro no relato da instituição, erro nos pares)"""
    if u == "pv" and w < CUT:
        return None
    base = {"nu": 10_000_000, "pl": 4_000_000, "sh": 1_000_000, "pv": 100_000}[u]
    return (base * 2, base // 5, base // 10) if w >= CUT else (base, base // 10, base // 10)


def build_db(path: Path) -> Path:
    con = sqlite3.connect(path)
    con.executescript(DDL + DDL_STATUS + DDL_ENDPOINTS)
    con.execute("CREATE TABLE payment_weekly (date TEXT)")
    con.execute("UPDATE source_info SET payments_through = '2026-11-27'")
    con.execute("INSERT INTO behavior_signals_run (id, computed_at, consents_through) VALUES (1, '2026-12-22', '2026-11-27')")
    for role, table in (("client", CLIENT_GAPS), ("server", SERVER_GAPS)):
        con.executemany("INSERT INTO reviewed_gaps VALUES (?, ?, ?, 'lacuna', '')",
                        [(u, role, w) for u, ws in table.items() for w in ws])
    con.execute("INSERT INTO reviewed_gaps VALUES ('nu', 'client', '2026-11-27', 'manter', '')")
    for u, name in NAMES.items():
        first = next(w for w in WEEKS if calls(u, w))
        con.execute("INSERT INTO institutions VALUES (?, ?, '', ?, 1, ?)", (u, name, first, "portal" if u == "pv" else "antigo"))
    con.execute("INSERT INTO endpoint_history (fetched_at, api, endpoint_id, endpoint_label) VALUES ('2026', 'accounts', 1, 'Saldos')")
    for w in WEEKS:
        src = "portal" if w >= CUT else "antigo"
        for u, name in NAMES.items():
            c = consents(u, w)
            if c is not None:
                con.execute("INSERT INTO unique_consents (date, receptor, receptor_uuid, cpf, cnpj, total, source) VALUES (?,?,?,?,0,?,?)",
                            (w, name, u, c, c, src))
                con.execute("INSERT INTO active_totals_weekly VALUES (?,?,'client',?,?,NULL,?,NULL)", (w, u, name, 2 * c, src))
            k = calls(u, w)
            if k is None:
                continue
            ok, err, err_pairs = k
            con.executemany("INSERT INTO api_receptor_weekly VALUES (?,?,?,?,?,?)", [(w, u, name, 200, ok, src), (w, u, name, 500, err, src)])
            con.execute("INSERT INTO api_group_weekly (date, receptor_uuid, receptor, grp, req_week, consents_total) VALUES (?,?,?,'Conta',?,?)",
                        (w, u, name, ok, c))
            con.execute("INSERT INTO api_endpoint_weekly VALUES (?,?,?,'accounts',1,'Saldos',?)", (w, u, name, ok))
            known = 9 if (u == "nu" and w >= CUT) else 10          # décimos com transmissor identificado
            for t, part in (("t-itau", 7), ("t-brad", known - 7)):
                con.executemany("INSERT INTO api_status_weekly VALUES (?,?,?,?,?,?,?)",
                                [(w, u, name, t, TX[t], 200, ok * part // 10), (w, u, name, t, TX[t], 500, err_pairs * part // 10)])
        for t, name in TX.items():
            if w not in SERVER_GAPS.get(t, []):
                con.execute("INSERT INTO active_totals_weekly VALUES (?,?,'server',?,?,NULL,?,NULL)",
                            (w, t, name, 6_000_000 if t == "t-itau" else 3_000_000, src))
    con.commit()
    con.close()
    return path
