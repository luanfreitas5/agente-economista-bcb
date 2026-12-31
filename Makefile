.PHONY: install export lint format typecheck security quality test check ingest app evaluate docs clean

install:  ## Instala dependências do projeto
	uv sync --all-groups
	uv run pre-commit install --hook-type pre-commit --hook-type commit-msg

export:  ## Exporta requirements.txt (para quem usa pip)
	uv export --no-hashes -o requirements.txt

lint:  ## Verifica estilo de código
	uv run ruff check src tests app
	uv run ruff format --check src tests app

format:  ## Formata código
	uv run ruff check --fix src tests app
	uv run ruff format src tests app

typecheck:  ## Verifica tipos de código
	uv run basedpyright

security:  ## Analisa segurança do código e audita dependências (pip-audit)
	uv run --group quality bandit -c pyproject.toml -r src
	uv export --frozen --all-groups --no-hashes --no-emit-project -o req-audit.txt
	uv run --group quality python scripts/audit_dependencies.py -r req-audit.txt --no-deps --disable-pip

quality:  ## Código morto, modernização, complexidade e docstrings
	uv run --group quality vulture
	uv run --group quality refurb src
	uv run --group quality xenon --max-absolute B --max-modules A --max-average A src
	uv run --group quality interrogate src

test:  ## Executa testes unitários
	uv run pytest --cov --cov-report=term-missing

check: lint typecheck security quality test  ## Executa todas as verificações de qualidade do código

ingest:  ## Executa ingestão de dados
	uv run python src/main.py ingest

app:  ## Executa aplicação Streamlit
	uv run streamlit run app/streamlit_app.py

evaluate:  ## Executa avaliação do modelo
	uv run python src/main.py evaluate

docs:  ## Executa servidor de documentação
	uv run --group docs mkdocs serve

clean:  ## Remove artefatos temporários
	rm -rf req-audit.txt .pytest_cache .ruff_cache .coverage htmlcov
