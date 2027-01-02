import pytest

from rag.measure import grade
from rag.proof import mentions, unsupported

SHARE = "sales to one direct customer represented 22% of revenue and another 14%"
TABLE = "Data Center $ 193,737 $ 115,186"
TOTAL = "Total revenue $ 215,938"
BILLION = "approximately $11.5 billion in the first quarter"
MILLION = "cash of $500 million"
NOTE = "4.975% Senior Notes, 282 million shares, $0.26 per share"
CONTEXT = "Published 2026-02-25. Year ended January 25, 2026. HBM4, 5G and early\u2011stage. Form 10-K, Item 1A."


def missing(answer, quote, calculations=(), question=""):
    return unsupported(answer, [quote], calculations, CONTEXT, question)


def calculation(operation, a, b):
    return [{"operation": operation, "a": a, "b": b}]


@pytest.mark.parametrize("answer, quote", [
    ("El 22 % de las ventas", SHARE), ("El 22% de las ventas", SHARE), ("El 22 por ciento", SHARE),
    ("The share was 22 percent", SHARE), ("Entre el 14 y el 22 %", SHARE), ("El 4,975 %", NOTE),
    ("Son 193.737 millones", TABLE), ("Son 193 737 millones", TABLE), ("Son 193\u202f737 millones", TABLE),
    ("Son 193,7 mil millones", TABLE), ("It was $193,737 million in the year", TABLE),
    ("It was $193.7 billion in the year", TABLE),
    ("Unos 11.500 millones de dólares", BILLION), ("Unos 11,5 mil millones", BILLION), ("Unos 11.500 M$", BILLION),
    ("Unos 11.500.000.000 $", BILLION), ("About $11.5bn in the quarter", BILLION),
    ("Unos 0,5 mil millones", MILLION), ("Unos 500 millones", MILLION),
    ("Son 282 millones de acciones", NOTE), ("Paga 0,26 $ por acción", NOTE),
])
def test_the_same_figure_written_in_another_way(answer, quote):
    assert missing(answer, quote) == []


@pytest.mark.parametrize("answer, quote", [
    ("El 40 % de las ventas", SHARE), ("El cuarenta por ciento", SHARE), ("Son 22 millones", SHARE),
    ("Son 22.000 millones", SHARE), ("Son 22 clientes", SHARE),
    ("Unos 11,5 billones de dólares", BILLION), ("Unos 11,5 millones", BILLION), ("El 11,5 %", BILLION),
    ("Unos 11,5 dólares", BILLION), ("Unos 11 mil millones", BILLION),
    ("Son 193,737 millones", TABLE), ("Son 193.737 dólares", TABLE), ("Son 200.000 millones", TABLE),
    ("It was $193.737 million in the year", TABLE),
])
def test_another_figure_or_another_unit_is_stopped(answer, quote):
    assert missing(answer, quote)


@pytest.mark.parametrize("date", ["25 de febrero de 2026", "25 de enero", "25/02/2026", "2026-02-25", "enero de 2026"])
def test_a_date_of_the_passage_is_not_a_figure(date):
    assert missing(f"Publicado el {date}, el 22 % de las ventas.", SHARE) == []


def test_dates_in_english():
    assert missing("Published on February 25, 2026 and 02/25/2026: 22% of the revenue", SHARE) == []


@pytest.mark.parametrize("date", ["31 de marzo de 2026", "25 de febrero de 2025", "26/02/2026", "marzo de 2026"])
def test_an_invented_date_is_stopped(date):
    assert missing(f"Publicado el {date}, el 22 % de las ventas.", SHARE) == [date]


def test_years_come_from_the_passages_or_the_question():
    assert missing("En el ejercicio 2026, el 22 %", SHARE) == []
    assert missing("En el ejercicio 2025/26 o FY2026, el 22 %", SHARE, question="¿Y en 2025?") == []
    assert missing("En el ejercicio 2019, el 22 %", SHARE) == ["2019"]


def test_labels_and_names_with_digits():
    assert missing("En el 3T 2026 y el Q3, la HBM4 y el 5G del formulario 10-K (1.º)", SHARE) == []
    assert missing("La HBM9 supone el 22 %", SHARE) == ["hbm9"]


def test_a_calculation_is_done_again_by_the_code():
    quotes, share = [TABLE, TOTAL], calculation("share", 193737, 215938)
    assert unsupported("El 89,7 %", quotes, share) == []
    assert unsupported("El 90 %", quotes, share) == []
    assert unsupported("El 91,7 %", quotes, share) == ["91,7 %"]
    assert missing("Los dos suman el 36 %", SHARE) == ["36 %"]
    assert missing("Los dos suman el 36 %", SHARE, calculation("sum", 22, 14)) == []
    assert missing("Los dos suman el 50 %", SHARE, calculation("sum", 22, 28)) == ["50 %"]


def test_a_calculation_uses_the_units():
    quotes = [BILLION, MILLION]
    assert unsupported("Es el 4,3 %", quotes, calculation("share", 500, 11.5)) == []
    assert unsupported("Suman 12.000 millones", quotes, calculation("sum", 11.5, 500)) == []
    assert unsupported("Suman 511,5 mil millones", quotes, calculation("sum", 11.5, 500)) == ["511,5 mil millones"]


def test_facts_of_an_answer():
    assert mentions("El 26 de agosto de 2025, 60.000 millones", "August 26, 2025")
    assert mentions("El 26 de agosto de 2025, 60.000 millones", "$60.0 billion")
    assert not mentions("El 26 de agosto de 2025, 60.000 millones", "$6.0 billion")
    assert mentions("Su módem", "modem")


def test_grades():
    q = {"kind": "text", "facts": [["22%"], ["modem", "chip"]]}
    assert grade(q, "answered", "El 22 % por su módem") == "right"
    assert grade(q, "answered", "El 23 % por su módem") == "wrong"
    assert grade(q, "unproven", "") == "lost"
    assert grade({"kind": "no_answer"}, "answered", "Es Dell") == "invented"
    assert grade({"kind": "no_answer"}, "refused", "") == "silent"
