# Contract: `GET /api/v2/evolution/base100`

Somente leitura. Parâmetros:

| Parâmetro | Valores | Padrão |
|---|---|---|
| `metric` | `unique_pf`, `unique_pj`, `active`, `api` | `unique_pf` |
| `base` | `AAAA-MM` entre os meses da base, menos o último | 12 meses antes do último |
| `mode` | `all`, `cohort` | `all` |
| `institutions` | até 5 uuids de receptor, separados por vírgula | — |

Erros 422 (com `detail` em português):
- métrica ou modo inválidos;
- `base` fora da base ou igual ao último mês;
- mais de 5 instituições.

Uuid desconhecido é ignorado.

Resposta:

```json
{
  "metric": "unique_pf", "mode": "all",
  "points": ["2024-11", "…", "2026-10"],
  "base": "2025-10", "last": "2026-10",
  "floor": 30000,          // piso da métrica: 30000; 1000 em unique_pj
  "groups": [
    {"key": "eco", "label": "Ecossistema", "color": null,
     "values": [123.0, "…"], "index": [null, "…", 100.0, "…", 197.0],
     "base_value": 83521000.0, "last_value": 164420030.0, "n_base": 35, "n_last": 40},
    {"key": "itps", "label": "ITPs", "color": "#1F8FD6", "…": "…"}
  ],
  "institutions": [
    {"uuid": "…", "name": "Nubank", "group": "neo_banks", "values": ["…"], "index": ["…"],
     "base_value": 0.0, "last_value": 0.0, "below_floor": false}
  ],
  "unavailable": []
}
```

- `groups` vêm sempre na ordem: `eco`, `neo_banks`, `itps`, `incumbentes`, `outros`. O `color` do `eco` é `null`: o navegador usa o token `--text`.
- `index[i]` é `null` antes da data-base, quando falta valor e quando a instituição avulsa está abaixo do piso.
- Sem a tabela da métrica: `unavailable: ["data"]` e listas vazias.
