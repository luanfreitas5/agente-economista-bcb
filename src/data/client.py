"""Cliente HTTP com timeout, limite de taxa e retry com backoff."""

import logging
import random
import time

import httpx

from config.settings import HttpSettings
from exceptions import DataSourceError

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class HttpFetcher:
    """Faz requisições GET respeitando a política de rede.

    Parameters
    ----------
    settings : HttpSettings
        Timeouts, tentativas e intervalo mínimo.
    transport : httpx.BaseTransport, optional
        Transporte alternativo (usado nos testes com ``httpx.MockTransport``).
    """

    def __init__(
        self, settings: HttpSettings, transport: httpx.BaseTransport | None = None
    ) -> None:
        """Cria o cliente HTTP com os timeouts configurados e identificação do projeto."""
        self._settings = settings
        self._client = httpx.Client(
            timeout=httpx.Timeout(settings.timeout_s, connect=settings.connect_timeout_s),
            headers={"User-Agent": "agente-economista-bcb"},
            transport=transport,
        )
        self._last_call = 0.0

    def fetch(self, url: str) -> bytes:
        """Retorna o corpo da resposta; 404 vira lista vazia (período sem dados no SGS).

        Parameters
        ----------
        url : str
            URL completa, já codificada.

        Returns
        -------
        bytes
            Corpo exatamente como recebido.

        Raises
        ------
        DataSourceError
            Em erro 4xx definitivo ou após esgotar as tentativas.
        """
        settings = self._settings
        reason = ""
        for attempt in range(1, settings.max_attempts + 1):
            time.sleep(max(0.0, settings.min_interval_s - (time.monotonic() - self._last_call)))
            self._last_call = time.monotonic()
            retry_after = None
            try:
                response = self._client.get(url)
            except httpx.TransportError as exc:
                reason = type(exc).__name__
            else:
                if response.status_code == httpx.codes.NOT_FOUND:
                    return b"[]"
                if response.status_code not in RETRYABLE_STATUS:
                    if response.is_error:
                        raise DataSourceError(f"HTTP {response.status_code} em {url}")
                    return response.content
                reason = f"HTTP {response.status_code}"
                retry_after = response.headers.get("Retry-After")
            if attempt < settings.max_attempts:
                delay = self._compute_delay(attempt, retry_after)
                logger.warning("%s; tentativa %d, aguardando %.1fs", reason, attempt, delay)
                time.sleep(delay)
        raise DataSourceError(f"Falha persistente ({reason}) em {url}")

    def _compute_delay(self, attempt: int, retry_after: str | None) -> float:
        """Backoff exponencial (ou ``Retry-After``, se numérico) com jitter."""
        base = self._settings.base_delay_s
        delay = base * 2 ** (attempt - 1)
        if retry_after and retry_after.isdigit():
            delay = float(retry_after)
        return delay + random.uniform(0, base)  # noqa: S311  # nosec B311
