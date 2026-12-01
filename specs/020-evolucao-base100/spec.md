# Feature Specification: Crescimento base 100 em "Como evolui?" (tema Dados)

**Feature Branch**: `020-evolucao-base100`

**Created**: 2026-12-01

**Status**: Implemented

**Input**: User description: "Em Como evolui de dados, quero acrescentar uma visão que permita ver crescimento a partir de uma data. Visão base 100 a partir de data por grupo (ecossistema, ITP, Incumbentes, Neobank)." Design validado no canvas [Dash 2.0 — Crescimento base 100](https://claude.ai/artifact/2B11oH4CzTBJ5C9wvMcVFK).

## Clarifications

### Session 2026-12-01

- Q: Onde fica o bloco? → A: No topo da aba "Como evolui?", antes dos blocos de hoje.
- Q: A data-base segue o filtro de período da aba? → A: Não; é independente e aceita qualquer mês da base.
- Q: "Outros" entra? → A: Sim, como linha.
- Q: Dá para incluir instituições? → A: Sim, instituições avulsas além dos grupos.
- Q: Padrão das instituições somadas nos grupos? → A: "Todas" (as que existem em cada mês); "Só as que já existiam na data-base" fica como alternativa no mesmo controle.

Decididas na especificação (registradas em research.md): até 5 instituições avulsas; piso na data-base para instituição avulsa: 30 mil (únicos PF, ativos, chamadas) e 1 mil (únicos PJ, revisto em 01/12 depois do teste local); data-base padrão = 12 meses antes do último mês; em "Chamadas de API" o índice usa o total de chamadas em 30 dias, mesmo com a aba na escala por consentimento.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Comparar o crescimento dos grupos desde uma data (Priority: P1)

O analista escolhe uma data-base e vê quanto cada grupo (Ecossistema, ITPs, Incumbentes, Neobancos, Outros) cresceu desde ela, todos partindo de 100.

**Why this priority**: é o pedido; grupos de tamanhos muito diferentes só ficam comparáveis em índice.

**Independent Test**: com a data-base em out/2025 e a métrica únicos PF, o índice do Ecossistema em out/2026 é igual ao total do ecossistema em out/2026 ÷ total em out/2025 × 100.

**Acceptance Scenarios**:

1. **Given** a aba aberta, **When** carrega, **Then** o bloco "Crescimento desde <mês> · base 100" aparece no topo com uma linha por grupo partindo de 100 na data-base padrão (12 meses antes do último mês), uma frase de leitura e a tabela com valor na data-base, valor no último mês, índice e número de instituições.
2. **Given** o bloco, **When** o usuário escolhe outra data-base, **Then** linhas, frase e tabela são recalculadas a partir dela.
3. **Given** o bloco, **When** troca a métrica na barra de filtros, **Then** o bloco passa a usar a métrica nova.
4. **Given** o bloco, **When** escolhe "Só as que já existiam na data-base", **Then** cada grupo soma só as instituições com dado na data-base, e o rodapé explica a regra.
5. **Given** os chips de grupos, **When** desliga um grupo, **Then** a linha some do gráfico e a escala se ajusta.

---

### User Story 2 - Incluir instituições avulsas (Priority: P1)

O analista adiciona instituições ao gráfico para comparar o crescimento delas com o dos grupos.

**Why this priority**: pedido explícito na validação do design.

**Independent Test**: adicionar Nubank e conferir o índice contra a série do Nubank na base.

**Acceptance Scenarios**:

1. **Given** o bloco, **When** o usuário clica em "+ Adicionar instituição" e escolhe Nubank, **Then** surge uma linha tracejada do Nubank, um chip com × e uma linha na tabela com o grupo dela.
2. **Given** 5 instituições escolhidas, **When** tenta adicionar outra, **Then** a busca avisa o limite e não adiciona.
3. **Given** uma instituição com menos de 30 mil na data-base, **When** é adicionada, **Then** fica fora do gráfico, a tabela mostra "base < 30 mil" e uma nota sugere uma data-base mais recente.

---

### Edge Cases

- Grupo sem nenhum valor na data-base: linha e índice "—".
- Mês sem dado de uma instituição depois da data-base: lacuna na linha, nunca zero (mesma regra da aba).
- Data-base igual ao último mês: não é oferecida (sem período para comparar).
- Métrica "Ativos" com "Evolução por transmissor": o bloco continua por receptor e diz isso.
- Tabela de dados ausente: o bloco mostra a mensagem de indisponível como os outros blocos.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A aba "Como evolui?" do tema Dados MUST ter, no topo, o bloco "Crescimento desde <mês> · base 100".
- **FR-002**: O índice de uma série no mês m MUST ser valor(m) ÷ valor(data-base) × 100, com o valor mensal pela mesma regra da aba (última semana com dado de cada instituição no mês; chamadas de API em 30 dias).
- **FR-003**: O bloco MUST mostrar uma linha por grupo: Ecossistema, ITPs, Incumbentes, Neobancos e Outros, com chips para ligar e desligar cada uma.
- **FR-004**: A data-base MUST ser escolhida no bloco entre os meses da base (menos o último), independente do filtro de período; padrão = 12 meses antes do último mês (ou o primeiro mês, se a base for menor).
- **FR-005**: O controle "Instituições" MUST oferecer "Todas" (padrão: cada mês soma as instituições que existem nele) e "Só as que já existiam na data-base".
- **FR-006**: O bloco MUST seguir a métrica da barra de filtros (únicos PF, únicos PJ, ativos, chamadas de API). Em chamadas de API, o índice usa o total em 30 dias e o subtítulo diz isso.
- **FR-007**: O usuário MUST poder adicionar até 5 instituições avulsas (qualquer receptor da base), cada uma como linha tracejada com a própria série, e removê-las.
- **FR-008**: Instituição avulsa abaixo do piso da métrica na data-base (30 mil; 1 mil em únicos PJ) MUST ficar fora do gráfico, com "< piso" na tabela e uma nota.
- **FR-009**: O bloco MUST ter uma frase de leitura gerada dos números (grupo que mais cresceu, ecossistema, grupo que menos cresceu e instituições escolhidas) e uma tabela com valor na data-base, valor no último mês, índice e instituições (grupo: quantas na data-base → no último mês; avulsa: o grupo dela).
- **FR-010**: A linha de 100 MUST ser marcada no gráfico, e cada linha MUST terminar com o índice escrito; passar o mouse mostra o índice de cada série no mês.
- **FR-011**: Data-base, modo, grupos desligados e instituições escolhidas MUST ficar guardados entre as abas (mesma sessão do navegador), sem apagar os campos de outras abas.
- **FR-013**: A tabela MUST nomear as colunas "Total em <data-base>" e "Total em <último mês>" (totais no início e no fim do período), e o bloco MUST ter, ao lado de "Copiar como imagem", um "Baixar para Excel (CSV)" com o resumo da tabela e a série mensal (total e índice) de cada item mostrado. (Pedido em 01/12 depois do teste local; um gráfico de valores absolutos ao lado foi testado e descartado.)
- **FR-012**: O bloco MUST seguir a casca §6.8: título, subtítulo, rodapé com regra e fonte, "Copiar como imagem" no formato de slide 1600×900 (frase em cima, gráfico redesenhado no tamanho da célula e tabela ao lado), estado de carga e mensagem de erro legível. O "Exportar CSV" da aba inclui as séries do bloco.

### Key Entities

- **Série base 100**: grupo ou instituição, valores mensais, índice por mês, valor na data-base e no último mês, número de instituições (grupos).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: O índice de cada grupo no último mês bate com a conta direta na base (valor ÷ valor na data-base × 100), com diferença só de arredondamento.
- **SC-002**: Trocar a data-base, o modo ou um grupo atualiza o bloco em até 1 s com a base local.
- **SC-003**: Adicionar uma instituição leva no máximo 3 interações (abrir, buscar, escolher).
- **SC-004**: A aba continua sem rolagem horizontal da página a 1280 × 800 e a 390 px.

## Assumptions

- A classificação em grupos é a atual (`resolve_institution_group`): neo_banks, itps, incumbentes, outros.
- O bloco não muda os blocos que já existem na aba.
- A rota da aba que já existe não muda; o bloco usa uma rota própria.
