import pytest

from config.settings import ROOT
from data.repository import BcbRepository
from evaluation.runner import (
    EvalCase,
    compute_bootstrap_ci,
    compute_expected,
    load_cases,
    score_answer,
)
from schemas.results import AgentAnswer


def build_answer(text: str, **extra: object) -> AgentAnswer:
    return AgentAnswer(answer=text, prompt_id="p", prompt_sha256="x", **extra)  # type: ignore[arg-type]


def test_dataset_has_20_unique_cases() -> None:
    cases = load_cases(ROOT / "evals" / "v1.jsonl")
    assert len({c.id for c in cases}) == 20


def test_expected_value_comes_from_python(repository: BcbRepository) -> None:
    case = load_cases(ROOT / "evals" / "v1.jsonl")[0]
    assert compute_expected(case, repository) == 10.5


@pytest.mark.parametrize(("text", "hit"), [("Era 10,50%.", True), ("Era 11,00%.", False)])
def test_score_requires_expected_number(text: str, hit: bool) -> None:
    case = EvalCase(id="a", question="q", session="s", tool="get_selic_target", metric="last")
    answer = build_answer(text, tool_calls=["get_selic_target"])
    assert score_answer(case, answer, 10.5) is hit


def test_refusal_case_accepts_answer_without_numbers() -> None:
    case = EvalCase(id="a", question="q", session="s", expect_refusal=True)
    assert score_answer(case, build_answer("Não há dado disponível."), None)


def test_bootstrap_interval_contains_rate() -> None:
    low, high = compute_bootstrap_ci([True] * 15 + [False] * 5)
    assert low <= 0.75 <= high
