"""Configuração do loader-portal (versão 2.0, arquivos do portal novo)."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
DB_PATH = Path(os.environ.get("OPF_PORTAL_DB_PATH") or DATA_DIR / "opf_portal.db")
OLD_COPY_PATH = DATA_DIR / "base_antiga.db"
FILES_DIR = DATA_DIR / "arquivos"
REPORT_DIR = DATA_DIR / "conferencia"

ENDPOINTS_CSV = ROOT / "endpoints.csv"
CONGLOMERATES_CSV = ROOT / "conglomerates.csv"
NAMES_CSV = ROOT / "institution_names.csv"
GAPS_CSV = ROOT / "ajustes.csv"

# Primeira semana (sexta-feira) da fonte nova. Antes dela, só o histórico.
SOURCE_CUT = "2026-10-09"
FIRST_MONTH = "2026-10"
OLD_THROUGH = "2026-11-27"   # última semana da base antiga; Pagamentos fica congelado aqui

# Publicação. O bucket e o projeto podem vir do ambiente; os da versão atual são recusados.
PUBLISHED_PATH = DATA_DIR / "opf_portal_pub.db"
PUBLISHED_BLOB = "data/opf_portal.db"
BUCKET = os.environ.get("GCS_BUCKET") or "opf-data-portal-us"
PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT") or "opf-dash"
CURRENT_VERSION_BUCKETS = ("opf-data-bucket-us", "opf-data-bucket")

BASE_URL = "https://dados.openfinancebrasil.org.br/arquivos"
