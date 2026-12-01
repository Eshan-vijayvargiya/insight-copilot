"""Groq client shared by all three agents. The free plan allows 8,000 tokens a minute per model, so it waits
out short limits, falls back to a second model, and otherwise raises Busy with a wait time safe to show users."""
import json
import math
import os
import re
import time

import requests

URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS = list(dict.fromkeys(m.strip() for m in os.environ.get(
    "GROQ_MODELS", "openai/gpt-oss-20b,openai/gpt-oss-120b").split(",") if m.strip()))
RETRY_WAIT_MAX = 8


class Busy(RuntimeError):
    def __init__(self, wait):
        self.wait = wait
        super().__init__(f"The copilot is busy right now. Please try again in about {wait} seconds.")


def _seconds(value):
    v = str(value or "").strip()
    if re.fullmatch(r"\d+(\.\d+)?", v):
        return float(v)
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", v)
    return sum(float(n) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[u] for n, u in parts) or None


def _wait_from(r):
    for h in ("retry-after", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        w = _seconds(r.headers.get(h))
        if w:
            return w
    return 20.0


def chat(messages, api_key, max_tokens=900):
    """One model call that returns the reply text."""
    soonest = None
    for model in MODELS:
        for attempt in range(2):
            body = {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
            if model.startswith("openai/gpt-oss"):
                body["reasoning_effort"] = "low"
            r = requests.post(URL, headers={"Authorization": f"Bearer {api_key}"}, json=body, timeout=45)
            if r.status_code == 429:
                wait = _wait_from(r)
                if attempt == 0 and wait <= RETRY_WAIT_MAX:
                    time.sleep(wait)
                    continue
                soonest = wait if soonest is None else min(soonest, wait)
                break
            if r.status_code != 200:
                raise RuntimeError(f"Groq error {r.status_code}")        # the body can hold account details
            return (r.json()["choices"][0]["message"].get("content") or "").strip()
    raise Busy(max(5, math.ceil(soonest or 20)))


def parse_json(text):
    """The first JSON object in the model's reply, even inside ``` fences or a sentence. None if there isn't one."""
    t = (text or "").strip()
    for candidate in (t, re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()):
        try:
            v = json.loads(candidate)
            return v if isinstance(v, dict) else None
        except ValueError:
            pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            v = json.loads(t[start:end + 1])
            return v if isinstance(v, dict) else None
        except ValueError:
            return None
    return None
