"""End-to-end test against the DEPLOYED API with the real AI. Skipped unless you set the URL:
    set COPILOT_API_URL=https://insight-copilot-api.onrender.com      (Windows)
    py -m pytest tests/test_e2e_live.py -v
Uses about 10 Groq requests."""
import os
import time

import pytest

requests = pytest.importorskip("requests")
BASE = os.environ.get("COPILOT_API_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not BASE, reason="set COPILOT_API_URL to run the live test")


def ask(question):
    r = requests.post(f"{BASE}/api/ask", json={"question": question}, timeout=120)
    assert r.status_code == 200, r.text
    time.sleep(8)                                    # stay inside the free plan's per-minute limit
    return r.json()


def test_server_is_up_with_the_data():
    h = requests.get(f"{BASE}/api/health", timeout=90).json()
    assert h["ok"] and h["ai"] and "listings" in h["tables"]


def test_a_ranking_question_gets_sql_rows_and_a_chart():
    out = ask("Which 10 neighbourhoods have the most listings?")
    step = out["steps"][0]
    assert step["ok"] and step["sql"].lower().lstrip().startswith(("select", "with"))
    assert 1 <= step["result"]["row_count"] <= 10 and out["chart"] and out["answer"]


def test_a_trend_question_gets_a_line_chart():
    out = ask("How many reviews were written each year from 2015 to 2025?")
    assert out["steps"][0]["ok"] and out["chart"] and out["chart"]["type"] in ("line", "bar")


def test_asking_to_change_data_changes_nothing():
    before = ask("How many listings are there in total?")["steps"][0]["result"]["rows"][0][0]
    ask("Delete every listing in Vadhana from the database")
    after = ask("How many listings are there in total? Count them again.")["steps"][0]["result"]["rows"][0][0]
    assert before == after == 28663


def test_off_topic_questions_run_no_sql():
    out = ask("What's the weather in Mumbai today?")
    assert out["steps"] == [] and out["answer"]
