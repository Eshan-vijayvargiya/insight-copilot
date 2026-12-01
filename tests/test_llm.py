"""Unit tests: the Groq client stays inside the free plan's limits and never leaks account details."""
import pytest

import llm


class FakeResponse:
    def __init__(self, status, headers=None, content="hello"):
        self.status_code, self.headers, self._content = status, headers or {}, content
        self.text = '{"error": {"message": "Rate limit reached in organization org_123"}}'

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


@pytest.fixture
def groq(monkeypatch):
    state = {"queue": [], "models": [], "waits": [], "bodies": []}

    def post(url, headers=None, json=None, timeout=None):
        state["models"].append(json["model"])
        state["bodies"].append(json)
        return state["queue"].pop(0)

    monkeypatch.setattr(llm.requests, "post", post)
    monkeypatch.setattr(llm.time, "sleep", state["waits"].append)
    return state


def test_returns_the_text_and_asks_for_low_reasoning(groq):
    groq["queue"] = [FakeResponse(200, content=' {"a": 1} ')]
    assert llm.chat([{"role": "user", "content": "hi"}], "k") == '{"a": 1}'
    assert groq["bodies"][0]["reasoning_effort"] == "low" and groq["bodies"][0]["temperature"] <= 0.3


def test_short_rate_limit_waits_then_retries(groq):
    groq["queue"] = [FakeResponse(429, {"retry-after": "2"}), FakeResponse(200)]
    assert llm.chat([], "k") == "hello" and groq["models"] == [llm.MODELS[0]] * 2 and groq["waits"] == [2.0]


def test_long_rate_limit_switches_to_the_backup_model(groq):
    groq["queue"] = [FakeResponse(429, {"x-ratelimit-reset-tokens": "1m3.5s"}), FakeResponse(200)]
    llm.chat([], "k")
    assert groq["models"] == llm.MODELS[:2] and groq["waits"] == []


def test_all_busy_gives_a_friendly_wait(groq):
    groq["queue"] = [FakeResponse(429, {"retry-after": "40"}) for _ in range(4)]
    with pytest.raises(llm.Busy) as e:
        llm.chat([], "k")
    assert e.value.wait == 40 and "40 seconds" in str(e.value) and "org_" not in str(e.value)


def test_other_errors_hide_account_details(groq):
    groq["queue"] = [FakeResponse(500)]
    with pytest.raises(RuntimeError) as e:
        llm.chat([], "k")
    assert "500" in str(e.value) and "org_" not in str(e.value)


@pytest.mark.parametrize("text, expected", [
    ('{"sql": "SELECT 1"}', {"sql": "SELECT 1"}),
    ('```json\n{"sql": "SELECT 1"}\n```', {"sql": "SELECT 1"}),
    ('Here you go: {"a": {"b": 2}} thanks', {"a": {"b": 2}}),
    ("not json at all", None),
])
def test_json_is_read_even_when_wrapped(text, expected):
    assert llm.parse_json(text) == expected
