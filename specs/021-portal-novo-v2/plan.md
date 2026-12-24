# Implementation Plan: Versão 2.0 com os arquivos do portal novo

**Branch**: `021-portal-novo-v2` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/021-portal-novo-v2/spec.md`

## Summary

Duas pastas novas, `loader-portal/` e `dashboard-portal/`, formam a versão 2.0. O loader baixa os arquivos mensais do portal novo, guarda cada edição, agrega para a semana, soma por conglomerado e grava em um banco próprio, criado a partir do histórico atual. O painel é um clone que lê esse banco, marca a troca de fonte em 09/10/2026 e troca a lista de consentimentos ativos por transmissor por chamadas por transmissor. Pagamentos fica com o histórico e um aviso. `data-loader/`, `dashboard/`, o banco e a produção atuais não mudam.

## Technical Context

**Language/Version**: Python 3.11+, JS puro

**Primary Dependencies**: loader: pandas, tenacity, google-cloud-storage e a biblioteca padrão para download e ZIP (sem Playwright). Painel: as mesmas de hoje (FastAPI, pandas, Chart.js)

**Storage**: SQLite `loader-portal/data/opf_portal.db`; ZIPs em `loader-portal/data/arquivos/`; bucket próprio no GCS

**Testing**: pytest com SQLite real e ZIPs sintéticos pequenos; httpx sobre a aplicação; conferência com os arquivos reais de outubro e novembro; validação manual no navegador

**Target Platform**: macOS local (loader); Cloud Run (painel)

**Project Type**: CLI + web-service com páginas estáticas

**Performance Goals**: carga de um mês em menos de 30 minutos (esperado: poucos minutos); rotas do painel em até 500 ms no p95

**Constraints**: nenhuma alteração na versão atual; uma fonte por semana; publicação só com aprovação

**Scale/Scope**: cerca de 3,3 milhões de linhas por mês nos arquivos; cerca de 80 mil linhas por semana nos pares; 4 abas de Dados adaptadas e 5 de Pagamentos com aviso

## Constitution Check

Verificado contra `.specify/memory/constitution.md` v2.1.0.

- [x] **I. Code Quality**: o coletor antigo não é copiado; só o que tem uso. O clone do painel duplica código por decisão do responsável (Complexity Tracking).
- [x] **II. Testing**: teste de integração com SQLite real para cada gravação, repetição da carga, republicação e falha no meio; teste HTTP para cada rota alterada; validação no navegador.
- [x] **III. UX Consistency**: cores de `constants.py`; estado em `opf:v2:filters`; carga e erro como hoje.
- [ ] **IV. Performance**: tabelas pré-agregadas mantidas e banco publicado reduzido. **Conflito**: a sondagem em três níveis não existe na fonte nova.
- [ ] **V. Paradigm**: sem importação entre componentes, SQL parametrizado, DDL em `open_db()`. **Conflito**: "exatamente dois componentes" e um único `consents.db`.
- [x] **VI. UI Shell**: casca §6.8 mantida; o selo no cabeçalho entra na emenda.

**Resultado**: os dois conflitos foram resolvidos pela emenda aprovada em 2026-12-22 ([constitution-amendment.md](constitution-amendment.md), constituição v2.2.0).

## Project Structure

### Documentation (this feature)

```text
specs/021-portal-novo-v2/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── constitution-amendment.md
├── contracts/   loader-cli.md · v2-api-delta.md · ui-delta.md
└── checklists/  requirements.md
```

### Source Code (repository root)

```text
data-loader/            # sem mudança
dashboard/              # sem mudança

loader-portal/          # novo
├── main.py             # comandos
├── config.py           # caminhos, SOURCE_CUT, OPF_PORTAL_DB_PATH
├── db.py               # open_db() e refresh_*
├── migrate.py          # banco atual → opf_portal.db
├── portal_files.py     # baixar, guardar e conferir ZIPs
├── weekly.py           # arquivos → semanas
├── load.py             # gravação em uma transação
├── signals.py          # clone, com regras por trecho
├── reconcile.py        # conferência entre fontes
├── publish.py          # banco publicado e envio
├── endpoints.csv
├── institution_names.csv
├── conglomerates.csv   # instituição → conglomerado
├── ajustes.csv         # decisões sobre falhas de envio
├── requirements.txt
└── tests/

dashboard-portal/       # clone de dashboard/
├── config.py           # só opf_portal.db; falha se não existir
├── server.py           # sem criação de tabela ou índice
├── services/v2_metrics.py   # corte, janelas por fonte, novas tabelas
├── services/export.py       # coluna de fonte
├── routers/v2.py
├── gui/v2/             # selo, marca do corte, avisos, transmissores
├── deploy.sh           # serviço, imagem e bucket próprios
└── tests/
```

**Structure Decision**: pastas irmãs no mesmo repositório (research R1). `.gitignore` recebe `loader-portal/data/`, `loader-portal/logs/`, `dashboard-portal/data/` e `dashboard-portal/logs/`. `deploy.ps1` e os `.bat` não são clonados: a operação da versão 2.0 é pelo macOS.

## Etapas

Cada etapa termina com algo que se pode conferir.

| # | Etapa | Entrega | Como conferir |
|---|---|---|---|
| 0 | Emenda e proteção | Emenda aprovada; registro do estado da versão atual (hash do banco e commit) | `git diff` vazio nas pastas atuais |
| 1 | Clone e migração | Duas pastas; `opf_portal.db` com histórico até 02/10/2026 | Semanas até o corte iguais às da versão atual |
| 2 | Carga | Download, arquivo por edição, conferência, agregação e gravação | Outubro e novembro carregados; segunda carga sem diferença |
| 3 | Alertas | Regras por trecho | Alertas até 02/10 iguais aos atuais; nenhum cruza o corte |
| 4 | Conferência | Relatório das oito semanas | Diferenças já conhecidas aparecem |
| 5 | Painel | Marca, avisos, transmissores, Pagamentos com aviso | Testes HTTP e quatro abas no navegador |
| 6 | Exportação | Coluna de fonte e tabela por instituição | Arquivo que atravessa o corte |
| 7 | Publicação | Banco publicado, scripts e documentação | Ensaio local com o banco publicado; envio e deploy só com pedido |

As etapas 5 e 6 podem começar com a 2 concluída. As etapas 1 a 4 formam o primeiro ponto de parada: com a conferência em mãos, o responsável decide se segue para o painel.

### Requisitos por etapa

| Etapa | Requisitos |
|---|---|
| 1 | FR-001, FR-002, FR-003, FR-005, FR-006, FR-007, FR-008, FR-009 |
| 2 | FR-011 a FR-018, FR-020 a FR-025, FR-035 a FR-037 |
| 3 | FR-019, FR-028 (cálculo), FR-029 |
| 4 | FR-033 |
| 5 | FR-004, FR-026, FR-027, FR-028 (tela), FR-030, FR-031, FR-032 |
| 6 | FR-008 e FR-026 na exportação |
| 7 | FR-001 (produção), FR-010, FR-034 |

## Riscos

| Risco | Tratamento |
|---|---|
| O portal muda colunas ou endereços | Conferência recusa o arquivo e preserva os dados; ZIPs guardados |
| Conglomerado muda ou surge instituição nova | Lista versionada; a carga avisa e não muda sozinha |
| Instituição envia valor errado ao portal novo | Variação suspeita bloqueia a publicação até haver decisão |
| O portal republica meses antigos | Carga compara conteúdo; `--mes` recarrega qualquer mês |
| Só há dois meses publicados para testar | Virada de mês testada com arquivos sintéticos; repetir a conferência quando dezembro sair |
| Diferenças grandes por instituição confundem o usuário | Corte marcado, avisos e conferência antes de publicar |
| O portal antigo é desligado antes da etapa 1 | O histórico necessário já está no banco local |
| Correção feita em uma versão não chega à outra | Enquanto as duas existirem, correções do painel são avaliadas para ambas |

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Quatro componentes em vez de dois | O responsável pediu manter a versão atual intacta e clonar | Adaptar no lugar alteraria a versão atual |
| Segundo banco e segundo bucket | Isolar dados e produção | Um banco único misturaria fontes e exporia a produção atual |
| Sem sondagem em três níveis | A fonte nova entrega arquivos prontos | Não há consultas a podar |
