"""Three agents that answer business questions from the database:

  Planner     -> decides if it's a data question, which tables it needs, and splits it into at most 3 steps
  SQL Analyst -> writes one read-only SQLite query per step, runs it, and fixes its own SQL from the error (3 tries)
  Reporter    -> turns the rows into a short answer, picks a chart and suggests follow-up questions

`llm` is any function that takes chat messages and returns the reply text (Groq in production, a script in tests).
"""
import re
import time

import runner
from llm import parse_json

DATASET = {"name": "the database", "notes": "", "describe": {}}    # filled in by dataset.py for the real data
MAX_STEPS, MAX_TRIES, SHOW_ROWS = 3, 3, 25

PLANNER = """You are the Planner in a data copilot for {name}. Tables:
{overview}
Reply with JSON only: {{"kind": "data" | "chat" | "off_topic", "tables": [...], "steps": [...], "reply": ""}}
- data: the question needs numbers from these tables. "steps": usually one precise restatement of the question;
  up to 3 only if it has clearly separate parts. "tables": every table the SQL will need.
- chat: greetings or questions about the data itself (tables, period, what you can do). Answer in "reply".
- off_topic: anything else. In "reply", say in one sentence what you can answer instead."""

ANALYST = """You are the SQL Analyst in a data copilot for {name}. Write SQLite SQL. Schema:
{schema}
{notes}
Rules: exactly one SELECT or WITH statement. Never SELECT *. Give computed columns short snake_case aliases.
Top-N questions: ORDER BY + LIMIT (10 unless asked). Round money to 0 decimals and rates or averages to 1.
Use SQLite functions only (strftime, julianday, ROUND, CAST, COALESCE).
Reply with JSON only: {{"sql": "...", "reason": "one short line"}}"""

REPORTER = """You are the Reporter in a data copilot for {name}. Turn the query results below into an answer for a
busy manager. Reply with JSON only:
{{"answer": "2-4 plain sentences with the key numbers, no markdown",
  "chart": {{"type": "bar" | "line" | "pie" | "none", "step": 0, "x": "column", "y": "numeric column", "title": "..."}},
  "follow_ups": ["three short follow-up questions that these tables can answer with numbers"]}}
Use line for time series, bar for comparisons, pie only for shares with 6 parts or fewer, none for single values.
Use only numbers that appear in the results. Don't guess causes the data can't show.
{notes}"""


def as_list(v):
    """Models sometimes give one string where a list was asked for."""
    return v if isinstance(v, list) else [v] if isinstance(v, str) and v.strip() else []


def plain(text):
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", str(text or ""))
    text = re.sub(r"(?m)^\s*[*-]\s+", "• ", text)
    return re.sub(r"(?m)^#+\s*", "", text).replace("*", "").strip()


def overview(db_path):
    s, d = runner.schema(db_path), DATASET["describe"]
    return "\n".join(f"- {t} ({s[t]['rows']:,} rows): {d.get(t, ', '.join(s[t]['columns'][:12]))}" for t in s)


def plan(question, db_path, llm, history=None):
    known = list(runner.schema(db_path))
    messages = [{"role": "system", "content": PLANNER.format(name=DATASET["name"], overview=overview(db_path))}]
    for q, a in (history or [])[-2:]:                       # so "and in 2024?" makes sense
        messages += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    messages.append({"role": "user", "content": question})
    p = parse_json(llm(messages)) or {}
    kind = p.get("kind") if p.get("kind") in ("data", "chat", "off_topic") else "data"
    tables = [t for t in as_list(p.get("tables")) if t in known] or known
    steps = [str(s).strip() for s in as_list(p.get("steps")) if str(s).strip()][:MAX_STEPS] or [question]
    if kind != "data":
        return {"kind": kind, "tables": [], "steps": [], "reply": plain(p.get("reply")) or
                "I can answer questions about this dataset. Try one of the examples."}
    return {"kind": "data", "tables": tables, "steps": steps, "reply": ""}


def analyse(step, tables, db_path, llm):
    system = ANALYST.format(name=DATASET["name"], schema=runner.schema_text(db_path, tables), notes=DATASET["notes"])
    messages = [{"role": "system", "content": system}, {"role": "user", "content": step}]
    attempts, sql = [], ""
    for _ in range(MAX_TRIES):
        reply = llm(messages)
        sql = str((parse_json(reply) or {}).get("sql") or "").strip()
        try:
            if not sql:
                raise runner.QueryError("The reply had no SQL. Reply with JSON containing \"sql\".")
            result = runner.run(sql, db_path)
            attempts.append({"sql": sql, "error": None})
            return {"question": step, "ok": True, "sql": sql, "result": result, "attempts": attempts}
        except runner.QueryError as e:
            attempts.append({"sql": sql, "error": str(e)})
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": f"That failed: {e}. Fix it and reply with JSON only."}]
    return {"question": step, "ok": False, "sql": sql, "error": attempts[-1]["error"], "attempts": attempts}


def _numeric(rows, i):
    vals = [r[i] for r in rows if r[i] is not None]
    return bool(vals) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals)


def _timeish(name, rows, i):
    return bool(re.search(r"month|date|year|week|day|quarter", name, re.I)) or \
        all(isinstance(r[i], str) and re.fullmatch(r"\d{4}(-\d{2}){0,2}", r[i]) for r in rows[:5])


def auto_chart(steps):
    for n, s in enumerate(steps):
        res = s.get("result") if s.get("ok") else None
        if not res or len(res["columns"]) < 2 or len(res["rows"]) < 2:
            continue
        cols, rows = res["columns"], res["rows"]
        x = next((i for i in range(len(cols)) if not _numeric(rows, i)), 0)
        y = next((i for i in range(len(cols)) if i != x and _numeric(rows, i)), None)
        if y is None:
            continue
        kind = "line" if _timeish(cols[x], rows, x) else "bar"
        return {"type": kind, "step": n, "x": cols[x], "y": cols[y], "title": f"{cols[y]} by {cols[x]}"}
    return None


def _valid_chart(c, steps):
    if not isinstance(c, dict) or c.get("type") not in ("bar", "line", "pie"):
        return None
    n = c.get("step", 0) if isinstance(c.get("step", 0), int) else 0
    if not (0 <= n < len(steps)) or not steps[n].get("ok"):
        return None
    cols, rows = steps[n]["result"]["columns"], steps[n]["result"]["rows"]
    if c.get("x") not in cols or c.get("y") not in cols or not _numeric(rows, cols.index(c["y"])) or len(rows) < 2:
        return None
    if c["type"] == "pie" and len(rows) > 8:
        return None
    return {"type": c["type"], "step": n, "x": c["x"], "y": c["y"], "title": str(c.get("title") or f"{c['y']} by {c['x']}")}


def report(question, steps, llm):
    good = [s for s in steps if s.get("ok")]
    if not good:
        why = next((s.get("error") for s in steps if s.get("error")), "no result")
        return {"answer": f"I couldn't get an answer from the data ({why}). Try rephrasing or asking something narrower.",
                "chart": None, "follow_ups": []}
    blocks = []
    for n, s in enumerate(steps):
        if s.get("ok"):
            r = s["result"]
            lines = [" | ".join(r["columns"])] + [" | ".join(str(v) for v in row) for row in r["rows"][:SHOW_ROWS]]
            more = f"(showing {SHOW_ROWS} of {r['row_count']}{'+' if r['truncated'] else ''} rows)" if r["row_count"] > SHOW_ROWS else ""
            blocks.append(f"Step {n}: {s['question']}\n" + "\n".join(lines) + f"\n{more}")
    messages = [{"role": "system", "content": REPORTER.format(name=DATASET["name"], notes=DATASET.get("caveats", ""))},
                {"role": "user", "content": f"Question: {question}\n\n" + "\n\n".join(blocks)}]
    p = parse_json(llm(messages)) or {}
    chart_spec = p.get("chart")
    chart = None if isinstance(chart_spec, dict) and chart_spec.get("type") == "none" else \
        (_valid_chart(chart_spec, steps) or auto_chart(steps))
    return {"answer": plain(p.get("answer")) or "Here are the results.", "chart": chart,
            "follow_ups": [plain(f) for f in as_list(p.get("follow_ups")) if str(f).strip()][:3]}


def ask(question, db_path, llm, history=None):
    start, trace = time.monotonic(), []
    p = plan(question, db_path, llm, history)
    trace.append({"agent": "Planner", "detail": f"{p['kind']}: " + ("; ".join(p["steps"]) or p["reply"]),
                  "tables": p["tables"]})
    if p["kind"] != "data":
        return {"question": question, "plan": p, "steps": [], "answer": p["reply"], "chart": None, "follow_ups": [],
                "trace": trace, "ms": round((time.monotonic() - start) * 1000)}
    steps = []
    for s in p["steps"]:
        out = analyse(s, p["tables"], db_path, llm)
        steps.append(out)
        trace.append({"agent": "SQL Analyst", "detail": f"{len(out['attempts'])} attempt(s), " +
                      (f"{out['result']['row_count']} rows" if out["ok"] else f"failed: {out['error']}")})
    r = report(question, steps, llm)
    trace.append({"agent": "Reporter", "detail": "chart: " + (r["chart"]["type"] if r["chart"] else "none")})
    return {"question": question, "plan": p, "steps": steps, **r, "trace": trace,
            "ms": round((time.monotonic() - start) * 1000)}
