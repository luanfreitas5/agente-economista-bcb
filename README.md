# 📈 Agente Economista BCB: respostas sobre Selic, IPCA e câmbio em que o Python calcula e o LLM explica

![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

Agente com ferramentas ([Agno](https://github.com/agno-agi/agno) + Ollama local) que responde em
português com dados do Banco Central do Brasil, cita a fonte e recusa quando não há dado.

> **Status:** os resultados da avaliação ainda não foram medidos. Após rodar `evaluate`,
> registre aqui a acurácia com IC 95% e o modelo usado.

## 🎯 Problema

LLMs inventam números econômicos com aparência de certeza. Aqui o modelo apenas escolhe
ferramentas e redige; os valores vêm de funções determinísticas, e uma checagem em código
recusa respostas com números sem origem.

## 🧭 Como funciona

```mermaid
flowchart LR
    U[Pergunta] --> A[Agente Agno]
    A -->|tool call| T[Ferramentas tipadas]
    T --> C[(bronze → silver)]
    C --> B[APIs SGS e Focus]
    T --> A
    A --> G{Números têm origem?}
    G -->|sim| R[Resposta com fontes]
    G -->|não| X[Recusa]
```

| Ferramenta | O que faz |
|---|---|
| `get_selic_target` | Meta Selic (SGS 432) |
| `get_ipca_monthly` | IPCA mensal (SGS 433) |
| `get_usd_exchange_rate` | Dólar de venda (SGS 1) |
| `get_focus_expectations` | Expectativas Focus |
| `calculate_ipca_accumulated` | Acumulado em 12 meses (ou outra janela) |
| `compare_periods` | Comparação entre períodos |
| `calculate_focus_error` | Erro do Focus no IPCA mensal |

## 🔁 Como rodar

Requisitos: [uv](https://docs.astral.sh/uv/) e [Ollama](https://ollama.com/) com um modelo que
suporte ferramentas. `make` é opcional.

### Preparação inicial (uma vez, antes do primeiro commit)

```bash
uv lock                                   # gera o uv.lock (versione-o)
uv sync --all-groups
uv run python src/main.py release-prompt system/v1   # grava o hash do prompt
uv run detect-secrets scan > .secrets.baseline
uv run pre-commit install
```

### Uso

```bash
ollama pull llama3.1:8b
cp .env.example .env
uv run python src/main.py ingest
uv run python src/main.py ask "Qual o IPCA acumulado em 12 meses?"
uv run streamlit run app/streamlit_app.py
uv run pytest
uv run python src/main.py evaluate
```

## 🧪 Testes e avaliação

- **Testes:** sem rede e sem LLM. A API do BCB é simulada com `httpx.MockTransport` e o modelo é
  um roteiro fixo.
- **Avaliação:** 20 perguntas em [`evals/v1.jsonl`](evals/v1.jsonl). A resposta esperada é
  calculada em Python no momento da execução. Um acerto exige a ferramenta certa e o número certo,
  ou a recusa quando devida. O relatório traz IC 95% por bootstrap e acurácia por tag.
- Com n = 20 o intervalo é largo (cerca de ±20 p.p.): serve para detectar quebras, não para
  comparar modelos próximos.

## 🔭 Observabilidade

- Logs estruturados em `logs/app.log` (JSON por linha).
- Traces em `logs/traces.jsonl`: um span por execução, por chamada ao modelo e por ferramenta.
- Phoenix ou Langfuse: defina `OTEL_EXPORTER_OTLP_ENDPOINT` no `.env`.
- O conteúdo das perguntas não é gravado nos traces.

## ⚠️ Riscos e mitigações

### Alucinação
- O prompt exige ferramentas para qualquer número.
- O código confere cada número da resposta contra os resultados das ferramentas.
- **Limites:** a checagem não detecta um número real usado no contexto errado (por exemplo, o
  valor de outro mês), nem afirmações qualitativas falsas ("a Selic caiu"). Inteiros até 31 e anos
  não são verificados. Confira a fonte antes de decidir.

### Injeção de prompt em conteúdo externo
- Das APIs só entram campos tipados (datas e números); texto livre é descartado.
- O agente tem apenas ferramentas de leitura, em lista fechada, com argumentos validados.
- Imagens e links são removidos da resposta.
- **Limite:** o usuário pode tentar contornar as instruções pela própria pergunta. Se novas fontes
  de texto (atas, notícias) forem adicionadas, trate-as como dados não confiáveis.

### Custo
- Com Ollama local não há cobrança por token; o custo é hardware e tempo.
- Cada execução limita chamadas ao modelo, ferramentas, tokens, custo e tamanho da pergunta
  ([`configs/llm.yaml`](configs/llm.yaml)). Os limites valem antes da próxima chamada, então a
  última pode ultrapassá-los.
- Ao adicionar um provedor pago, preencha a tabela de preços; sem preço, o custo aparece como
  desconhecido e o limite de custo não se aplica.

## 🧱 Estrutura

```
src/                        config, data, schemas, analysis, tools, agent, observability, evaluation,
                            exceptions e main.py (ponto de entrada)
app/                        chat Streamlit
prompts/  evals/  configs/  prompts versionados, casos de avaliação, YAML
tests/  notebooks/  docs/
data/{bronze,silver,gold}/  fora do Git
```

Decisões de projeto: [`docs/arquitetura.md`](docs/arquitetura.md). Dados:
[`reports/datasheets/bcb_series.md`](reports/datasheets/bcb_series.md).

## 📄 Licença

MIT, ver [LICENSE](LICENSE). Este projeto não é recomendação de investimento.
