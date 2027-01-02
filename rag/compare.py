"""Can a cheaper model prepare the questions as well? Same ten questions, one run per model.

python -m rag.compare
"""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg

from rag.answer import PLAN, PLAN_RULES
from rag.evaluate import QUESTIONS, position
from rag.search import search
from rag.usage import call

MODELS = ("claude-opus-5-6", "claude-haiku-5-5")


def grade(con, q, plan):
    """Return (right kind, company and figure, place of the proof or None)."""
    kind = "advice" if q["id"] == 10 else "figure" if q["kind"] == "figure" else "question"
    keys = {"advice": (), "question": ("entity",), "figure": ("entity", "measure", "quarter")}[kind]
    right = plan["kind"] == kind and all(plan[key] == q[key] for key in keys)
    place = position(search(con, plan["entity"], plan["english"]), q["evidence"]) if q["kind"] == "text" else None
    return right, place


def main():
    texts = sum(q["kind"] == "text" for q in QUESTIONS)
    print(f"{'model':<18} {'right':>6} {'top 10':>7} {'top 5':>6} {'USD for 10':>11}")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        for model in MODELS:
            run = uuid.uuid4()

            def prepare(q, run=run, model=model):
                return call(con, run, "compare", PLAN_RULES, q["question"], PLAN, model=model)

            with ThreadPoolExecutor(4) as pool:
                plans = list(pool.map(prepare, QUESTIONS))
            grades = [grade(con, q, plan) for q, plan in zip(QUESTIONS, plans, strict=True)]
            for q, plan, (right, _) in zip(QUESTIONS, plans, grades, strict=True):
                if not right:
                    print(f"  wrong, question {q['id']}: {plan}")
            places = [place for _, place in grades if place]
            cost = con.execute("SELECT sum(cost_usd) FROM model_calls WHERE request = %s", (run,)).fetchone()[0]
            print(f"{model:<18} {sum(right for right, _ in grades):>3}/{len(QUESTIONS)} {len(places):>5}/{texts} "
                  f"{sum(place <= 5 for place in places):>4}/{texts} {cost:>11.4f}")


if __name__ == "__main__":
    main()
