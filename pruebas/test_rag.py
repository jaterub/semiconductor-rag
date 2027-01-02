import os

import psycopg
import pytest

from datos import passages
from rag.evaluate import QUESTIONS, position
from rag.search import search


def test_ten_questions_with_evidence_for_every_text_one():
    assert [q["id"] for q in QUESTIONS] == list(range(1, 11))
    assert all(q["question"].startswith("¿") for q in QUESTIONS)
    assert all(q["evidence"] for q in QUESTIONS if q["kind"] == "text")


def test_position_needs_all_the_evidence_in_one_passage():
    found = [{"text": "sales 10"}, {"text": "sales 10, total 20"}]
    assert position(found, ["sales 10", "total 20"]) == 2
    assert position(found, ["total 30"]) is None


@pytest.fixture
def con():
    if "DATABASE_URL" not in os.environ:
        pytest.skip("no DATABASE_URL")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        con.execute("DROP SCHEMA IF EXISTS rag_test CASCADE; CREATE SCHEMA rag_test; SET search_path TO rag_test")
        con.execute((passages.HERE / "passages.sql").read_text(encoding="utf-8"))
        for entity, text in (("AAA", "We depend on few customers"), ("AAA", "Weather"), ("BBB", "Few customers")):
            filing = {"entity": entity, "filing_id": text, "form": "10-K", "published_on": "2026-01-01", "url": "u"}
            passages.load(con, filing, [("Item 1A", text)])
        yield con
        con.execute("DROP SCHEMA rag_test CASCADE")


def test_search_stays_in_one_company_and_keeps_the_source(con):
    found = search(con, "AAA", "How many customers does it depend on?")
    assert [(p["text"], p["section"], p["url"]) for p in found] == [("We depend on few customers", "Item 1A", "u")]


def test_search_without_useful_words_finds_nothing(con):
    assert search(con, "AAA", "what is the?") == []
