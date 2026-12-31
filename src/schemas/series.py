"""Contratos ``pandera`` da camada silver."""

import pandera.polars as pa
import polars as pl


class SeriesSchema(pa.DataFrameModel):
    """Série temporal do SGS: uma observação por data."""

    date: pl.Date = pa.Field(unique=True, nullable=False)
    value: float = pa.Field(nullable=False, ge=-100, le=1_000_000)

    class Config(pa.DataFrameModel.Config):
        """Rejeita colunas inesperadas."""

        strict = True


class FocusSchema(pa.DataFrameModel):
    """Expectativas Focus: uma linha por data de coleta e referência."""

    survey_date: pl.Date = pa.Field(nullable=False)
    reference: str = pa.Field(nullable=False)
    median: float = pa.Field(nullable=False)
    mean: float = pa.Field(nullable=True)
    std: float = pa.Field(nullable=True, ge=0)
    respondents: int = pa.Field(nullable=True, ge=0)

    class Config(pa.DataFrameModel.Config):
        """Rejeita colunas inesperadas."""

        strict = True
