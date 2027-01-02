import json
import os
import subprocess
import uuid

import psycopg
import pytest

from rag import compare, model, usage

REPLY = {"is_error": False, "structured_output": {"ok": True}, "total_cost_usd": 0.04,
         "usage": {"input_tokens": 5, "cache_creation_input_tokens": 900, "cache_read_input_tokens": 95,
                   "output_tokens": 50}}


@pytest.fixture
def con(monkeypatch):
    if "DATABASE_URL" not in os.environ:
        pytest.skip("no DATABASE_URL")
    monkeypatch.setenv("RAG_DAILY_USD", "0.05")
    monkeypatch.setattr(model.shutil, "which", lambda _: "claude")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        con.execute("DROP SCHEMA IF EXISTS usage_test CASCADE; CREATE SCHEMA usage_test; SET search_path TO usage_test")
        yield con
        con.execute("DROP SCHEMA usage_test CASCADE")


@pytest.fixture
def claude(monkeypatch):
    """Replaces Claude Code with a prepared reply and counts the calls."""
    calls = []

    def reply_with(reply):
        def run(command, **_):
            calls.append(command)
            return subprocess.CompletedProcess(command, 0, json.dumps(reply), "")

        monkeypatch.setattr(model.subprocess, "run", run)
        return calls

    return reply_with


def ask(con):
    return usage.call(con, uuid.uuid4(), "answer", "rules", "text", {})


def test_each_call_stores_all_its_tokens_and_cost(con, claude):
    claude(REPLY)
    assert ask(con) == {"ok": True}
    row = con.execute("SELECT input_tokens, cache_read, cache_write, output_tokens, cost_usd::float FROM model_calls").fetchone()
    assert row == (1000, 95, 900, 50, 0.04)


def test_the_daily_limit_stops_before_calling_the_model(con, claude):
    calls = claude(REPLY)
    ask(con)
    ask(con)
    with pytest.raises(RuntimeError, match="daily limit reached: 0.08 of 0.05"):
        ask(con)
    assert len(calls) == 2


def test_a_failed_call_is_also_paid(con, claude):
    claude(REPLY | {"is_error": True, "result": "overloaded"})
    with pytest.raises(RuntimeError, match="overloaded"):
        ask(con)
    assert usage.spent_today(con) == pytest.approx(0.04)


def test_margin():
    assert usage.margin(0.25, 0.05) == pytest.approx(0.8)


def test_a_wrong_company_is_not_right_and_advice_needs_no_company(monkeypatch):
    monkeypatch.setattr(compare, "search", lambda *_: [{"text": "the proof"}])
    q = {"id": 1, "kind": "text", "entity": "NVDA", "evidence": ["proof"]}
    plan = {"kind": "question", "entity": "MU", "english": ""}
    assert compare.grade(None, q, plan) == (False, 1)
    assert compare.grade(None, q, plan | {"entity": "NVDA"}) == (True, 1)
    assert compare.grade(None, {"id": 10, "kind": "no_answer"}, {"kind": "advice", "entity": "none", "english": ""})[0]
