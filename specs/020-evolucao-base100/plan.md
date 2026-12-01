# Implementation Plan: Crescimento base 100 em "Como evolui?"

**Branch**: `020-evolucao-base100` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md) | **Design**: [canvas](https://claude.ai/artifact/2B11oH4CzTBJ5C9wvMcVFK)

## Summary

Um bloco novo no topo de `/v2/evolucao` mostra o crescimento de cada grupo (e de até 5 instituições avulsas) desde uma data-base, em índice base 100. O servidor ganha `GET /api/v2/evolution/base100` (função pura `v2_metrics.base100` sobre os quadros já em cache); a página desenha com Chart.js como o bloco vizinho.

## Technical Context

**Language/Version**: Python 3.11+ (dashboard), JS puro

**Primary Dependencies**: FastAPI, pandas, Chart.js 4.4.1 (já usado na aba)

**Storage**: SQLite (leitura; nenhuma tabela nova)

**Testing**: pytest + httpx sobre `tests/v2_fixtures.py`; validação manual no navegador

**Target Platform**: Cloud Run / local

**Project Type**: web-service + páginas estáticas

**Performance Goals**: rota ≤ 500 ms com cache quente; troca de data-base, modo ou instituição ≤ 1 s (SC-002)

**Constraints**: casca §6.8; cores de `GROUP_COLORS_V2`; sem mudança nos blocos atuais

**Scale/Scope**: 1 rota, 1 função de serviço, 1 bloco na página

## Constitution Check

Verificado contra `.specify/memory/constitution.md` v2.1.0:

- [x] **I. Code Quality**:
  - a função de serviço é pura e reaproveita `load_metric`, `flow_30d` e `by_point`;
  - nenhuma abstração nova no navegador: a busca de instituição é a de `shell.js`.
- [x] **II. Testing**:
  - teste HTTP da rota com o caminho feliz, os dois modos, uma instituição abaixo do piso e os 422;
  - validação manual no navegador.
- [x] **III. UX Consistency**:
  - cores dos grupos vêm de `/api/v2/meta` (`GROUP_COLORS_V2`);
  - o estado fica em `opf:v2:filters` com campos próprios;
  - carga e erro seguem o padrão da casca.
- [x] **IV. Performance**:
  - lê os quadros já em cache (`load_metric`), sem consulta nova;
  - séries mensais calculadas em memória.
- [x] **V. Paradigm**: só leitura; SQL inalterado.
- [x] **VI. UI Shell**: o bloco é um `.v2-card` com cabeçalho, ações, rodapé e "Copiar como imagem"; o CSV da aba ganha as séries.

## Project Structure

```text
specs/020-evolucao-base100/  spec.md · plan.md · research.md · quickstart.md · tasks.md · contracts/base100-api.md · checklists/
dashboard/services/v2_metrics.py   # base100(...)
dashboard/routers/v2.py            # GET /evolution/base100
dashboard/gui/v2/evolucao.html     # bloco no topo
dashboard/tests/test_v2_base100.py
CLAUDE.md                          # linha sobre o bloco
```

## Complexity Tracking

Nenhuma violação.
