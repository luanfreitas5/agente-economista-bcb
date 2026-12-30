"""Fábrica de modelos por provedor (``AEB_LLM__PROVIDER``).

Para adicionar um provedor: inclua o valor no ``Literal`` de ``LlmSettings.provider`` e
registre uma função aqui.
"""

from collections.abc import Callable

from agno.models.base import Model
from agno.models.ollama import Ollama

from config.settings import Settings


def build_ollama(settings: Settings) -> Model:
    """Cria o modelo Ollama com timeout, retries e limite de tokens de saída."""
    llm = settings.llm
    return Ollama(
        id=llm.model,
        host=llm.host,
        timeout=llm.timeout_s,
        retries=llm.max_retries,
        exponential_backoff=True,
        options={
            "temperature": llm.temperature,
            "seed": llm.seed,
            "num_ctx": llm.num_ctx,
            "num_predict": settings.limits.max_output_tokens,
        },
    )


PROVIDERS: dict[str, Callable[[Settings], Model]] = {"ollama": build_ollama}


def build_model(settings: Settings) -> Model:
    """Cria o modelo do provedor configurado."""
    return PROVIDERS[settings.llm.provider](settings)
