import itertools
from datetime import date

import httpx
import pytest

from config.settings import HttpSettings, Settings
from data.client import HttpFetcher
from data.pipeline import run_ingestion
from data.repository import BcbRepository
from data.sources import IPCA, parse_sgs, split_windows
from exceptions import DataSourceError

FAST = HttpSettings(base_delay_s=0, min_interval_s=0, max_attempts=3)


def test_fetch_retries_transient_errors() -> None:
    statuses = iter([503, 429, 200])
    fetcher = HttpFetcher(FAST, httpx.MockTransport(lambda _: httpx.Response(next(statuses))))
    assert fetcher.fetch("https://exemplo.test") == b""


def test_fetch_fails_fast_on_client_error() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(400)

    with pytest.raises(DataSourceError):
        HttpFetcher(FAST, httpx.MockTransport(handler)).fetch("https://exemplo.test")
    assert len(calls) == 1


def test_split_windows_covers_period_without_overlap() -> None:
    windows = split_windows(date(2000, 1, 1), date(2024, 12, 31))
    assert windows[0][0] == date(2000, 1, 1)
    assert windows[-1][1] == date(2024, 12, 31)
    assert all((b[0] - a[1]).days == 1 for a, b in itertools.pairwise(windows))


def test_parse_sgs_rejects_unexpected_payload() -> None:
    with pytest.raises(DataSourceError):
        parse_sgs(b'{"erro": "x"}')


def test_repeated_ingestion_reuses_bronze_snapshot(
    repository: BcbRepository, settings: Settings
) -> None:
    for _ in range(2):
        repository.load_series(IPCA, date(2024, 1, 1), date(2024, 3, 1))
    snapshots = list((settings.paths.resolve("data_dir") / "bronze").rglob("manifest.json"))
    assert len(snapshots) == 1


def test_ingestion_writes_monthly_panel(repository: BcbRepository) -> None:
    assert run_ingestion(repository, date(2023, 1, 1), date(2024, 12, 31)).exists()
