# Quickstart: validar a versão 2.0

Nada aqui grava na versão atual.

## 1. Registrar o estado da versão atual

```bash
git diff --stat 6889dbe -- data-loader dashboard
shasum -a 256 data-loader/data/consents.db
```

O primeiro deve sair vazio. Guardar o segundo para comparar no fim. Não rodar a coleta atual durante o teste. Comparar o hash logo depois do passo 3, **antes** de abrir o painel atual: ao iniciar, ele cria índices e pode mudar o arquivo.

## 2. Migrar e carregar

```bash
cd loader-portal
python main.py migrar --origem ../data-loader/data/consents.db
python main.py carregar
python main.py carregar
python main.py status
```

- A segunda carga informa "sem novidade".
- `status` mostra histórico até 02/10/2026 e portal de 09/10 a 27/11/2026 (mais semanas, se dezembro já tiver saído).

## 3. Conferir

```bash
python main.py conferir
```

Esperado para as oito semanas: chamadas com sucesso do total entre 1% e 4% acima da base antiga por semana; Nubank perto de −10%; BTG perto de −5%, já somado com Pan; Votorantim com o valor de 26/11 na semana de 27/11; Pluggy, Shopee e Bradesco (transmissor) apontados como variação suspeita. BTG em 27/11 com 1.428 mil PF, igual à base antiga.

## 4. Abrir os dois painéis

Atual na porta 8000 e versão 2.0 na 8010.

| Verificação | Esperado |
|---|---|
| Semana de 02/10/2026 nas duas | Mesmos valores |
| Como evolui?, 12 meses | Marca entre setembro e outubro; aviso no crescimento |
| Grupo do Nubank, Inter, C6 e Lina | Neobancos e ITPs, como hoje |
| O que mudou?, novembro | Aviso no topo; nenhum alerta que cruze o corte |
| Casas Bahia Pay e MagaluPay em chamadas | Com nome e com página |
| Pan, Digio, Bradescard e Losango | Somados no conglomerado, sem linha própria do corte em diante |
| Instituição Bradesco | Chamadas por transmissor, com "Sem transmissor identificado" |
| Pagamentos, cinco abas | Aviso e números iguais aos da versão atual |
| Imagem, slide, CSV e Excel | Nota de fonte presente |
| Largura de 1280 px, tema claro e escuro | Sem rolagem horizontal; marca legível |

## 5. Testes

```bash
cd loader-portal && python -m pytest -q
cd dashboard-portal && python -m pytest -q
```

Casos obrigatórios do loader: carga repetida; edição nova; semana que cruza meses; arquivo com coluna faltando, linha a menos ou data fora do período; falha no meio da gravação; vazio diferente de zero; sexta-feira sem dado; endpoint desconhecido; nome novo sem mudança de grupo; soma por conglomerado; troca de instituição informante sem contar duas vezes; variação suspeita impede publicar; estreia no corte sem alerta; alerta de consentimento volta na segunda semana da fonte nova; nenhuma observação do trecho antigo.

## 6. Repetir o `git diff` do passo 1

Deve continuar vazio.
