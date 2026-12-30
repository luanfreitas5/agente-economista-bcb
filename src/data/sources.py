"""URLs e parsing das APIs SGS e Expectativas (Focus) do BCB."""

import json
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import quote

import polars as pl

from exceptions import DataSourceError

SGS_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"
FOCUS_URL = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/{resource}"
FOCUS_RESOURCES = {"mensal": "ExpectativaMercadoMensais", "anual": "ExpectativasMercadoAnuais"}
# Séries diárias do SGS aceitam no máximo 10 anos por consulta.
MAX_WINDOW_DAYS = 3650


@dataclass(frozen=True)
class SeriesInfo:
    """Descrição de uma série do SGS."""

    code: int
    name: str
    unit: str


SELIC = SeriesInfo(432, "Meta Selic definida pelo Copom", "% ao ano")
IPCA = SeriesInfo(433, "IPCA, variação mensal", "% no mês")
USD = SeriesInfo(1, "Dólar americano (venda)", "R$/US$")


def split_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Divide o período em janelas aceitas pelo SGS.

    Parameters
    ----------
    start, end : date
        Limites inclusivos.

    Returns
    -------
    list[tuple[date, date]]
        Janelas consecutivas, sem sobreposição.
    """
    windows = []
    while start <= end:
        window_end = min(end, start + timedelta(days=MAX_WINDOW_DAYS - 1))
        windows.append((start, window_end))
        start = window_end + timedelta(days=1)
    return windows


def build_sgs_url(code: int, start: date, end: date) -> str:
    """Monta a URL de consulta de uma série do SGS."""
    return (
        f"{SGS_URL.format(code=code)}?formato=json"
        f"&dataInicial={start:%d/%m/%Y}&dataFinal={end:%d/%m/%Y}"
    )


def parse_sgs(content: bytes) -> pl.DataFrame:
    """Converte a resposta do SGS em ``date`` e ``value``.

    Raises
    ------
    DataSourceError
        Se o conteúdo não tiver o formato esperado.
    """
    try:
        rows = json.loads(content)
        frame = pl.DataFrame(
            {"date": [r["data"] for r in rows], "value": [r["valor"] for r in rows]},
            schema={"date": pl.String, "value": pl.String},
        )
        return frame.with_columns(
            pl.col("date").str.to_date("%d/%m/%Y"), pl.col("value").cast(pl.Float64)
        )
    except (ValueError, KeyError, TypeError, pl.exceptions.PolarsError) as exc:
        raise DataSourceError("Resposta inesperada do SGS") from exc


def build_focus_url(indicator: str, frequency: str, reference: str) -> str:
    """Monta a consulta OData das expectativas para um indicador e uma referência.

    Parameters
    ----------
    indicator : str
        ``IPCA``, ``Selic`` ou ``Câmbio``.
    frequency : str
        ``mensal`` ou ``anual``.
    reference : str
        ``MM/AAAA`` (mensal) ou ``AAAA`` (anual).
    """
    filters = f"Indicador eq '{indicator}' and DataReferencia eq '{reference}' and baseCalculo eq 0"
    query = (
        f"$filter={quote(filters, safe=chr(39))}"
        f"&$orderby={quote('Data desc')}&$top=1000&$format=json"
    )
    return f"{FOCUS_URL.format(resource=FOCUS_RESOURCES[frequency])}?{query}"


def parse_focus(content: bytes) -> pl.DataFrame:
    """Converte a resposta do Focus, mantendo apenas campos tipados (sem texto livre)."""
    try:
        payload = json.loads(content)
        rows = payload["value"] if isinstance(payload, dict) else payload
        frame = pl.DataFrame(
            {
                "survey_date": [r["Data"] for r in rows],
                "reference": [r["DataReferencia"] for r in rows],
                "median": [r["Mediana"] for r in rows],
                "mean": [r.get("Media") for r in rows],
                "std": [r.get("DesvioPadrao") for r in rows],
                "respondents": [r.get("numeroRespondentes") for r in rows],
            },
            schema={
                "survey_date": pl.String,
                "reference": pl.String,
                "median": pl.Float64,
                "mean": pl.Float64,
                "std": pl.Float64,
                "respondents": pl.Int64,
            },
            strict=False,
        )
        return frame.with_columns(pl.col("survey_date").str.to_date("%Y-%m-%d")).sort("survey_date")
    except (ValueError, KeyError, TypeError, pl.exceptions.PolarsError) as exc:
        raise DataSourceError("Resposta inesperada do Focus") from exc
