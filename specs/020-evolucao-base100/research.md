# Research: Crescimento base 100

## R1. Rota própria no servidor

- **Decision**: `GET /api/v2/evolution/base100?metric=&base=AAAA-MM&mode=all|cohort&institutions=uuid,…` em `routers/v2.py`. Os cálculos ficam em `services/v2_metrics.py::base100`, uma função pura sobre o quadro largo já em cache (`load_metric`). A resposta traz todos os grupos (o navegador liga e desliga as linhas sem novo pedido), as instituições pedidas e os meses da base.
- **Rationale**: o cálculo de "só as que já existiam" precisa das séries por instituição, que só o servidor tem. A rota `/evolution` já é grande e tem outra semântica (período, granularidade); misturar complicaria as duas.
- **Alternatives**: mandar as séries de todas as instituições ao navegador (~50 instituições × 24 meses × 4 métricas; possível, mas duplicaria no cliente a regra mensal).

## R2. Valor mensal e meses

- **Decision**: `by_point(vals, primeira semana, última semana, "month")`: o último valor de cada instituição no mês, NaN quando falta. Chamadas de API usam `flow_30d`. Os meses são os da base inteira, porque a data-base é independente do período da aba.
- **Rationale**: é a mesma regra dos outros blocos da aba (FR-002).

## R3. Soma dos grupos

- **Decision**:
  - **"Todas"**: soma, em cada mês, as instituições do grupo com valor no mês (`sum(min_count=1)`).
  - **"Só as que já existiam"**: o conjunto é o das instituições do grupo com valor > 0 na data-base, somado em cada mês.
  - **Ecossistema**: todos os receptores.
  - **Grupos**: `resolve_institution_group`, com Outros incluído.
  - **Contagem de instituições**: com valor > 0 na data-base e no último mês.

## R4. Instituição avulsa

- **Decision**: a série é a da própria instituição. Abaixo do piso da métrica na data-base, a série volta com `below_floor: true` e sem índice. Piso: 30 mil (o dos alertas) em únicos PF, ativos e chamadas; 1 mil em únicos PJ. No teste local de 01/12, o piso único de 30 mil deixava de fora 18 de 29 instituições em PJ (Itaú e Bradesco inclusive, com data-base jan/2025).
- **Rationale**: no protótipo, o Banco Inter tinha valor minúsculo em out/2025 e dava índice 35.523, o que esmagava a escala do gráfico.

## R5. Padrões e limites

- **Decision**:
  - **Data-base padrão**: 12 meses antes do último mês; se a base for menor, o primeiro mês.
  - **Instituições avulsas**: até 5 (422 acima disso).
  - **Data-base**: precisa ser anterior ao último mês (422 se não for).
  - **Escala por consentimento** (chamadas de API): o índice usa o total em 30 dias e o subtítulo avisa.
- **Rationale**:
  - **Escala**: um índice de uma razão (chamadas por consentimento) mistura dois crescimentos e não é o que foi pedido.
  - **5 instituições**: mais do que isso deixa o gráfico ilegível ao lado dos 5 grupos.

## R6. Gráfico

- **Decision**: Chart.js, como o gráfico de linhas da mesma aba:
  - grupos com as cores de `GROUP_COLORS_V2` (o Ecossistema com `--text`, linha mais grossa);
  - instituições tracejadas com os traços que a aba já usa (`DASHES`);
  - linha de 100 tracejada (plugin de linha horizontal simples, sem dependência nova);
  - rótulo do índice no fim de cada linha;
  - dica do Chart.js com o índice de cada série no mês.
- **Rationale**: "Copiar como imagem" já sabe converter canvas, a dica vem pronta e o visual fica igual ao bloco vizinho.

## R7. Estado

- **Decision**: `sessionStorage['opf:v2:filters']` ganha `b100_base`, `b100_mode`, `b100_off` (grupos desligados) e `b100_inst`, gravados com `V2.setFilters`, que preserva os outros campos.
