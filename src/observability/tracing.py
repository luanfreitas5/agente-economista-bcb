"""Traces com OpenTelemetry: JSONL local e exportação OTLP opcional (Phoenix/Langfuse)."""

import json
import os
from collections.abc import Sequence
from pathlib import Path

from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

tracer = trace.get_tracer("agente-economista-bcb")
_provider: TracerProvider | None = None


class JsonlSpanExporter(SpanExporter):
    """Grava um span por linha em arquivo local.

    Parameters
    ----------
    path : Path
        Arquivo JSONL de destino.
    """

    def __init__(self, path: Path) -> None:
        """Cria a pasta do arquivo de traces, se necessário."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        """Acrescenta os spans ao arquivo."""
        with self._path.open("a", encoding="utf-8") as handle:
            for span in spans:
                row = {
                    "trace_id": format(span.context.trace_id, "032x") if span.context else None,
                    "name": span.name,
                    "status": span.status.status_code.name,
                    "duration_ms": ((span.end_time or 0) - (span.start_time or 0)) / 1e6,
                } | dict(span.attributes or {})
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return SpanExportResult.SUCCESS


def configure_tracing(jsonl_path: Path) -> None:
    """Configura o provider uma única vez por processo.

    Se ``OTEL_EXPORTER_OTLP_ENDPOINT`` estiver definido, também exporta por OTLP/HTTP.
    """
    global _provider  # noqa: PLW0603
    if _provider is not None:
        return
    _provider = TracerProvider()
    _provider.add_span_processor(SimpleSpanProcessor(JsonlSpanExporter(jsonl_path)))
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter  # noqa: PLC0415

        _provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(_provider)
