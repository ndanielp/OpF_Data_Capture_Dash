"""Comandos do loader-portal. Contrato: specs/021-portal-novo-v2/contracts/loader-cli.md."""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import date
from pathlib import Path

import config
import db
import load as loader
import migrate
import portal_files as pf
import publish
import reconcile
import weekly as wk


def _open():
    if not config.DB_PATH.exists():
        raise loader.LoadError(f"{config.DB_PATH} não existe; rode `migrar` primeiro")
    return db.open_db(config.DB_PATH)


def _br(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


def cmd_migrar(a) -> int:
    counts = migrate.migrate(a.origem, config.DB_PATH, config.OLD_COPY_PATH, redo=a.refazer)
    for t, n in counts.items():
        print(f"  {t}: {n:,}".replace(",", "."))
    print(f"[OK] Histórico até a semana anterior a {config.SOURCE_CUT} em {config.DB_PATH}")
    return 0


def _packages_from_folder(folder: Path, month: str, tmp: Path) -> dict[str, Path]:
    """Copia os pacotes para uma pasta temporária; os originais ficam onde estão."""
    out = {}
    for ds in pf.DATASETS:
        src = folder / f"{month}_{ds}.zip"
        if src.exists():
            out[ds] = tmp / src.name
            out[ds].write_bytes(src.read_bytes())
    return out


def cmd_carregar(a) -> int:
    con = _open()
    new: list[pf.Edition] = []
    failures: list[str] = []
    try:
        if not a.sem_baixar:
            months = [a.mes] if a.mes else loader.months_back(date.today())
            found = 0
            with tempfile.TemporaryDirectory(dir=config.DATA_DIR) as tmpdir:
                tmp = Path(tmpdir)
                for month in months:
                    if found == 3:
                        break
                    if a.de_pasta:
                        packages = _packages_from_folder(a.de_pasta, month, tmp)
                    else:
                        packages = {ds: p for ds in pf.DATASETS if (p := pf.download(ds, month, tmp))}
                    if not packages:
                        if a.mes:
                            raise loader.LoadError(f"{month} ainda não foi publicado")
                        continue
                    found += 1
                    try:
                        new += loader.receive(con, month, packages, config.FILES_DIR)
                    except loader.LoadError as e:
                        failures.append(str(e))
        if failures:
            raise loader.LoadError("; ".join(failures))
        result = loader.load(con, new, loader.Paths(), everything=a.sem_baixar)
        _print_summary(con, result)
        return 0
    finally:
        con.close()


def _print_summary(con, r: dict) -> None:
    fresh = {(e.dataset, e.month) for e in r["new"]}
    months: dict[str, list[pf.Edition]] = {}
    for e in r["editions"]:
        months.setdefault(e.month, []).append(e)
    print("Meses: " + " · ".join(
        f"{m} (edição {'/'.join(str(n) for n in sorted({e.edition for e in es}))}, "
        f"{'nova' if any((e.dataset, m) in fresh for e in es) else 'sem novidade'})" for m, es in sorted(months.items())))
    if r["partial"]:
        print("Semanas incompletas, não publicadas: " + ", ".join(r["partial"]))
    if not r["weeks"]:
        print("[OK] Sem novidade; nada foi alterado.")
        return
    agg, name = r["aggregated"], dict(con.execute("SELECT uuid, name FROM institutions"))
    members = dict(con.execute("SELECT institution_uuid, institution_name FROM conglomerate_members"))
    who = lambda u: members.get(u) or name.get(u, u)
    line = lambda label, items: print(f"{label}: " + ("; ".join(items) if items else "nenhum"))
    print(f"Semanas atualizadas: {r['weeks'][0]} a {r['weeks'][-1]} ({len(r['weeks'])})")
    line("Consentimentos por dia anterior", [f"{who(u)} ({'receptor' if role == 'client' else 'transmissor'}) "
                                             f"{_br(w)} → {_br(d)}" for _, w, d, u, role in r["earlier"]])
    line("Sem dado na semana", [f"{who(u)} ({'receptor' if role == 'client' else 'transmissor'}) {_br(w)}"
                                for u, role, w in r["absent"]])
    line("Conglomerados que só existem no portal novo", [f"{n} ({'receptor' if rec else 'só transmissor'}, desde {_br(w)})"
                                                         for _, n, w, rec in r["new_institutions"]])
    line("Estreias a revisar", [f"{n} ({_br(w)})" for n, w in r["debuts"]])
    line("Vínculos de conglomerado a revisar", r["links"])
    pending = [c for c in wk.group_suspects(r["suspects"]) if not c.decision]
    line("Variação suspeita sem decisão (detalhe em `conferir`)",
         [f"{name.get(c.conglomerate)} ({'receptor' if c.role == 'client' else 'transmissor'}) "
          + (_br(c.weeks[0]) if len(c.weeks) == 1 else f"{_br(c.weeks[0])} a {_br(c.weeks[-1])}") for c in pending])
    line("Endpoints desconhecidos", [f"{p} ({n:,})".replace(",", ".") for p, n in agg.unknown_paths.most_common()])
    line("Dias sem nenhuma chamada", agg.empty_days)
    ratios = [x for _, x in r["pair_ratio"]]
    print(f"Pares ÷ total: {min(ratios):.2%} a {max(ratios):.2%}".replace(".", ","))
    for w, x in r["pair_ratio"]:
        if abs(1 - x) > loader.PAIR_GAP_WARN:
            print(f"  AVISO: {w} tem diferença acima de 0,5%")
    s = r["signals"]
    print(f"Alertas: {s['total']} ({s['portal']} no portal novo) · {s['watch']} em observação")
    print("[OK] Carga gravada.")


def cmd_status(_a) -> int:
    con = _open()
    for ds, m, ed, through, st, why in con.execute(
            "SELECT dataset, month, edition, data_through, status, reason FROM file_editions ORDER BY month, dataset"):
        print(f"  {m} {ds}: edição {ed}, até {through} [{st}] {why}")
    for src, a, b, n in con.execute(
            "SELECT source, MIN(date), MAX(date), COUNT(DISTINCT date) FROM api_receptor_weekly GROUP BY source"):
        print(f"  semanas da fonte {src}: {a} a {b} ({n})")
    con.close()
    return 0


def cmd_conferir(_a) -> int:
    con = _open()
    out = reconcile.report(con, config.OLD_COPY_PATH, config.REPORT_DIR / date.today().isoformat(),
                           loader.Paths().config())
    con.close()
    print(f"[OK] {out}")
    return 0


def cmd_publicar(a) -> int:
    con = _open()
    try:
        publish.check_ready(con, loader.Paths().config(), a.conferido_em.isoformat(), config.REPORT_DIR)
    finally:
        con.close()
    if not a.so_gerar:
        publish.check_destination(config.BUCKET)
    counts = publish.build(config.DB_PATH, config.PUBLISHED_PATH, a.com_exportacao)
    size = config.PUBLISHED_PATH.stat().st_size / 1_048_576
    print(f"[OK] {config.PUBLISHED_PATH} gerado: {len(counts)} tabelas, {size:.0f} MB, "
          f"{'com' if a.com_exportacao else 'sem'} as tabelas da exportação")
    if a.so_gerar:
        print("Nada foi enviado (--so-gerar).")
        return 0
    publish.upload(config.PUBLISHED_PATH, config.BUCKET, config.PROJECT)
    print(f"[OK] Enviado para gs://{config.BUCKET}/{config.PUBLISHED_BLOB}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="main.py")
    sub = p.add_subparsers(required=True)
    s = sub.add_parser("migrar", help="cria o banco com o histórico da base atual")
    s.add_argument("--origem", type=Path, required=True)
    s.add_argument("--refazer", action="store_true")
    s.set_defaults(fn=cmd_migrar)
    s = sub.add_parser("carregar", help="baixa, confere e grava os arquivos do portal")
    s.add_argument("--mes")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--sem-baixar", action="store_true", help="refaz a carga com os arquivos guardados")
    g.add_argument("--de-pasta", type=Path, help="usa pacotes já baixados em vez da rede")
    s.set_defaults(fn=cmd_carregar)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("conferir").set_defaults(fn=cmd_conferir)
    s = sub.add_parser("publicar", help="gera o banco reduzido e envia ao bucket da versão 2.0")
    s.add_argument("--conferido-em", type=date.fromisoformat, required=True, metavar="AAAA-MM-DD",
                   help="data da conferência lida (pasta em data/conferencia)")
    s.add_argument("--com-exportacao", action="store_true", help="inclui as tabelas brutas da exportação")
    s.add_argument("--so-gerar", action="store_true", help="gera o arquivo e não envia nada")
    s.set_defaults(fn=cmd_publicar)
    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except (loader.LoadError, pf.InvalidFile, pf.Transient, FileNotFoundError, FileExistsError, ValueError) as e:
        print(f"[ERRO] {e}\nNenhum dado publicado foi alterado.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
