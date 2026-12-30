"""Ponto de entrada de linha de comando."""

import argparse
import sys
from datetime import date

from dotenv import load_dotenv
from rich.console import Console

from agent.prompts import release_prompt
from agent.service import AgentService
from config.settings import ROOT, Settings, load_settings
from data.pipeline import run_ingestion
from data.repository import BcbRepository
from evaluation.runner import run_evaluation
from exceptions import AgentError
from observability.log_config import configure_logging
from observability.tracing import configure_tracing


def bootstrap() -> Settings:
    """Carrega ``.env``, configuração, logs e traces."""
    load_dotenv(ROOT / ".env")
    settings = load_settings()
    logs_dir = settings.paths.resolve("logs_dir")
    configure_logging(logs_dir, settings.observability.log_level)
    if settings.observability.trace_enabled:
        configure_tracing(logs_dir / "traces.jsonl")
    return settings


def build_parser() -> argparse.ArgumentParser:
    """Define os subcomandos."""
    parser = argparse.ArgumentParser(prog="main.py")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="baixa as séries e gera o painel mensal")
    ingest.add_argument("--start", type=date.fromisoformat, default=date(2018, 1, 1))
    ingest.add_argument("--end", type=date.fromisoformat, default=date.today())
    ask = commands.add_parser("ask", help="faz uma pergunta ao agente")
    ask.add_argument("question")
    commands.add_parser("evaluate", help="roda o conjunto de avaliação")
    release = commands.add_parser("release-prompt", help="registra uma versão nova de prompt")
    release.add_argument("prompt_id")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Executa o subcomando e devolve o código de saída."""
    args = build_parser().parse_args(argv)
    settings = bootstrap()
    console = Console()
    try:
        if args.command == "release-prompt":
            digest = release_prompt(settings.paths.resolve("prompts_dir"), args.prompt_id)
            console.print(f"{args.prompt_id} registrado: {digest}")
        elif args.command == "ingest":
            console.print(run_ingestion(BcbRepository(settings), args.start, args.end))
        elif args.command == "ask":
            answer = AgentService(settings).ask(args.question, session_id="cli")
            console.print_json(answer.model_dump_json())
        else:
            repository = BcbRepository(settings)
            report = run_evaluation(
                AgentService(settings, repository),
                repository,
                settings.paths.resolve("evals_dir") / "v1.jsonl",
                settings.paths.resolve("reports_dir") / "metrics" / "eval_v1.json",
            )
            console.print(f"Acurácia: {report['accuracy']:.2f} | IC95: {report['ci95']}")
    except AgentError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
