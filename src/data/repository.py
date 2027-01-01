"""Acesso aos dados: cache bronze, parsing e validação para a camada silver."""

import logging
from datetime import date
from pathlib import Path

import pandera.errors
import polars as pl

from config.settings import Settings
from data.cache import SnapshotStore
from data.client import HttpFetcher
from data.sources import (
    SeriesInfo,
    build_focus_url,
    build_sgs_url,
    parse_focus,
    parse_sgs,
    split_windows,
)
from exceptions import DataSourceError, NoDataError
from schemas.series import FocusSchema, SeriesSchema

logger = logging.getLogger(__name__)


class BcbRepository:
    """Fornece séries e expectativas já validadas.

    Parameters
    ----------
    settings : Settings
        Configuração do projeto.
    fetcher : HttpFetcher, optional
        Cliente HTTP; criado a partir da configuração quando omitido.
    """

    def __init__(self, settings: Settings, fetcher: HttpFetcher | None = None) -> None:
        """Define as pastas das camadas bronze, silver e gold sob ``data_dir``."""
        data_dir = settings.paths.resolve("data_dir")
        self.silver_dir = data_dir / "silver"
        self.gold_dir = data_dir / "gold"
        self._store = SnapshotStore(data_dir / "bronze", settings.data.cache_ttl_hours)
        self._fetcher = fetcher or HttpFetcher(settings.http)

    def _fetch_cached(self, source: str, url: str) -> tuple[bytes, bool]:
        """Obtém o corpo da resposta do cache válido ou, na falta dele, da rede.

        Não grava snapshot do que foi baixado.

        Parameters
        ----------
        source : str
            Nome da fonte de dados.
        url : str
            URL completa da requisição.

        Returns
        -------
        tuple[bytes, bool]
            Conteúdo e indicador de que ele veio do cache.

        Raises
        ------
        DataSourceError
            Se o download falhar.
        """
        cached = self._store.load(source, url)
        if cached is not None:
            return cached, True
        return self._fetcher.fetch(url), False

    def load_series(self, series: SeriesInfo, start: date, end: date) -> pl.DataFrame:
        """Carrega uma série do SGS no período.

        Parameters
        ----------
        series : SeriesInfo
            Série desejada.
        start, end : date
            Limites inclusivos.

        Returns
        -------
        pl.DataFrame
            Colunas ``date`` e ``value``, ordenadas por data.

        Raises
        ------
        NoDataError
            Se não houver observação no período.
        DataSourceError
            Se a fonte falhar ou os dados violarem o contrato.
        """
        source = f"sgs_{series.code}"
        frames = []
        for window_start, window_end in split_windows(start, end):
            url = build_sgs_url(series.code, window_start, window_end)
            content, from_cache = self._fetch_cached(source, url)
            frame = parse_sgs(content)
            if not from_cache and frame.height:
                self._store.save(source, url, content)
            frames.append(frame)
        if not frames or not sum(f.height for f in frames):
            raise NoDataError(f"Sem dados da série {series.code} entre {start} e {end}")
        merged = pl.concat(frames).unique("date", keep="last").sort("date")
        return self._validate(SeriesSchema, merged, self.silver_dir / f"{source}.parquet", "date")

    def load_focus(self, indicator: str, frequency: str, reference: str) -> pl.DataFrame:
        """Carrega o histórico de expectativas Focus para uma referência.

        Raises
        ------
        NoDataError
            Se não houver expectativa para a referência.
        """
        url = build_focus_url(indicator, frequency, reference)
        content, from_cache = self._fetch_cached("focus", url)
        frame = parse_focus(content)
        if not frame.height:
            raise NoDataError(f"Sem expectativa Focus de {indicator} para {reference}")
        if not from_cache:
            self._store.save("focus", url, content)
        name = f"focus_{indicator}_{frequency}_{reference.replace('/', '-')}.parquet"
        return self._validate(FocusSchema, frame, self.silver_dir / name, "survey_date")

    def _validate(
        self,
        schema: type[SeriesSchema] | type[FocusSchema],
        frame: pl.DataFrame,
        path: Path,
        key: str,
    ) -> pl.DataFrame:
        """Aplica o contrato de dados e acumula o resultado no Parquet de destino.

        Em chaves repetidas, prevalece o dado novo.

        Parameters
        ----------
        schema : type[SeriesSchema] | type[FocusSchema]
            Contrato pandera aplicado a ``frame``.
        frame : pl.DataFrame
            Dados recém-convertidos.
        path : Path
            Arquivo Parquet de destino.
        key : str
            Coluna que identifica cada linha e ordena o arquivo.

        Returns
        -------
        pl.DataFrame
            Somente os dados recebidos, sem o histórico acumulado.

        Raises
        ------
        DataSourceError
            Se os dados violarem o contrato; nada é gravado.
        """
        try:
            schema.validate(frame, lazy=True)
        except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as exc:
            raise DataSourceError("Dados fora do contrato") from exc
        path.parent.mkdir(parents=True, exist_ok=True)
        stored = frame
        if path.exists():  # acumula o histórico já validado sem perder períodos antigos
            stored = pl.concat([pl.read_parquet(path), frame]).unique(key, keep="last").sort(key)
        stored.write_parquet(path)
        return frame
