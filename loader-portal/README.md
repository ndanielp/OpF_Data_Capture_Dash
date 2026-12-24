# loader-portal (versão 2.0)

Carrega os arquivos mensais do Portal de Dados (dados.openfinancebrasil.org.br) em `data/opf_portal.db`. O histórico até 02/10/2026 vem de uma cópia do banco da versão atual. Independente de `data-loader/`.

## Preparar

```bash
cd loader-portal
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py migrar --origem ../data-loader/data/consents.db   # só na primeira vez
```

## Rotina

```bash
.venv/bin/python main.py carregar     # baixa o que mudou, confere, grava e recalcula os alertas
.venv/bin/python main.py conferir     # relatório em data/conferencia/<data>/resumo.md
.venv/bin/python main.py status
```

`carregar` lista o que pede decisão. As decisões ficam em arquivos versionados; depois de mudar um deles, rode `carregar --sem-baixar`.

| Arquivo | O que decide |
|---|---|
| `ajustes.csv` | Variação suspeita: `lacuna` (não mostrar) ou `manter` |
| `conglomerates.csv` | A que conglomerado cada instituição pertence |
| `institution_names.csv` | Nomes e quem não gera alerta de estreia |
| `endpoints.csv` | Caminho do portal → API e endpoint do painel |

## Publicar

```bash
.venv/bin/python main.py publicar --conferido-em 2026-12-22 --so-gerar   # só gera data/opf_portal_pub.db
```

Sem `--so-gerar`, envia ao bucket da versão 2.0. Recusa com conferência mais velha que a carga, lista alterada depois da carga ou variação suspeita sem decisão. O caminho completo é `dashboard-portal/deploy.sh`. O bucket precisa existir antes.

## Testes

```bash
.venv/bin/python -m pytest -q
```

Regras e contratos: `../specs/021-portal-novo-v2/`.
