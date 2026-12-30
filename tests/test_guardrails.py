import pytest

from agent.guardrails import find_ungrounded_numbers, sanitize_markdown

pytestmark = pytest.mark.smoke


@pytest.mark.parametrize(
    "answer",
    [
        "A Selic estava em 10,50% em 31/12/2024.",
        "Nos últimos 12 meses, até 12/2024, a meta era de 10,5% a.a.",
        "1. Dólar: R$ 5,00 (série 1)",
    ],
)
def test_grounded_answers_pass(answer: str) -> None:
    assert find_ungrounded_numbers(answer, "Qual a Selic?", {10.5, 5.0}) == []


@pytest.mark.parametrize("answer", ["A Selic é 13,75%.", "Subiu 40%.", "O dólar vale 6,12."])
def test_invented_numbers_are_flagged(answer: str) -> None:
    assert find_ungrounded_numbers(answer, "Qual a Selic?", {10.5})


def test_images_and_links_are_removed() -> None:
    text = "![x](http://a.test/?q=1) veja [aqui](http://a.test)"
    assert sanitize_markdown(text) == " veja aqui"
