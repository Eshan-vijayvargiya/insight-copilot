"""Integration tests for the website: the real page in Chromium with stand-in API answers.
Needs:  pip install pytest-playwright  and  playwright install chromium"""
import functools
import http.server
import json
import threading
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
DOCS = Path(__file__).resolve().parents[1] / "docs"

RESULT = {"columns": ["neighbourhood", "listings", "avg_price_thb_under_50k"],
          "rows": [["Vadhana", 4135, 2900.4], ["Huai Khwang", 3866, 1500.0], ["Khlong Toei", 3536, 2100.0]],
          "row_count": 3, "truncated": False, "ms": 12}
ANSWER = {
    "question": "Top neighbourhoods?", "cached": False, "ms": 2300,
    "plan": {"kind": "data", "tables": ["listings"], "steps": ["Listings and average price per neighbourhood"], "reply": ""},
    "steps": [{"question": "Listings and average price per neighbourhood", "ok": True,
               "sql": "SELECT neighbourhood, COUNT(*) AS listings FROM listings GROUP BY 1 ORDER BY 2 DESC LIMIT 10",
               "result": RESULT, "attempts": [{"sql": "SELECT hood FROM listings", "error": "no such column: hood"},
                                              {"sql": "SELECT neighbourhood ...", "error": None}]}],
    "answer": "Vadhana has the most listings (4,135) <b>at</b> about 2,900 THB a night.",
    "chart": {"type": "bar", "step": 0, "x": "neighbourhood", "y": "listings", "title": "Listings by neighbourhood"},
    "follow_ups": ["Which of these has the best ratings?", "How does price change by room type?"],
    "trace": [{"agent": "Planner", "detail": "data: Listings per neighbourhood"},
              {"agent": "SQL Analyst", "detail": "2 attempt(s), 3 rows"}, {"agent": "Reporter", "detail": "chart: bar"}],
}
SCHEMA = {"listings": {"columns": ["listing_id", "neighbourhood", "price_thb"], "types": ["INTEGER", "TEXT", "REAL"],
                       "rows": 28663, "about": "one row per Airbnb listing"},
          "reviews": {"columns": ["listing_id", "review_date"], "types": ["INTEGER", "TEXT"], "rows": 582502,
                      "about": "one row per guest review"}}


@pytest.fixture(scope="module")
def site():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:
            pytest.skip(f"Chromium not available: {e}")
        yield b
        b.close()


class FakeAPI:
    def __init__(self, *answers):
        self.answers, self.asks = list(answers), []

    def __call__(self, route):
        req, url = route.request, route.request.url
        if "/api/" not in url:
            return route.continue_() if url.startswith("http://127.0.0.1") else route.abort()
        if url.endswith("/api/health"):
            return route.fulfill(json={"ok": True, "ai": True, "tables": list(SCHEMA)})
        if url.endswith("/api/schema"):
            return route.fulfill(json=SCHEMA)
        if url.endswith("/api/examples"):
            return route.fulfill(json=["Top neighbourhoods?", "Reviews per year?"])
        if url.endswith("/api/ask"):
            self.asks.append(json.loads(req.post_data))
            a = self.answers.pop(0) if self.answers else ANSWER
            if isinstance(a, tuple):
                return route.fulfill(status=a[0], json={"detail": a[1]})
            return route.fulfill(json=a)
        return route.fulfill(status=404, json={})


def open_page(browser, site, api):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.route("**/*", api)
    page.goto(f"{site}/index.html?api={site}")
    page.wait_for_selector("#examples button")
    return page


def test_asking_shows_answer_agents_chart_sql_and_table(browser, site):
    api = FakeAPI()
    page = open_page(browser, site, api)
    page.click("#examples button >> nth=0")
    page.wait_for_selector("#answer .text")
    assert api.asks[0] == {"question": "Top neighbourhoods?", "history": []}
    assert "Vadhana has the most listings" in page.text_content("#answer .text")
    assert "<b>" in page.text_content("#answer .text")                       # shown as text, never as HTML
    assert page.locator("#pipeline .node.done").count() == 3
    assert page.locator("#chart svg rect.bar").count() == 3
    assert "GROUP BY" in page.text_content("#sql") and "Fixed after 2 tries" in page.text_content("#sql")
    assert page.locator("#table tbody tr").count() == 3
    page.close()


def test_follow_up_sends_the_conversation(browser, site):
    api = FakeAPI()
    page = open_page(browser, site, api)
    page.fill("#q", "Top neighbourhoods?")
    page.click("#ask-btn")
    page.wait_for_selector("#followups button")
    page.click("#followups button >> nth=0")
    page.wait_for_function("document.querySelectorAll('#followups button').length && window.__asks === 2")
    assert api.asks[1]["question"] == "Which of these has the best ratings?"
    assert api.asks[1]["history"][0][0] == "Top neighbourhoods?"
    page.close()


def test_busy_and_rate_limit_messages_are_shown(browser, site):
    api = FakeAPI((503, "The copilot is busy right now. Please try again in about 30 seconds."))
    page = open_page(browser, site, api)
    page.fill("#q", "anything")
    page.press("#q", "Enter")
    page.wait_for_selector("#answer .error")
    assert "30 seconds" in page.text_content("#answer .error")
    assert page.is_enabled("#ask-btn")
    page.close()


def test_data_section_lists_tables_from_the_api(browser, site):
    page = open_page(browser, site, FakeAPI())
    page.wait_for_selector("#tables .table-card")
    text = page.text_content("#tables")
    assert "listings" in text and "28,663" in text and "review_date" in text
    page.close()


def test_csv_download_has_the_result_rows(browser, site):
    page = open_page(browser, site, FakeAPI())
    page.click("#examples button >> nth=0")
    page.wait_for_selector("#csv")
    with page.expect_download() as d:
        page.click("#csv")
    csv = Path(d.value.path()).read_text(encoding="utf-8-sig")
    assert csv.splitlines()[0] == "neighbourhood,listings,avg_price_thb_under_50k" and "Vadhana,4135,2900.4" in csv
    page.close()


# ---------- look and feel (written before the 3D / glass / button work) ----------
class SleepyAPI(FakeAPI):
    """The free server is asleep for the first few health checks, then wakes up."""

    def __init__(self, naps):
        super().__init__()
        self.naps = naps

    def __call__(self, route):
        if route.request.url.endswith("/api/health") and self.naps > 0:
            self.naps -= 1
            return route.abort()
        return super().__call__(route)


def test_no_photo_names_or_credits_on_the_page(browser, site):
    page = open_page(browser, site, FakeAPI())
    text = page.inner_text("body")
    assert "Photo" not in text and "Unsplash" not in text
    page.close()


def test_cards_tilt_in_3d_under_the_pointer(browser, site):
    page = open_page(browser, site, FakeAPI())
    card = page.locator(".console")
    box = card.bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.85, box["y"] + 40)
    page.wait_for_timeout(250)
    assert "matrix3d" in page.evaluate("getComputedStyle(document.querySelector('.console')).transform")
    page.close()


def test_buttons_ripple_when_pressed(browser, site):
    page = open_page(browser, site, FakeAPI())
    page.click("#ask-btn")
    assert page.locator("#ask-btn .ripple").count() >= 1
    page.close()


def test_sections_and_steps_are_glass(browser, site):
    page = open_page(browser, site, FakeAPI())
    blur = page.evaluate("getComputedStyle(document.querySelector('.step')).backdropFilter")
    assert "blur" in blur
    page.close()


def test_status_waits_for_a_sleeping_server_then_turns_online(browser, site):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.route("**/*", SleepyAPI(naps=3))
    page.add_init_script("window.COPILOT_RETRY_MS = 60")
    page.goto(f"{site}/index.html?api={site}")
    page.wait_for_function("document.getElementById('status').textContent.includes('online')", timeout=5000)
    page.close()


# ---------- written after the live site showed a one-off "didn't answer", and asked for photos behind the glass ----------
def test_a_failed_answer_is_retried_once_quietly(browser, site):
    api = FakeAPI((502, "The AI service didn't answer. Please try again in a moment."), ANSWER)
    page = open_page(browser, site, api)
    page.click("#examples button >> nth=0")
    page.wait_for_selector("#answer .text", timeout=8000)
    assert len(api.asks) == 2 and "Vadhana" in page.text_content("#answer .text")
    page.close()


def test_backgrounds_are_real_photos_behind_glass_not_colour_glows(browser, site):
    page = open_page(browser, site, FakeAPI())
    assert page.locator(".orb").count() == 0
    srcs = page.eval_on_selector_all(".backdrop img", "els => els.map(e => e.getAttribute('src'))")
    assert len(srcs) >= 3 and all(s.startswith("https://images.unsplash.com/") for s in srcs)
    for section in ("ask", "how", "data"):
        page.locator(f"#{section} h2").scroll_into_view_if_needed()
        page.wait_for_function(f"document.querySelector('.backdrop img.on')?.dataset.for === '{section}'", timeout=3000)
    assert "blur" in page.evaluate("getComputedStyle(document.querySelector('.console')).backdropFilter")
    page.close()
