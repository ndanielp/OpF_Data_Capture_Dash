# Feature Specification: Versão 2.0 com os arquivos do portal novo

**Feature Branch**: `021-portal-novo-v2`

**Created**: 2026-12-22

**Status**: Draft

**Input**: User description: "Nossa estratégia será manter o Dash e Dataloader atuais como estão. Clonar para uma versão 2.0. Como as bases novas somente estão com dados de nov e outubro, vamos usar como histórico o que já temos (clona o banco de dados). Dada a visão atual, vamos ter que adaptar tanto o banco de dados para ajustar as colunas, como também o dashboard para aquelas análises que a gente não terá mais dados."

## Contexto

O portal que alimenta o painel será extinto. O substituto (dados.openfinancebrasil.org.br) publica arquivos mensais com dados diários, desde outubro de 2026. Ele não publica tudo o que o painel usa hoje, e os números não são idênticos aos do portal antigo.

**Nomes usados aqui**

- **Versão atual**: o coletor, o banco e o painel de hoje. O painel já se chama "Dashboard 2.0" e usa endereços `/v2`; isso não muda.
- **Versão 2.0**: o clone descrito nesta especificação.
- **Corte**: a primeira semana que vem do portal novo, a que termina em **09/10/2026**.
- **Conglomerado**: a unidade do painel, como hoje. Reúne as instituições do mesmo grupo (ex.: BTG Pactual e Pan). O portal novo publica por instituição.
- **Semana**: de sábado a sexta, identificada pela sexta-feira, como hoje.

## Clarifications

### Session 2026-12-22

- Q: O portal antigo continua como fonte complementar? → A: Não. Ele será extinto; só o portal novo alimenta a versão 2.0.
- Q: Alterar os componentes atuais ou criar novos? → A: Manter os atuais como estão e clonar para uma versão 2.0.
- Q: De onde vem o histórico? → A: De um clone do banco atual.
- Q: O que fazer com as análises que perdem os dados? → A: Adaptar o banco e o painel da versão 2.0.
- Q: O tema Pagamentos entra nesta entrega? → A: Não. O foco é o tema Dados; Pagamentos será atualizado depois.
- Q: O portal novo tem a mesma granularidade do antigo? → A: Não. O antigo era por conglomerado e o novo é por instituição. A versão 2.0 soma por conglomerado para continuar comparável.
- Q: A composição dos conglomerados pode variar entre os arquivos? → A: Não. O conjunto de instituições de um conglomerado é o mesmo em todos os arquivos.

As demais escolhas são padrões propostos nesta especificação e estão em [Assumptions](#assumptions).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ter a versão 2.0 com o histórico, sem tocar na atual (Priority: P1)

O responsável pelo painel cria a versão 2.0 a partir da atual, com uma cópia do banco. As duas funcionam lado a lado, e nada feito em uma afeta a outra.

**Why this priority**: é a premissa do pedido e a base das demais histórias.

**Independent Test**: criar a versão 2.0, abrir os dois painéis e comparar uma semana anterior ao corte. Depois, alterar dados na versão 2.0 e confirmar que a atual não mudou.

**Acceptance Scenarios**:

1. **Given** a versão atual funcionando, **When** a versão 2.0 é criada, **Then** o código, o banco e a produção da versão atual ficam idênticos ao que eram.
2. **Given** as duas versões no mesmo computador, **When** são abertas sem configuração extra, **Then** cada uma lê somente o próprio banco.
3. **Given** uma semana anterior ao corte, **When** é consultada nas duas versões, **Then** as métricas que não foram redefinidas têm o mesmo valor.
4. **Given** uma publicação da versão 2.0, **When** ela termina, **Then** o endereço e os dados em produção da versão atual não mudaram.

---

### User Story 2 - Carregar um mês do portal novo (Priority: P1)

O responsável executa a carga. Ela encontra os meses publicados, baixa os arquivos, guarda cada edição, confere o conteúdo e atualiza a base.

**Why this priority**: sem ela a versão 2.0 para no histórico.

**Independent Test**: partir do histórico clonado, carregar outubro e novembro de 2026 e conferir os totais por semana contra os arquivos. Repetir a carga e confirmar que nada mudou.

**Acceptance Scenarios**:

1. **Given** outubro e novembro publicados, **When** a carga roda, **Then** a base passa a ter as semanas de 09/10 a 27/11 do portal novo.
2. **Given** um mês já carregado e sem edição nova, **When** a carga roda de novo, **Then** nenhum dado é duplicado nem alterado, e o resumo diz "sem novidade".
3. **Given** um mês republicado, **When** a carga roda, **Then** a edição nova é guardada ao lado da anterior, e as semanas afetadas são recalculadas, inclusive as que cruzam a virada do mês.
4. **Given** um arquivo incompleto, com colunas diferentes ou com datas fora do mês, **When** a carga o confere, **Then** ele é recusado com o motivo, e os dados anteriores continuam disponíveis.
5. **Given** o fim de uma carga, **When** o responsável lê o resumo, **Then** ele vê meses e edições processados, semanas atualizadas, semanas incompletas, instituições sem dado e avisos.

---

### User Story 3 - Usar o tema Dados com as duas fontes (Priority: P1)

O analista usa as mesmas telas de Dados, com séries longas, e percebe onde a fonte mudou.

**Why this priority**: é o uso principal do painel, e a troca de fonte pode ser confundida com movimento do mercado.

**Independent Test**: abrir as quatro abas após a carga e conferir valores, a marca do corte e a ausência de alertas causados pela troca de fonte.

**Acceptance Scenarios**:

1. **Given** um gráfico que passa pelo corte, **When** é exibido, **Then** há uma marca na semana ou no mês da mudança e uma nota curta que a explica.
2. **Given** um crescimento, ritmo ou índice base 100 com início antes e fim depois do corte, **When** é exibido, **Then** traz o aviso "compara fontes diferentes".
3. **Given** uma instituição cujo volume mudou por causa da fonte, **When** "O que mudou?" é calculado, **Then** ela não gera alerta nem "em observação" enquanto a comparação cruzar o corte.
4. **Given** a aba "Como opera uma instituição?", **When** o analista vê os transmissores, **Then** a lista mostra **chamadas por transmissor**, com sua data, no lugar de consentimentos ativos por transmissor.

---

### User Story 4 - Saber que Pagamentos ainda não foi atualizado (Priority: P2)

O analista abre o tema Pagamentos na versão 2.0 e encontra as telas de hoje, com o histórico clonado e um aviso de que o tema ainda usa a fonte antiga.

**Why this priority**: evita que alguém leia dados parados em 27/11/2026 como se fossem atuais.

**Independent Test**: carregar um mês do portal novo e confirmar que os números de Pagamentos não mudaram e que o aviso aparece nas cinco abas.

**Acceptance Scenarios**:

1. **Given** qualquer aba de Pagamentos, **When** é aberta, **Then** mostra "dados até 27/11/2026, fonte anterior" e os mesmos números da versão atual na data do clone.
2. **Given** uma carga do portal novo, **When** termina, **Then** nenhum número de Pagamentos mudou.

---

### User Story 5 - Conferir as duas fontes antes de publicar (Priority: P2)

O responsável compara as duas fontes nas oito semanas em comum e decide se a versão 2.0 pode ir para a produção.

**Why this priority**: há diferenças grandes já conhecidas em algumas instituições.

**Independent Test**: gerar a conferência e confirmar que as diferenças já conhecidas aparecem.

**Acceptance Scenarios**:

1. **Given** as semanas de 09/10 a 27/11 nas duas fontes, **When** a conferência é gerada, **Then** mostra, por métrica e por instituição, os dois valores e a diferença.
2. **Given** uma diferença acima de 10%, **When** a conferência é lida, **Then** a instituição aparece destacada, assim como as que existem em só uma das fontes.
3. **Given** a conferência pronta, **When** o responsável não aprovou, **Then** a versão 2.0 não é publicada.

---

### User Story 6 - Exportar dados com a origem identificada (Priority: P3)

Quem exporta sabe de qual fonte veio cada linha e o que cada coluna significa.

**Why this priority**: a exportação não aparece no menu e hoje está desligada em produção.

**Independent Test**: exportar um período que passa pelo corte e conferir a coluna de origem e o arquivo explicativo.

**Acceptance Scenarios**:

1. **Given** um período que passa pelo corte, **When** o usuário exporta, **Then** cada linha indica a fonte.
2. **Given** consentimentos ativos por par, **When** o usuário escolhe um período posterior a 27/11/2026, **Then** a tela informa que esse detalhe terminou nessa data.

### Edge Cases

- **Semana que cruza dois meses** (ex.: 04/12): só é publicada quando os dois meses estão carregados. Até lá, fica fora do painel, sem total parcial.
- **Instituição sem dado na sexta-feira** (ex.: Belvo em 30/10): vale o último dia disponível da mesma semana. Se não houver nenhum, a semana fica vazia, nunca zero.
- **Valor vazio no arquivo**: significa "não medido" e nunca vira zero.
- **Dias faltando nas chamadas**: a semana é sinalizada como incompleta no resumo da carga.
- **Outubro de 2026**: nos pontos mensais, usa só as semanas a partir do corte. Setembro é o último mês da fonte anterior.
- **Conglomerado que só existe no portal novo** (ex.: Neon e Pagueveloz em chamadas): a série começa no corte e a instituição não é anunciada como nova no mercado.
- **Instituição que some no portal novo**: a série termina no último dado, sem zero.
- **Instituição com nome diferente**: é reconhecida pelo identificador e mantém o nome e o grupo usados hoje. O portal novo muda todos os nomes em comum.
- **API, endpoint ou base desconhecidos**: entram no total de chamadas, aparecem como "não classificado" e geram aviso na carga.
- **Mês ainda não publicado**: a carga termina normalmente e informa o último mês disponível.
- **Portal fora do ar ou download interrompido**: a base fica como estava, e a carga pode ser repetida.
- **Instituições do mesmo conglomerado**: aparecem somadas em uma linha só. O mesmo cliente em duas delas conta duas vezes, como na fonte anterior.
- **Instituição que passa a informar por outra do conglomerado** (ex.: Pan no lugar da Pan Financeira desde 21/11): a série continua, sem somar as duas na semana da troca.
- **Valor que despenca ou salta por falha de envio** (ex.: Bradesco como transmissor vai de 19,9 milhões a 3 em 20/11): é sinalizado e revisto antes de publicar; se for falha, a semana vira lacuna.
- **Mesma chamada informada pelos dois lados**: é contada uma vez só, conforme o lado definido para cada métrica.

## Requirements *(mandatory)*

### Functional Requirements

**Separação entre as versões**

- **FR-001**: A versão 2.0 DEVE ter código, banco, armazenamento em nuvem e endereço de produção próprios.
- **FR-002**: A entrega NÃO PODE alterar o coletor, o banco, o painel nem a produção da versão atual.
- **FR-003**: Sem configuração extra, a versão 2.0 DEVE ler e gravar somente o próprio banco, e DEVE falhar com mensagem clara se ele não existir, sem recorrer ao da versão atual.
- **FR-004**: O painel da versão 2.0 DEVE se identificar no cabeçalho, para não ser confundido com o atual.

**Histórico**

- **FR-005**: O histórico DEVE vir de uma cópia do banco atual, feita sem alterar o original.
- **FR-006**: Até a semana de 02/10/2026 DEVE valer o histórico copiado; a partir de 09/10/2026, somente o portal novo. Uma mesma semana NÃO PODE somar as duas fontes. A regra vale para o tema Dados.
- **FR-007**: Os dados antigos de 09/10 a 27/11/2026 DEVEM ser usados só na conferência, com duas exceções: os consentimentos ativos por par, guardados até 27/11/2026 como histórico para exportação, e os dados de Pagamentos, que seguem na fonte antiga.
- **FR-008**: Todo dado DEVE guardar a fonte; os do portal novo DEVEM guardar também o mês e a edição do arquivo.
- **FR-009**: O banco DEVE representar por instituição o que o portal só publica por instituição, sem inventar pares.
- **FR-010**: O banco publicado DEVE conter só o que o painel e a exportação usam. Dados diários, arquivos originais e registros de coleta ficam fora dele.

**Carga dos arquivos**

- **FR-011**: A carga DEVE usar somente os arquivos mensais públicos do portal novo, sem depender do antigo.
- **FR-012**: A carga DEVE usar os conjuntos `consentimentos`, `chamadas-de-apis` e `chamadas-entre-instituicoes`.
- **FR-013**: A carga DEVE encontrar sozinha os meses ainda não carregados e as novas edições, e permitir a escolha de um mês específico.
- **FR-014**: Cada edição baixada DEVE ser guardada sem sobrescrever as anteriores.
- **FR-015**: Antes de gravar, a carga DEVE conferir se o arquivo está íntegro, tem as colunas esperadas, tem datas dentro do período do mês e tem os totais declarados, quando houver.
- **FR-016**: A atualização DEVE ser completa ou não acontecer: em caso de falha, os dados anteriores permanecem.
- **FR-017**: Repetir a carga da mesma edição NÃO PODE mudar os dados.
- **FR-018**: Só semanas com os sete dias cobertos pelos arquivos carregados DEVEM ser publicadas.
- **FR-019**: A carga DEVE recalcular as tabelas derivadas e os alertas e mostrar um resumo do resultado.
- **FR-020**: Os endpoints do portal novo DEVEM ser associados às APIs e aos nomes usados hoje. A associação DEVE funcionar sem o portal antigo.

**Regras das métricas**

- **FR-021**: Métricas de receptor DEVEM usar o que o próprio receptor informou; as de transmissor, o que o próprio transmissor informou. Os dois lados NÃO PODEM ser somados.
- **FR-022**: Consentimentos DEVEM usar o valor da sexta-feira ou, na falta dele, o último dia disponível da mesma semana.
- **FR-023**: Uma resposta com pedido recusado (código 422) DEVE contar como falha em toda métrica por instituição.
- **FR-024**: Em toda taxa de erro ou falha, o numerador e o denominador DEVEM vir do mesmo lado e da mesma fonte.
- **FR-025**: As chamadas de pagamento contidas nos arquivos NÃO PODEM entrar nas métricas de Dados nem nas de Pagamentos. Elas ficam nos arquivos guardados, para que a etapa de Pagamentos possa carregá-las desde outubro de 2026.

**Conglomerado e qualidade**

- **FR-035**: Toda métrica do painel DEVE ser somada por conglomerado, com a mesma composição da fonte anterior. A relação entre instituição e conglomerado DEVE ficar em uma lista única e revisável, aplicada a todos os arquivos (consentimentos, chamadas por instituição e chamadas por par, nos dois lados), e o detalhe por instituição DEVE ser guardado.
- **FR-036**: Instituição ainda sem conglomerado definido DEVE aparecer sozinha e ser listada no resumo da carga para revisão.
- **FR-037**: Variação semanal de consentimentos acima de 50%, ou queda a zero, em conglomerado com mais de 50 mil DEVE ser sinalizada. A publicação DEVE ser recusada enquanto houver caso sem decisão registrada. Valor considerado falha vira lacuna, nunca é estimado.

**Painel**

- **FR-026**: As telas DEVEM seguir a tabela [O que muda em cada tela](#o-que-muda-em-cada-tela).
- **FR-027**: Gráficos que passam pelo corte DEVEM marcá-lo. Comparações que o cruzam DEVEM ter aviso na tela e nas exportações de imagem, slide, Excel e CSV.
- **FR-028**: "O que mudou?" (Dados) NÃO PODE gerar alerta nem "em observação" quando a janela, incluindo a de confirmação, cruza o corte. A tela DEVE dizer a partir de quando os alertas voltam.
- **FR-029**: Alertas anteriores ao corte DEVEM continuar visíveis.
- **FR-030**: O cabeçalho DEVE mostrar a última semana disponível, e os blocos com data diferente DEVEM mostrar a própria data.
- **FR-031**: Rodapés DEVEM citar a fonte correta do período exibido.
- **FR-032**: Uma análise sem dado DEVE ser substituída ou retirada; NÃO PODE aparecer vazia, com zero ou congelada como se fosse atual. As telas de Pagamentos DEVEM ficar como no clone, com a data final e a fonte anterior visíveis.

**Conferência e publicação**

- **FR-033**: DEVE existir uma conferência entre as fontes para as semanas de 09/10 a 27/11/2026, por métrica e por instituição, com destaque para diferenças acima de 10% e para instituições presentes em só uma fonte.
- **FR-034**: A versão 2.0 só DEVE ir para a produção depois da aprovação do responsável.

### O que muda em cada tela

| Tela | Situação | O que muda |
|---|---|---|
| Dados · Quem lidera? | Mantém | Aviso no crescimento e no ritmo quando cruzam o corte |
| Dados · Como evolui? | Mantém | Marca do corte nas séries, na participação e na base 100 |
| Dados · O que mudou? | Adapta | Sem alertas que cruzem o corte |
| Dados · Instituição: indicadores e "Quais dados busca" | Mantém | Marca do corte e fonte no rodapé |
| Dados · Instituição: transmissores | **Substitui** | Chamadas por transmissor no lugar de consentimentos ativos por par; o que não tem transmissor identificado aparece à parte |
| Dados · Instituição: taxa de erro | Adapta | Comparação com o período anterior ao corte traz aviso |
| Pagamentos · todas as abas | Mantém, sem atualização | Histórico clonado até 27/11/2026, com aviso da data e da fonte |
| Exportar dados | Adapta | Coluna de fonte, colunas explicadas; ativos por par só até 27/11/2026 |
| Slide e imagens | Adapta | Mesmos blocos adaptados, com aviso de troca de fonte |

### Key Entities

- **Edição de arquivo**: um conjunto, um mês e uma versão publicada, com data de apuração, data final dos dados e resultado da conferência.
- **Conglomerado**: identificador e nome usados no painel e as instituições que o compõem, com a origem de cada vínculo.
- **Consentimentos da instituição na semana**: instituição, papel, ativos, únicos PF, únicos PJ, dia usado e fonte.
- **Chamadas da instituição na semana**: instituição, papel, API, endpoint, resultado, quantidade e fonte.
- **Chamadas do par na semana**: receptor, transmissor, API, endpoint, quantidade e fonte.
- **Correspondência de endpoints**: ligação entre o endereço usado no portal novo e a API e o nome usados no painel.
- **Corte**: data da mudança de fonte, única para todo o painel.
- **Conferência**: valores das duas fontes por métrica, instituição e semana, com a diferença.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Carregar um mês publicado leva menos de 30 minutos, contra cerca de 26 horas da última coleta completa.
- **SC-002**: A versão atual não tem nenhuma diferença em código, dados ou produção depois da entrega.
- **SC-003**: Em todas as semanas até 02/10/2026, 100% dos valores não redefinidos são iguais nas duas versões.
- **SC-004**: Para cada semana carregada, os totais do painel são iguais à soma dos arquivos, pela regra de cada métrica.
- **SC-005**: Repetir a carga de um mês produz zero diferença nos dados.
- **SC-006**: Os números de Pagamentos são iguais aos da versão atual na data do clone, antes e depois de cada carga.
- **SC-007**: Nenhum alerta é gerado por comparação que cruze o corte.
- **SC-008**: 100% das telas da tabela funcionam sem bloco vazio, zerado ou congelado por falta de dado.
- **SC-009**: 100% das diferenças acima de 10% na conferência estão listadas para a decisão de publicar.
- **SC-011**: Nas semanas sem falha de envio, os consentimentos únicos PF de BTG Pactual e Bradesco ficam a até 1% da base anterior depois da soma por conglomerado.
- **SC-010**: As telas da versão 2.0 abrem em tempo igual ou menor que o da atual.

## Assumptions

- **Um corte só, em 09/10/2026.** É a primeira semana de sábado a sexta com chamadas completas no portal novo. Os consentimentos começam antes (26/09), mas seguem o mesmo corte para manter as métricas alinhadas.
- **Sem ajuste artificial.** O histórico não é multiplicado por um fator para "encaixar" no nível novo: as diferenças variam muito entre instituições (de −35% a mais de 20 vezes). A diferença fica visível e explicada.
- **Atualização mensal.** Novembro saiu em 18/12. O painel passa a avançar por mês e pode ficar até cerca de sete semanas atrás, contra atualização semanal hoje.
- **Pagamentos continua visível.** As telas ficam no ar com o histórico e o aviso, em vez de serem escondidas até a próxima etapa.
- **Mesmos nomes e regras.** Grupos de instituições, pisos e limites de alerta continuam iguais aos da versão atual.
- **Ativos dos dois lados não fecham.** Em 27/11 receptores somam 298 milhões e transmissores, 289 milhões. As telas não os apresentam como o mesmo total.
- **Exportação.** Continua fora do menu e desligada em produção, salvo pedido.
- **Endereço de produção.** A versão 2.0 fica em endereço separado. Trocar o principal é decisão futura.

### Fora do escopo

- **Pagamentos com o portal novo**, em etapa seguinte. Já se sabe que os dados por par contam pedidos recusados como sucesso; a proposta inicial é medir a matriz em tentativas.
- Dados do mês em curso, que o portal oferece por outro caminho e só em parte.
- Conjuntos novos: funil de conversão, portabilidade de crédito, disponibilidade, resiliência, tempo de resposta e qualidade.
- Visões diárias; os dados diários ficam guardados para uso futuro.
- Desligar ou alterar a versão atual.
- Nova coleta no portal antigo.

### Dependências

- O portal novo continuar publicando os três conjuntos com o mesmo formato.
- A versão 2.0 parte da branch `020-evolucao-base100`, cujo PR ainda está aberto.
- A constituição do projeto prevê exatamente dois componentes, um banco único e coleta por sondagem. O plano precisa propor uma emenda, para aprovação do responsável.
