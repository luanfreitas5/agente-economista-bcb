"""Cache local em snapshots imutáveis na camada bronze."""

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

TIMESTAMP_FORMAT = "%Y-%m-%dT%H%M%S%fZ"
LICENSE = "ODbL (Portal de Dados Abertos do BCB; confirmar por conjunto)"
TERMS_URL = "https://dadosabertos.bcb.gov.br/"


class SnapshotStore:
    """Grava e reutiliza respostas brutas.

    A mesma URL dentro da validade do cache reaproveita o último snapshot (ingestão
    idempotente). Depois disso, um novo snapshot datado é criado; nada é sobrescrito.

    Parameters
    ----------
    bronze_dir : Path
        Raiz da camada bronze.
    ttl_hours : float
        Validade do cache em horas.
    """

    def __init__(self, bronze_dir: Path, ttl_hours: float) -> None:
        """Define a raiz e a validade do cache, sem criar nada em disco."""
        self._bronze_dir = bronze_dir
        self._ttl = timedelta(hours=ttl_hours)

    def _request_dir(self, source: str, url: str) -> Path:
        """Calcula a pasta dos snapshots de uma requisição.

        Parameters
        ----------
        source : str
            Nome da fonte de dados.
        url : str
            URL completa; o início do seu SHA-256 identifica a pasta.

        Returns
        -------
        Path
            Caminho dentro da camada bronze, que pode ainda não existir.
        """
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        return self._bronze_dir / source / key

    def load(self, source: str, url: str) -> bytes | None:
        """Retorna o snapshot válido e íntegro mais recente, ou ``None``."""
        snapshots = sorted(self._request_dir(source, url).glob("*Z"))
        if not snapshots:
            return None
        latest = snapshots[-1]
        manifest = json.loads((latest / "manifest.json").read_text(encoding="utf-8"))
        collected_at = datetime.fromisoformat(manifest["collected_at"])
        if datetime.now(timezone.utc) - collected_at > self._ttl:
            return None
        content = (latest / "response.json").read_bytes()
        if hashlib.sha256(content).hexdigest() != manifest["sha256"]:
            logger.warning("Snapshot corrompido, será baixado novamente: %s", latest)
            return None
        return content

    def save(self, source: str, url: str, content: bytes) -> Path:
        """Grava um novo snapshot com manifesto; o diretório só aparece completo."""
        collected_at = datetime.now(timezone.utc)
        final_dir = self._request_dir(source, url) / collected_at.strftime(TIMESTAMP_FORMAT)
        partial_dir = final_dir.with_name(final_dir.name + ".partial")
        partial_dir.mkdir(parents=True, exist_ok=False)
        (partial_dir / "response.json").write_bytes(content)
        manifest = {
            "source": source,
            "url": url,
            "collected_at": collected_at.isoformat(),
            "sha256": hashlib.sha256(content).hexdigest(),
            "license": LICENSE,
            "terms_url": TERMS_URL,
        }
        (partial_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        partial_dir.rename(final_dir)
        return final_dir
