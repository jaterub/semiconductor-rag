from datetime import date
from decimal import Decimal

import pytest

from rag import answer, figures


def row(value, start, end, weeks=13, **changes):
    return {"valor": Decimal(value), "desde": date.fromisoformat(start), "hasta": date.fromisoformat(end),
            "semanas": weeks, "calculado": False, "nota": "", "etiqueta": "Tag", "moneda": "USD",
            "fecha_publicacion": date(2026, 12, 9), "urls": "u"} | changes


@pytest.fixture
def find(monkeypatch):
    def run(rows, measure="revenue", quarter="2027-Q1"):
        monkeypatch.setattr(figures, "quarters", lambda *_: rows)
        return figures.find(None, "MU", "Micron", measure, quarter)

    return run


NOW = row(3_000_000_000, "2026-09-04", "2026-12-03")
BEFORE = row(2_000_000_000, "2025-08-29", "2025-11-27")


def test_a_figure_has_its_growth_and_both_sources(find):
    text, sources = find({("ventas", "2027-Q1"): NOW, ("ventas", "2026-Q1"): BEFORE})
    assert "3.000 millones de USD, un 50 % más que un año antes (2.000 millones de USD)" in text
    assert len(sources) == 2


def test_latest_is_the_last_quarter_of_that_measure(find):
    text, _ = find({("ventas", "2026-Q1"): BEFORE, ("ventas", "2027-Q1"): NOW, ("caja_operativa", "2027-Q2"): NOW},
                   quarter="latest")
    assert "primer trimestre fiscal de 2027" in text


@pytest.mark.parametrize("quarter", ["2030-Q1", "2027", ""])
def test_a_missing_quarter_is_not_replaced_by_another(find, quarter):
    assert find({("ventas", "2027-Q1"): NOW}, quarter=quarter) is None


def test_quarters_of_different_length_are_not_compared(find):
    text, _ = find({("ventas", "2027-Q1"): NOW, ("ventas", "2026-Q1"): BEFORE | {"semanas": 14}})
    assert "no comparo" in text and "%" not in text


@pytest.mark.parametrize("text", ["2027-Q1", "Q1 2027", "2027Q1", "1T 2027", "T1 2027", "FY27 Q1"])
def test_a_quarter_can_be_written_in_many_ways(find, text):
    assert "primer trimestre fiscal de 2027, cerrado el 3 de diciembre de 2026" in find({("ventas", "2027-Q1"): NOW},
                                                                                       quarter=text)[0]


def test_a_small_change_keeps_one_decimal(find):
    rows = {("ventas", "2027-Q1"): NOW, ("ventas", "2026-Q1"): NOW | {"valor": Decimal(2_914_000_000)}}
    assert "un 3,0 % más" in find(rows)[0]


def test_a_negative_figure_has_no_percentage(find):
    rows = {("caja_operativa", "2027-Q1"): NOW, ("caja_operativa", "2026-Q1"): BEFORE | {"valor": Decimal(-5_000_000)}}
    assert "%" not in find(rows, "operating_cash_flow")[0]


def test_a_calculated_quarter_says_so(find):
    assert "sale de restar acumulados" in find({("ventas", "2027-Q1"): NOW | {"calculado": True}})[0]


def test_inventory_days_need_the_cost_of_the_same_quarter(find):
    stock = row(3_000_000_000, "2026-12-03", "2026-12-03", "")
    assert find({("inventario", "2027-Q1"): stock}, "inventory_days") is None
    text, sources = find({("inventario", "2027-Q1"): stock, ("coste_ventas", "2027-Q1"): NOW}, "inventory_days")
    assert "91 días" in text and len(sources) == 2


def test_a_figure_question_uses_one_call_and_no_search(monkeypatch):
    plans = [{"kind": "figure", "entity": "MU", "english": "...", "measure": "revenue", "quarter": "2027-Q1"}]
    monkeypatch.setattr(answer, "call", lambda *_, **__: plans.pop(0))
    monkeypatch.setattr(answer, "search", lambda *_: pytest.fail("it searched the reports"))
    monkeypatch.setattr(answer, "find", lambda *_: ("3.000 millones", ["source"]))
    found = answer.respond(None, "¿...?")
    assert (found["status"], found["answer"], found["sources"]) == ("answered", "3.000 millones", ["source"])
