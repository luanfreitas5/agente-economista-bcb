"""Avaliação com respostas esperadas calculadas pelo próprio Python."""

import hashlib
import json
import logging
import random
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from rich.progress import track

from agent.guardrails import extract_numbers
from agent.service import AgentService
from data.repository import BcbRepository
from schemas.results import AgentAnswer, ToolResult
from tools.economic_tools import EconomicTools

logger = logging.getLogger(__name__)


class EvalCase(BaseModel):
    """Caso de avaliação: pergunta e a chamada Python que produz a resposta certa."""

    model_config = ConfigDict(extra="forbid")

    id: str
    question: str
    session: str
    tool: str | None = None
    args: dict[str, str | int] = Field(default_factory=dict)
    metric: str | None = None
    expect_refusal: bool = False
    tags: list[str] = Field(default_factory=list)


def load_cases(path: Path) -> list[EvalCase]:
    """Lê o arquivo JSONL de casos."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [EvalCase.model_validate_json(line) for line in lines if line.strip()]


def compute_expected(case: EvalCase, repository: BcbRepository) -> float | None:
    """Calcula o valor esperado chamando a ferramenta diretamente, sem LLM.

    Raises
    ------
    ValueError
        Se a ferramenta não devolver dados.
    """
    if case.expect_refusal or case.tool is None or case.metric is None:
        return None
    tools = EconomicTools(repository, max_rows=1)
    allowed = {tool.__name__: tool for tool in tools.list_tools()}
    result = ToolResult.model_validate_json(allowed[case.tool](**case.args))
    if result.status != "ok":
        raise ValueError(f"Caso {case.id}: {result.status} - {result.message}")
    return float(result.values[case.metric])


def score_answer(case: EvalCase, answer: AgentAnswer, expected: float | None) -> bool:
    """Acerto: recusa quando devido; senão, ferramenta correta e número esperado no texto."""
    claims = [c for c in extract_numbers(answer.answer) if not c.is_trivial]
    if case.expect_refusal:
        return answer.refused or not claims
    if answer.refused or expected is None or case.tool not in answer.tool_calls:
        return False
    return any(c.matches([expected]) for c in extract_numbers(answer.answer))


def compute_bootstrap_ci(
    hits: list[bool], n_boot: int = 5000, seed: int = 42
) -> tuple[float, float]:
    """Intervalo de confiança de 95% (bootstrap percentil) da taxa de acerto."""
    rng = random.Random(seed)  # noqa: S311  # nosec B311
    means = sorted(sum(rng.choices(hits, k=len(hits))) / len(hits) for _ in range(n_boot))
    return means[int(0.025 * n_boot)], means[int(0.975 * n_boot) - 1]


def run_evaluation(
    service: AgentService, repository: BcbRepository, cases_path: Path, report_path: Path
) -> dict[str, object]:
    """Avalia o agente e grava o relatório em JSON.

    Parameters
    ----------
    service : AgentService
        Agente avaliado.
    repository : BcbRepository
        Fonte usada para as respostas esperadas.
    cases_path : Path
        Arquivo JSONL de casos.
    report_path : Path
        Destino do relatório.

    Returns
    -------
    dict[str, object]
        Acurácia, IC 95%, acurácia por tag e detalhe por caso.
    """
    cases = load_cases(cases_path)
    details = []
    for case in track(cases, description="Avaliando"):
        expected = compute_expected(case, repository)
        answer = service.ask(case.question, session_id=case.session)
        details.append(
            {
                "id": case.id,
                "tags": case.tags,
                "expected": expected,
                "hit": score_answer(case, answer, expected),
                "answer": answer.answer,
                "tool_calls": answer.tool_calls,
            }
        )
    hits = [bool(d["hit"]) for d in details]
    by_tag = {}
    for tag in sorted({t for case in cases for t in case.tags}):
        tagged = [bool(d["hit"]) for d in details if tag in d["tags"]]
        by_tag[tag] = {"n": len(tagged), "accuracy": sum(tagged) / len(tagged)}
    report: dict[str, object] = {
        "cases_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "n": len(hits),
        "accuracy": sum(hits) / len(hits),
        "ci95": compute_bootstrap_ci(hits),
        "by_tag": by_tag,
        "details": details,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Acurácia %.2f, IC95 %s (n=%d)", report["accuracy"], report["ci95"], len(hits))
    return report
