"""Saídas estruturadas das ferramentas e do agente."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SourceRef(BaseModel):
    """Metadados de proveniência de um dado."""

    model_config = ConfigDict(extra="forbid")

    source: str
    series: str
    series_code: int | None = None
    unit: str
    period_start: str
    period_end: str


class ToolResult(BaseModel):
    """Retorno de uma ferramenta: valores calculados, dados e fonte."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    status: Literal["ok", "sem_dados", "erro"]
    message: str = ""
    values: dict[str, float | int | str] = Field(default_factory=dict)
    data: list[dict[str, Any]] = Field(default_factory=list)
    truncated: bool = False
    sources: list[SourceRef] = Field(default_factory=list)


class Usage(BaseModel):
    """Consumo de uma execução."""

    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = 0.0


class AgentAnswer(BaseModel):
    """Resposta final do agente, montada e validada pelo código."""

    model_config = ConfigDict(extra="forbid")

    answer: str
    refused: bool = False
    refusal_reason: str | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    tool_calls: list[str] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    prompt_id: str
    prompt_sha256: str
