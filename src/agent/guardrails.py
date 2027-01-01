"""Guardrails determinísticos sobre a resposta do modelo."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from schemas.results import ToolResult

DATE_PATTERN = re.compile(r"\b(?:\d{4}-\d{2}(?:-\d{2})?|(?:\d{1,2}/)?\d{1,2}/\d{4})\b")
LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s")
NUMBER_PATTERN = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")
MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


MAX_DAY = 31
MIN_YEAR, MAX_YEAR = 1900, 2100
THOUSANDS_GROUP = 3


@dataclass(frozen=True)
class NumberClaim:
    """Número afirmado no texto e suas leituras possíveis (valor, casas decimais)."""

    text: str
    readings: tuple[tuple[float, int], ...]
    is_percent: bool

    @property
    def is_trivial(self) -> bool:
        """Contagens, dias e anos (inteiros sem %) não precisam de lastro."""
        value, decimals = self.readings[0]
        return (
            not self.is_percent
            and decimals == 0
            and (value <= MAX_DAY or MIN_YEAR <= value <= MAX_YEAR)
        )

    def matches(self, known: Iterable[float]) -> bool:
        """Verdadeiro se algum valor conhecido arredonda para o número afirmado."""
        return any(
            abs(abs(candidate) - value) <= 0.5 * 10**-decimals + 1e-9
            for candidate in known
            for value, decimals in self.readings
        )


def _read_number(token: str) -> tuple[tuple[float, int], ...]:
    """Interpreta um trecho numérico em formato brasileiro ou com ponto decimal.

    Parameters
    ----------
    token : str
        Número como capturado por ``NUMBER_PATTERN``.

    Returns
    -------
    tuple[tuple[float, int], ...]
        Pares (valor, casas decimais). Há duas leituras quando um único ponto seguido de
        três dígitos pode ser decimal ou separador de milhar.
    """
    if "," in token:
        integer, _, fraction = token.replace(".", "").partition(",")
        return ((float(f"{integer}.{fraction}"), len(fraction)),)
    if token.count(".") == 1:  # ambíguo: decimal com ponto ou separador de milhar
        fraction = token.split(".")[1]
        readings = [(float(token), len(fraction))]
        if len(fraction) == THOUSANDS_GROUP:
            readings.append((float(token.replace(".", "")), 0))
        return tuple(readings)
    return ((float(token.replace(".", "")), 0),)


def extract_numbers(text: str) -> list[NumberClaim]:
    """Extrai os números de um texto, ignorando datas e marcadores de lista.

    Examples
    --------
    >>> [c.readings[0][0] for c in extract_numbers("Selic em 10,50% em 05/2024")]
    [10.5]
    """
    cleaned = LIST_MARKER.sub(" ", DATE_PATTERN.sub(" ", text))
    claims = []
    for match in NUMBER_PATTERN.finditer(cleaned):
        rest = cleaned[match.end() :].lstrip()
        is_percent = rest.startswith(("%", "p.p."))
        claims.append(NumberClaim(match.group(), _read_number(match.group()), is_percent))
    return claims


def collect_known_numbers(results: Iterable[ToolResult]) -> set[float]:
    """Reúne todos os valores numéricos produzidos pelas ferramentas."""
    known: set[float] = set()
    for result in results:
        if result.status != "ok":
            continue
        for row in (result.values, *result.data):
            known.update(
                float(v)
                for v in row.values()
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            )
        known.update(float(s.series_code) for s in result.sources if s.series_code)
    return known


def find_ungrounded_numbers(answer: str, question: str, known: set[float]) -> list[str]:
    """Lista os números da resposta sem origem em ferramenta nem na pergunta.

    Parameters
    ----------
    answer : str
        Texto gerado pelo modelo.
    question : str
        Pergunta do usuário (repetir um número dela é permitido).
    known : set[float]
        Valores vindos das ferramentas.

    Returns
    -------
    list[str]
        Trechos numéricos sem lastro.
    """
    asked = {value for claim in extract_numbers(question) for value, _ in claim.readings}
    return [
        claim.text
        for claim in extract_numbers(answer)
        if not claim.is_trivial and not claim.matches(known | asked)
    ]


def sanitize_markdown(text: str) -> str:
    """Remove imagens e links, que poderiam vazar dados ao serem renderizados."""
    return MARKDOWN_LINK.sub(r"\1", MARKDOWN_IMAGE.sub("", text))
