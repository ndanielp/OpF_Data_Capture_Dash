# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

System for collecting and visualizing Open Finance Brasil (OpF) data. Two independent components with separate venvs:

- **`data-loader/`** — runs locally; collects data via Playwright + stores in SQLite + syncs to GCS
- **`dashboard/`** — deployed on Google Cloud Run; reads `consents.db` from GCS; serves FastAPI + Chart.js frontend

**Single DB in dev local**: `data-loader/data/consents.db` is the only physical SQLite file. `dashboard/config.py` auto-detects it (resolution order: `OPF_DB_PATH` env → `../data-loader/data/consents.db` → `./data/consents.db`). In Cloud Run, the `entrypoint.sh` downloads from GCS to `/app/data/consents.db`.

## Commands

### data-loader

```bash
cd data-loader

# Setup (first time)
pip install -r requirements.txt
playwright install chromium

# Run collection
python main.py run                          # last 4 weeks, all receptors
python main.py run -s 1w -e today -r Bradesco   # 1 week, single receptor
python main.py run -s 3m -r Itau Nubank    # 3 months, multiple receptors (substring match)
python main.py run -w 4                    # parallel workers

# Inspect
python main.py status       # CSV stats + recent runs
python main.py last-run     # tail of latest log
python main.py preview consents --rows 20

# After collection, before sync: rebuild behavior alerts (feature 010) and the
# "em observação" conditions (behavior_watch, feature 011), and payment_weekly
# (Pagamentos subject, feature 018). Also refreshes
# api_group_weekly and api_status_weekly, which the collector only refreshes when a
# run finishes — an interrupted run leaves them stale until this is run.
python compute_signals.py

# Sync to GCS after collection
python sync_to_gcs.py
```

### dashboard

```bash
cd dashboard

# Local dev
pip install -r requirements.txt
uvicorn server:app --reload --port 8000

# Docker (local only — nao necessario para deploy)
docker compose up

# Deploy to Cloud Run (nao requer Docker local — usa Cloud Build)
.\deploy.ps1           # sync data + build (Cloud Build) + deploy
.\deploy.ps1 -SyncOnly
.\deploy.ps1 -SkipSync
```

## Architecture

### Data Flow

```
[Local] main.py run
    └─ collector.py
        ├─ Phase 1: scrapers.run_consents()
        │     OpFSession.post("/api/unique-consents") → unique_consents table
        ├─ Phase 2: _active_receptors() → filter to receptors with data
        └─ Phase 3: scrapers.run_api_requests()
              probe_receptor() → probe_transmitter() → probe_api() → fetch_api_combo()
              POST /api/api-requests → api_requests table
                                           ↓
                               data/consents.db (SQLite)
                                           ↓
                               sync_to_gcs.py → GCS bucket
                                           ↓
                               dashboard/server.py (Cloud Run)
```

### SQLite Schema (`data/consents.db`)

All DDL lives in `scrapers.open_db()` (the dashboard never creates data tables — Constitution, Principle V).

Collected data:
- `unique_consents` — weekly consent counts per receptor (`receptor_uuid`, `date`, `total`, `cpf`, `cnpj`)
- `active_consents` — weekly active consents per receptor × transmitter
- `api_requests` — API call metrics per receptor × transmitter × api × endpoint × status × date
- `payment_api_requests` — payment-initiation calls (PISP × holder × api × endpoint × status)
- `endpoint_history` — daily snapshot of API/endpoint metadata (detects ID drift)

Telemetry:
- `fetch_attempts` — 1 row per HTTP call (phase, target, status, duration_ms, records_count)
- `run_summary` — 1 row per run_id with aggregated counters (ok/failed/skipped)

Derived (rebuilt by the collector at the end of a run and by `compute_signals.py`):
- `api_group_weekly` — pre-aggregation by group (Conta, Cartao, Credito, Investimento, Cambio, Identidade, Resource) joined with consents_total. Populated by `scrapers.refresh_api_group_weekly`; consumed by the 2.0 API mix.
- `api_status_weekly` — week × receptor × transmitter × status (200/500), excluding the `consents` API. Populated by `scrapers.refresh_api_status_weekly`; feeds the 2.0 API ranking (status filter) and error rates.
- `api_endpoint_weekly` — week × receptor × API × endpoint (status 200, no `consents`); `endpoint_id = 0` holds the calls of the API that no endpoint accounts for. Populated by `scrapers.refresh_api_endpoint_weekly`; feeds the 2.0 "Por endpoint" view (feature 012).
- **`api_requests` has two levels per API**: the API total (`endpoint_id = 0`) and one row per endpoint that splits that same total. `api_group_weekly` and `api_status_weekly` sum only `endpoint_id = 0`; summing both levels counts every call twice (fixed in feature 012). Any raw `FROM api_requests` sum must filter the level itself.
- `behavior_signals` / `behavior_signals_run` — behavior-change alerts and run metadata (feature 010; 30k floor always on unique consents).
- `behavior_watch` — API alert conditions seen in the latest week, awaiting the confirmation week ("em observação", feature 011).
- `payment_weekly` — week × initiator (`receptor`) × holder (`transmitter`) × endpoint × status, only the endpoints the payments subject reads (65/129 Criar iniciação, 66/130 consultas, 133/135/136/137/139 vínculo). Populated by `scrapers.refresh_payment_weekly` at the end of `run-pi` and in `compute_signals.py`; feeds `/api/v2/payments/*` (feature 018).

### Session & HTTP

`OpFSession` (`session.py`) manages a single Playwright browser + page that navigates `dashboard.openfinancebrasil.org.br` to acquire CloudFront cookies, then makes `page.request.post()` / `page.request.get()` calls (HTTP direct, not DOM interaction). Error classification:
- `OpFTransientError` → retried via `@_RETRY_POLICY` (tenacity, 3 attempts, exponential backoff)
- `OpFFatalError` → aborts immediately

`browser.py` handles anti-detection (webdriver spoof, user-agent, proxy support via `PLAYWRIGHT_PROXY` env).

### Collection Pipeline Details

**Hierarchical probe strategy** (3-level pruning before full data fetch):
1. `probe_receptor()` — receptor-level, no transmitter/api filter
2. `probe_transmitter()` — receptor + transmitter, skip if 0 results
3. `probe_api()` — receptor + transmitter + api, skip if 0 results
4. `fetch_api_combo()` — full query with endpoint + status

Each level records a `status='skipped'` row in `fetch_attempts` when pruned. This reduces calls by ~55–70% compared to flat iteration.

**Multiprocessing**: `run_api_requests` and `run_consents` use `ProcessPoolExecutor` with workers sharing a `Manager().Queue()` for progress. Each worker owns 1 OpFSession. Workers stagger start by `_WORKER_STAGGER` seconds to avoid simultaneous bootstraps.

**Checkpoint/resumability**: `telemetry.already_done()` checks `fetch_attempts` for `status IN ('ok','empty')` before each call — allows resuming interrupted runs within the same day without re-fetching.

### Telemetry

`telemetry.py` writes to `fetch_attempts` and `run_summary`. Key query:

```sql
-- Efficiency summary for a run
SELECT phase_api_ok, phase_api_skipped, phase_api_failed, total_upserted
FROM run_summary WHERE run_id = '2026-04-09_17-42-33';

-- Skips by type
SELECT target LIKE 'probe_transmitter|%' AS is_l1,
       target LIKE 'probe_api|%' AS is_l2,
       COUNT(*)
FROM fetch_attempts WHERE run_id = ? AND status = 'skipped'
GROUP BY 1, 2;
```

### Dashboard

`dashboard/server.py` serves the Dashboard 2.0 pages and `/api/v2/*`, which read SQLite directly (no ORM). The v1 panel (Ecossistema / Perfil Receptor / Consentimentos Ativos) was removed in feature 016: `/`, `/profile` and `/active-consents` redirect (307) to `/v2`.

**Group metadata is centralized** in `dashboard/services/constants.py::API_GROUPS`, keyed by DB slug (`Conta`, `Cartao`, `Credito`, `Investimento`, `Cambio`, `Identidade`, `Resource`) — same values stored in `api_group_weekly.grp`. Each entry has `{display, color, apis}`; `GET /api/v2/meta` exposes it (with institution groups and colors) to the frontend. Institution → market-segment classification is `constants.resolve_institution_group`.

### Dashboard 2.0 (feature 011)

Panel organized by analytical question (the only panel since feature 016). Spec: `specs/011-dashboard-v2/`; shell rules: Constitution §6.8.

| Page | Tab | API |
|---|---|---|
| `/v2` | Quem lidera? (ranking Top 15, pin/exclude, pace, growth) | `GET /api/v2/ranking` |
| `/v2/evolucao` | Como evolui? (lines, group share, pp gains/losses, quarterly pace) | `GET /api/v2/evolution` |
| `/v2/mudancas` | O que mudou? (alerts by month, oscillation, "em observação") | `GET /api/v2/changes` |
| `/v2/instituicao` | Como opera uma instituição? (KPIs, "Quais dados busca" = API mix by group or by endpoint, transmitters, error rate, alerts) | `GET /api/v2/institution/{uuid}`, `GET /api/v2/institution/{uuid}/endpoints` |
| `/v2/exportar` | Exportar dados (feature 015; **not in the tab menu**, URL only; code-protected; collected tables as CSV/ZIP) | `/api/v2/export/{session,options,count,ticket,file}` |

- `GET /api/v2/meta` — data dates, group colors/labels and the institution catalog (used by every tab).
- Code: `routers/v2.py` (endpoints, contract in `specs/011-dashboard-v2/contracts/v2-api.md`), `services/v2_metrics.py` (pure pandas rules over wide weekly frames; `TTLCache` keyed by DB mtime, warmed at startup by `server._warm_v2_cache`).
- Frontend: `gui/v2/` — `shell.js` (`window.V2`: header/tabs, filters shared via `sessionStorage['opf:v2:filters']`, ranking prefs in `localStorage['opf:v2:ranking']`, formatting, 16:9 image and CSV export), `v2.css` (light theme default), one HTML per tab. Group colors: `services/constants.py::GROUP_COLORS_V2`.
- Shared rules: API flows are normalized as the last 4 weeks → 30 days; "por consentimento/mês" = that ÷ mean unique consents (PF + PJ), ecosystem counting only receptors with calls in each week; monthly points = last week with data of each institution in the month (a missing week is a gap, never zero).
- Base 100 (feature 020, `specs/020-evolucao-base100/`): the top block of `/v2/evolucao` indexes each group (Ecossistema, Neobancos, ITPs, Incumbentes, Outros) and up to 5 chosen receptors to 100 at a base month picked in the block (independent of the period filter; default 12 months before the last). Modes: `all` (each month sums the institutions present; default) or `cohort` (only institutions with data at the base). A chosen institution under the metric floor at the base (30 mil; 1 mil for unique PJ) gets no index. `GET /api/v2/evolution/base100?metric=&base=&mode=&institutions=` (`v2_metrics.base100`); API calls use the 30-day total even in the per-consent scale. State in `opf:v2:filters` (`b100_base`, `b100_mode`, `b100_off`, `b100_inst`).
- Period filter: `V2.PERIODS` / `V2.periodStart` / `V2.periodShort` in `shell.js` (12m, 6m, 3m, "Desde o começo do ano" = Jan 1 of the year of `data_through`, all). `GET /api/v2/evolution` takes `scale=total|per_consent` (metric=api only; the page opens in per-consent, where share blocks are off and `share_available` is false). `GET /api/v2/institution/{uuid}/endpoints?api=` lists every endpoint of one API (catalog from `endpoint_history`, unused ones with zero); contract in `specs/012-periodo-ano-api-endpoint/contracts/v2-api-delta.md`.
- Slide export (feature 014): `/v2/instituicao` has "Exportar slide" in the filter bar — a 1600×900 PNG built by `V2.exportSlide` (`shell.js`, shares the frame with `V2.exportImage`) from the page's blocks, without alerts, the API error rate or the by-group calls; "Quais dados busca" (the block formerly "Para que usa os dados") always comes complete, transmitters are cut with "+N" (text never shrinks). Front-end only.
- Export portal (feature 015): `/v2/exportar` lets a user with the access code pick 1–4 of the *collected* tables (`unique`, `active`, `api`, `pay` — the closed list `EXPORT_TABLES` in `services/export.py`; logs and derived tables have no path out), filter, see rows/size and download a streamed CSV (one table) or ZIP with `LEIAME.txt` (several). `routers/export.py` is read-only; the access code is fixed in the server (`EXPORT_CODE` in `services/export.py`, checked only there and never sent to the page; `deploy.sh`/`deploy.ps1` pass `--timeout 3600`). Session token (12 h) and download ticket (60 s) are HMAC-signed with a key derived from the code, so changing the code invalidates both; wrong codes are rate-limited per instance (5 in 10 min → 60 s). At most 2 concurrent downloads per instance. Call level (`level=api` → `endpoint_id = 0`, `endpoint` → `<> 0`) is never mixed in one file. Constitution §6.8 v1.5.0 allows this unlisted page. The portal is switched per deploy: `OPF_EXPORT_ENABLED=0` (set by `./deploy.sh --no-export` / `.\deploy.ps1 -NoExport`; default on) makes `/v2/exportar` and `/api/v2/export/*` answer 404 and leaves the rest untouched. Spec: `specs/015-export-portal/`.
- Tests: `dashboard/tests/test_v2_*.py` over the synthetic DB in `tests/v2_fixtures.py`.

### Tema Pagamentos (feature 018)

The header carries a "Dados | Pagamentos" selector (Constitution §6.8 v2.1.0). Pagamentos has five tabs: `/v2/pagamentos` (Quem lidera?), `/v2/pagamentos/matriz` (Quem paga com quem?, initiator × holder by month with a timeline), `/v2/pagamentos/evolucao`, `/v2/pagamentos/mudancas`, `/v2/pagamentos/instituicao?uuid=&role=ini|det`. Spec and UX: `specs/018-pagamentos-dash/` (`ux-handoff.md`, contract in `contracts/payments-api.md`).

- Rules: transaction = 200 in Criar iniciação (65 `payments` "Iniciação de Pagamento", 129 `automatic-payments` "Pagamento Automático"); failure = 500 ÷ (200 + 500), 500 includes 4xx; initiator = `receptor`, holder = `transmitter`; last 4 weeks × 30/28; month = sum ÷ weeks of the month in the table × 30/7. The vínculo funnel (133 → 139 → 136 → 137, JSR only) is always a collapsed detail.
- Code: `services/payments.py` (loads `payment_weekly` once per DB mtime), `routers/payments.py` (`/api/v2/payments/{meta,ranking,flows,enrollment,changes,institution/{uuid}}`); the pages do the "recorte" (include/exclude chips) and the reading sentences in the browser with the shared `V2.pay` helpers in `shell.js`. Colors: `constants.PAYMENT_APIS` / `PAYMENT_HEAT`.
- Changes: last 4 weeks vs the 4 before, per institution × role; volume −10%/+20%, failure and vínculo conversion ±5 pp; floor 30 mil transações/30 dias (rates: in both windows) and 1.000 vínculos; alert when it also holds with the window ending the week before, else "em observação". Computed on request, no table.
- Month, scope and any institution (feature 019, `specs/019-pagamentos-polish/`): every payments tab has a month selector ("Últimas 4 semanas" only in Quem lidera?); bars are buttons (hover/focus tooltip, click picks the month) and failure lines have points and a per-month tooltip. The "recorte" is by inclusion: "todas" or chips added with "+ Adicionar" (any institution, search sorted by the month's volume); with picks on a side, that side's "Outras" leaves the sums. Month and picks are shared across tabs in `opf:v2:filters` (`pay_month`, `pay_r`, `pay_c`) and mirrored in the URL (`?month=&r=&c=`; the institution tab keeps its counterparts in `?cp=`). API params: `/ranking?month=`, `/flows?rows=&cols=` (≤ 12, "Outras" carries `others_count`), `/institution/{uuid}?counterparts=`, `/changes?month=` (+ `months` counts); `/meta` institutions carry `volume` per role and month. Image export keeps `button[data-keep]` (matrix cells, bars).
- Tests: `dashboard/tests/test_payments.py` (synthetic DB `tests/pay_fixtures.py`), `data-loader/tests/test_payment_weekly.py`.

### Versão 2.0 — portal novo (feature 021)

Two independent versions live side by side; **no component imports code from the other** (Constitution v2.2.0). `data-loader/` + `dashboard/` = current version, untouched. `loader-portal/` + `dashboard-portal/` = version 2.0, fed only by the monthly files of dados.openfinancebrasil.org.br. Spec: `specs/021-portal-novo-v2/`.

- **Cut**: weeks before `2026-10-09` come from a clone of the current DB (`source='antigo'`), later ones from the portal (`source='portal'`). Payments subject is frozen on the old source through 27/11/2026.
- **Loader** (`loader-portal/README.md`): `python main.py migrar|carregar|conferir|status|publicar`. DB: `loader-portal/data/opf_portal.db`. Human decisions live in versioned CSVs (`ajustes.csv`, `conglomerates.csv`, `institution_names.csv`, `endpoints.csv`); after editing one run `carregar --sem-baixar`.
- **Level**: the panel works by conglomerate; `institution_consents` / `institution_requests` keep the institution. `endpoint_id = 0` is the API total in `institution_requests` / `api_requests` and the residual in `api_endpoint_weekly`.
- **Success = 2xx**, everything else is error (422 included) in `api_receptor_weekly`; pairs (`api_status_weekly`) follow the file, where 422 is success. Active consents per receptor × transmitter ended on 27/11/2026: transmitters are shown by API calls.
- **Reviewed gaps** (`reviewed_gaps`, decision `lacuna`) remove consents, never calls. 4-week windows, gap fills and trends never cross the cut (research R10-A); values that compare both sources carry `crosses_cut` and the "≠ fonte" sign (`V2.cut` in `shell.js`).
- **Panel setup** (own venv, not the one in `dashboard/`): `cd dashboard-portal && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest pytest-asyncio httpx`.
- **Panel**: `cd dashboard-portal && .venv/bin/uvicorn server:app --port 8010`; opens the DB read-only and refuses to start without the 2.0 DB (`OPF_PORTAL_DB_PATH` overrides; `OPF_DB_PATH` is ignored). Export has the extra table `inst` (calls as reported by each institution) and answers 404 when the DB has no raw tables.
- **Deploy**: `dashboard-portal/deploy.sh --conferido-em AAAA-MM-DD` (`--dry-run`, `--with-export`; export is off by default) → service `opf-dashboard-portal`, bucket `opf-data-portal-us`; refuses the current version's names and never creates the bucket. Only on explicit request.
- Tests: `loader-portal/tests/`, `dashboard-portal/tests/` (`test_cut.py` covers the cut).

## Key Configuration

**`data-loader/config.py`**: `DB_PATH`, `LOG_DIR`, `DATA_DIR`, `META_CACHE_PATH` (API/endpoint discovery cache, 24h TTL), `DEFAULT_WORKERS=4`.

**`dashboard/config.py`**: only exposes `DB_PATH` (auto-resolved per environment) and `LOG_DIR`. Override the DB location with `OPF_DB_PATH` env var if needed.

**`.env` overrides** (copy `.env.example`): `LOCAL_LOG_DIR`, `DB_PATH`, `DEFAULT_WORKERS`.

**GCS env vars** (Cloud Run): `GCS_BUCKET`, `GCS_PREFIX` (default `data/`), `GOOGLE_CLOUD_PROJECT`. The bucket (`opf-data-bucket-us`) must stay in the same region as the Cloud Run service (`us-central1`): every instance start downloads the whole `consents.db`, and cross-region transfer is billed per GB.

## API Payload Reference

Both collection endpoints are on `https://dashboard.openfinancebrasil.org.br`:

- `POST /api/unique-consents` — fields: `dates`, `orgs` (list of UUIDs), `role` (`"client"`)
- `POST /api/api-requests` — fields: `axis` (`"date"`), `phase` (`"transactional-data"`), `receivers`, `dates`; optional: `transmitters`, `apis`, `endpoints`, `status`

Omitting optional fields in `/api/api-requests` acts as "no filter" — used by the probe functions.

<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan
at `specs/021-portal-novo-v2/plan.md`.
<!-- SPECKIT END -->
