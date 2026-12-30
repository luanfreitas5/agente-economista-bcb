"""Configuração validada. Precedência: argumentos explícitos > ambiente > YAML > padrões.

O ``.env`` é carregado para o ambiente pelo ponto de entrada (``load_dotenv``), para que as
variáveis ``OTEL_*`` e ``OLLAMA_API_KEY`` também cheguem às bibliotecas que as leem.
"""

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

ROOT = Path(__file__).resolve().parents[2]


class StrictModel(BaseModel):
    """Modelo base que rejeita chaves desconhecidas."""

    model_config = ConfigDict(extra="forbid")


class PathSettings(StrictModel):
    """Diretórios do projeto, relativos à raiz quando não absolutos."""

    data_dir: Path = Path("data")
    logs_dir: Path = Path("logs")
    prompts_dir: Path = Path("prompts")
    evals_dir: Path = Path("evals")
    reports_dir: Path = Path("reports")

    def resolve(self, name: str) -> Path:
        """Retorna o caminho absoluto do diretório ``name``."""
        path: Path = getattr(self, name)
        return path if path.is_absolute() else ROOT / path


class HttpSettings(StrictModel):
    """Política de rede: timeout, tentativas e intervalo entre requisições."""

    timeout_s: float = Field(default=30, gt=0)
    connect_timeout_s: float = Field(default=10, gt=0)
    max_attempts: int = Field(default=4, ge=1, le=10)
    base_delay_s: float = Field(default=1.0, ge=0)
    min_interval_s: float = Field(default=0.3, ge=0)


class DataSettings(StrictModel):
    """Cache e tamanho máximo das séries devolvidas ao modelo."""

    cache_ttl_hours: float = Field(default=12, ge=0)
    max_rows: int = Field(default=36, ge=1, le=500)


class LlmSettings(StrictModel):
    """Provedor e parâmetros do modelo."""

    provider: Literal["ollama"] = "ollama"
    model: str = "llama3.1:8b"
    host: str = "http://localhost:11434"
    temperature: float = Field(default=0.0, ge=0, le=2)
    seed: int = 42
    num_ctx: int = Field(default=8192, gt=0)
    timeout_s: float = Field(default=120, gt=0)
    max_retries: int = Field(default=2, ge=0, le=5)


class LimitSettings(StrictModel):
    """Limites por execução."""

    max_tool_calls: int = Field(default=6, ge=1)
    max_model_calls: int = Field(default=8, ge=1)
    max_total_tokens: int = Field(default=40_000, gt=0)
    max_output_tokens: int = Field(default=800, gt=0)
    max_cost_usd: float = Field(default=0.05, ge=0)
    max_question_chars: int = Field(default=1000, gt=0)
    history_runs: int = Field(default=5, ge=0)


class PricingSettings(StrictModel):
    """Tabela de preços versionada (USD por 1M de tokens)."""

    version: str = "não informada"
    verified: bool = False
    per_million_tokens: dict[str, tuple[float, float]] = Field(default_factory=dict)


class ObservabilitySettings(StrictModel):
    """Logs e traces."""

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    trace_enabled: bool = True
    capture_content: bool = False


class Settings(BaseSettings):
    """Configuração global, carregada de ``configs/*.yaml`` e variáveis ``AEB_*``."""

    model_config = SettingsConfigDict(env_prefix="AEB_", env_nested_delimiter="__", extra="forbid")

    prompt_id: str = "system/v1"
    paths: PathSettings = PathSettings()
    http: HttpSettings = HttpSettings()
    data: DataSettings = DataSettings()
    llm: LlmSettings = LlmSettings()
    limits: LimitSettings = LimitSettings()
    pricing: PricingSettings = PricingSettings()
    observability: ObservabilitySettings = ObservabilitySettings()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Define a precedência: a primeira fonte vence."""
        yaml_files = [ROOT / "configs" / "config.yaml", ROOT / "configs" / "llm.yaml"]
        return (
            init_settings,
            env_settings,
            YamlConfigSettingsSource(settings_cls, yaml_file=yaml_files),
        )


def load_settings(**overrides: Any) -> Settings:
    """Carrega e valida toda a configuração.

    Parameters
    ----------
    **overrides : Any
        Valores que têm precedência sobre ambiente e YAML.

    Returns
    -------
    Settings
        Configuração validada.

    Examples
    --------
    >>> load_settings().llm.provider
    'ollama'
    """
    return Settings(**overrides)
