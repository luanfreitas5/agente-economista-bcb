"""Serviço do agente: monta o Agno, aplica limites e valida a resposta."""

import logging
from collections.abc import Callable
from datetime import date

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.base import Model
from agno.run import RunStatus

from agent.budget import RunBudget, guard_model
from agent.guardrails import (
    collect_known_numbers,
    find_ungrounded_numbers,
    sanitize_markdown,
)
from agent.models import build_model
from agent.prompts import load_prompt
from config.settings import Settings
from data.repository import BcbRepository
from observability.tracing import tracer
from schemas.results import AgentAnswer, SourceRef, ToolResult
from tools.economic_tools import EconomicTools

logger = logging.getLogger(__name__)

REFUSAL = "Não consigo responder com segurança: {reason}."


def unique_sources(results: list[ToolResult]) -> list[SourceRef]:
    """Fontes dos resultados bem-sucedidos, sem repetição."""
    sources: list[SourceRef] = []
    for result in results:
        if result.status == "ok":
            sources.extend(s for s in result.sources if s not in sources)
    return sources


class AgentService:
    """Responde perguntas mantendo a memória de cada sessão.

    Parameters
    ----------
    settings : Settings
        Configuração do projeto.
    repository : BcbRepository, optional
        Fonte de dados.
    model_factory : Callable[[], Model], optional
        Cria o modelo de cada execução; os testes injetam um modelo simulado.
    today : date, optional
        Data de referência, by default hoje.
    """

    def __init__(
        self,
        settings: Settings,
        repository: BcbRepository | None = None,
        model_factory: Callable[[], Model] | None = None,
        today: date | None = None,
    ) -> None:
        """Monta as dependências padrão e carrega o prompt, conferindo o hash antes de atender."""
        self._settings = settings
        self._repository = repository or BcbRepository(settings)
        self._model_factory = model_factory or (lambda: build_model(settings))
        self._today = today or date.today()
        self._prompt = load_prompt(settings.paths.resolve("prompts_dir"), settings.prompt_id)
        self._db = InMemoryDb()
        self._history: dict[str, list[ToolResult]] = {}

    def ask(self, question: str, session_id: str) -> AgentAnswer:
        """Executa uma pergunta.

        Parameters
        ----------
        question : str
            Pergunta em português.
        session_id : str
            Identificador da conversa.

        Returns
        -------
        AgentAnswer
            Resposta validada, com fontes, ferramentas usadas e consumo.
        """
        limits = self._settings.limits
        if not question.strip() or len(question) > limits.max_question_chars:
            return self._refuse("pergunta vazia ou longa demais")

        tools = EconomicTools(self._repository, self._settings.data.max_rows, self._today)
        model = self._model_factory()
        budget = RunBudget(limits, self._settings.pricing, model.id)
        agent = Agent(
            model=guard_model(model, budget, self._prompt.sha256),
            tools=tools.list_tools(),
            instructions=[self._prompt.template, f"Data de hoje: {self._today.isoformat()}."],
            db=self._db,
            add_history_to_context=True,
            num_history_runs=limits.history_runs,
            tool_call_limit=limits.max_tool_calls,
            markdown=True,
            telemetry=False,
        )
        with tracer.start_as_current_span("agent.run") as span:
            span.set_attribute("app.prompt.id", self._prompt.prompt_id)
            run = agent.run(question, session_id=session_id)
            span.set_attribute("app.tool_calls", len(tools.results))

        history = self._history.setdefault(session_id, [])
        history.extend(tools.results)
        details = {"tool_calls": [r.tool for r in tools.results], "usage": budget.usage}

        if budget.exceeded_reason:
            return self._refuse(f"{budget.exceeded_reason} atingido", **details)
        if run.status == RunStatus.error or not run.content:
            logger.error("Execução do agente falhou", extra={"session_id": session_id})
            return self._refuse("falha ao consultar o modelo de linguagem", **details)

        text = sanitize_markdown(str(run.content))
        ungrounded = find_ungrounded_numbers(text, question, collect_known_numbers(history))
        if ungrounded:
            logger.warning("Números sem origem em ferramenta: %d", len(ungrounded))
            return self._refuse("a resposta continha números sem origem nos dados", **details)

        sources = unique_sources(tools.results) or unique_sources(history[-3:])
        return AgentAnswer(
            answer=text,
            sources=sources,
            prompt_id=self._prompt.prompt_id,
            prompt_sha256=self._prompt.sha256,
            **details,
        )

    def _refuse(self, reason: str, **details: object) -> AgentAnswer:
        """Monta a resposta de recusa, identificando o prompt usado.

        Parameters
        ----------
        reason : str
            Motivo da recusa, inserido na mensagem ao usuário.
        **details : object
            Campos adicionais de ``AgentAnswer``.

        Returns
        -------
        AgentAnswer
            Resposta com ``refused=True``.
        """
        return AgentAnswer(
            answer=REFUSAL.format(reason=reason),
            refused=True,
            refusal_reason=reason,
            prompt_id=self._prompt.prompt_id,
            prompt_sha256=self._prompt.sha256,
            **details,  # type: ignore[arg-type]
        )
