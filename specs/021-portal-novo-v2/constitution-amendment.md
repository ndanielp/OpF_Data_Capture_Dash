# Proposta de emenda à constituição: 2.1.0 → 2.2.0

**Situação**: aprovada pelo responsável e aplicada em 2026-12-22 (constituição v2.2.0).

**Tipo**: MINOR. As regras atuais continuam para `data-loader/` e `dashboard/`; a emenda acrescenta a versão 2.0.

## Princípio IV, "Collection efficiency"

Acrescentar:

> A sondagem em três níveis vale para coletas que consultam o portal por combinação (`data-loader/`). `loader-portal/` lê arquivos mensais prontos: DEVE guardar cada edição baixada, conferi-la antes de gravar e atualizar os dados em uma única transação.

## Princípio IV, "DB sync"

Acrescentar:

> `loader-portal/` DEVE publicar um banco reduzido, sem tabelas brutas de chamadas, salvo quando a exportação for ligada no deploy.

## Princípio V

Trocar "The system is composed of exactly two independent components" por:

> O sistema tem duas versões independentes, cada uma com um loader e um painel: a atual (`data-loader/` + `dashboard/`, banco `consents.db`) e a 2.0 (`loader-portal/` + `dashboard-portal/`, banco `opf_portal.db`). Nenhum componente importa código de outro. Uma versão NÃO PODE ler nem gravar o banco, o bucket ou o serviço da outra. A única exceção é a migração inicial, que lê `consents.db` em modo somente leitura.

As demais regras do princípio (sem ORM, SQL parametrizado, configuração, `.venv` próprios, painel sem escrita) valem para as duas versões.

## Princípio VI, §6.8

Acrescentar:

> Na versão 2.0, o cabeçalho traz o selo "Versão 2.0 · portal novo". Gráficos que passam pela troca de fonte trazem a marca do corte, e comparações que a cruzam trazem aviso.

## Restrições de stack

"Browser automation: Playwright" passa a valer só para `data-loader/`.
