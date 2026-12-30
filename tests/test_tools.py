import pytest

from schemas.results import ToolResult
from tools.economic_tools import EconomicTools


def parse(raw: str) -> ToolResult:
    return ToolResult.model_validate_json(raw)


def test_selic_returns_value_and_metadata(tools: EconomicTools) -> None:
    result = parse(tools.get_selic_target("2024-01-01", "2024-03-31"))
    assert result.status == "ok"
    assert result.values["last"] == 10.5
    assert result.sources[0].series_code == 432


def test_usd_rows_are_truncated_but_stats_use_full_period(tools: EconomicTools) -> None:
    result = parse(tools.get_usd_exchange_rate("2024-01-01", "2024-01-31"))
    assert result.truncated
    assert len(result.data) == 5
    assert result.values["n"] == 31


def test_ipca_accumulated_12_months(tools: EconomicTools) -> None:
    result = parse(tools.calculate_ipca_accumulated("2024-12"))
    assert result.values["accumulated_pct"] == pytest.approx((1.005**12 - 1) * 100, abs=1e-4)


def test_compare_periods_reports_difference(tools: EconomicTools) -> None:
    result = parse(
        tools.compare_periods("cambio", "2023-01-01", "2023-01-31", "2024-01-01", "2024-01-31")
    )
    assert result.values["difference"] == 0


def test_focus_expectations_and_error(tools: EconomicTools) -> None:
    assert parse(tools.get_focus_expectations("ipca", "2024-03")).values["median"] == 0.4
    error = parse(tools.calculate_focus_error("2024-01", "2024-03"))
    assert error.values["mean_absolute_error_pp"] == pytest.approx(0.1)


@pytest.mark.parametrize(
    ("call", "status"),
    [
        (("2035-01-01", "2035-02-01"), "sem_dados"),
        (("1990-01-01", "1990-02-01"), "sem_dados"),
        (("ontem", "hoje"), "erro"),
    ],
)
def test_bad_periods_never_raise(tools: EconomicTools, call: tuple[str, str], status: str) -> None:
    assert parse(tools.get_selic_target(*call)).status == status


def test_unknown_focus_indicator_is_rejected(tools: EconomicTools) -> None:
    assert parse(tools.get_focus_expectations("pib", "2024")).status == "erro"
