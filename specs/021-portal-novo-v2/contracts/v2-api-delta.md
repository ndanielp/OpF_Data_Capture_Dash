# Contract: mudanças na API do `dashboard-portal`

As rotas e os campos atuais continuam. Só o que está abaixo muda; nada muda no `dashboard/`.

## `GET /api/v2/meta`
Novo campo:
```json
"source": {
  "version_label": "Versão 2.0 · portal novo",
  "cut_week": "2026-10-09", "cut_month": "2026-10",
  "old": "dashboard Open Finance Brasil",
  "new": "Portal de Dados Open Finance Brasil",
  "payments_through": "2026-11-27",
  "api_alerts_from": "2026-12-04"
}
```
`updated_at` passa a ser a data da última carga. `institutions` lista receptores com consentimentos ou chamadas.

## Campo comum: comparação entre fontes
- Todo objeto `growth`, `ref_growth` e `pace` ganha `crosses_cut: true|false`.
- `growth.kind` ganha o valor `no_old_source` ("sem dado na fonte anterior"), usado no lugar de `debut` quando a instituição aparece pela primeira vez na semana do corte. Em `share_changes`, `debut_month` fica nulo e `no_old_source` é `true`.
- Com `pace.crosses_cut` verdadeiro, `trend` é `flat`.
- `/evolution`: `crosses_cut` também em `headline`, em cada linha de `share_changes` e em `quarterly_pace`; `cut_point` traz o primeiro ponto da fonte nova na granularidade pedida, ou `null` se estiver fora do período.
- `/evolution/base100`: `crosses_cut` e `cut_point`.

## `GET /api/v2/institution/{uuid}`
- `transmitters`: deixa de ser consentimentos ativos e passa a ser o total de chamadas (sucesso + erro) em 30 dias, com a mesma forma de linha. Novo objeto `transmitters_info`: `{"metric": "api", "week": "AAAA-MM-DD"}`. A lista pode ter a linha `{"name": "Sem transmissor identificado", "unidentified": true}`.
- `error_rate.current`, `ref_current` e `series`: do relato da própria instituição (`api_receptor_weekly`). `by_transmitter`: dos pares.

## `GET /api/v2/evolution?metric=active&by=transmitter`
Mesma forma; lê os totais informados pelos transmissores.

## `GET /api/v2/changes`
Novo campo `notice`: texto sobre o corte e a data de volta dos alertas, ou `null` quando o mês é anterior ao corte.

## `GET /api/v2/payments/*`
Sem mudança.

## `/api/v2/export/*`
- Coluna `source` nas tabelas de Dados.
- `api` (pares): descrição informa que o 422 conta como sucesso a partir do corte.
- Tabela nova `inst`: chamadas por instituição e papel, a partir do corte.
- `active`: descrição e contagem informam o fim em 27/11/2026.
- Sem as tabelas brutas no banco publicado, a exportação responde 404, como já faz quando desligada.
- `options` traz `note` por tabela; a mesma nota sai no CSV e no `LEIAME.txt`.
- Em `inst`, `receptors` filtra o papel `client` e `transmitters` o papel `server`, pelo conglomerado.

## `/api/v2/institution/{uuid}`
- `consents_gap`: a semana exibida é lacuna revisada nos consentimentos da instituição.
