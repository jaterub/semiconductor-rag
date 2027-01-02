"""Breaks the load on purpose, end to end. Each test prints what the loader says.

Run: uv run pytest pruebas/test_failures.py -v -s
"""

import io
import json
import os
import shutil
from contextlib import redirect_stdout
from datetime import date, timedelta

import psycopg
import pytest

from datos import edgar


def report(first=100, second=110, name="Example Company", days_late=0):
    """Two quarters of sales, as the SEC sends them."""
    def day(ago):
        return str(date.today() - timedelta(ago + days_late))

    common = {"form": "10-Q", "fy": 2026}
    rows = [
        common | {"val": first, "start": day(200), "end": day(110), "filed": day(100), "accn": "filing-1", "fp": "Q1"},
        common | {"val": second, "start": day(109), "end": day(19), "filed": day(5), "accn": "filing-2", "fp": "Q2"},
    ]
    return {"entityName": name, "facts": {"us-gaap": {"Revenues": {"units": {"USD": rows}}}}}


@pytest.fixture
def db():
    if "DATABASE_URL" not in os.environ:
        pytest.skip("no DATABASE_URL")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        con.execute("DROP SCHEMA IF EXISTS failures CASCADE; CREATE SCHEMA failures; SET search_path TO failures")
        yield con
        con.execute("DROP SCHEMA failures CASCADE")


@pytest.fixture
def load(db, monkeypatch, tmp_path):
    """Runs the real loader on a given response. Returns its exit code and what it printed."""
    shutil.copy(edgar.AQUI / "esquema.sql", tmp_path)
    (tmp_path / "empresas.csv").write_text("cik,ticker,nombre,papel\n1,TEST,EXAMPLE COMPANY,test\n", encoding="utf-8")
    url = os.environ["DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", psycopg.conninfo.make_conninfo(url, options="-csearch_path=failures"))
    monkeypatch.setenv("SEC_USER_AGENT", "test")
    monkeypatch.setattr(edgar, "AQUI", tmp_path)
    monkeypatch.setattr(edgar, "KPIS", {"ventas": edgar.KPIS["ventas"]})
    monkeypatch.setattr("sys.argv", ["edgar"])

    def run(response):
        monkeypatch.setattr(edgar, "descargar", lambda *_: (json.dumps(response).encode(), 1))
        printed = io.StringIO()
        with redirect_stdout(printed), pytest.raises(SystemExit) as end:
            edgar.main()
        print("\n" + printed.getvalue().rstrip())
        return end.value.code, printed.getvalue()

    return run


def stored(db):
    return [int(value) for value, in db.execute("SELECT valor FROM hechos ORDER BY hasta")]


def test_1_wrong_company_stores_nothing(load, db):
    code, text = load(report(name="Another Company"))
    assert code == 1 and "[STOP]" in text
    assert stored(db) == []


def test_2_repeated_load_adds_nothing(load, db):
    assert load(report())[0] == 0
    assert load(report())[0] == 0
    assert stored(db) == [100, 110]


def test_3_figure_changed_in_the_same_filing_keeps_the_first(load, db):
    load(report())
    code, text = load(report(second=120))
    assert code == 1 and "1 rejected" in text
    assert stored(db) == [100, 110]


def test_4_wrong_first_figure_is_flagged(load, db):
    code, text = load(report(second=110_000))
    assert code == 1 and "ventas jumped x1100" in text
    assert stored(db) == [100, 110_000]


def test_5_old_data_is_flagged(load):
    code, text = load(report(days_late=edgar.STALE_DAYS))
    assert code == 1 and "nothing published for 135 days" in text


def test_6_a_rejected_figure_is_never_ok(load, db):
    code, text = load(report(second=-110))
    assert code == 1 and "[OK]" not in text
    assert "1 rejected" in db.execute("SELECT error FROM cargas").fetchone()[0]
