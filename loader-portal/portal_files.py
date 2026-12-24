"""Arquivos mensais do portal novo: baixar, conferir e guardar."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import shutil
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

import config

CONSENTS, CALLS, PAIRS = "consentimentos", "chamadas-de-apis", "chamadas-entre-instituicoes"
DATASETS = (CONSENTS, CALLS, PAIRS)
COLUMNS = {
    CONSENTS: ["data", "instituicao_id", "instituicao", "conglomerado_id", "conglomerado", "cadeira", "papel",
               "consentimentos_ativos", "unicos_pf", "unicos_pj", "envios", "mes_de_referencia"],
    CALLS: ["data", "base", "instituicao_id", "instituicao", "papel", "endpoint", "familia_de_api",
            "metodo_http", "codigo_http", "chamadas"],
    PAIRS: ["data", "base", "cliente_id", "cliente", "servidor_id", "servidor", "endpoint", "desfecho",
            "classe_de_erro", "chamadas"],
}
TITLES = {CONSENTS: "Consentimentos", CALLS: "Chamadas de APIs", PAIRS: "Chamadas por par de instituições"}


class InvalidFile(Exception):
    """O arquivo não pode ser usado; os dados publicados ficam como estão."""


class Transient(Exception):
    """Falha de rede que vale repetir."""


class Edition(NamedTuple):
    dataset: str
    month: str
    edition: int
    sha256: str           # do CSV extraído
    data_from: str
    data_through: str
    computed_at: str
    rows: int
    path: Path

    @property
    def tag(self) -> str:
        return f"{self.month}:{self.edition}"


def _month_bounds(month: str) -> tuple[date, date]:
    first = date.fromisoformat(month + "-01")
    return first, (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def _csv_name(z: zipfile.ZipFile, dataset: str, month: str) -> str:
    name = f"{month}_{dataset}.csv"
    if name not in z.namelist():
        raise InvalidFile(f"o pacote não contém {name}")
    return name


def inspect(path: Path, dataset: str, month: str) -> Edition:
    """Lê o LEIA-ME e o SHA-256 do CSV; confere conjunto e mês."""
    try:
        with zipfile.ZipFile(path) as z:
            name = _csv_name(z, dataset, month)
            readme = z.read("LEIA-ME.txt").decode("utf-8")
            with z.open(name) as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
    except (zipfile.BadZipFile, KeyError, EOFError, OSError, UnicodeDecodeError) as e:
        raise InvalidFile(f"pacote ilegível: {e}") from e

    def field(pattern: str, what: str) -> str:
        m = re.search(pattern, readme, re.M)
        if not m:
            raise InvalidFile(f"LEIA-ME sem {what}")
        return m.group(1)

    if f"{TITLES[dataset]} · {month}" not in readme.splitlines()[:4]:
        raise InvalidFile("o LEIA-ME descreve outro conjunto ou outro mês")
    if field(r"^\s*Mês de referência\s+(\d{4}-\d{2})", "mês de referência") != month:
        raise InvalidFile("mês de referência diferente do pedido")
    window = re.search(r"janela de (\d{4}-\d{2}-\d{2}) a (\d{4}-\d{2}-\d{2})", readme)
    first, last = (window.groups() if window else (d.isoformat() for d in _month_bounds(month)))
    through = field(r"^\s*Dados até\s+(\d{4}-\d{2}-\d{2})", "data final")
    return Edition(dataset, month, int(field(r"^\s*Versão do arquivo\s+(\d+)", "versão")), sha, first,
                   min(through, last), field(r"^\s*Apuração do mês\s+(\S+)", "apuração"),
                   int(field(r"^\s*Linhas\s+([\d.]+)", "total de linhas").replace(".", "")), Path(path))


def read_rows(ed: Edition) -> Iterator[list[str]]:
    """Linhas do CSV, conferindo colunas, período e total. Levanta InvalidFile no primeiro problema."""
    n = 0
    with zipfile.ZipFile(ed.path) as z, z.open(_csv_name(z, ed.dataset, ed.month)) as raw:
        reader = csv.reader(ln for ln in io.TextIOWrapper(raw, "utf-8", newline="") if not ln.startswith("#"))
        if next(reader, None) != COLUMNS[ed.dataset]:
            raise InvalidFile("colunas diferentes das esperadas")
        width, lo, hi = len(COLUMNS[ed.dataset]), ed.data_from, ed.data_through
        try:
            for row in reader:
                if len(row) != width:
                    raise InvalidFile(f"linha {n + 1} com {len(row)} colunas")
                if not lo <= row[0] <= hi:
                    raise InvalidFile(f"data {row[0]} fora do período {lo} a {hi}")
                n += 1
                yield row
        except (zipfile.BadZipFile, csv.Error, UnicodeDecodeError, EOFError) as e:
            raise InvalidFile(f"CSV ilegível: {e}") from e
    if n != ed.rows:
        raise InvalidFile(f"{n} linhas no CSV; o LEIA-ME declara {ed.rows}")


def count(value: str, *, empty_ok: bool = False) -> int | None:
    """Inteiro ≥ 0. Vazio é ausência, nunca zero."""
    if value == "" and empty_ok:
        return None
    if not (value.isascii() and value.isdigit()):
        raise InvalidFile(f"quantidade inválida: {value!r}")
    return int(value)


# ── Rede ─────────────────────────────────────────────────────────────────────

@retry(retry=retry_if_exception_type(Transient), stop=stop_after_attempt(3),
       wait=wait_exponential(min=2, max=20), reraise=True)
def download(dataset: str, month: str, target_dir: Path, base_url: str = config.BASE_URL) -> Path | None:
    """Baixa um pacote para um arquivo temporário completo. None = mês não publicado (404)."""
    target_dir.mkdir(parents=True, exist_ok=True)
    tmp = target_dir / f"{month}_{dataset}.parcial"
    req = urllib.request.Request(f"{base_url}/{month}_{dataset}.zip", headers={"User-Agent": "loader-portal/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
            expected = r.headers.get("Content-Length")
        if expected and tmp.stat().st_size != int(expected):
            raise Transient("download incompleto")
    except urllib.error.HTTPError as e:
        tmp.unlink(missing_ok=True)
        if e.code == 404:
            return None
        if e.code == 429 or e.code >= 500:
            raise Transient(f"HTTP {e.code} em {month}_{dataset}") from e
        raise
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        tmp.unlink(missing_ok=True)
        raise Transient(f"falha de rede em {month}_{dataset}: {e}") from e
    return tmp


def store(tmp: Path, ed: Edition, files_dir: Path) -> Edition:
    """Move o pacote conferido para o acervo: <conjunto>/<mês>_ed<edição>_<sha8>.zip."""
    dest = files_dir / ed.dataset / f"{ed.month}_ed{ed.edition}_{ed.sha256[:8]}.zip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(tmp, dest)
    return ed._replace(path=dest)


def reject(path: Path, dataset: str, month: str, files_dir: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    dest = files_dir / "recusados" / f"{month}_{dataset}_{stamp}.zip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(path, dest)
    return dest
