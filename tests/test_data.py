"""Tests for the data build: the small cleaning helpers (unit) and the finished database (integrity checks)."""
import sqlite3
from pathlib import Path

import pytest

import build_data as b
import runner

DB = Path(__file__).resolve().parents[1] / "data" / "bangkok.db"
runner.ensure_db(DB)                     # unpack data/bangkok.db.xz from the repo if needed


@pytest.mark.parametrize("raw, expected", [("$1,338.49", 1338.49), ("1200", 1200.0), ("", None), (None, None), ("abc", None)])
def test_price_text_becomes_a_number(raw, expected):
    assert b.money(raw) == expected


@pytest.mark.parametrize("raw, expected", [("95%", 95.0), ("100%", 100.0), ("N/A", None), (None, None)])
def test_percent_text_becomes_a_number(raw, expected):
    assert b.percent(raw) == expected


@pytest.mark.parametrize("raw, expected", [("t", 1), ("f", 0), (None, None), ("", None)])
def test_true_false_flags_become_1_and_0(raw, expected):
    assert b.flag(raw) == expected


def test_columns_with_no_data_are_dropped():
    import pandas as pd
    df = b.drop_empty(pd.DataFrame({"a": [1, 2], "b": [None, None]}))
    assert list(df.columns) == ["a"]


def test_amenities_list_is_read_and_tidied():
    assert b.amenities('["Wifi", "Pool", "Free parking on premises", "Wifi"]') == ["Wifi", "Pool", "Free parking on premises"]
    assert b.amenities("not a list") == [] and b.amenities(None) == []


needs_db = pytest.mark.skipif(not DB.exists(), reason="run scripts/build_data.py first")


@needs_db
def test_finished_database_has_every_table_and_sane_keys():
    con = sqlite3.connect(DB)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"listings", "hosts", "neighbourhoods", "reviews", "amenities", "calendar_monthly"} <= tables
    one = lambda sql: con.execute(sql).fetchone()[0]
    assert one("SELECT COUNT(*) FROM listings") > 20000
    assert one("SELECT COUNT(*) - COUNT(DISTINCT listing_id) FROM listings") == 0
    assert one("SELECT COUNT(*) FROM listings WHERE host_id NOT IN (SELECT host_id FROM hosts)") == 0
    assert one("SELECT COUNT(*) FROM listings WHERE neighbourhood NOT IN (SELECT neighbourhood FROM neighbourhoods)") == 0
    assert one("SELECT COUNT(*) FROM reviews WHERE listing_id NOT IN (SELECT listing_id FROM listings)") == 0
    assert one("SELECT COUNT(*) FROM listings WHERE price_thb <= 0") == 0
    assert one("SELECT MIN(review_date) FROM reviews") >= "2008-01-01"
    assert one("SELECT COUNT(*) FROM calendar_monthly WHERE days_available > days_in_month") == 0
    types = {r[1]: r[2] for r in con.execute("PRAGMA table_info(hosts)")}
    assert types["is_superhost"] == "INTEGER" and "host_since" not in types              # empty columns dropped
