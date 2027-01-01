"""Limites por execução, aplicados antes de cada chamada ao modelo."""

from typing import Any

from agno.models.base import Model

from config.settings import LimitSettings, PricingSettings
from exceptions import BudgetExceededError
from observability.tracing import tracer
from schemas.results import Usage


class RunBudget:
    """Contabiliza chamadas, tokens e custo de uma execução.

    Parameters
    ----------
    limits : LimitSettings
        Máximos de chamadas, tokens e custo.
    pricing : PricingSettings
        Preço por milhão de tokens de cada modelo.
    model_id : str
        Modelo usado na execução.
    """

    def __init__(self, limits: LimitSettings, pricing: PricingSettings, model_id: str) -> None:
        """Inicia a contabilidade zerada; o custo fica ``None`` se o modelo não tiver preço."""
        self._limits = limits
        self._pricing = pricing
        self._model_id = model_id
        self.usage = Usage(cost_usd=0.0 if model_id in pricing.per_million_tokens else None)
        self.exceeded_reason: str | None = None

    def check(self) -> None:
        """Impede a próxima chamada se algum limite já foi atingido.

        Raises
        ------
        BudgetExceededError
            Com o nome do limite atingido.
        """
        usage, limits = self.usage, self._limits
        reason = None
        if usage.model_calls >= limits.max_model_calls:
            reason = "limite de chamadas ao modelo"
        elif usage.input_tokens + usage.output_tokens >= limits.max_total_tokens:
            reason = "limite de tokens"
        elif usage.cost_usd is not None and usage.cost_usd > limits.max_cost_usd:
            reason = "limite de custo"
        if reason:
            self.exceeded_reason = reason
            raise BudgetExceededError(reason)

    def record(self, input_tokens: int, output_tokens: int) -> None:
        """Soma o consumo de uma chamada; modelo sem preço fica com custo ``None``."""
        self.usage.model_calls += 1
        self.usage.input_tokens += input_tokens
        self.usage.output_tokens += output_tokens
        price = self._pricing.per_million_tokens.get(self._model_id)
        if price and self.usage.cost_usd is not None:
            self.usage.cost_usd += (input_tokens * price[0] + output_tokens * price[1]) / 1e6


def guard_model(model: Model, budget: RunBudget, prompt_sha256: str) -> Model:
    """Envolve ``model.invoke`` com o controle de limites e um span por chamada."""
    original = model.invoke

    def invoke(*args: Any, **kwargs: Any) -> Any:
        """Chama o modelo somente dentro dos limites e registra o consumo em um span.

        Parameters
        ----------
        *args : Any
            Argumentos posicionais repassados a ``model.invoke``.
        **kwargs : Any
            Argumentos nomeados repassados a ``model.invoke``.

        Returns
        -------
        Any
            Resposta original do modelo, sem alterações.

        Raises
        ------
        BudgetExceededError
            Se algum limite já tiver sido atingido; o modelo não é chamado.
        """
        budget.check()
        with tracer.start_as_current_span("llm.generate") as span:
            response = original(*args, **kwargs)
            usage = response.response_usage
            input_tokens = (usage.input_tokens or 0) if usage else 0
            output_tokens = (usage.output_tokens or 0) if usage else 0
            budget.record(input_tokens, output_tokens)
            span.set_attributes(
                {
                    "gen_ai.request.model": model.id,
                    "gen_ai.usage.input_tokens": input_tokens,
                    "gen_ai.usage.output_tokens": output_tokens,
                    "app.prompt.sha256": prompt_sha256,
                }
            )
            return response

    model.invoke = invoke  # type: ignore[method-assign]
    return model
