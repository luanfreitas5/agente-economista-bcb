"""Ingestão completa e construção do painel mensal (gold)."""

import logging
from datetime import date
from pathlib import Path

import polars as pl

from analysis.calculations import add_rolling_accumulated
from data.repository import BcbRepository
from data.sources import IPCA, SELIC, USD

logger = logging.getLogger(__name__)


def run_ingestion(repository: BcbRepository, start: date, end: date) -> Path:
    """Baixa as três séries e grava ``data/gold/monthly_panel.parquet``.

    Parameters
    ----------
    repository : BcbRepository
        Fonte de dados.
    start, end : date
        Período de ingestão.

    Returns
    -------
    Path
        Caminho do painel mensal.
    """
    selic = repository.load_series(SELIC, start, end)
    ipca = repository.load_series(IPCA, start, end)
    usd = repository.load_series(USD, start, end)

    month = pl.col("date").dt.truncate("1mo").alias("month")
    panel = (
        add_rolling_accumulated(ipca, window=12)
        .select(month, pl.col("value").alias("ipca_month"), pl.col("accumulated"))
        .rename({"accumulated": "ipca_12m"})
        .join(
            selic.group_by(month).agg(pl.col("value").sort_by("date").last().alias("selic_target")),
            on="month",
            how="full",
            coalesce=True,
        )
        .join(
            usd.group_by(month).agg(pl.col("value").mean().alias("usd_mean")),
            on="month",
            how="full",
            coalesce=True,
        )
        .sort("month")
    )
    path = repository.gold_dir / "monthly_panel.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    panel.write_parquet(path)
    logger.info("Painel mensal gravado em %s (%d meses)", path, panel.height)
    return path
