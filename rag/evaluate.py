"""Measure the search with questions whose answer is already known.

python -m rag.evaluate      position of the right passage for each text question
python -m rag.evaluate 4    question 4 with its expected answer and the passage that proves it
"""

import json
import os
import sys
from pathlib import Path

import psycopg

from rag.search import search

QUESTIONS = json.loads((Path(__file__).parent / "questions.json").read_text(encoding="utf-8"))


def position(passages, evidence):
    """Place of the first passage that holds all the evidence, or None."""
    return next((i for i, p in enumerate(passages, 1) if all(e in p["text"] for e in evidence)), None)


def measure(con, language):
    """Return {question id: position} for the text questions, asked in one language."""
    return {
        q["id"]: position(search(con, q["entity"], q[language]), q["evidence"])
        for q in QUESTIONS
        if q["kind"] == "text"
    }


def show(con, number):
    q = next(q for q in QUESTIONS if q["id"] == number)
    print(f"{q['id']}. {q['question']}\nExpected: {q['expected']}")
    passages = search(con, q["entity"], q["english"])
    place = position(passages, q["evidence"]) if q["kind"] == "text" else None
    if place:
        p = passages[place - 1]
        print(f"Found in place {place}: {p['entity']}, {p['section']}, published {p['published_on']}\n{p['url']}\n")
        print(p["text"])


def main():
    with psycopg.connect(os.environ["DATABASE_URL"]) as con:
        if len(sys.argv) > 1:
            return show(con, int(sys.argv[1]))
        english, spanish = measure(con, "english"), measure(con, "question")
    print("question  english  spanish")
    for number in english:
        print(f"{number:>8}  {english[number] or '-':>7}  {spanish[number] or '-':>7}")
    for name, places in (("English", english), ("Spanish", spanish)):
        found = [p for p in places.values() if p]
        print(f"{name}: {len(found)} of {len(places)} in the top 10, {sum(p <= 5 for p in found)} in the top 5")


if __name__ == "__main__":
    main()
