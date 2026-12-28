# Semiconductor RAG

This file is the source of the board: when a change is merged into `main`, GitHub Actions updates the cards.

## Canonical check

* ✅ P1. Project foundation
  1. ✅ P1.1 Reproducible environment with uv
  2. ✅ P1.2 Secret blocking and protected main branch
  3. ✅ P1.3 Board synced by GitHub Actions
* ⏳ P2. Data
  1. ✅ P2.1 Quarterly accounts extracted from the SEC
  2. ⏳ P2.2 Every figure validated against the original filing
  3. ⏳ P2.3 Point-in-time data: what was known on each date
  4. ⏳ P2.4 Load schedule
  5. ☐ P2.5 News between quarters and more sources
* ⏳ P3. RAG with LangChain and LangGraph
  1. ⏳ P3.1 User questions, including between quarters
  2. ☐ P3.2 State graph: search, answer with citations or say there is no evidence
  3. ☐ P3.3 Answer quality evaluation
* ⏳ P4. Analysis
  1. ⏳ P4.1 Method and example filters
* ⏳ P5. Governance and operations
  1. ⏳ P5.1 Rules: every figure has a source, no investment recommendations
  2. ☐ P5.2 Automatic weekly review
* ☐ P6. Learn by doing
  1. ☐ P6.1 Step-by-step guide for each block: command, what it does, common errors
  2. ☐ P6.2 Lessons other projects can reuse
