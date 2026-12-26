# semiconductor-rag

Question answering over public data on semiconductors, AI hardware and actuators, where every figure links back to its official source.

> **Status: early stage.** The environment is set up. Data extraction comes next, starting with company accounts filed with the U.S. SEC.

## Planned flow

```
official sources ─▶ extract ─▶ validate ─▶ PostgreSQL ─▶ retrieve ─▶ answer with citations, or abstain
```

- **Traceable:** each figure keeps its source, period and publication date.
- **Honest about gaps:** if the evidence is missing, the system says so instead of guessing.
- **Measured:** a fixed set of questions will check every change before it is merged.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/jaterub/semiconductor-rag.git
cd semiconductor-rag
uv sync
```

## Disclaimer

Technical demonstration built on public data. It is not an investment recommendation or an advisory service. It may contain errors; always check the source.
