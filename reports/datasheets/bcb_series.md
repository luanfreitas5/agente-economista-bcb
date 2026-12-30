# Datasheet: séries do Banco Central do Brasil

## Motivação
Fornecer dados oficiais para um agente que responde perguntas sobre Selic, IPCA e câmbio.

## Composição
| Conjunto | Origem | Frequência | Unidade |
|---|---|---|---|
| Meta Selic (SGS 432) | BCB/SGS | diária | % ao ano |
| IPCA (SGS 433, produzido pelo IBGE) | BCB/SGS | mensal | % no mês |
| Dólar venda (SGS 1) | BCB/SGS | dias úteis | R$/US$ |
| Expectativas Focus | BCB/Olinda | diária | % ou R$/US$ |

## Coleta
APIs públicas, sob demanda ou via `ingest`. Cada resposta vira um snapshot imutável em
`data/bronze/` com `manifest.json` (URL, data de coleta, SHA-256, licença).

## Pré-processamento
Tipagem, ordenação e deduplicação por data; validação `pandera` na camada silver. A camada gold
agrega por mês.

## Licença
Portal de Dados Abertos do BCB (ODbL). Confirme os termos de cada conjunto antes de redistribuir:
<https://dadosabertos.bcb.gov.br/>.

## Privacidade (LGPD)
Somente agregados macroeconômicos; não há dados pessoais. As perguntas dos usuários não são
gravadas em traces (`capture_content: false`).

## Limitações
- Séries podem ser revisadas pela fonte; snapshots registram o valor na data da coleta.
- A meta Selic é publicada até a próxima reunião do Copom; o agente corta em "hoje".
- O erro do Focus usa a última coleta dentro do mês de referência.
