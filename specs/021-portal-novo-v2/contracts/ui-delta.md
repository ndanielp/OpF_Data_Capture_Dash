# Contract: mudanças nas telas do `dashboard-portal`

Vale a casca §6.8. Textos em português, no tom das telas atuais.

| Elemento | Regra |
|---|---|
| Cabeçalho | Selo "Versão 2.0 · portal novo" ao lado da marca, em todas as páginas |
| Gráfico de linha ou colunas que passa pelo corte | Linha vertical tracejada entre o último ponto antigo e o primeiro novo, com o rótulo "nova fonte" |
| Crescimento, ritmo e índice que cruzam o corte | Indicadores e resumos: sinal "≠ fonte" junto ao valor, com explicação ao focar ou passar o mouse. Linhas de lista: sinal curto "≠", com texto para leitor de tela e explicação no rodapé do bloco |
| Alertas por mês | Marca dentro da coluna de outubro, no dia do corte, com frase no rodapé: o mês tem as duas fontes |
| Consentimentos em lacuna revisada | "—" com "Sem dado válido nesta semana"; a instituição é nomeada no rodapé de rankings e evolução |
| Instituição sem dado antes do corte | "sem dado na fonte anterior", no lugar de "estreou em out/2026" |
| Bloco com comparação que cruza o corte | Nota no rodapé: "Compara fontes diferentes: até 02/10/2026, portal anterior; depois, Portal de Dados." |
| Rodapé de fonte | Só antiga, só nova ou as duas, conforme o período exibido |
| Imagem, slide, CSV e Excel | Levam a mesma nota; CSV e Excel ganham coluna de fonte nas séries |
| O que mudou? | Aviso no topo a partir de outubro de 2026: "A fonte mudou em 09/10/2026. Alertas de API voltam na semana de 04/12/2026." |
| Instituição: transmissores | Título "De quem busca os dados"; total de chamadas em 30 dias, semana própria no subtítulo e "Sem transmissor identificado" ao fim |
| Pagamentos (cinco abas) | Aviso no topo: "Pagamentos ainda usa a fonte anterior, com dados até 27/11/2026." |

O sinal "≠ fonte" não usa só cor. A cor da marca vem de variável de CSS, com versões clara e escura.
