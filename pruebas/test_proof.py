import pytest

from rag.measure import grade
from rag.proof import unsupported

QUOTE = ["one direct customer represented 22% and another 14% of revenue"]
TABLE = ["Data Center $ 193,737", "Total revenue $ 215,938"]


def calculation(operation, a, b):
    return [{"operation": operation, "a": a, "b": b}]


def test_a_figure_that_is_not_in_the_quote_is_found():
    assert unsupported("Un cliente supuso el 22 %.", QUOTE) == []
    assert unsupported("Un cliente supuso el 40 %.", QUOTE) == ["40"]


@pytest.mark.parametrize("text", ["193.737 millones", "193,737 million", "$193,737"])
def test_the_same_figure_in_two_languages(text):
    assert unsupported(text, TABLE) == []


def test_billions_written_as_millions():
    assert unsupported("11.500 millones", ["approximately $11.5 billion"]) == []


def test_a_calculation_is_done_again_by_the_code():
    share = calculation("share", 193737, 215938)
    assert unsupported("El 89,7 %", TABLE, share) == []
    assert unsupported("El 90 %", TABLE, share) == []
    assert unsupported("El 91,7 %", TABLE, share) == ["91,7"]
    assert unsupported("El 36 %", QUOTE) == ["36"]
    assert unsupported("El 36 %", QUOTE, calculation("sum", 22, 14)) == []


def test_a_calculation_with_an_invented_number_does_not_count():
    assert unsupported("El 50 %", QUOTE, calculation("sum", 22, 28)) == ["50"]


def test_only_years_can_come_from_the_context():
    assert unsupported("En 2026, el 22 %.", QUOTE, context="fiscal year 2026, 40%") == []
    assert unsupported("En 2026, el 40 %.", QUOTE, context="fiscal year 2026, 40%") == ["40"]


def test_a_product_name_is_not_a_figure():
    assert unsupported("La HBM4 supone el 22 %.", QUOTE) == []


def test_grades():
    q = {"kind": "text", "facts": [["22"], ["modem", "chip"]]}
    assert grade(q, "answered", "El 22 % por su módem") == "right"
    assert grade(q, "answered", "El 23 % por su módem") == "wrong"
    assert grade(q, "unproven", "") == "lost"
    assert grade({"kind": "no_answer"}, "answered", "Es Dell") == "invented"
    assert grade({"kind": "no_answer"}, "refused", "") == "silent"
