"""Integration tests: the HTTP API with the agents, the guard and the database wired together.
Only the AI model is scripted. Needs:  pip install -r backend/requirements.txt pytest httpx"""
import importlib

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import llm  # noqa: E402
from conftest import ScriptedLLM  # noqa: E402

PLAN = {"kind": "data", "tables": ["orders", "order_payments"], "steps": ["Paid amount per order status"]}
SQL = {"sql": "SELECT o.order_status AS status, ROUND(SUM(p.payment_value)) AS paid FROM orders o "
              "JOIN order_payments p USING (order_id) GROUP BY 1 ORDER BY paid DESC"}
REPORT = {"answer": "Delivered orders brought in 285.", "chart": {"type": "bar", "step": 0, "x": "status", "y": "paid"},
          "follow_ups": ["Which state pays most?"]}


@pytest.fixture
def api(monkeypatch, tiny_db):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("DATA_DB", str(tiny_db))
    import main
    main = importlib.reload(main)
    script = ScriptedLLM()
    monkeypatch.setattr(main, "model", script)
    with TestClient(main.app) as client:
        yield client, script, main


def test_health_schema_and_examples(api):
    client, _, _ = api
    h = client.get("/api/health").json()
    assert h["ok"] and h["ai"] and "orders" in h["tables"]
    schema = client.get("/api/schema").json()
    assert schema["orders"]["rows"] == 3 and "order_status" in schema["orders"]["columns"]
    assert len(client.get("/api/examples").json()) >= 6


def test_ask_runs_the_three_agents_and_returns_everything_the_page_needs(api):
    client, script, _ = api
    script.replies += [PLAN, SQL, REPORT]
    r = client.post("/api/ask", json={"question": "How much was paid per order status?"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["answer"].startswith("Delivered") and out["chart"]["type"] == "bar"
    assert out["steps"][0]["sql"].startswith("SELECT") and out["steps"][0]["result"]["rows"][0] == ["delivered", 285.0]
    assert [t["agent"] for t in out["trace"]] == ["Planner", "SQL Analyst", "Reporter"] and out["cached"] is False


def test_the_same_question_is_answered_from_cache_without_the_ai(api):
    client, script, _ = api
    script.replies += [PLAN, SQL, REPORT]
    client.post("/api/ask", json={"question": "Paid per status?"})
    calls = len(script.seen)
    again = client.post("/api/ask", json={"question": "  paid per STATUS? "}).json()
    assert again["cached"] is True and len(script.seen) == calls


def test_follow_up_questions_carry_the_conversation(api):
    client, script, _ = api
    script.replies += [{"kind": "chat", "reply": "Sure."}]
    client.post("/api/ask", json={"question": "and for 2018?", "history": [["Orders per year?", "2017: 1, 2018: 2"]]})
    planner_prompt = script.seen[0]["messages"]
    assert planner_prompt[1]["content"] == "Orders per year?" and planner_prompt[-1]["content"] == "and for 2018?"


def test_bad_input_is_rejected(api):
    client, _, _ = api
    assert client.post("/api/ask", json={"question": ""}).status_code == 422
    assert client.post("/api/ask", json={"question": "x" * 401}).status_code == 422


def test_rate_limit_per_visitor(api):
    client, script, main = api
    script.replies += [{"kind": "chat", "reply": "hi"}] * 20
    codes = [client.post("/api/ask", json={"question": f"hello {i}"}).status_code for i in range(main.PER_MINUTE + 1)]
    assert codes[:-1] == [200] * main.PER_MINUTE and codes[-1] == 429


def test_busy_ai_and_broken_ai_are_reported_plainly(api, monkeypatch):
    client, _, main = api
    monkeypatch.setattr(main, "model", ScriptedLLM(llm.Busy(30)))
    busy = client.post("/api/ask", json={"question": "q1"})
    assert busy.status_code == 503 and "30 seconds" in busy.json()["detail"]
    monkeypatch.setattr(main, "model", ScriptedLLM(RuntimeError("Groq error 500 org_123")))
    broken = client.post("/api/ask", json={"question": "q2"})
    assert broken.status_code == 502 and "org_" not in broken.json()["detail"]


def test_no_key_means_503(monkeypatch, tiny_db):
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("DATA_DB", str(tiny_db))
    import main
    main = importlib.reload(main)
    with TestClient(main.app) as client:
        assert client.post("/api/ask", json={"question": "hi"}).status_code == 503
