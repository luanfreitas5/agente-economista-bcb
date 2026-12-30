from datetime import date

import polars as pl
import pytest
from hypothesis import given
from hypothesis import strategies as st

from analysis.calculations import (
    accumulate_rates,
    calculate_accumulated_window,
    compute_change_points,
    compute_focus_errors,
    shift_months,
)
from exceptions import NoDataError

pytestmark = pytest.mark.smoke


def test_accumulate_rates_compounds() -> None:
    assert accumulate_rates(pl.Series([10.0, 10.0])) == pytest.approx(21.0)


@given(st.lists(st.floats(-5, 5), min_size=1, max_size=24))
def test_accumulate_rates_does_not_depend_on_order(rates: list[float]) -> None:
    forward = accumulate_rates(pl.Series(rates))
    assert forward == pytest.approx(accumulate_rates(pl.Series(rates[::-1])), abs=1e-9)


@given(st.integers(-600, 600))
def test_shift_months_is_reversible(offset: int) -> None:
    month = date(2024, 5, 1)
    assert shift_months(shift_months(month, offset), -offset) == month


def test_window_requires_every_month() -> None:
    frame = pl.DataFrame({"date": [date(2024, 1, 1), date(2024, 3, 1)], "value": [1.0, 1.0]})
    with pytest.raises(NoDataError):
        calculate_accumulated_window(frame, date(2024, 3, 1), window=3)


def test_change_points_keep_first_and_changes() -> None:
    days = [date(2024, 1, d) for d in range(1, 5)]
    frame = pl.DataFrame({"date": days, "value": [10.0, 10.0, 11.0, 11.0]})
    assert compute_change_points(frame)["date"].to_list() == [days[0], days[2]]


def test_focus_error_ignores_surveys_after_reference_month() -> None:
    month = date(2024, 1, 1)
    realized = pl.DataFrame({"date": [month], "value": [0.5]})
    expectations = pl.DataFrame(
        {
            "month": [month, month],
            "survey_date": [date(2024, 1, 20), date(2024, 2, 5)],
            "median": [0.3, 0.5],
        }
    )
    result = compute_focus_errors(realized, expectations)
    assert result["error"].item() == pytest.approx(0.2)
