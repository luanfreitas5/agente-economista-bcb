"""Fixtures compartilhadas; nenhum teste acessa a rede ou um LLM real."""

import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
import pytest
from agno.models.response import ModelResponse

from agent.prompts import release_prompt
from agent.service import AgentService
from config.settings import ROOT, Settings, load_settings
from data.client import HttpFetcher
from data.repository import BcbRepository
from fakes import ScriptedModel, answer_fake_bcb
from tools.economic_tools import EconomicTools

TODAY = date(2024, 12, 31)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    prompts_dir = tmp_path / "prompts"
    shutil.copytree(ROOT / "prompts", prompts_dir)
    (prompts_dir / "prompts.lock.json").write_text("{}", encoding="utf-8")
    release_prompt(prompts_dir, "system/v1")
    return load_settings(
        paths={"data_dir": tmp_path / "data", "prompts_dir": prompts_dir},
        http={"base_delay_s": 0, "min_interval_s": 0},
    )


@pytest.fixture
def repository(settings: Settings) -> BcbRepository:
    fetcher = HttpFetcher(settings.http, transport=httpx.MockTransport(answer_fake_bcb))
    return BcbRepository(settings, fetcher)


@pytest.fixture
def tools(repository: BcbRepository) -> EconomicTools:
    return EconomicTools(repository, max_rows=5, today=TODAY)


@pytest.fixture
def build_service(
    settings: Settings, repository: BcbRepository
) -> Callable[[list[ModelResponse]], AgentService]:
    def build(script: list[ModelResponse]) -> AgentService:
        # A mesma lista é consumida ao longo de várias perguntas da sessão.
        return AgentService(
            settings,
            repository,
            model_factory=lambda: ScriptedModel(id="scripted", script=script),
            today=TODAY,
        )

    return build
