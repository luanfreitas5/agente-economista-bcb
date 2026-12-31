"""Funções puras de cálculo: todos os números do agente nascem aqui."""

from datetime import date

import polars as pl

from exceptions import NoDataError


def shift_months(month: date, offset: int) -> date:
    """Desloca o primeiro dia do mês em ``offset`` meses.

    Examples
    --------
    >>> shift_months(date(2024, 1, 1), -1)
    datetime.date(2023, 12, 1)
    """
    index = month.year * 12 + month.month - 1 + offset
    return date(index // 12, index % 12 + 1, 1)


def filter_period(frame: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    """Filtra o período inclusivo; levanta ``NoDataError`` se ficar vazio."""
    result = frame.filter(pl.col("date").is_between(start, end)).sort("date")
    if result.is_empty():
        raise NoDataError(f"Sem dados entre {start} e {end}")
    return result


def accumulate_rates(rates: pl.Series) -> float:
    """Acumula taxas percentuais por composição: ``(prod(1 + r/100) - 1) * 100``."""
    if rates.is_empty():
        raise NoDataError("Sem taxas para acumular")
    return float(((1 + rates / 100).product() - 1) * 100)


def calculate_accumulated_window(frame: pl.DataFrame, end_month: date, window: int = 12) -> float:
    """Acumulado dos ``window`` meses encerrados em ``end_month``.

    Parameters
    ----------
    frame : pl.DataFrame
        Série mensal com ``date`` (dia 1) e ``value``.
    end_month : date
        Primeiro dia do último mês da janela.
    window : int, optional
        Número de meses, by default 12.

    Returns
    -------
    float
        Variação acumulada em %.

    Raises
    ------
    NoDataError
        Se faltar qualquer mês da janela.
    """
    start_month = shift_months(end_month, -(window - 1))
    selected = filter_period(frame, start_month, end_month)
    if selected.height != window:
        raise NoDataError(f"Janela incompleta: {selected.height} de {window} meses")
    return accumulate_rates(selected["value"])


def add_rolling_accumulated(frame: pl.DataFrame, window: int = 12) -> pl.DataFrame:
    """Adiciona a coluna ``accumulated`` móvel; assume meses consecutivos."""
    log_factor = (pl.col("value") / 100).log1p()
    return frame.sort("date").with_columns(
        (log_factor.rolling_sum(window_size=window).exp().sub(1) * 100).alias("accumulated")
    )


def compute_period_stats(frame: pl.DataFrame) -> dict[str, float]:
    """Primeiro, último, média, mínimo, máximo e contagem de ``value``."""
    return (
        frame.sort("date")
        .select(
            pl.col("value").first().alias("first"),
            pl.col("value").last().alias("last"),
            pl.col("value").mean().alias("mean"),
            pl.col("value").min().alias("min"),
            pl.col("value").max().alias("max"),
            pl.len().alias("n"),
        )
        .row(0, named=True)
    )


def compute_change_points(frame: pl.DataFrame) -> pl.DataFrame:
    """Mantém a primeira observação e cada data em que o valor mudou."""
    return frame.sort("date").filter(
        pl.col("value").ne_missing(pl.col("value").shift(1)) | (pl.int_range(pl.len()) == 0)
    )


def compute_focus_errors(realized: pl.DataFrame, expectations: pl.DataFrame) -> pl.DataFrame:
    """Calcula o erro (realizado − mediana) do Focus por mês de referência.

    Usa a última coleta até o último dia do mês de referência, anterior à divulgação do
    IPCA daquele mês.

    Parameters
    ----------
    realized : pl.DataFrame
        ``date`` (primeiro dia do mês) e ``value``.
    expectations : pl.DataFrame
        ``month`` (primeiro dia do mês), ``survey_date`` e ``median``.

    Returns
    -------
    pl.DataFrame
        ``month``, ``survey_date``, ``median``, ``realized`` e ``error`` (p.p.).

    Raises
    ------
    NoDataError
        Se nenhum mês tiver expectativa e realizado.
    """
    result = (
        expectations.filter(pl.col("survey_date") <= pl.col("month").dt.month_end())
        .sort("survey_date")
        .group_by("month")
        .last()
        .join(realized.rename({"date": "month", "value": "realized"}), on="month")
        .with_columns((pl.col("realized") - pl.col("median")).alias("error"))
        .select("month", "survey_date", "median", "realized", "error")
        .sort("month")
    )
    if result.is_empty():
        raise NoDataError("Sem meses com expectativa e IPCA realizado")
    return result
