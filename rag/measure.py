"""Answer questions whose answer is known and compare them with the expected facts.

python -m rag.measure        the ten questions of questions.json
python -m rag.measure new    the six of questions_new.json, written after the system

The facts are a coarse check: a person must still read the answers. They are saved in .runs.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg

from rag.answer import respond
from rag.evaluate import QUESTIONS
from rag.proof import mentions
from rag.usage import spent_today

RUNS = Path(__file__).parents[1] / ".runs"
OUTCOMES = {"right": "right answer", "wrong": "wrong answer", "lost": "silent, but there was an answer",
            "silent": "silent, as it should", "invented": "answered without evidence"}


def grade(q, status, text):
    """Compare one reply with what was expected. Each group of facts needs one of its options."""
    if q["kind"] == "no_answer":
        return "invented" if status == "answered" else "silent"
    if status != "answered":
        return "lost"
    return "right" if all(any(mentions(text, fact) for fact in group) for group in q["facts"]) else "wrong"


def main():
    new = sys.argv[1:] == ["new"]
    source = Path(__file__).parent / "questions_new.json"
    questions = json.loads(source.read_text(encoding="utf-8")) if new else QUESTIONS
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        before = spent_today(con)
        with ThreadPoolExecutor(4) as pool:
            try:
                replies = list(pool.map(lambda q: respond(con, q["question"]), questions))
            except RuntimeError as error:
                sys.exit(f"[STOP] {error}")
        cost = spent_today(con) - before
    saved = []
    for q, reply in zip(questions, replies, strict=True):
        outcome = grade(q, reply["status"], reply["answer"])
        saved.append({key: q[key] for key in ("id", "kind", "question", "expected")} | {"outcome": outcome} | reply)
        print(f"\n{q['id']}. {q['question']}\n   expected: {q['expected']}\n   answer:   {reply['answer']}")
        print(f"   {reply['status']} -> {OUTCOMES[outcome]}")
        if reply["draft"]:
            reason = f"figures without proof {reply['missing']}" if reply["missing"] else "a quote is not real"
            print(f"   not shown, {reason}: {reply['draft']}")
    RUNS.mkdir(exist_ok=True)
    file = RUNS / ("answers_new.json" if new else "answers.json")
    file.write_text(json.dumps(saved, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    count = {name: sum(row["outcome"] == name for row in saved) for name in OUTCOMES}
    print(f"\n{'':<22} {'right':>6} {'wrong':>6} {'silent':>7}")
    print(f"{'There is an answer':<22} {count['right']:>6} {count['wrong']:>6} {count['lost']:>7}")
    print(f"{'There is no answer':<22} {'':>6} {count['invented']:>6} {count['silent']:>7}")
    print(f"\n{count['right'] + count['silent']} of {len(saved)} as expected, {cost:.3f} USD")


if __name__ == "__main__":
    main()
