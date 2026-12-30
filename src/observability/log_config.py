"""Logs: console legível com rich e arquivo estruturado em JSON Lines."""

import json
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from rich.logging import RichHandler

EXTRA_FIELDS = ("tool", "session_id", "status")


class JsonFormatter(logging.Formatter):
    """Formata cada registro como um objeto JSON."""

    def format(self, record: logging.LogRecord) -> str:
        """Serializa o registro, incluindo campos extras conhecidos."""
        payload = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        payload.update({k: getattr(record, k) for k in EXTRA_FIELDS if hasattr(record, k)})
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(logs_dir: Path, level: str = "INFO") -> None:
    """Configura o logger raiz; chame apenas no ponto de entrada.

    Parameters
    ----------
    logs_dir : Path
        Diretório dos arquivos de log (rotação diária).
    level : str, optional
        Nível mínimo, by default "INFO".
    """
    logs_dir.mkdir(parents=True, exist_ok=True)
    console = RichHandler(rich_tracebacks=True)
    file_handler = TimedRotatingFileHandler(
        logs_dir / "app.log", when="midnight", backupCount=14, encoding="utf-8"
    )
    file_handler.setFormatter(JsonFormatter())
    logging.basicConfig(
        level=level, format="%(message)s", handlers=[console, file_handler], force=True
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
