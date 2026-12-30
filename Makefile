.PHONY: install lint format typecheck security test check ingest app evaluate docs

install:  ## Instala dependências do projeto
	uv sync --all-groups
	uv run pre-commit install

export:  ## Exporta requirements.txt (para quem usa pip)
	uv export --no-hashes -o requirements.txt

lint:  ## Verifica estilo de código
	uv run ruff check src tests app
	uv run ruff format --check src tests app

format:  ## Formata código
	uv run ruff check --fix src tests app
	uv run ruff format src tests app

typecheck:  ## Verifica tipos de código
	uv run --group quality basedpyright

security:  ## Verifica vulnerabilidades de segurança
	uv run --group quality bandit -c pyproject.toml -r src

test:  ## Executa testes unitários
	uv run pytest --cov --cov-report=term-missing

check: lint typecheck security test  ## Executa todas as verificações de qualidade do código

ingest:  ## Executa ingestão de dados
	uv run python src/main.py ingest

app:  ## Executa aplicação Streamlit
	uv run streamlit run app/streamlit_app.py

evaluate:  ## Executa avaliação do modelo
	uv run python src/main.py evaluate

docs:  ## Executa servidor de documentação
	uv run --group docs mkdocs serve
