"""
server.py — painel da versão 2.0, alimentada pelo portal novo (feature 021)
===========================================================================
Serve as páginas `/v2*` (temas Dados e Pagamentos), a API `/api/v2/*` (inclusive a exportação de dados
e os pagamentos) e os arquivos
estáticos. As páginas do painel v1 foram removidas (feature 016): `/`, `/profile` e
`/active-consents` apenas redirecionam para `/v2`.
"""

import os
import threading
import uvicorn
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

import config

# Portal de exportação (feature 015) ligado/desligado por deploy: OPF_EXPORT_ENABLED=0 tira a página
# /v2/exportar e a API /api/v2/export/* (404). Padrão: ligado em desenvolvimento;
# o deploy.sh sobe desligado, salvo --with-export.
EXPORT_ENABLED = os.environ.get("OPF_EXPORT_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off", "")

def _warm_v2_cache():
    """Dashboard 2.0: carrega as séries pesadas antes do primeiro acesso."""
    try:
        from services import v2_metrics
        v2_metrics.warm()
    except Exception:
        pass
    try:   # tema Pagamentos (feature 018)
        from services import payments
        payments.warm()
    except Exception:
        pass
    if not EXPORT_ENABLED:
        return
    try:   # exportação (feature 015): catálogo e contagem inicial, para a primeira contagem sair rápida
        if not export_service.available():
            return
        export_service.catalog()
        export_service.count_rows(export_service.ExportRequest(tables=["unique"]))
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.check_database()   # sem o banco da versão 2.0 o painel não sobe; nada é criado nem alterado nele
    # Pré-aquece o cache em background — o servidor aceita conexões imediatamente.
    threading.Thread(target=_warm_v2_cache, daemon=True).start()
    yield


from routers import v2 as v2_router
from routers import export as export_router
from services import export as export_service
from routers import payments as payments_router


def _require_export() -> None:
    """404 também quando a base publicada não tem as tabelas brutas (feature 021)."""
    if not EXPORT_ENABLED or not export_service.available():
        raise StarletteHTTPException(status_code=404)


app = FastAPI(title="OPF Dashboard · versão 2.0 (portal novo)", lifespan=lifespan)
app.include_router(v2_router.router, prefix="/api/v2")
app.include_router(payments_router.router, prefix="/api/v2/payments")
if EXPORT_ENABLED:
    app.include_router(export_router.router, prefix="/api/v2/export", dependencies=[Depends(_require_export)])

GUI_DIR = Path(__file__).parent / "gui"

# Dashboard 2.0 (feature 011) — uma página por aba; `/v2/exportar` fica fora do menu (feature 015).
_V2_PAGES = {
    "/v2": "index.html",
    "/v2/evolucao": "evolucao.html",
    "/v2/mudancas": "mudancas.html",
    "/v2/instituicao": "instituicao.html",
    # Tema Pagamentos (feature 018).
    "/v2/pagamentos": "pagamentos.html",
    "/v2/pagamentos/matriz": "pagamentos-matriz.html",
    "/v2/pagamentos/evolucao": "pagamentos-evolucao.html",
    "/v2/pagamentos/mudancas": "pagamentos-mudancas.html",
    "/v2/pagamentos/instituicao": "pagamentos-instituicao.html",
}
if EXPORT_ENABLED:
    _V2_PAGES["/v2/exportar"] = "exportar.html"


def _v2_page(filename: str):
    async def page() -> HTMLResponse:
        return HTMLResponse((GUI_DIR / "v2" / filename).read_text(encoding="utf-8"))
    return page


for _route, _file in _V2_PAGES.items():
    app.add_api_route(_route, _v2_page(_file), methods=["GET"], response_class=HTMLResponse, include_in_schema=False,
                      dependencies=[Depends(_require_export)] if _route == "/v2/exportar" else [])


def _to_v2():
    async def redirect() -> RedirectResponse:
        # 307 (e não 301): o navegador não guarda o destino de forma permanente. A query string é descartada.
        return RedirectResponse("/v2", status_code=307)
    return redirect


# Endereços do painel v1 (removido na feature 016) levam ao Dashboard 2.0.
for _old in ("/", "/profile", "/active-consents"):
    app.add_api_route(_old, _to_v2(), methods=["GET", "HEAD"], include_in_schema=False)


class _RevalidatingStatic(StaticFiles):
    """StaticFiles que manda Cache-Control: no-cache. Sem cabeçalho, o navegador guarda o JS/CSS
    por tempo heurístico e pode juntar um shell.js antigo com uma página nova (TypeError, tela
    quebrada). Com no-cache ele revalida a cada carga pelo ETag e recebe 304 quando nada mudou."""

    async def get_response(self, path, scope):
        # Com a exportação desligada, a página dela também não sai pelo estático.
        if path.lstrip("/") == "v2/exportar.html":
            _require_export()
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", _RevalidatingStatic(directory=str(GUI_DIR)), name="static")

def run_server(port: int = 8000):
    GUI_DIR.mkdir(parents=True, exist_ok=True)
    print(f"🚀 Iniciando Dashboard Servidor em http://localhost:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
