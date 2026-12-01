# Tasks: Crescimento base 100 em "Como evolui?"

**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [contracts/base100-api.md](contracts/base100-api.md)

## Phase 1: Servidor (bloqueia a página)

- [x] T001 `base100(metric, base, mode, institutions)` em `dashboard/services/v2_metrics.py`: meses da base inteira, grupos (eco, neo_banks, itps, incumbentes, outros) nos dois modos, contagens, instituições com piso de 30 mil (FR-002–FR-008, R2–R5)
- [x] T002 `GET /api/v2/evolution/base100` em `dashboard/routers/v2.py`, com validação (422) e `unavailable` sem tabela (contrato)
- [x] T003 [P] Testes HTTP em `dashboard/tests/test_v2_base100.py`: índice = valor ÷ valor na data-base × 100 (SC-001), padrão de data-base, modo cohort, instituição abaixo do piso, uuid desconhecido ignorado, 422 (base inválida, último mês, 6 instituições, métrica)

## Phase 2: User Story 1 — Grupos (P1) 🎯 MVP

- [x] T004 [US1] Bloco no topo de `dashboard/gui/v2/evolucao.html`:
  - cabeçalho com título, subtítulo e "Copiar como imagem";
  - controles: data-base, "Instituições" (Todas / Só as que já existiam) e chips de grupos;
  - frase de leitura;
  - gráfico Chart.js com a linha de 100, rótulo no fim de cada linha e dica;
  - tabela e rodapé;
  - carga e erro (FR-001, FR-003–FR-006, FR-009, FR-010, FR-012);
  - com "Ativos" e "Evolução por transmissor", o bloco segue por receptor e o subtítulo diz isso (Edge Cases);
  - cores dos grupos por `V2.groupColor`, que troca a variante no tema escuro.
- [x] T005 [US1] Estado `b100_*` em `opf:v2:filters` preservando os outros campos; recarregar o bloco ao trocar a métrica (FR-011).

## Phase 3: User Story 2 — Instituições avulsas (P1)

- [x] T006 [US2] "+ Adicionar instituição":
  - abre a busca de `shell.js`, até 5 instituições, com chips com ×;
  - cada instituição vira uma linha tracejada;
  - a tabela mostra o grupo dela ou "base < 30 mil", com a nota (FR-007, FR-008).

## Phase 4: Polish

- [x] T007 Incluir as séries base 100 no "Exportar CSV" da aba (FR-012)
- [x] T008 Suíte do painel; conferir SC-001 contra a conta direta; medir a rota (≤ 500 ms)
- [x] T009 Validação manual (quickstart): tema claro e escuro, 1280 / 390 px, teclado
- [x] T011 Colunas "Total em …" na tabela e "Baixar para Excel (CSV)" do bloco: resumo + série mensal de cada item (FR-013)
- [x] T010 Atualizar `CLAUDE.md` (bloco e rota) e marcar as tarefas
