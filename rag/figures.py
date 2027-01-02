"""Answer with a figure of the SEC's data service. The model only says which one: the code finds it and calculates.

python -m rag.figures NVDA revenue 2027-Q3
python -m rag.figures MU inventory_days latest
"""

import os
import re
import sys

import psycopg
from psycopg.rows import dict_row

from datos.edgar import KPIS, etiquetas, trimestres

MEASURES = {
    "revenue": ("ventas", "Ventas"),
    "cost_of_sales": ("coste_ventas", "Coste de ventas"),
    "inventory": ("inventario", "Inventario"),
    "receivables": ("cobros_pendientes", "Cobros pendientes"),
    "operating_cash_flow": ("caja_operativa", "Caja de las operaciones"),
    "capital_spending": ("inversion_fija", "Inversión en fábricas y equipos"),
    "inventory_days": ("inventario", "Días de inventario"),
}
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]
ORDINALS = {"Q1": "primer", "Q2": "segundo", "Q3": "tercer", "Q4": "cuarto"}


def quarters(con, entity):
    """Return {(kpi, fiscal quarter): row}, built with the same rules as the load."""
    with con.cursor(row_factory=dict_row) as cur:
        facts = cur.execute("SELECT * FROM hechos WHERE entidad = %s", (entity,)).fetchall()
    for fact in facts:
        rule = KPIS[fact["kpi"]]
        notes = rule.get("notas", {})
        fact["prioridad"] = etiquetas(rule, entity).index(fact["etiqueta"])
        fact["nota"] = notes.get(fact["etiqueta"]) or notes.get(entity, "")
    return {(row["kpi"], row["trimestre_fiscal"]): row for row in trimestres(facts) if row["trimestre_fiscal"]}


def year_before(quarter):
    """2027-Q3 -> 2026-Q3"""
    year, name = quarter.split("-")
    return f"{int(year) - 1}-{name}"


def inventory_days(rows, quarter):
    """Return (days, rows used), or None. Days that the inventory lasts at the cost of sales of that quarter."""
    stock, cost = rows.get(("inventario", quarter)), rows.get(("coste_ventas", quarter))
    if not stock or not cost or not cost["valor"]:
        return None
    length = (cost["hasta"] - cost["desde"]).days + 1
    return stock["valor"] / cost["valor"] * length, [stock, cost]


def value(rows, measure, quarter):
    """Return (value, rows used), or None when a figure is missing."""
    if measure == "inventory_days":
        return inventory_days(rows, quarter)
    row = rows.get((MEASURES[measure][0], quarter))
    return (row["valor"], [row]) if row else None


def written(number, measure):
    """115844000000 -> 115.844 millones de USD"""
    if measure == "inventory_days":
        return f"{number:.0f} días"
    return f"{number / 1_000_000:,.0f} millones de USD".replace(",", ".")


def written_date(day):
    return f"{day.day} de {MONTHS[day.month - 1]} de {day.year}"


def written_percent(number):
    """103,2 -> 103 % and 2,94 -> 2,9 %"""
    return f"{number:.{0 if number >= 10 else 1}f} %".replace(".", ",")


def quarter_name(text):
    """Q3 2027, 2027Q3, 3T 2027 or FY27 Q3 -> 2027-Q3. Without a year it is not guessed."""
    year = re.search(r"20(\d\d)", text) or re.search(r"FY ?(\d\d)", text.upper())
    part = re.search(r"[QT]([1-4])|([1-4])[QT]", text.upper())
    return f"20{year[1]}-Q{part[1] or part[2]}" if year and part else ""


def find(con, entity, name, measure, quarter):
    """Return (answer, sources), or None when the figure is not stored. It never guesses another quarter."""
    rows = quarters(con, entity)
    if quarter == "latest":
        quarter = max((q for kpi, q in rows if kpi == MEASURES[measure][0]), default="")
    else:
        quarter = quarter_name(quarter)
    now = value(rows, measure, quarter)
    if not now:
        return None
    number, used = now
    year, part = quarter.split("-")
    text = (f"{MEASURES[measure][1]} de {name} en el {ORDINALS[part]} trimestre fiscal de {year}, "
            f"cerrado el {written_date(used[0]['hasta'])}: {written(number, measure)}")
    before = value(rows, measure, year_before(quarter))
    if not before:
        text += ". No tengo el mismo trimestre del año anterior."
    elif measure != "inventory_days" and before[1][0]["semanas"] != used[0]["semanas"]:
        text += f". Un año antes: {written(before[0], measure)}, pero no comparo: un trimestre tuvo una semana más."
    elif measure == "inventory_days" or before[0] <= 0 or number <= 0:
        text += f", frente a {written(before[0], measure)} un año antes."
    else:
        change = number / before[0] - 1
        text += (f", un {written_percent(abs(change) * 100)} {'más' if change >= 0 else 'menos'} que un año antes "
                 f"({written(before[0], measure)}).")
    if measure == "inventory_days":
        text += " Es el inventario entre el coste de ventas, por los días del trimestre."
    if any(row["calculado"] for row in used):
        text += " La empresa no publica ese trimestre suelto: sale de restar acumulados."
    text += "".join(f" {note}." for note in dict.fromkeys(row["nota"] for row in used) if note)
    sources = [
        {"fact": f"{row['etiqueta']}: {row['valor']:,.0f} {row['moneda']}, {row['desde']} to {row['hasta']}",
         "entity": entity, "section": "SEC data service", "published_on": row["fecha_publicacion"], "url": row["urls"]}
        for row in (*used, *(before[1] if before else ()))
    ]
    return text, sources


def main():
    if len(sys.argv) != 4 or sys.argv[2] not in MEASURES:
        sys.exit(f"{__doc__}\nMeasures: {', '.join(MEASURES)}")
    entity, measure, quarter = sys.argv[1:]
    with psycopg.connect(os.environ["DATABASE_URL"]) as con:
        found = find(con, entity, entity, measure, quarter)
    print(found[0] if found else "No data")


if __name__ == "__main__":
    main()
