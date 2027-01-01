# semiconductor-rag

Chip-company accounts where every figure links back to its official SEC filing. Question answering with citations comes next.

> **Status:** the data layer works. Search and answers are not built yet.

## What it does

- **Loads quarterly accounts** for NVIDIA, Micron, Applied Materials, Qualcomm and MP Materials from the SEC's official API.
- **Keeps the source:** each figure stores its filing, period and publication date. A later correction does not erase the first figure.
- **Gives six measures per quarter:** revenue, cost of sales, inventory, receivables, operating cash flow and capital spending. Quarters worked out by subtraction are marked.

See [how the data is extracted and checked](datos/README.md) (in Spanish), or open the [sample of 12 quarters](datos/muestra/trimestres.csv).

## How it works

```mermaid
flowchart LR
    A[SEC filings] --> B[Extract] --> C[Validate] --> D[(PostgreSQL)]
    D -.-> E[Retrieve] -.-> F[Answer with citations,<br/>or say there is no evidence]
```

Solid lines work today. Dotted lines are planned.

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
