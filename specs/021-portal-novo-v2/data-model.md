# Data Model: Versão 2.0 com os arquivos do portal novo

Todo o DDL fica em `loader-portal/db.py::open_db()`. `source` vale `antigo` ou `portal`. `edition` é nula no histórico.

## Tabelas novas

### `source_info` (uma linha)
| Coluna | Uso |
|---|---|
| `cut_week` | `2026-10-09` |
| `cut_month` | `2026-10` |
| `payments_through` | `2026-11-27` |
| `cloned_at` | momento da cópia do banco atual |
| `loaded_at` | última carga bem-sucedida |
| `config_sha` | SHA-256 das listas versionadas; se mudar, a próxima carga refaz todas as semanas |

### `file_editions`
Uma linha por arquivo baixado: `dataset`, `month`, `edition`, `sha256` (do CSV), `data_through`, `computed_at`, `rows`, `path`, `downloaded_at`, `status` (`valid`, `rejected`), `reason`. Chave: `(dataset, month, sha256)`.

A edição em uso é a `valid` mais recente. As tabelas de dados guardam em `edition` o texto `mês:edição`; semanas que cruzam meses guardam as duas.

### `institutions`
`uuid` (chave), `name` (nome usado no painel), `portal_name`, `first_week`, `is_receptor` (teve consentimentos ou chamadas no papel `client`), `source`. O catálogo do painel lista `is_receptor = 1`.

### `conglomerate_members`
`institution_uuid` (chave), `institution_name`, `conglomerate_uuid`, `origin` (`portal`, `base antiga`, `nome`, `própria`), `replaced_by`. Carregada de `conglomerates.csv`. Quem não está na lista é o próprio conglomerado.

### `institution_consents`
Detalhe por instituição, sem soma: `(date, institution_uuid, role)` como chave, `conglomerate_uuid`, `active`, `pf`, `pj`, `day_used`, `edition`. Só do corte em diante. É a origem de `unique_consents` e `active_totals_weekly`.

### `reviewed_gaps`
Decisões de `ajustes.csv`: `conglomerate_uuid`, `role`, `week`, `decision`, `reason`. Semana com `lacuna` não gera linha nas tabelas do painel; o valor original fica em `institution_consents`.

### `institution_requests`
Chamadas da instituição na semana, uma linha por `(date, institution_uuid, role, api, endpoint_id, status)`, com `conglomerate_uuid`, `endpoint`, `total`, `source`, `edition`.
- `role`: `client` (receptor) ou `server` (transmissor).
- Dois níveis, como hoje: `endpoint_id = 0` é o total da API; os demais repartem esse total. Toda soma escolhe um nível.
- Caminho desconhecido de API conhecida soma só no nível 0.
- Histórico: não é preenchida; as tabelas semanais trazem o passado.

### `active_totals_weekly`
Consentimentos ativos por instituição e papel: `(date, uuid, role)` como chave, `name`, `total`, `day_used`, `source`, `edition`.
- Histórico: soma de `active_consents` por receptor (`client`) e por transmissor (`server`).
- Os dois papéis não são somados nem comparados como se fossem o mesmo total.

### `api_receptor_weekly`
Chamadas por receptor e resultado: `(date, receptor_uuid, status)`, `receptor`, `total`, `source`.
- Histórico: soma de `api_status_weekly` por receptor.
- Do corte em diante: `institution_requests`, papel `client`, nível 0, sem `consents`.

**Nível**: `institutions` e todas as tabelas lidas pelo painel usam o identificador do **conglomerado**, o mesmo da base atual. `institution_consents` e `institution_requests` guardam a instituição.

## Tabelas mantidas, com `source` e `edition`

| Tabela | Histórico | Do corte em diante |
|---|---|---|
| `unique_consents` | até 02/10/2026 | `consentimentos`, papel `client`; ganha `day_used` |
| `api_requests` (pares) | até 02/10/2026 | `chamadas-entre-instituicoes`, base de dados do cliente |
| `api_group_weekly` | copiada até 02/10 | de `institution_requests`, papel `client` |
| `api_endpoint_weekly` | copiada até 02/10 | de `institution_requests`, papel `client` |
| `api_status_weekly` (pares) | copiada até 02/10 | de `api_requests` |
| `endpoint_history` | copiada | acrescida do endpoint 1001 |

## Tabelas copiadas e congeladas

- `active_consents` (pares): até 27/11/2026, lida só pela exportação.
- `payment_weekly`, `payment_api_requests`: até 27/11/2026.

## Tabelas recalculadas

`behavior_signals`, `behavior_watch`, `behavior_signals_run`: mesma estrutura. Os alertas até 02/10/2026 devem sair iguais aos atuais.

## Tabelas não levadas

`fetch_attempts`, `run_summary`.

## Banco publicado

Contém: `source_info`, `institutions`, `reviewed_gaps`, `unique_consents`, `active_totals_weekly`, `api_receptor_weekly`, `api_group_weekly`, `api_endpoint_weekly`, `api_status_weekly`, `endpoint_history`, `behavior_*`, `payment_weekly`.
Com `--com-exportacao`, também: `active_consents`, `api_requests`, `institution_requests`, `payment_api_requests`, `conglomerate_members`.

Medido em 22/12/2026: 159 MB sem a exportação.

## Regras de validação

1. Nenhuma semana tem as duas fontes na mesma tabela de Dados.
2. `date < cut_week` ⇔ `source = 'antigo'`, exceto nas tabelas congeladas.
3. Soma dos endpoints ≤ total da API em `institution_requests`.
4. Do corte em diante, `api_group_weekly` = `api_receptor_weekly` (status 200) por receptor e semana. Receptor sem consentimentos na semana entra com `consents_total` nulo: uma lacuna em consentimentos não pode apagar as chamadas. No histórico ele fica fora, como hoje.
5. Soma das instituições de um conglomerado = valor no painel, exceto semana com `lacuna`.
6. Vazio no arquivo não gera linha; zero gera linha com zero.
