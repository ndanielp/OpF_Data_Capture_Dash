#!/usr/bin/env bash
# deploy.sh - Publica a VERSAO 2.0 do painel (portal novo) no Cloud Run, via Cloud Build
# =================================================================
# Uso: ./deploy.sh --conferido-em AAAA-MM-DD
#   --conferido-em  Data da conferencia lida (loader-portal/data/conferencia/<data>)
#   --skip-sync     Nao envia dados (so build + deploy); dispensa --conferido-em
#   --sync-only     So envia os dados, sem build nem deploy
#   --with-export   Liga a tela de exportacao e envia as tabelas brutas (banco bem maior).
#                   Sem a flag, a exportacao fica desligada.
#   --dry-run       Mostra os comandos sem executar nada
#
# Servico, imagem e bucket sao proprios. O script recusa os nomes da versao atual e nao cria
# o bucket: crie-o antes, na mesma regiao (us-central1).
# =================================================================
set -euo pipefail

SKIP_SYNC=0; SYNC_ONLY=0; EXPORT_ENABLED=0; DRY_RUN=0; REVIEWED=""
while [ $# -gt 0 ]; do
    case "$1" in
        --conferido-em) REVIEWED="${2:-}"; shift ;;
        --skip-sync) SKIP_SYNC=1 ;;
        --sync-only) SYNC_ONLY=1 ;;
        --with-export) EXPORT_ENABLED=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Argumento desconhecido: $1 (veja --help)" >&2; exit 2 ;;
    esac
    shift || true
done

PROJECT_ID="${OPF_PORTAL_PROJECT:-opf-dash}"
REGION="us-central1"
REPO="opf-repo"
SERVICE_NAME="${OPF_PORTAL_SERVICE:-opf-dashboard-portal}"
GCS_BUCKET="${OPF_PORTAL_BUCKET:-opf-data-portal-us}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/${SERVICE_NAME}:latest"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOADER_DIR="${HERE}/../loader-portal"

step() { printf '\n>>> %s\n' "$1"; }
fail() { printf '[ERRO] %s\n' "$1" >&2; exit 1; }
run()  { if [ "$DRY_RUN" -eq 1 ]; then printf '  (dry-run)'; printf ' %q' "$@"; printf '\n'; else "$@"; fi; }

# A versao atual nunca e destino deste script.
case "$SERVICE_NAME" in ""|opf-dashboard) fail "O servico '${SERVICE_NAME}' e o da versao atual." ;; esac
case "$GCS_BUCKET" in ""|opf-data-bucket|opf-data-bucket-us) fail "O bucket '${GCS_BUCKET}' e o da versao atual." ;; esac
[ "$SKIP_SYNC" -eq 1 ] && [ "$SYNC_ONLY" -eq 1 ] && fail "--skip-sync e --sync-only nao combinam."
[ "$SKIP_SYNC" -eq 1 ] || [ -n "$REVIEWED" ] || fail "Informe --conferido-em AAAA-MM-DD (a conferencia que voce leu)."

printf 'Servico: %s | Bucket: %s | Projeto: %s | Exportacao: %s\n' "$SERVICE_NAME" "$GCS_BUCKET" "$PROJECT_ID" \
    "$([ "$EXPORT_ENABLED" -eq 1 ] && echo ligada || echo desligada)"

if [ "$DRY_RUN" -eq 0 ]; then
    command -v gcloud >/dev/null 2>&1 || fail "gcloud CLI nao encontrado."
    gcloud auth print-access-token >/dev/null 2>&1 || fail "Nao autenticado no GCP. Execute: gcloud auth login"
fi

if [ "$SKIP_SYNC" -eq 0 ]; then
    step "Gerando e enviando o banco publicado..."
    PY="${LOADER_DIR}/.venv/bin/python"
    [ -x "$PY" ] || fail "Falta o ambiente do loader-portal (${PY})."
    ARGS=(publicar --conferido-em "$REVIEWED")
    if [ "$EXPORT_ENABLED" -eq 1 ]; then ARGS+=(--com-exportacao); fi
    # Sem dados novos conferidos nao ha deploy: a falha aqui para tudo.
    run env GCS_BUCKET="$GCS_BUCKET" GOOGLE_CLOUD_PROJECT="$PROJECT_ID" "$PY" "${LOADER_DIR}/main.py" "${ARGS[@]}" \
        || fail "Os dados nao foram enviados; deploy cancelado."
    if [ "$SYNC_ONLY" -eq 1 ]; then echo "[OK] So os dados (--sync-only)."; exit 0; fi
fi

step "Build da imagem no Cloud Build..."
run gcloud builds submit "$HERE" --tag "$IMAGE" --project "$PROJECT_ID" || fail "Falha no Cloud Build."

step "Deploy no Cloud Run (${REGION})..."
# O banco fica no filesystem em memoria: ~160 MB sem a exportacao, ~2,6 GB com ela.
if [ "$EXPORT_ENABLED" -eq 1 ]; then MEMORY=8Gi; CPU=2; else MEMORY=2Gi; CPU=1; fi
run gcloud run deploy "$SERVICE_NAME" --image "$IMAGE" --platform managed --region "$REGION" --project "$PROJECT_ID" \
    --port 8000 --memory "$MEMORY" --cpu "$CPU" --timeout 3600 --allow-unauthenticated \
    --min-instances 0 --max-instances 3 --cpu-boost --quiet \
    --set-env-vars "GCS_BUCKET=${GCS_BUCKET},GOOGLE_CLOUD_PROJECT=${PROJECT_ID},OPF_EXPORT_ENABLED=${EXPORT_ENABLED}" \
    || fail "Falha no deploy do Cloud Run."
if [ "$DRY_RUN" -eq 0 ]; then
    gcloud run services describe "$SERVICE_NAME" --region "$REGION" --project "$PROJECT_ID" --format 'value(status.url)'
fi
