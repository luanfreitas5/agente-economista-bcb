"""Dublês: API do BCB simulada e modelo de LLM roteirizado."""

import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import unquote

import httpx
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse


def answer_fake_bcb(request: httpx.Request) -> httpx.Response:
    """Séries sintéticas: Selic 10,5; IPCA 0,5 ao mês; dólar 5,0; Focus mediana 0,4."""
    url = unquote(str(request.url))
    if "olinda" in url:
        reference = url.split("DataReferencia eq '")[1].split("'")[0]
        year = reference[-4:]
        month = reference[:2] if "/" in reference else "01"
        row = {
            "Data": f"{year}-{month}-10",
            "DataReferencia": reference,
            "Mediana": 0.4,
            "Media": 0.41,
            "DesvioPadrao": 0.05,
            "numeroRespondentes": 100,
        }
        return httpx.Response(200, json={"value": [row]})
    code = int(url.split("bcdata.sgs.")[1].split("/")[0])
    params = request.url.params
    start = datetime.strptime(params["dataInicial"], "%d/%m/%Y").date()
    end = min(datetime.strptime(params["dataFinal"], "%d/%m/%Y").date(), date(2024, 12, 31))
    value = {432: "10.50", 433: "0.50", 1: "5.00"}[code]
    rows = []
    current = max(start, date(2020, 1, 1))
    while current <= end:
        if code != 433 or current.day == 1:
            rows.append({"data": current.strftime("%d/%m/%Y"), "valor": value})
        current += timedelta(days=1)
    return httpx.Response(200 if rows else 404, json=rows)


def build_tool_call(name: str, **arguments: Any) -> ModelResponse:
    """Resposta do modelo pedindo uma ferramenta."""
    call = {"type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
    return ModelResponse(
        role="assistant",
        tool_calls=[call],
        response_usage=MessageMetrics(input_tokens=10, output_tokens=5, total_tokens=15),
    )


def build_text(content: str) -> ModelResponse:
    """Resposta final em texto."""
    return ModelResponse(
        role="assistant",
        content=content,
        response_usage=MessageMetrics(input_tokens=10, output_tokens=5, total_tokens=15),
    )


@dataclass
class ScriptedModel(Model):
    """Modelo que devolve respostas pré-definidas, na ordem."""

    script: list[ModelResponse] = field(default_factory=list)

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self.script.pop(0)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self.script.pop(0)

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self.script.pop(0)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self.script.pop(0)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response
