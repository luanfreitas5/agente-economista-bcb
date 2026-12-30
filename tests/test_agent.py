"""Fluxo do agente com LLM simulado."""

from collections.abc import Callable

from agno.models.response import ModelResponse

from agent.service import AgentService
from fakes import build_text, build_tool_call

Builder = Callable[[list[ModelResponse]], AgentService]

SELIC_CALL = {"start_date": "2024-12-01", "end_date": "2024-12-31"}


def test_tool_then_grounded_answer(build_service: Builder) -> None:
    service = build_service(
        [build_tool_call("get_selic_target", **SELIC_CALL), build_text("A meta é 10,50% a.a.")]
    )
    answer = service.ask("Qual a Selic?", "s1")
    assert not answer.refused
    assert answer.tool_calls == ["get_selic_target"]
    assert answer.sources[0].series_code == 432
    assert answer.usage.model_calls == 2


def test_hallucinated_number_is_refused(build_service: Builder) -> None:
    service = build_service([build_text("A meta Selic é 13,75%.")])
    assert service.ask("Qual a Selic?", "s1").refused


def test_follow_up_can_reuse_session_numbers(build_service: Builder) -> None:
    service = build_service(
        [
            build_tool_call("get_selic_target", **SELIC_CALL),
            build_text("A meta é 10,50%."),
            build_text("Sim, 10,50% é o valor informado."),
        ]
    )
    service.ask("Qual a Selic?", "s1")
    assert not service.ask("Confirma?", "s1").refused


def test_empty_question_is_refused(build_service: Builder) -> None:
    assert build_service([]).ask("  ", "s1").refused


def test_model_call_limit_is_enforced(build_service: Builder, settings) -> None:  # type: ignore[no-untyped-def]
    settings.limits.max_model_calls = 1
    service = build_service(
        [build_tool_call("get_selic_target", **SELIC_CALL), build_text("A meta é 10,50%.")]
    )
    answer = service.ask("Qual a Selic?", "s1")
    assert answer.refused
    assert "chamadas" in (answer.refusal_reason or "")


def test_model_failure_becomes_refusal(build_service: Builder) -> None:
    assert build_service([]).ask("Qual a Selic?", "s1").refused
