"""Answer the ten known questions and compare them with the expected facts.

python -m rag.measure

The facts are a coarse check: a person must still read the answers. They are saved in .runs/answers.json.
"""

import json
import os
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg

from rag.answer import respond
from rag.evaluate import QUESTIONS
from rag.proof import contains, values
from rag.usage import spent_today

RESULTS = Path(__file__).parents[1] / ".runs" / "answers.json"
OUTCOMES = {"right": "right answer", "wrong": "wrong answer", "lost": "silent, but there was an answer",
            "silent": "silent, as it should", "invented": "answered without evidence"}


def simple(text):
    """Lower case, without accents."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def has(text, fact):
    return contains(values(text), float(fact)) if fact[0].isdigit() else simple(fact) in simple(text)


def grade(q, status, text):
    """Compare one reply with what was expected. Each group of facts needs one of its options."""
    if q["kind"] == "no_answer":
        return "invented" if status == "answered" else "silent"
    if status != "answered":
        return "lost"
    return "right" if all(any(has(text, fact) for fact in group) for group in q["facts"]) else "wrong"


def main():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        before = spent_today(con)
        with ThreadPoolExecutor(4) as pool:
            try:
                replies = list(pool.map(lambda q: respond(con, q["question"]), QUESTIONS))
            except RuntimeError as error:
                sys.exit(f"[STOP] {error}")
        cost = spent_today(con) - before
    saved = []
    for q, reply in zip(QUESTIONS, replies, strict=True):
        outcome = grade(q, reply["status"], reply["answer"])
        saved.append({key: q[key] for key in ("id", "kind", "question", "expected")} | {"outcome": outcome} | reply)
        print(f"\n{q['id']}. {q['question']}\n   expected: {q['expected']}\n   answer:   {reply['answer']}")
        print(f"   {reply['status']} -> {OUTCOMES[outcome]}")
        if reply["draft"]:
            reason = f"figures without proof {reply['missing']}" if reply["missing"] else "a quote is not real"
            print(f"   not shown, {reason}: {reply['draft']}")
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(saved, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    count = {name: sum(row["outcome"] == name for row in saved) for name in OUTCOMES}
    print(f"\n{'':<22} {'right':>6} {'wrong':>6} {'silent':>7}")
    print(f"{'There is an answer':<22} {count['right']:>6} {count['wrong']:>6} {count['lost']:>7}")
    print(f"{'There is no answer':<22} {'':>6} {count['invented']:>6} {count['silent']:>7}")
    print(f"\n{count['right'] + count['silent']} of {len(saved)} as expected, {cost:.3f} USD")


if __name__ == "__main__":
    main()
