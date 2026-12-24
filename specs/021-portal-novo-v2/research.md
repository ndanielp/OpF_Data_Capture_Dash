# Research: Versão 2.0 com os arquivos do portal novo

Decisões técnicas do plano. "Medido" indica número obtido em 2026-12-22 com os arquivos de outubro e novembro de 2026 (edição 3 de outubro; edições 2 e 10 de novembro) e uma leitura da base atual, sem alterá-la. "Semanas em comum" são as oito de 09/10 a 27/11/2026.

## R1. Onde fica o clone

- **Decision**: duas pastas novas no mesmo repositório, `loader-portal/` e `dashboard-portal/`, com `.venv` próprios. `data-loader/` e `dashboard/` não mudam.
- **Rationale**: a versão atual continua executável no mesmo checkout, as duas são comparadas lado a lado e o histórico do git fica único. Os nomes evitam confusão com o "Dashboard 2.0" e os endereços `/v2` que já existem.
- **Alternatives**: repositório novo (separa specs e histórico); branch de longa duração (não permite usar as duas versões ao mesmo tempo); chave dentro do código atual (altera a versão atual).

## R2. O que é clonado

- **Decision**: o painel é clonado inteiro. Do coletor são levados só `signals.py`, as funções `refresh_*`, `compute_signals.py` e o envio à nuvem. Playwright, sessão, sondagem e telemetria de coleta não são levados.
- **Rationale**: a fonte nova é um download simples. Copiar cerca de 3 mil linhas sem uso contraria o Princípio I.

## R3. Banco

- **Decision**: `loader-portal/data/opf_portal.db`, criado por uma migração que lê o banco atual em modo somente leitura. O caminho pode ser trocado por `OPF_PORTAL_DB_PATH`; a variável antiga `OPF_DB_PATH` é ignorada. O painel falha na partida se o arquivo não existir.
- **Rationale**: nome e variável diferentes impedem que uma versão leia ou grave o banco da outra.
- A migração usa a cópia consistente do próprio SQLite (`backup`) para `data/base_antiga.db`, guardada como referência da conferência, e monta o banco novo a partir dela. Há 313 GB livres; a cópia ocupa 5 GB.

## R4. Não há banco de dados diários

- **Decision**: o arquivo ZIP guardado é o registro diário. A carga lê os meses necessários e agrega direto para a semana.
- **Rationale**: medido, ler e agregar um mês leva 1,7 s (chamadas por instituição) e 4,8 s (pares). Uma base diária intermediária só acrescentaria cópia e risco de divergência.
- A semana de 04/12 lê novembro e dezembro.

## R5. Duas leituras: por instituição e por par

- **Decision**: totais de receptor vêm de `chamadas-de-apis`, lado `client`. Visões por transmissor vêm de `chamadas-entre-instituicoes`. São tabelas separadas; uma não é derivada da outra.
- **Rationale**: medido, os pares cobrem 99,9% do volume, mas a diferença se concentra no Bradesco (5 a 7 milhões de chamadas por semana sem transmissor identificado). Somar pares subestimaria essa instituição.
- **Consequência**: a lista de transmissores ganha a linha "Sem transmissor identificado" quando a diferença passa de 0,05% do total da instituição. A lista e a diferença são medidas em chamadas totais (200 + 500), em que as duas fontes contam a mesma coisa. Medido: nenhuma diferença negativa.
- **Alternatives**: gravar a diferença como um transmissor vazio na tabela de pares. Descartada porque as duas fontes classificam o 422 de forma diferente (R6).

## R6. Sucesso e erro

- **Decision**: por instituição, sucesso = 2xx; erro = todo o resto, incluindo 4xx, 422 e 5xx. São gravados como 200 e 500, os valores que o painel já entende. Por par, vale o desfecho do arquivo, em que o 422 é sucesso.
- **Rationale**: é a regra que reproduz a base antiga. Medido, em milhões por semana:

| Semana | Erro antigo | Erro novo + 422 | Sucesso antigo | Sucesso novo |
|---|---|---|---|---|
| 09/10 | 198,8 | 199,8 | 8.351,8 | 8.478,0 |
| 16/10 | 200,6 | 202,4 | 8.152,6 | 8.307,5 |
| 23/10 | 203,9 | 203,4 | 8.339,9 | 8.421,4 |
| 30/10 | 234,1 | 232,2 | 8.252,6 | 8.553,2 |
| 06/11 | 222,6 | 228,6 | 8.542,0 | 8.884,3 |
| 13/11 | 239,5 | 237,5 | 8.634,7 | 8.890,4 |
| 20/11 | 216,6 | 213,6 | 8.605,6 | 8.748,3 |
| 27/11 | 217,2 | 229,3 | 8.174,4 | 8.372,3 |

- O 422 em Dados soma 48,9 milhões em oito semanas, 0,07% das chamadas. A divergência por par é desprezível neste tema; em Pagamentos não é, e por isso fica para a etapa própria.
- O painel do portal calcula sucesso de outro jeito (422 conta como sucesso e a maioria dos 4xx fica fora). Os percentuais das duas telas não serão iguais, e o rodapé informa a regra.

## R7. Endpoints

- **Decision**: arquivo versionado `loader-portal/endpoints.csv`: caminho sem versão → API, id e nome atuais. O sufixo `/v2/`, `/v3/` é removido antes da busca.
- **Rationale**: medido, os 14 grupos de API (sem `consents`) têm correspondência um a um. O único caminho sem par, `/accounts/{accountid}/reserved-balances` (1,59 bi), explica o "sem endpoint identificado" da base antiga (1,51 bi). Ele recebe id novo, 1001, e o nome "Saldos reservados da Conta". O histórico não é reclassificado.
- Caminho desconhecido: soma no total da API quando o primeiro trecho é conhecido, com endpoint 0; se a API também é desconhecida, fica fora das métricas e gera aviso com o volume.
- `consents` continua fora das métricas de chamadas, como hoje. As bases de pagamentos, portabilidade e segurança são ignoradas nesta etapa.

## R8. Nomes e grupos das instituições

- **Decision**: tabela `institutions`, com o identificador como chave. Instituição conhecida mantém o nome atual. Instituição nova recebe o nome do portal, com ajuste opcional em `loader-portal/institution_names.csv`.
- **Rationale**: medido, os 77 nomes em comum são diferentes entre as fontes. Como o painel define o grupo pelo nome, usar os do portal tiraria Nubank ("Nu Pagamentos"), Inter, C6 ("Bco C6") e Lina dos seus grupos, e as séries por grupo quebrariam.
- O catálogo de receptores passa a ser quem tem consentimentos **ou** chamadas no papel `client`. Medido: Casas Bahia Pay, MagaluPay e Prototype têm chamadas e nenhum consentimento; pela regra atual apareceriam no ranking com o identificador no lugar do nome e sem página. Quem é só transmissor não entra.
- **A confirmar com o responsável**: grupo das instituições novas no papel de receptor. Pela regra atual, Pagueveloz → ITPs e as demais (99Pay, Asa, Casas Bahia Pay, Friday, Infinia, MagaluPay, Prototype, QI, Sofisa e as que surgirem) → Outros. As que pertencem a um conglomerado seguem o grupo dele.

## R8-A. Conglomerado

- **Achado**: o portal antigo publicava por conglomerado; o novo, por instituição. Na nossa base, o Banco Digio aparece separado até 05/07/2024 e o Banco Pan até 27/12/2024; depois passam a somar no Bradesco e no BTG.
- **Achado**: a coluna `conglomerado_id` do arquivo de consentimentos resolve só parte. Ela agrupa "a instituição de conglomerado sem gestão própria", nas palavras do LEIA-ME. Pan e Digio aparecem como conglomerados próprios. Os arquivos de chamadas não têm a coluna.
- **Medido**, únicos PF em 27/11: BTG 359 mil + Pan 1.069 mil = 1.428 mil, igual à base antiga. Bradesco + Bradesco Financ + Bradescard + Losango + Digio = 5.660 mil, contra 5.672 mil (0,2%).
- **Decision**: arquivo versionado `loader-portal/conglomerates.csv` (`uuid`, `nome`, `conglomerado_uuid`, `conglomerado`, `origem`, `substituida_por`), iniciado com a coluna do portal e completado com o que a base antiga comprova:

| Conglomerado | Instituições somadas | Origem |
|---|---|---|
| Bradesco | Ágora CTVM, Bradesco Financ, Bradescard, Losango | portal |
| Bradesco | Digio | base antiga |
| BTG Pactual | Pan Financeira | portal |
| BTG Pactual | Pan | base antiga |
| Santander | Santander CTVM, Santander CCVM, Getnet, RCI, Hyundai Capital, Aymoré | portal |
| Votorantim | Acesso Soluções de Pagamento | portal |
| Itaú Unibanco | Itaucard, Itaú BBA, Luizacred, Itaú Consignado (este sem volume em Dados) | nome; a confirmar (volume de 0,23 milhão em oito semanas) |

- **Premissa confirmada pelo responsável (2026-12-22)**: a composição de um conglomerado é a mesma em todos os arquivos. A coluna do arquivo de consentimentos vale, então, para os de chamadas, que não a têm, e valerá para Pagamentos na etapa própria.
- O portal traz 69 instituições em consentimentos. A lista muda com o tempo: a carga compara a coluna do portal com o arquivo e avisa sobre vínculo novo ou alterado, sem mudar sozinha.
- A soma é feita por instituição e depois por conglomerado, em todas as métricas e nos dois lados dos pares. Chamadas entre instituições do mesmo conglomerado ficam como par consigo mesmo, o que já existe na base antiga.
- `substituida_por` trata a troca Pan Financeira → Pan em 21/11: quando a substituta tem dado na semana, a antiga não é preenchida com o dia anterior.
- **Efeito na comparação de chamadas de receptores** (oito semanas): BTG passa de −35% para −4,9%; Bradesco fica em +8,4%. Nubank (−10%), Inter (+255%), Cumbuca (+66%) e Shopee não mudam: não são efeito de conglomerado.

## R8-B. Falhas de envio no portal novo

Medido na série diária de consentimentos:

| Instituição | O que acontece | Base antiga |
|---|---|---|
| Bradesco, transmissor | 19,96 milhões até 19/11; 3 consentimentos em 20/11 e 92 mil em 27/11 | 20,9 milhões em 27/11 |
| Cumbuca, receptor | 16,1 milhões de ativos em 23/10; 3 mil só em 30/10 | 16,7 milhões em 30/10 |
| 99Pay, transmissor | 3 mil até 13/11; 283 mil em 27/11 | 738 a 857 mil |
| Stone, transmissor | parada em 181 mil até 06/11; 376 mil em 13/11 | 283 a 349 mil |
| Banco Master, transmissor | 524 em todas as semanas | 65 a 74 mil |
| Pluggy, receptor | 1,42 milhão PF até 20/10; 1 em 21/10 e 27 mil PF em 27/11 | 1,58 milhão |
| Shopee, receptor | cerca de 6 mil PF até meados de novembro, com dois picos isolados; depois 9,2 a 9,5 milhões | 8,7 a 9,9 milhões |
| Shopee, transmissor | mil por dia, com picos de 1,1 milhão, até meados de novembro | não medido |
| Itaú, transmissor | 23,7 para 20,3 milhões em 05/11 | 25,6 milhões em 27/11 |

- As células não vêm vazias: a fonte publica um valor residual. Por isso a regra do último dia disponível não recupera a semana.
- **Decision**: a referência é a mediana das últimas quatro semanas válidas, inclusive as anteriores ao corte, e um valor suspeito não entra nela. Assim todas as semanas de um nível errado aparecem, e não só a primeira. Com `manter`, o novo nível vira a referência.
- **Decision**: a carga aponta os casos (FR-037) e a decisão fica em `loader-portal/ajustes.csv` (`conglomerado_uuid`, `conglomerado`, `papel`, `semana_inicial`, `semana_final`, `decisao` = `lacuna` ou `manter`, `motivo`). `publicar` recusa casos sem decisão. Mudanças menores que 50%, como as do Itaú e da Stone, aparecem na conferência, que mede a distância entre as duas fontes semana a semana. Depois de 27/11/2026 não há mais base antiga para essa comparação: só a regra de 50% continua valendo.
- **Proposta para o responsável aprovar**: a seção 1 da conferência lista os 13 casos com a sugestão de cada um. `ajustes.csv` nasce vazio.
- A base antiga também tem falha: o BTG aparece com metade do valor em 02/10, 09/10 e 23/10. A semana de 02/10 fica como está no histórico; não afeta os pontos mensais, que usam 25/09 e 30/10.

## R9. Consentimentos

- **Decision**: valor da sexta-feira ou do último dia disponível da mesma semana; o dia usado é gravado. `total` = PF + PJ, como hoje.
- **Rationale**: medido no lado receptor, 7 ausências na sexta-feira em oito semanas; 6 são cobertas pela regra. Só a Pan Financeira em 27/11 fica sem valor.
- Lacuna conhecida: o Agibank não informa como receptor de 26/09 a 30/10; reaparece em 31/10. Na base antiga ele tinha de 130 a 161 mil únicos nessas semanas. A série fica com um buraco em outubro, sem zero.
- No papel `client`, só entra em `unique_consents` quem tem valor de PF ou de PJ. Nas sextas medidas não há vazios.

## R10. Corte

- **Decision**: constante única `SOURCE_CUT = 2026-10-09`, gravada na tabela `source_info` e servida ao navegador por `/api/v2/meta`.
- **Decision**: janelas de quatro semanas são calculadas dentro de cada fonte, sem misturar. O mesmo vale para o preenchimento de lacunas curtas da participação.
- **Decision**: nos pontos mensais, outubro de 2026 usa só semanas a partir do corte. Como o ponto mensal é a última semana do mês (30/10) e a janela de quatro semanas vai de 09/10 a 30/10, **outubro fica inteiro na fonte nova**. O último mês inteiro da fonte antiga é setembro. A marca do gráfico fica entre setembro e outubro.
- Instituição sem dado na fonte anterior não aparece como "estreou em out/2026" em crescimento e participação; recebe o texto "sem dado na fonte anterior".
- Crescimento, base 100, trimestre e participação que cruzam o corte são exibidos com aviso. O ritmo que cruza o corte também recebe aviso e fica sem seta de tendência.

## R10-A. Cálculos em volta do corte

- **Decision**: nenhuma janela mistura fontes.
  - Janelas e médias de 4 semanas e o preenchimento de lacunas curtas (até 3 semanas) ficam dentro de cada fonte. Nas primeiras semanas do portal a janela é menor.
  - Outubro de 2026 é todo da fonte nova: 02/10 não serve de ponto mensal. Nos alertas por mês, que contam semanas, outubro mistura as duas e a marca fica dentro da coluna.
  - `crosses_cut` vem das datas de fato usadas na conta. Com ele, a tendência fica neutra e a tela mostra "≠ fonte" no lugar da seta.
- **Lacunas revisadas** (`reviewed_gaps`, decisão `lacuna`): tiram consentimentos, nunca chamadas. Quem está em lacuna numa das pontas sai dos ganhos e perdas e do ritmo do ecossistema, e é nomeado no rodapé. Participações usam no denominador o último valor da mesma fonte. O crescimento bruto do ecossistema não é ajustado.
- **Por consentimento**: a razão de um conjunto deixa de fora as chamadas de quem não tem consentimentos na semana.
- **Rationale**: sem isso, a troca de fonte e as falhas de envio apareceriam como crescimento, queda ou perda de espaço que não aconteceram.

## R11. Alertas

- **Decision**: as regras rodam separadamente em cada trecho (antes do corte; do corte em diante) e os resultados são unidos. Nenhuma comparação cruza o corte por construção.
- **Decision**: a idade da instituição vem da série completa, e não do trecho. Quem aparece pela primeira vez no corte é tratado como já estabelecido, como hoje se faz com a primeira semana da base. Sem isso, todas "estreariam" em 09/10 e os alertas de consentimento só voltariam em abril de 2027.
- **Decision**: "em observação" usa só o trecho mais recente. No trecho antigo ficariam observações de 02/10 que nunca se resolvem.
- **Decision**: as entradas do cálculo mudam. Ativos vêm de `active_totals_weekly`, papel `client`, e o alerta mantém o nome de métrica `active_consents`. A trava de cobertura usa, no trecho antigo, `api_requests` como hoje, para os alertas saírem iguais; no novo, `api_receptor_weekly`.
- **Decision**: "novo entrante" exige que a estreia, na série completa, seja posterior ao corte. Quem aparece pela primeira vez em 09/10, já somado por conglomerado (Asa, Sofisa, Friday, QI, Infinia e Pagueveloz), não é anunciado. Semanas marcadas como lacuna não geram alerta.
- Estreias posteriores ao corte aparecem no resumo da carga para revisão, e a coluna `sem_estreia` de `institution_names.csv` impede o anúncio.
- Datas de volta: consentimentos em 16/10; "em observação" de API em 27/11 (4 + 4 semanas); alertas de API em 04/12, quando existe a segunda semana de confirmação.
- **Alternatives**: suprimir alertas depois de calculados (deixaria as médias misturadas).

## R12. Descobrir meses e edições

- **Decision**: sem escolha de mês, a carga baixa os três meses mais recentes que existirem e compara o conteúdo com o guardado. `--mes` escolhe um mês. 404 significa "não publicado".
- **Rationale**: o portal não informou data de alteração nem identificador de versão no download; a edição só aparece no LEIA-ME, dentro do ZIP. Um mês dos três conjuntos tem cerca de 58 MB.
- Uma edição nova é a que tem CSV diferente (SHA-256 do CSV extraído, e não do ZIP, que poderia mudar sem mudança nos dados). O arquivo guardado leva o número da edição e o início do SHA.

## R13. Conferência do arquivo

O arquivo é recusado quando: o ZIP está corrompido; as colunas não são exatamente as esperadas; o número de linhas difere de "Linhas" no LEIA-ME; há data fora do período declarado; há quantidade negativa ou não inteira; o conjunto ou o mês do LEIA-ME não é o pedido; ou os três conjuntos do mês não estão presentes. "Dados até" limita as semanas publicadas.

Geram aviso, sem recusa: dias sem nenhuma chamada, caminhos desconhecidos, instituições novas, instituições ausentes e diferença entre pares e total acima de 0,5% na semana (medido: 0,12% a 0,16%).

## R14. Gravação

- **Decision**: a carga calcula tudo em memória e, em uma única transação, apaga e regrava as semanas afetadas, refaz as tabelas derivadas e grava os alertas. Se algo falhar, nada muda.
- Republicar um mês recalcula também as semanas que começam ou terminam no mês vizinho.

## R15. Banco publicado

- **Decision**: `publicar` gera um arquivo separado, `opf_portal_pub.db`, só com as tabelas que o painel lê. As tabelas brutas de chamadas entram apenas com `--com-exportacao`.
- **Rationale**: medido, `api_requests` e seus índices ocupam cerca de 4,1 GB dos 5 GB, e os registros de coleta, 0,55 GB. As telas não leem essas tabelas; só a exportação lê. A estimativa sem elas é de 200 a 300 MB, o que reduz o tempo de partida e permite testar menos memória que os 8 GiB atuais.
- A partida do painel deixa de criar índices no banco: eles nascem no loader, e o painel abre em modo somente leitura.

## R16. Produção separada

- **Decision**: serviço `opf-dashboard-portal`, imagem própria e bucket `opf-data-portal-us` na mesma região. Os scripts recusam rodar se o serviço ou o bucket for o da versão atual.
- A criação do bucket, do serviço e a publicação só acontecem com pedido explícito. A exportação fica desligada por padrão.

## R17. Pagamentos

- **Decision**: `payment_weekly` e `payment_api_requests` são copiadas até 27/11/2026 e nenhuma etapa da carga grava nelas. As cinco abas recebem um aviso fixo com data e fonte.
- Os ZIPs guardados já contêm as chamadas de pagamento desde outubro de 2026.
