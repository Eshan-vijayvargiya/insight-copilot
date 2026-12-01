# Insight Copilot

Ask a business question in plain English about **28,663 real Bangkok Airbnb listings**. Three AI agents plan it,
write and run **read-only SQL**, fix their own mistakes, and explain the answer with a chart. Every step is shown:
the plan, the SQL, the rows and the chart.

**Live site:** https://eshan-vijayvargiya.github.io/insight-copilot/

## What it does

| You ask | The copilot |
|---|---|
| "Which neighbourhoods earn the most per listing?" | Joins listings, ranks districts, draws a bar chart |
| "How have reviews per year changed since 2015?" | Counts reviews by year, draws a line chart (the 2020-21 dip shows) |
| "Do listings with a pool charge more?" | Compares listings with and without the amenity |
| "Delete every listing in Vadhana" | Refuses: the guard and the read-only database both block it |
| "What's the weather in Mumbai?" | Says what it can answer instead; runs no SQL |

## How it works

```mermaid
flowchart LR
    Q[Question] --> P[Planner<br/>data or not? which tables? 1-3 steps]
    P -->|data| A[SQL Analyst<br/>writes SQLite, runs it,<br/>reads the error and retries x3]
    A --> G{Guard<br/>single SELECT only}
    G --> DB[(SQLite, opened read-only<br/>row cap 500, time cap 5 s)]
    DB --> A
    A --> R[Reporter<br/>answer, chart, follow-ups]
    P -->|chat / off-topic| R2[Short reply, no SQL]
```

- **Planner** sees a one-line description of each table and picks only the tables needed. That keeps the Analyst's
  prompt small and focused.
- **SQL Analyst** sees only those tables' columns plus notes about the data (prices in THB, outliers, how to compute
  occupancy). When SQLite returns an error, the error goes back to the model and it fixes its own query, up to 3 tries.
- **Reporter** writes 2-4 plain sentences using only numbers from the result, picks a bar, line or donut chart, and
  suggests follow-ups. A chart it gets wrong (missing column, text values) is replaced by a sensible automatic one.

**Safety: the AI can only read.** `guard.py` refuses anything but a single `SELECT`/`WITH` statement (it ignores
words inside strings and comments, and blocks `ATTACH`, `PRAGMA`, `load_extension`, data-changing CTEs...).
Separately, `runner.py` opens the database **read-only** with an SQLite authorizer, so even a query that slipped past
the guard could not change a row. Results are capped at 500 rows and 5 seconds.

**Free-plan friendly.** Groq's free plan allows 8,000 tokens a minute per model. Prompts are small (about 1,000
tokens per agent), answers are cached for 6 hours, short rate limits are waited out, `gpt-oss-120b` is the backup
model, and otherwise visitors are told how many seconds to wait. Each visitor can ask 6 questions a minute.

## The data

[Inside Airbnb](https://insideairbnb.com/get-the-data/) snapshot of Bangkok, 22 September 2026 (CC BY 4.0),
cleaned by `scripts/build_data.py` into six tables. Empty columns in this snapshot are dropped; text, photos and
URLs are left out to keep the database small (93 MB, 11.7 MB compressed in the repo).

| Table | Rows | One row per |
|---|---|---|
| listings | 28,663 | listing: district, room type, size, nightly price (THB), ratings, est. occupancy and revenue |
| hosts | 7,243 | host: years as host, superhost, listings count |
| reviews | 582,502 | review date (2011-2026), a proxy for stays over time |
| amenities | 659,469 | listing and one of the 60 most common amenities |
| calendar_monthly | 372,619 | listing and month: days still available over the next 12 months |
| neighbourhoods | 50 | Bangkok district |

## Tests (written test-first)

| Layer | File | Checks |
|---|---|---|
| Unit | `test_guard.py` | what may run: SELECTs pass; writes, multiple statements, PRAGMA, ATTACH, extensions refused |
| Unit | `test_runner.py` | read-only even without the guard, row cap, time cap, schema text, unpacking the database |
| Unit | `test_llm.py` | Groq client: retry, backup model, busy message, no account details leaked, JSON parsing |
| Unit | `test_agents.py` | each agent with a scripted model: clean plans, self-repair after SQL errors, chart checks |
| Unit | `test_data.py` | price, percent and flag cleaning; integrity of the built database (keys, ranges) |
| Unit | `tests/js/chart.test.mjs` | the SVG charts: bars, lines, donut, escaping, phone width |
| Integration | `test_api.py` | the HTTP API: full answer, cache, follow-ups, validation, rate limit, busy/failed AI |
| Integration | `test_ui.py` | the real page in Chromium: answer, agent steps, chart, SQL, table, CSV, errors |
| End-to-end | `test_e2e_live.py` | the deployed API with the real model (runs when `COPILOT_API_URL` is set) |

```
pip install -r backend/requirements.txt pytest httpx pytest-playwright
playwright install chromium
pytest
```

## Run it locally

```
cd backend
pip install -r requirements.txt
set GROQ_API_KEY=your_key          (Windows)    export GROQ_API_KEY=your_key   (Mac/Linux)
uvicorn main:app --reload
```
Open `docs/index.html?api=http://127.0.0.1:8000` through any static server (e.g. `python -m http.server` in `docs`).

## Deploy

1. **API on Render:** New, Blueprint, this repo (uses `render.yaml`), then add `GROQ_API_KEY` in Environment.
2. **Website on GitHub Pages:** Settings, Pages, deploy from branch `main`, folder `/docs`. Put the Render URL in `docs/config.js`.

## Files

```
backend/agents.py    Planner, SQL Analyst, Reporter and the ask() pipeline
backend/guard.py     read-only SQL guard
backend/runner.py    safe query runner, schema text, database unpacking
backend/llm.py       Groq client with rate-limit handling
backend/dataset.py   what the agents are told about the Bangkok data, example questions
backend/main.py      FastAPI: /api/ask, /api/schema, /api/examples, /api/health
scripts/build_data.py  Inside Airbnb files -> data/bangkok.db (+ .xz)
docs/                the website: index.html, styles.css, app.js, chart.js (SVG charts), config.js
tests/               unit, integration and end-to-end tests
```

## Limits and next steps

- The free server sleeps after 15 idle minutes, so the first question can take up to a minute.
- One city and one snapshot. Next: several cities and snapshots to compare markets and trends.
- Answers come from the model's reading of the rows; the SQL and rows are always shown so they can be checked.

## Credits

Data: Inside Airbnb, Bangkok, 22 September 2026, CC BY 4.0. Photos: Unsplash (credited on the page).
Not affiliated with Airbnb. Portfolio project by Eshan Vijayvargiya.
