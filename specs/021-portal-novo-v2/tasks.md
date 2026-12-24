# Tasks: Versão 2.0 com os arquivos do portal novo

**Input**: Design documents from `/specs/021-portal-novo-v2/`

**Tests**: pedidos pela constituição (Princípio II) e pelo quickstart.

**Ponto de parada**: depois da Fase 5 (comparação das fontes). O painel só começa com o aval do responsável.

## Phase 1: Setup

- [X] T001 Registrar hash de `data-loader/data/consents.db` e `git diff` vazio de `data-loader/` e `dashboard/`
- [X] T002 Criar `loader-portal/` com `config.py`, `requirements.txt`, `.venv` e entradas no `.gitignore`

## Phase 2: Foundational

- [X] T003 Criar o esquema e as funções `refresh_*` em `loader-portal/db.py`
- [X] T004 [P] Criar `loader-portal/endpoints.csv` com a correspondência de caminhos
- [X] T005 [P] Criar `loader-portal/conglomerates.csv`, `loader-portal/institution_names.csv` e `loader-portal/ajustes.csv`

## Phase 3: User Story 1 — Versão 2.0 com o histórico, sem tocar na atual (P1)

**Goal**: banco próprio com o histórico até 02/10/2026. **Independent Test**: semanas anteriores ao corte iguais às da versão atual.

- [X] T006 [US1] Implementar a migração em `loader-portal/migrate.py`
- [X] T007 [US1] Testar a migração em `loader-portal/tests/test_migrate.py`
- [X] T008 [US1] Migrar o banco real e comparar semana a semana com o atual

## Phase 4: User Story 2 — Carregar um mês do portal novo (P1)

**Goal**: outubro e novembro carregados. **Independent Test**: totais iguais aos dos arquivos; segunda carga sem diferença.

- [X] T009 [P] [US2] Baixar, guardar e conferir arquivos em `loader-portal/portal_files.py`
- [X] T010 [P] [US2] Agregar por semana e somar por conglomerado em `loader-portal/weekly.py`
- [X] T011 [US2] Gravar em uma transação em `loader-portal/load.py`
- [X] T012 [US2] Rodar os alertas por trecho em `loader-portal/signals.py` e `loader-portal/compute_signals.py`
- [X] T013 [US2] Expor os comandos em `loader-portal/main.py`
- [X] T014 [P] [US2] Testar arquivos em `loader-portal/tests/test_portal_files.py`
- [X] T015 [P] [US2] Testar carga em `loader-portal/tests/test_load.py`
- [X] T016 [P] [US2] Testar alertas em `loader-portal/tests/test_signals.py`
- [X] T017 [US2] Carregar outubro e novembro reais e conferir os totais

## Phase 5: User Story 5 — Conferir as duas fontes (P2, antecipada)

**Goal**: relatório para a decisão. **Independent Test**: as diferenças já conhecidas aparecem.

- [X] T018 [US5] Gerar a comparação em `loader-portal/reconcile.py`
- [X] T019 [US5] Testar a comparação em `loader-portal/tests/test_reconcile.py`
- [X] T020 [US5] Gerar o relatório real em `loader-portal/data/conferencia/`

**PARADA: decisão do responsável sobre as falhas de envio e as diferenças.**

## Phase 6: User Story 3 — Tema Dados com as duas fontes (P1)

- [X] T021 [US3] Clonar `dashboard/` em `dashboard-portal/` e isolar banco e partida em `dashboard-portal/config.py` e `dashboard-portal/server.py`
- [X] T022 [US3] Ler as tabelas novas e separar janelas por fonte em `dashboard-portal/services/v2_metrics.py`
- [X] T023 [US3] Aplicar o contrato da API em `dashboard-portal/routers/v2.py`
- [X] T024 [US3] Pôr selo, marca e avisos em `dashboard-portal/gui/v2/shell.js` e `dashboard-portal/gui/v2/v2.css`
- [X] T025 [P] [US3] Adaptar `dashboard-portal/gui/v2/index.html`
- [X] T026 [P] [US3] Adaptar `dashboard-portal/gui/v2/evolucao.html`
- [X] T027 [P] [US3] Adaptar `dashboard-portal/gui/v2/mudancas.html`
- [X] T028 [P] [US3] Adaptar `dashboard-portal/gui/v2/instituicao.html`
- [X] T029 [US3] Testar as rotas em `dashboard-portal/tests/` e validar no navegador

## Phase 7: User Story 4 — Aviso em Pagamentos (P2)

- [X] T030 [US4] Pôr o aviso nas cinco páginas `dashboard-portal/gui/v2/pagamentos*.html`
- [X] T031 [US4] Testar que a carga não muda Pagamentos em `loader-portal/tests/test_load.py`

## Phase 8: User Story 6 — Exportação com a origem (P3)

- [X] T032 [US6] Adaptar `dashboard-portal/services/export.py` e `dashboard-portal/gui/v2/exportar.html`
- [X] T033 [US6] Testar em `dashboard-portal/tests/test_v2_export.py`

## Phase 9: Polish

- [X] T034 Gerar o banco publicado e travar casos sem decisão em `loader-portal/publish.py`
- [X] T035 Criar `dashboard-portal/deploy.sh` com serviço, imagem e bucket próprios
- [X] T036 Documentar a versão 2.0 em `CLAUDE.md` e `loader-portal/README.md`
- [X] T037 Rodar o `quickstart.md` completo

## Dependencies

- Fase 1 → 2 → US1 → US2 → US5 → **parada** → US3 → US4 e US6 → Polish.
- T004 e T005 podem ser feitos juntos; T009 e T010 também; T014 a T016 também; T025 a T028 depois de T024.

## Implementation Strategy

O primeiro incremento é US1 + US2 + US5: dados novos carregados e comparados, sem tela. Publicar exige pedido explícito.
