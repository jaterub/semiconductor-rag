import json
import subprocess

import pytest

from rag import answer, model

PASSAGE = {"entity": "NVDA", "section": "Item 7", "published_on": "2026-02-25", "url": "u",
           "text": "Direct Customers\nNVIDIA\u2019s one direct customer represented 22% of total revenue."}


@pytest.fixture
def respond(monkeypatch):
    """Runs the real flow with prepared model replies. An unexpected call fails the test."""
    def run(*replies, passages=(PASSAGE,)):
        pending = list(replies)
        monkeypatch.setattr(answer, "call", lambda *_, **__: pending.pop(0))
        monkeypatch.setattr(answer, "search", lambda *_: list(passages))
        return answer.respond(None, "¿...?")

    return run


def plan(kind="question", entity="NVDA"):
    return {"kind": kind, "entity": entity, "english": "..."}


def reply(quote, number=1, found=True):
    return {"found": found, "answer": "El 22 %.", "citations": [{"passage": number, "quote": quote}],
            "calculations": []}


def test_an_answer_keeps_its_quote_and_source(respond):
    found = respond(plan(), reply("Customers NVIDIA's one direct customer represented 22%"))
    assert (found["status"], found["answer"], found["sources"][0]["url"]) == ("answered", "El 22 %.", "u")


@pytest.mark.parametrize("bad", [reply("one direct customer represented 25%"), reply("represented 22%", number=2),
                                 reply(""), reply("x") | {"citations": []}])
def test_an_answer_without_a_real_quote_is_not_shown(respond, bad):
    found = respond(plan(), bad)
    assert (found["status"], found["answer"], found["sources"]) == ("unproven", answer.NO_EVIDENCE, [])


def test_a_wrong_figure_with_a_real_quote_is_not_shown(respond):
    found = respond(plan(), reply("one direct customer represented 22%") | {"answer": "El 40 %."})
    assert (found["status"], found["answer"], found["missing"]) == ("unproven", answer.NO_EVIDENCE, ["40 %"])


def test_the_model_can_say_there_is_no_evidence(respond):
    assert respond(plan(), reply("", found=False))["status"] == "no_evidence"


def test_advice_other_companies_and_empty_searches_stop_before_the_answer(respond):
    assert respond(plan(kind="advice"))["status"] == "refused"
    assert respond(plan(entity="none"))["status"] == "not_covered"
    assert respond(plan(), passages=())["status"] == "no_evidence"


@pytest.mark.parametrize("output, message", [
    (json.dumps({"is_error": True, "result": "usage limit reached"}), "usage limit reached"),
    (json.dumps({"is_error": False, "result": "text"}), "text"),
    ("", "no answer"),
])
def test_a_failed_call_is_an_error_and_not_an_answer(monkeypatch, output, message):
    monkeypatch.setattr(model.shutil, "which", lambda _: "claude")
    monkeypatch.setattr(model.subprocess, "run", lambda *_, **__: subprocess.CompletedProcess([], 1, output, ""))
    with pytest.raises(RuntimeError, match=message):
        model.ask("rules", "text", {})
