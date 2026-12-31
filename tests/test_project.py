"""Testes de configuração, prompts versionados e interface."""

from pathlib import Path

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from agent.prompts import load_prompt
from config.settings import ROOT, Settings, load_settings
from exceptions import PromptLockError


def test_unknown_setting_is_rejected() -> None:
    with pytest.raises(ValidationError):
        load_settings(limits={"max_tool_cals": 3})


def test_environment_overrides_yaml(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEB_LLM__MODEL", "outro-modelo")
    assert load_settings().llm.model == "outro-modelo"


def test_committed_prompt_matches_lock() -> None:
    """Falha até `release-prompt system/v1` ser executado e o lock ser versionado."""
    settings = load_settings()
    load_prompt(ROOT / "prompts", settings.prompt_id)


def test_edited_prompt_is_rejected(settings: Settings) -> None:
    path: Path = settings.paths.resolve("prompts_dir") / "system" / "v1.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("curta", "longa"), encoding="utf-8")
    with pytest.raises(PromptLockError):
        load_prompt(settings.paths.resolve("prompts_dir"), "system/v1")


def test_app_renders_without_errors() -> None:
    app = AppTest.from_file("../app/streamlit_app.py", default_timeout=60).run()
    assert not app.exception
