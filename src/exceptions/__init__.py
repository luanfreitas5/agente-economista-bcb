"""Hierarquia de exceções do projeto."""


class AgentError(Exception):
    """Exceção base do projeto."""


class DataSourceError(AgentError):
    """Falha ao consultar ou interpretar uma fonte de dados."""


class NoDataError(AgentError):
    """Não há dado para a consulta solicitada."""


class BudgetExceededError(AgentError):
    """Limite de chamadas, tokens ou custo da execução foi atingido."""


class PromptLockError(AgentError):
    """Prompt ausente do lock ou alterado após o registro."""
