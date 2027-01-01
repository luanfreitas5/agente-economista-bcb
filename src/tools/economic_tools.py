"""Ferramentas tipadas e determinísticas expostas ao Agno.

As docstrings dos métodos públicos são lidas pelo modelo como descrição das ferramentas.
Nenhuma ferramenta levanta exceção: falhas viram ``status`` ``sem_dados`` ou ``erro``.
"""

import logging
import re
from collections.abc import Callable
from datetime import date
from typing import Any, cast

import polars as pl

from analysis.calculations import (
    accumulate_rates,
    calculate_accumulated_window,
    compute_change_points,
    compute_focus_errors,
    compute_period_stats,
    filter_period,
    shift_months,
)
from data.repository import BcbRepository
from data.sources import IPCA, SELIC, USD, SeriesInfo
from exceptions import DataSourceError, NoDataError
from observability.tracing import tracer
from schemas.results import SourceRef, ToolResult

logger = logging.getLogger(__name__)

SERIES_BY_NAME = {"selic": SELIC, "ipca": IPCA, "cambio": USD}
FOCUS_INDICATORS = {"ipca": "IPCA", "selic": "Selic", "cambio": "Câmbio"}
MAX_FOCUS_MONTHS = 24


MAX_MONTHS = 120


def parse_month(text: str) -> date:
    """Converte ``AAAA-MM`` no primeiro dia do mês."""
    if not re.fullmatch(r"\d{4}-\d{2}", text):
        raise ValueError(f"Mês inválido: {text}. Use AAAA-MM.")
    return date.fromisoformat(f"{text}-01")


def build_source(series: SeriesInfo, start: date, end: date) -> SourceRef:
    """Monta os metadados de fonte de uma série do SGS."""
    return SourceRef(
        source="BCB/SGS",
        series=series.name,
        series_code=series.code,
        unit=series.unit,
        period_start=start.isoformat(),
        period_end=end.isoformat(),
    )


class EconomicTools:
    """Ferramentas de uma execução, com registro dos resultados produzidos.

    Parameters
    ----------
    repository : BcbRepository
        Acesso aos dados.
    max_rows : int
        Máximo de linhas devolvidas ao modelo (os cálculos usam o período inteiro).
    today : date, optional
        Data de referência, by default hoje.
    """

    def __init__(self, repository: BcbRepository, max_rows: int, today: date | None = None) -> None:
        """Inicia a execução sem resultados registrados."""
        self._repository = repository
        self._max_rows = max_rows
        self._today = today or date.today()
        self.results: list[ToolResult] = []

    def list_tools(self) -> list[Callable[..., str]]:
        """Allowlist de ferramentas entregue ao agente."""
        return [
            self.get_selic_target,
            self.get_ipca_monthly,
            self.get_usd_exchange_rate,
            self.get_focus_expectations,
            self.calculate_ipca_accumulated,
            self.compare_periods,
            self.calculate_focus_error,
        ]

    # ------------------------------------------------------------------ ferramentas

    def get_selic_target(self, start_date: str, end_date: str) -> str:
        """Consulta a meta Selic (SGS 432) no período.

        Parameters
        ----------
        start_date : str
            Data inicial AAAA-MM-DD.
        end_date : str
            Data final AAAA-MM-DD. Para o valor atual, use os últimos 90 dias.

        Returns
        -------
        str
            JSON com meta inicial, final, mínima, máxima, mudanças e fonte.
        """

        def build() -> ToolResult:
            """Carrega a meta Selic e resume o período e suas mudanças.

            Returns
            -------
            ToolResult
                Resultado com os valores calculados e as fontes.

            Raises
            ------
            NoDataError
                Se não houver dados no período.
            ValueError
                Se uma data não estiver em AAAA-MM-DD.
            DataSourceError
                Se a fonte falhar ou os dados violarem o contrato.
            """
            start, end = self._parse_range(start_date, end_date)
            frame = self._repository.load_series(SELIC, start, end)
            return self._series_result(
                "get_selic_target", SELIC, frame, compute_change_points(frame), start, end
            )

        return self._execute("get_selic_target", build)

    def get_ipca_monthly(self, start_month: str, end_month: str) -> str:
        """Consulta o IPCA mensal (SGS 433) e o acumulado no período.

        Parameters
        ----------
        start_month : str
            Mês inicial AAAA-MM.
        end_month : str
            Mês final AAAA-MM.

        Returns
        -------
        str
            JSON com os valores mensais, o acumulado do período e a fonte.
        """

        def build() -> ToolResult:
            """Carrega o IPCA mensal e acrescenta o acumulado do período.

            Returns
            -------
            ToolResult
                Resultado com os valores calculados e as fontes.

            Raises
            ------
            NoDataError
                Se não houver dados no período.
            ValueError
                Se um mês não estiver em AAAA-MM.
            DataSourceError
                Se a fonte falhar ou os dados violarem o contrato.
            """
            start, end = parse_month(start_month), parse_month(end_month)
            frame = self._repository.load_series(IPCA, start, end)
            result = self._series_result("get_ipca_monthly", IPCA, frame, frame, start, end)
            result.values["accumulated_pct"] = round(accumulate_rates(frame["value"]), 4)
            return result

        return self._execute("get_ipca_monthly", build)

    def get_usd_exchange_rate(self, start_date: str, end_date: str) -> str:
        """Consulta o dólar de venda (SGS 1) no período.

        Parameters
        ----------
        start_date : str
            Data inicial AAAA-MM-DD.
        end_date : str
            Data final AAAA-MM-DD.

        Returns
        -------
        str
            JSON com primeira, última, média, mínima, máxima, variação e fonte.
        """

        def build() -> ToolResult:
            """Carrega o câmbio e acrescenta a variação entre o primeiro e o último valor.

            Returns
            -------
            ToolResult
                Resultado com os valores calculados e as fontes.

            Raises
            ------
            NoDataError
                Se não houver dados no período.
            ValueError
                Se uma data não estiver em AAAA-MM-DD.
            DataSourceError
                Se a fonte falhar ou os dados violarem o contrato.
            """
            start, end = self._parse_range(start_date, end_date)
            frame = self._repository.load_series(USD, start, end)
            result = self._series_result("get_usd_exchange_rate", USD, frame, frame, start, end)
            change = (result.values["last"] / result.values["first"] - 1) * 100  # type: ignore[operator]
            result.values["change_pct"] = round(change, 4)
            return result

        return self._execute("get_usd_exchange_rate", build)

    def get_focus_expectations(self, indicator: str, reference: str, as_of_date: str = "") -> str:
        """Consulta expectativas de mercado do relatório Focus.

        Parameters
        ----------
        indicator : str
            "ipca", "selic" (só anual) ou "cambio".
        reference : str
            Mês AAAA-MM ou ano AAAA a que a expectativa se refere.
        as_of_date : str, optional
            Usa a última coleta até esta data AAAA-MM-DD; vazio usa a mais recente.

        Returns
        -------
        str
            JSON com mediana, média, desvio, data da coleta e fonte.
        """

        def build() -> ToolResult:
            """Seleciona a coleta Focus mais recente, respeitando ``as_of_date``.

            Returns
            -------
            ToolResult
                Resultado com os valores calculados e as fontes.

            Raises
            ------
            NoDataError
                Se não houver coleta até ``as_of_date`` ou para a referência.
            ValueError
                Se o indicador, a referência ou a data forem inválidos.
            DataSourceError
                Se a fonte falhar ou os dados violarem o contrato.
            """
            key = indicator.strip().lower()
            if key not in FOCUS_INDICATORS:
                raise ValueError("Indicador deve ser ipca, selic ou cambio.")
            if re.fullmatch(r"\d{4}", reference):
                frequency, api_reference = "anual", reference
            else:
                frequency, api_reference = "mensal", f"{parse_month(reference):%m/%Y}"
            frame = self._repository.load_focus(FOCUS_INDICATORS[key], frequency, api_reference)
            if as_of_date:
                frame = frame.filter(pl.col("survey_date") <= date.fromisoformat(as_of_date))
            if frame.is_empty():
                raise NoDataError(f"Sem coleta Focus até {as_of_date}")
            row = frame.sort("survey_date").row(-1, named=True)
            values: dict[str, float | int | str] = {
                "median": row["median"],
                "survey_date": row["survey_date"].isoformat(),
                "reference": reference,
            }
            for name in ("mean", "std", "respondents"):
                if row[name] is not None:
                    values[name] = row[name]
            source = SourceRef(
                source="BCB/Focus (Sistema de Expectativas de Mercado)",
                series=f"Expectativa {frequency} de {FOCUS_INDICATORS[key]}",
                unit="R$/US$" if key == "cambio" else "%",
                period_start=values["survey_date"],  # type: ignore[arg-type]
                period_end=values["survey_date"],  # type: ignore[arg-type]
            )
            return ToolResult(
                tool="get_focus_expectations", status="ok", values=values, sources=[source]
            )

        return self._execute("get_focus_expectations", build)

    def calculate_ipca_accumulated(self, end_month: str = "", months: int = 12) -> str:
        """Calcula o IPCA acumulado em uma janela de meses (padrão: 12 meses).

        Parameters
        ----------
        end_month : str, optional
            Último mês AAAA-MM; vazio usa o último mês divulgado.
        months : int, optional
            Tamanho da janela, de 1 a 120.

        Returns
        -------
        str
            JSON com o acumulado em % e a fonte.
        """

        def build() -> ToolResult:
            """Acumula a janela de IPCA; sem ``end_month``, usa o último mês disponível.

            Returns
            -------
            ToolResult
                Resultado com os valores calculados e as fontes.

            Raises
            ------
            NoDataError
                Se faltar algum mês da janela.
            ValueError
                Se ``months`` ou ``end_month`` forem inválidos.
            DataSourceError
                Se a fonte falhar ou os dados violarem o contrato.
            """
            if not 1 <= months <= MAX_MONTHS:
                raise ValueError(f"months deve estar entre 1 e {MAX_MONTHS}.")
            if end_month:
                end = parse_month(end_month)
                frame = self._repository.load_series(IPCA, shift_months(end, 1 - months), end)
            else:
                current = self._today.replace(day=1)
                frame = self._repository.load_series(
                    IPCA, shift_months(current, -months - 3), current
                )
                end = cast(date, frame["date"].max())
            value = calculate_accumulated_window(frame, end, months)
            start = shift_months(end, 1 - months)
            return ToolResult(
                tool="calculate_ipca_accumulated",
                status="ok",
                values={
                    "accumulated_pct": round(value, 4),
                    "months": months,
                    "end_month": f"{end:%Y-%m}",
                },
                sources=[build_source(IPCA, start, end)],
            )

        return self._execute("calculate_ipca_accumulated", build)

    def compare_periods(
        self, indicator: str, first_start: str, first_end: str, second_start: str, second_end: str
    ) -> str:
        """Compara um indicador entre dois períodos.

        Parameters
        ----------
        indicator : str
            "selic", "ipca" ou "cambio".
        first_start, first_end : str
            Primeiro período, AAAA-MM-DD.
        second_start, second_end : str
            Segundo período, AAAA-MM-DD.

        Returns
        -------
        str
            JSON com o valor de cada período (IPCA: acumulado; demais: média e valor final)
            e a diferença do segundo em relação ao primeiro.
        """

        def build() -> ToolResult:
            """Resume os dois períodos e calcula a diferença do segundo para o primeiro.

            Returns
            -------
            ToolResult
                Resultado com os valores calculados e as fontes.

            Raises
            ------
            NoDataError
                Se um dos períodos não tiver dados.
            ValueError
                Se o indicador ou uma data forem inválidos.
            DataSourceError
                Se a fonte falhar ou os dados violarem o contrato.
            """
            key = indicator.strip().lower()
            if key not in SERIES_BY_NAME:
                raise ValueError("Indicador deve ser selic, ipca ou cambio.")
            series = SERIES_BY_NAME[key]
            values: dict[str, float | int | str] = {}
            sources = []
            for label, start_text, end_text in (
                ("first", first_start, first_end),
                ("second", second_start, second_end),
            ):
                start, end = self._parse_range(start_text, end_text)
                frame = filter_period(self._repository.load_series(series, start, end), start, end)
                if key == "ipca":
                    values[f"{label}_accumulated_pct"] = round(accumulate_rates(frame["value"]), 4)
                else:
                    stats = compute_period_stats(frame)
                    values[f"{label}_mean"] = round(stats["mean"], 4)
                    values[f"{label}_last"] = stats["last"]
                sources.append(build_source(series, start, end))
            metric = "accumulated_pct" if key == "ipca" else "mean"
            first, second = float(values[f"first_{metric}"]), float(values[f"second_{metric}"])
            values["difference"] = round(second - first, 4)
            values["difference_unit"] = "R$" if key == "cambio" else "p.p."
            if key == "cambio":
                values["change_pct"] = round((second / first - 1) * 100, 4)
            return ToolResult(tool="compare_periods", status="ok", values=values, sources=sources)

        return self._execute("compare_periods", build)

    def calculate_focus_error(self, start_month: str, end_month: str) -> str:
        """Calcula o erro do Focus para o IPCA mensal (realizado menos mediana).

        Parameters
        ----------
        start_month : str
            Mês inicial AAAA-MM.
        end_month : str
            Mês final AAAA-MM (no máximo 24 meses).

        Returns
        -------
        str
            JSON com erro por mês, erro médio, erro absoluto médio e fontes.
        """

        def build() -> ToolResult:
            """Cruza o IPCA realizado com a última expectativa Focus de cada mês.

            Returns
            -------
            ToolResult
                Resultado com os valores calculados e as fontes.

            Raises
            ------
            NoDataError
                Se nenhum mês tiver realizado e expectativa.
            ValueError
                Se um mês for inválido ou o intervalo exceder o máximo.
            DataSourceError
                Se a fonte falhar ou os dados violarem o contrato.
            """
            start, end = parse_month(start_month), parse_month(end_month)
            months = []
            month = start
            while month <= end and len(months) <= MAX_FOCUS_MONTHS:
                months.append(month)
                month = shift_months(month, 1)
            if not months or len(months) > MAX_FOCUS_MONTHS:
                raise ValueError(f"Informe de 1 a {MAX_FOCUS_MONTHS} meses.")
            realized = self._repository.load_series(IPCA, start, end)
            available = set(realized["date"].to_list())
            expectations = []
            for month in months:
                if month in available:
                    frame = self._repository.load_focus("IPCA", "mensal", f"{month:%m/%Y}")
                    expectations.append(
                        frame.select(pl.lit(month).alias("month"), "survey_date", "median")
                    )
            if not expectations:
                raise NoDataError("Sem IPCA realizado no período")
            errors = compute_focus_errors(realized, pl.concat(expectations))
            rows = errors.with_columns(pl.col("error").round(4)).to_dicts()
            return ToolResult(
                tool="calculate_focus_error",
                status="ok",
                values={
                    "mean_error_pp": round(errors["error"].mean(), 4),  # type: ignore[arg-type]
                    "mean_absolute_error_pp": round(errors["error"].abs().mean(), 4),  # type: ignore[arg-type]
                    "n_months": errors.height,
                },
                data=self._serialize_rows(rows),
                truncated=len(rows) > self._max_rows,
                sources=[
                    build_source(IPCA, start, end),
                    SourceRef(
                        source="BCB/Focus (Sistema de Expectativas de Mercado)",
                        series="Expectativa mensal de IPCA",
                        unit="% no mês",
                        period_start=start.isoformat(),
                        period_end=end.isoformat(),
                    ),
                ],
            )

        return self._execute("calculate_focus_error", build)

    # ---------------------------------------------------------------------- apoio

    def _parse_range(self, start_text: str, end_text: str) -> tuple[date, date]:
        """Converte as datas do período, limitando o fim à data de referência.

        Parameters
        ----------
        start_text : str
            Data inicial AAAA-MM-DD.
        end_text : str
            Data final AAAA-MM-DD; datas futuras são trocadas pela data de referência.

        Returns
        -------
        tuple[date, date]
            Início e fim do período.

        Raises
        ------
        ValueError
            Se uma data não estiver no formato ISO.
        NoDataError
            Se o início for posterior ao fim já limitado.
        """
        start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
        # A meta Selic é publicada até a próxima reunião do Copom: não devolver datas futuras.
        end = min(end, self._today)
        if start > end:
            raise NoDataError(f"Período sem dados: {start_text} a {end_text}")
        return start, end

    def _serialize_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Prepara as linhas para JSON, mantendo apenas as últimas ``max_rows``.

        Parameters
        ----------
        rows : list[dict[str, Any]]
            Linhas em ordem cronológica.

        Returns
        -------
        list[dict[str, Any]]
            Cópias das linhas finais, com datas em texto ISO.
        """
        return [
            {k: v.isoformat() if isinstance(v, date) else v for k, v in row.items()}
            for row in rows[-self._max_rows :]
        ]

    def _series_result(
        self,
        tool: str,
        series: SeriesInfo,
        frame: pl.DataFrame,
        rows: pl.DataFrame,
        start: date,
        end: date,
    ) -> ToolResult:
        """Monta o resultado de uma série com estatísticas, linhas e fonte.

        Parameters
        ----------
        tool : str
            Nome da ferramenta.
        series : SeriesInfo
            Série do SGS consultada.
        frame : pl.DataFrame
            Dados completos, base das estatísticas e das datas extremas.
        rows : pl.DataFrame
            Linhas devolvidas ao modelo, truncadas em ``max_rows``.
        start : date
            Início do período solicitado.
        end : date
            Fim do período solicitado.

        Returns
        -------
        ToolResult
            Resultado ``ok``; ``truncated`` indica que houve corte de linhas.

        Raises
        ------
        NoDataError
            Se ``frame`` estiver vazio.
        """
        stats = compute_period_stats(frame)
        values: dict[str, float | int | str] = {k: round(v, 4) for k, v in stats.items()}
        values["first_date"] = frame["date"].min().isoformat()  # type: ignore[union-attr]
        values["last_date"] = frame["date"].max().isoformat()  # type: ignore[union-attr]
        return ToolResult(
            tool=tool,
            status="ok",
            values=values,
            data=self._serialize_rows(rows.to_dicts()),
            truncated=rows.height > self._max_rows,
            sources=[build_source(series, start, end)],
        )

    def _execute(self, name: str, build: Callable[[], ToolResult]) -> str:
        """Executa uma ferramenta, convertendo falhas esperadas em resultado para o modelo.

        Todo resultado, inclusive de erro, é registrado em ``self.results`` e em um span.

        Parameters
        ----------
        name : str
            Nome da ferramenta.
        build : Callable[[], ToolResult]
            Função que produz o resultado.

        Returns
        -------
        str
            ``ToolResult`` serializado em JSON, com status ``ok``, ``sem_dados`` ou ``erro``.
        """
        with tracer.start_as_current_span(f"tool.{name}") as span:
            try:
                result = build()
            except NoDataError as exc:
                result = ToolResult(tool=name, status="sem_dados", message=str(exc))
            except ValueError as exc:
                result = ToolResult(tool=name, status="erro", message=f"Argumento inválido: {exc}")
            except (DataSourceError, pl.exceptions.PolarsError, OSError):
                logger.exception("Falha na ferramenta %s", name)
                result = ToolResult(tool=name, status="erro", message="Fonte indisponível")
            span.set_attribute("app.tool.status", result.status)
            logger.info("Ferramenta %s: %s", name, result.status, extra={"tool": name})
            self.results.append(result)
            return result.model_dump_json()
