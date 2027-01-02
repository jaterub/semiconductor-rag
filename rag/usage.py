"""What each question costs, and a daily limit.

python -m rag.usage          calls, tokens and cost
python -m rag.usage 0.25     the same, with the margin at a price of 0.25 USD per question

The cost is the estimate of Claude Code at API prices, also when the calls are paid by a subscription.
"""

import os
import sys
from pathlib import Path

import psycopg

from rag.model import MODEL, ask

SCHEMA = (Path(__file__).parent / "usage.sql").read_text(encoding="utf-8")


def daily_limit():
    return float(os.environ.get("RAG_DAILY_USD", "1"))


def spent_today(con):
    return float(con.execute("SELECT coalesce(sum(cost_usd), 0) FROM model_calls "
                             "WHERE called_at >= current_date").fetchone()[0])


def call(con, request, step, rules, text, schema, model=MODEL):
    """Ask the model, unless today's limit is spent, and store what the call used."""
    con.execute(SCHEMA)
    spent, limit = spent_today(con), daily_limit()
    if spent >= limit:
        raise RuntimeError(f"daily limit reached: {spent:.2f} of {limit:.2f} USD. The model was not called")

    def store(used):
        con.execute(
            """INSERT INTO model_calls (request, step, model, input_tokens, cache_read, cache_write, output_tokens,
                                        cost_usd, seconds, failed)
               VALUES (%(request)s, %(step)s, %(model)s, %(input)s, %(cache_read)s, %(cache_write)s, %(output)s,
                       %(cost)s, %(seconds)s, %(failed)s)""",
            used | {"request": request, "step": step, "model": model},
        )

    return ask(rules, text, schema, model=model, meter=store)


def margin(price, cost):
    """Part of the price that is left after paying the model."""
    return (price - cost) / price


def main():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        con.execute(SCHEMA)
        rows = con.execute("""SELECT step, model, count(*), avg(input_tokens), avg(cache_read),
                                     avg(cache_write), avg(output_tokens), avg(cost_usd)
                              FROM model_calls GROUP BY step, model ORDER BY step, model""").fetchall()
        questions, total = con.execute("""SELECT count(DISTINCT request), coalesce(sum(cost_usd), 0)
                                          FROM model_calls WHERE step IN ('prepare', 'answer')""").fetchone()
        spent = spent_today(con)
    print(f"{'step':<9} {'model':<18} {'calls':>5} {'input':>7} {'read':>6} {'written':>7} {'output':>7} {'USD/call':>9}")
    for step, model, calls, sent, read, written, received, cost in rows:
        print(f"{step:<9} {model:<18} {calls:>5} {sent:>7.0f} {read:>6.0f} {written:>7.0f} {received:>7.0f} "
              f"{cost:>9.4f}")
    print(f"\nToday: {spent:.3f} of {daily_limit():.2f} USD")
    if questions:
        cost = float(total) / questions
        print(f"Per question: {cost:.4f} USD, {questions} questions, with or without an answer")
        if len(sys.argv) > 1:
            price = float(sys.argv[1])
            print(f"Margin at an example price of {price:.2f} USD: {margin(price, cost):.0%}. Only the model is counted")


if __name__ == "__main__":
    main()
