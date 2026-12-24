# Contract: comandos do `loader-portal`

`python main.py <comando>`. Saída em português. Código 0 = sucesso (inclusive "sem novidade"); 1 = falha, sem alteração dos dados; 2 = uso incorreto.

| Comando | O que faz |
|---|---|
| `migrar --origem <banco atual>` | Copia o banco atual em modo somente leitura e cria `opf_portal.db`. Recusa se o destino existir, salvo `--refazer`. |
| `carregar [--mes AAAA-MM]` | Baixa, guarda, confere, agrega, grava e recalcula alertas. Sem `--mes`, olha os três meses mais recentes. |
| `carregar --sem-baixar` | Refaz todas as semanas com os arquivos já guardados. |
| `carregar --de-pasta <pasta>` | Usa pacotes já baixados em vez da rede, com a mesma conferência. |
| `status` | Meses e edições guardados, semanas publicadas por fonte e semanas incompletas. |
| `conferir` | Gera a conferência das semanas de 09/10 a 27/11/2026. |
| `publicar --conferido-em AAAA-MM-DD [--com-exportacao] [--so-gerar]` | Gera o banco publicado e envia ao bucket próprio. Sem `--conferido-em`, ou com variação suspeita sem decisão, recusa. |

## Resumo de `carregar`

```text
Meses: 2026-10 (edição 3, nova) · 2026-11 (edição 2/10, nova)
Semanas incompletas, não publicadas: 2026-12-04
Semanas atualizadas: 2026-10-09 a 2026-11-27 (8)
Consentimentos por dia anterior: BANCO VOTORANTIM (receptor) 27/11 → 26/11; …
Sem dado na semana: Losango (transmissor) 27/11
Conglomerados que só existem no portal novo: Friday (receptor, desde 09/10); …
Estreias a revisar: 99PAY … (20/11)
Vínculos de conglomerado a revisar: nenhum
Variação suspeita sem decisão (detalhe em `conferir`): BRADESCO (transmissor) 20/11 a 27/11; …
Endpoints desconhecidos: nenhum
Dias sem nenhuma chamada: nenhum
Pares ÷ total: 99,84% a 99,88%
Alertas: 322 (7 no portal novo) · 10 em observação
```

## Arquivos guardados

`loader-portal/data/arquivos/<conjunto>/<AAAA-MM>_ed<edição>_<sha8>.zip`. Arquivos recusados vão para `data/arquivos/recusados/` com o motivo em `file_editions`.

## Rede

Somente `GET https://dados.openfinancebrasil.org.br/arquivos/AAAA-MM_<conjunto>.zip`, um por vez, com três tentativas em falhas de conexão, 429 ou 5xx. O download vai para um arquivo temporário e só é guardado depois de completo. O cliente se identifica com um nome genérico, sem dados pessoais.

## Conferência

`data/conferencia/<data>/resumo.md` e `detalhe.csv`, com métrica, instituição, semana, valor antigo, valor novo, diferença e situação (`ok`, `acima de 10%`, `só no antigo`, `só no novo`). A comparação é por conglomerado, com a composição de cada um em anexo. Métricas: únicos PF, únicos PJ, ativos por receptor, ativos por transmissor, chamadas com sucesso, chamadas com erro e chamadas por API.
