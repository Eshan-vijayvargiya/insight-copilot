"""Unit tests: the three agents (Planner, SQL Analyst, Reporter) with a scripted model on a tiny database."""
import agents
from conftest import ScriptedLLM


# ---------- Planner ----------
def test_planner_returns_a_clean_plan(tiny_db):
    llm = ScriptedLLM({"kind": "data", "tables": ["orders", "customers", "nope"], "steps": ["Orders per state"]})
    plan = agents.plan("How many orders per state?", tiny_db, llm)
    assert plan == {"kind": "data", "tables": ["orders", "customers"], "steps": ["Orders per state"], "reply": ""}
    assert "orders" in llm.seen[0]["messages"][0]["content"]          # it was shown the tables


def test_planner_falls_back_safely_on_bad_output(tiny_db):
    plan = agents.plan("Revenue by month?", tiny_db, ScriptedLLM("sorry I can't do JSON"))
    assert plan["kind"] == "data" and plan["steps"] == ["Revenue by month?"] and "orders" in plan["tables"]


def test_planner_keeps_at_most_three_steps_and_passes_chat_replies(tiny_db):
    many = agents.plan("q", tiny_db, ScriptedLLM({"kind": "data", "tables": ["orders"], "steps": list("abcde")}))
    assert many["steps"] == ["a", "b", "c"]
    chat = agents.plan("hi", tiny_db, ScriptedLLM({"kind": "chat", "reply": "Hi! Ask me about orders."}))
    assert chat["kind"] == "chat" and chat["reply"].startswith("Hi")


# ---------- SQL Analyst ----------
def test_analyst_fixes_its_own_sql_after_an_error(tiny_db):
    llm = ScriptedLLM({"sql": "SELECT state, COUNT(*) FROM customers GROUP BY 1"},
                      '```json\n{"sql": "SELECT customer_state AS state, COUNT(*) AS customers FROM customers GROUP BY 1 ORDER BY 1"}\n```')
    out = agents.analyse("Customers per state", ["customers"], tiny_db, llm)
    assert out["ok"] and out["result"]["columns"] == ["state", "customers"] and len(out["attempts"]) == 2
    assert "no such column: state" in llm.seen[1]["messages"][-1]["content"]       # the error was fed back


def test_analyst_refusals_count_as_attempts_and_it_gives_up_after_three(tiny_db):
    llm = ScriptedLLM({"sql": "DELETE FROM orders"}, {"sql": "SELECT nope FROM orders"}, {"bad": "json"})
    out = agents.analyse("Delete everything", ["orders"], tiny_db, llm)
    assert not out["ok"] and len(out["attempts"]) == 3 and "read data" in out["attempts"][0]["error"]
    assert out["error"]


def test_analyst_only_shows_the_tables_the_planner_chose(tiny_db):
    llm = ScriptedLLM({"sql": "SELECT COUNT(*) AS n FROM sellers"})
    agents.analyse("How many sellers?", ["sellers"], tiny_db, llm)
    system = llm.seen[0]["messages"][0]["content"]
    assert "sellers(" in system and "orders(" not in system


# ---------- Reporter ----------
RESULT = {"columns": ["state", "revenue"], "rows": [["SP", 165.0], ["RJ", 120.0]], "row_count": 2, "truncated": False}


def test_reporter_keeps_a_valid_chart_and_cleans_the_text():
    llm = ScriptedLLM({"answer": "**SP** leads with R$165.", "chart": {"type": "bar", "step": 0, "x": "state", "y": "revenue",
                                                                        "title": "Revenue by state"},
                       "follow_ups": ["a", "b", "c", "d"]})
    out = agents.report("Revenue by state?", [{"question": "q", "ok": True, "result": RESULT}], llm)
    assert out["answer"] == "SP leads with R$165." and out["chart"]["type"] == "bar" and out["follow_ups"] == ["a", "b", "c"]


def test_reporter_replaces_a_broken_chart_with_a_sensible_one():
    llm = ScriptedLLM({"answer": "SP leads.", "chart": {"type": "bar", "x": "nope", "y": "revenue"}})
    chart = agents.report("q", [{"question": "q", "ok": True, "result": RESULT}], llm)["chart"]
    assert chart == {"type": "bar", "step": 0, "x": "state", "y": "revenue", "title": "revenue by state"}


def test_reporter_without_results_says_so_plainly():
    out = agents.report("q", [{"question": "q", "ok": False, "error": "no such column", "attempts": []}], ScriptedLLM())
    assert "couldn't" in out["answer"].lower() and out["chart"] is None


def test_auto_chart_picks_line_for_time_series_and_none_for_single_numbers():
    months = {"columns": ["month", "orders"], "rows": [["2018-01", 5], ["2018-02", 7]]}
    assert agents.auto_chart([{"ok": True, "result": months}])["type"] == "line"
    single = {"columns": ["orders"], "rows": [[42]]}
    assert agents.auto_chart([{"ok": True, "result": single}]) is None


# ---------- the whole team ----------
def test_ask_runs_planner_analyst_and_reporter_in_order(tiny_db):
    llm = ScriptedLLM(
        {"kind": "data", "tables": ["orders", "order_payments"], "steps": ["Paid amount per order status"]},
        {"sql": "SELECT o.order_status AS status, ROUND(SUM(p.payment_value)) AS paid FROM orders o "
                "JOIN order_payments p USING (order_id) GROUP BY 1 ORDER BY paid DESC"},
        {"answer": "Delivered orders brought in R$285.", "chart": {"type": "bar", "step": 0, "x": "status", "y": "paid"},
         "follow_ups": ["Which state pays most?"]})
    out = agents.ask("How much was paid per order status?", tiny_db, llm)
    assert out["plan"]["kind"] == "data" and out["steps"][0]["result"]["rows"] == [["delivered", 285.0], ["canceled", 38.0]]
    assert out["answer"].startswith("Delivered") and out["chart"]["x"] == "status" and out["ms"] >= 0
    assert [a["agent"] for a in out["trace"]] == ["Planner", "SQL Analyst", "Reporter"]


def test_ask_answers_chat_questions_without_running_sql(tiny_db):
    llm = ScriptedLLM({"kind": "off_topic", "reply": "I can only answer questions about this dataset."})
    out = agents.ask("What's the weather?", tiny_db, llm)
    assert out["steps"] == [] and out["answer"].startswith("I can only") and len(llm.seen) == 1


def test_reporter_is_told_the_data_caveats(monkeypatch):
    monkeypatch.setitem(agents.DATASET, "caveats", "2026 is a partial year.")
    llm = ScriptedLLM({"answer": "ok"})
    agents.report("Reviews per year?", [{"question": "q", "ok": True, "result": RESULT}], llm)
    system = llm.seen[0]["messages"][0]["content"]
    assert "2026 is a partial year." in system and "can answer with numbers" in system


def test_planner_copes_with_a_single_string_instead_of_a_list(tiny_db):
    plan = agents.plan("q", tiny_db, ScriptedLLM({"kind": "data", "tables": "orders", "steps": "Orders per state"}))
    assert plan["tables"] == ["orders"] and plan["steps"] == ["Orders per state"]


def test_reporter_copes_with_follow_ups_given_as_one_string():
    steps = [{"question": "q", "ok": True, "sql": "s", "attempts": [],
              "result": {"columns": ["a", "n"], "rows": [["x", 1], ["y", 2]], "row_count": 2, "truncated": False}}]
    r = agents.report("q", steps, ScriptedLLM({"answer": "ok", "follow_ups": "What about 2025?"}))
    assert r["follow_ups"] == ["What about 2025?"]
