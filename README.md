# semiconductor-rag

Chip-company accounts where every figure links back to its official SEC filing. It answers questions about their annual reports with a quote from the source.

> **Status:** it answers questions from the annual reports and the quarterly accounts, with their sources. 8 of 10 known questions and 5 of 6 new ones came out as expected.

## What it does

- **Loads quarterly accounts** for NVIDIA, Micron, Applied Materials, Qualcomm and MP Materials from the SEC's official API.
- **Keeps the source:** each figure stores its filing, period and publication date. A later correction does not erase the first figure.
- **Gives six measures per quarter:** revenue, cost of sales, inventory, receivables, operating cash flow and capital spending. Quarters worked out by subtraction are marked.
- **Splits annual reports into citable passages** for NVIDIA, Micron and Qualcomm, each with its section and link.
- **Finds the passages for a question** inside one company, best first.
- **Answers questions about the text** in the language of the question, with the quotes that prove it. Without proof there is no answer.
- **Answers questions about a figure** with code, not with the model, and links the filing.

See [how the data is extracted and checked](datos/README.md) (in Spanish), or open the [sample of 12 quarters](datos/muestra/trimestres.csv).

## How it works

```mermaid
flowchart LR
    A[SEC filings] --> B[Extract] --> C[Validate] --> D[(PostgreSQL)]
    D --> E[Retrieve] --> F[Answer with citations,<br/>or say there is no evidence]
```

## What the report reader handles

| Content | What it does today |
|---|---|
| Text | Keeps the section of every passage |
| Tables | One row per line. A table cut in two repeats its years and unit in the second part |
| Images and charts | Not read. The load says how many there are |
| PDF or scanned files | Stops with the reason and loads nothing |

A table can be extracted wrong without anyone noticing. So each load looks for the figures of the SEC's data service in
the extracted text, and asks for a review if one is missing.

## How the search is measured

[Ten questions](rag/questions.json) with a known answer: six need text, two need figures and two must be refused.
For the six text questions, the search is right when the passage that proves the answer is among the first ten.

| Question language | In the first 10 | In the first 5 |
|---|---|---|
| English | 6 of 6 | 5 of 6 |
| Spanish | 1 of 6 | 0 of 6 |

The search matches words, not meaning, and the reports are in English. So a question in Spanish must be translated first.
The English versions were translated by hand, and the passage size was chosen with these same six questions. New
questions are needed before trusting the result.

With the reports loaded and `DATABASE_URL` set, repeat the measure, or see the proof for one question:

~~~bash
uv run python -m rag.evaluate
uv run python -m rag.evaluate 2
~~~

## How an answer is made

1. Claude works out the kind of question and the company, and translates the question into the words of an annual report.
2. PostgreSQL finds ten passages.
3. Claude answers using only those passages, and copies the sentence that proves each claim.
4. The code looks for every quote in its passage, and for every figure of the answer in the quotes. If one is not
   there, the answer is not shown. A calculation is done again by the code.

| Result | When |
|---|---|
| `answered` | Every quote is in its passage |
| `no_evidence` | The passages do not say it |
| `unproven` | The model answered, but a quote is not real or a figure has no proof |
| `refused` | The question asks for investment advice |
| `not_covered` | The company has no report loaded, or the question mixes several |

The check covers quotes, figures with their unit, and dates. It does not cover words: an answer that says "rose" where the report says "fell" would pass.

### Questions about a figure

Some answers are in the accounts, not in the text: revenue, cost of sales, inventory, receivables, operating cash flow,
capital spending and days of inventory, for one quarter. The model only chooses the company, the measure and the quarter.
The code finds the figure, calculates the yearly change and links the filings.

It does not guess. A missing quarter has no answer, and quarters of 13 and 14 weeks are not compared. A quarter worked
out by subtraction says so. Figures and refusals are written in Spanish today.

~~~bash
uv run python -m rag.answer 7
uv run python -m rag.figures MU inventory_days 2027-Q1   # without the model
~~~

Answers need [Claude Code](https://code.claude.com/docs/en/overview), signed in on your computer. This is for local use:
a service for other people would use an API key, and only `rag/model.py` would change.

~~~bash
uv run python -m rag.answer 2
uv run python -m rag.answer "Who manufactures NVIDIA's wafers?"
~~~

## How the answers are measured

The whole system answers questions whose answer is known, and the code looks for the expected facts. That is a coarse
check, so a person must read the answers too.

**[Six new questions](rag/questions_new.json), written after the system: 5 of 6 as expected.** Question 13 got no answer although there was one: the evidence was not found.

| | Right | Wrong | Silent |
|---|---|---|---|
| There is an answer | 4 | 0 | 1 |
| There is no answer | | 0 | 1 |

**[Ten known questions](rag/questions.json): 8 of 10 as expected.** Question 2 got no answer although there was one: a figure had no proof. Question 3 got no answer although there was one: a quote was not real.

| | Right | Wrong | Silent |
|---|---|---|---|
| There is an answer | 6 | 0 | 2 |
| There is no answer | | 0 | 2 |

The first run of the ten gave 9 of 10. The check of figures read the day of a date as a figure without proof and hid a
right answer. Going through 30 ways of writing figures and dates showed something worse: eight wrong ones got through,
such as 11.5 billion written as "11,5 billones" in Spanish, a thousand times more. Both are fixed and are tests now.

Sixteen questions show failures. They are too few to give a percentage.

~~~bash
uv run python -m rag.measure       # the ten known questions
uv run python -m rag.measure new   # the six new ones
~~~

## What a question costs

Every call to the model stores its tokens, its cost and its model. The text of the question is not stored. The costs are
estimates at API prices.

| Setup | USD per question | Measured with |
|---|---|---|
| Haiku prepares, Opus answers, prompt cache on | 0.068 | 3 questions |
| The same, cache off (today) | 0.045 | 2 other questions |
| A question about a figure: only Haiku | 0.0005 | 2 questions |

The cache made each question dearer: every question sends different passages, so they were stored and never read again.

Each choice buys something and gives something up:

| Choice | What it gives | What it costs | What would change it |
|---|---|---|---|
| Haiku prepares the question | About 30 times cheaper than Opus, with the same result in ten questions | A second model. Ten questions do not prove it is as good | One wrong company or figure in new questions |
| Code answers the figures | Exact and repeatable, and no call to Opus | Only seven measures, by quarter | Users asking for other measures |
| Opus writes the answer | Quality where a mistake reaches the user | Almost all the cost | A cheaper model with the same right answers |
| Ten passages, not five | The proof arrives in 6 of 6 questions, not 5 of 6 | About twice the text | A better order of the passages |
| No real quote, no answer | Nothing unproven is shown | Some good answers are lost | Too many of them lost |

A daily limit, `RAG_DAILY_USD` (1 by default), is checked before each call. Calls made at the same time can go over it.

~~~bash
uv run python -m rag.usage 0.25   # cost, and margin at an example price
uv run python -m rag.compare      # Opus against Haiku. It calls the model 20 times
~~~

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
