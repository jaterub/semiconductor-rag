# semiconductor-rag

Chip-company accounts where every figure links back to its official SEC filing. Question answering with citations comes next.

> **Status:** the data layer works. Search and answers are not built yet.

## What it does

- **Loads quarterly accounts** for NVIDIA, Micron, Applied Materials, Qualcomm and MP Materials from the SEC's official API.
- **Keeps the source:** each figure stores its filing, period and publication date. A later correction does not erase the first figure.
- **Gives six measures per quarter:** revenue, cost of sales, inventory, receivables, operating cash flow and capital spending. Quarters worked out by subtraction are marked.
- **Splits annual reports into citable passages** for NVIDIA, Micron and Qualcomm, each with its section and link.

See [how the data is extracted and checked](datos/README.md) (in Spanish), or open the [sample of 12 quarters](datos/muestra/trimestres.csv).

## How it works

```mermaid
flowchart LR
    A[SEC filings] --> B[Extract] --> C[Validate] --> D[(PostgreSQL)]
    D -.-> E[Retrieve] -.-> F[Answer with citations,<br/>or say there is no evidence]
```

Solid lines work today. Dotted lines are planned.

## What the report reader handles

| Content | What it does today |
|---|---|
| Text | Keeps the section of every passage |
| Tables | One row per line. A table cut in two repeats its years and unit in the second part |
| Images and charts | Not read. The load says how many there are |
| PDF or scanned files | Stops with the reason and loads nothing |

A table can be extracted wrong without anyone noticing. So each load looks for the figures of the SEC's data service in
the extracted text, and asks for a review if one is missing.

## When something goes wrong

Six failures, chosen for the damage they do. Each one has a control and a test that causes it on purpose.

| Failure | Control | Test |
|---|---|---|
| Wrong company | The name must match the SEC's | `test_1` |
| Load repeated or cut halfway | Unique key, one transaction per company | `test_2`, `test_corte_a_mitad` |
| Figure changed inside the same filing | Compared with the stored value, which is kept | `test_3` |
| First figure already wrong | Compared with the previous quarter | `test_4` |
| Old data: the load works but nothing new arrives | Days since the last filing | `test_5` |
| Nobody notices | Any of these ends the run with an error | `test_6` |

The limits come from the real history of the five companies. Sales, cost and inventory never moved more than about 2x
between quarters, so 5x is flagged. Cash flow, receivables and capital spending reached 45x, so the limit is 100x.
The longest normal wait between filings was 120 days, so 130 is flagged. None of them raises a false alarm today.

They do not catch a small error, such as a figure that is 10% too high. That needs a check against the filing.

With `DATABASE_URL` pointing to a PostgreSQL database, see each failure and what the loader says:

~~~bash
uv run pytest pruebas/test_failures.py -v -s
~~~

## How I built it

I build with AI coding agents. I decide what to build, set the limits and approve what ships. The agents write most of the code.

## Setup

You need [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/jaterub/semiconductor-rag.git
cd semiconductor-rag
uv sync
```

The steps to load the data are in [datos/README.md](datos/README.md).

## Disclaimer

Technical demonstration built on public data. It is not an investment recommendation or an advisory service. It may contain errors; always check the source.
