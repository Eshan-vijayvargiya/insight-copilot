"""Unit tests: running SQL safely against the database (read-only, row cap, time cap, clear errors)."""
import sqlite3

import pytest

import runner


def test_runs_a_query_and_returns_columns_and_rows(tiny_db):
    out = runner.run("SELECT customer_state AS state, COUNT(*) AS n FROM customers GROUP BY 1 ORDER BY 1", tiny_db)
    assert out["columns"] == ["state", "n"] and out["rows"] == [["MG", 1], ["RJ", 1], ["SP", 1]]
    assert out["row_count"] == 3 and out["truncated"] is False and out["ms"] >= 0


def test_rows_are_capped(tiny_db):
    out = runner.run("WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 2000) SELECT x FROM n",
                     tiny_db, max_rows=500)
    assert out["row_count"] == 500 and out["truncated"] is True


def test_the_database_itself_refuses_writes_even_if_the_guard_were_bypassed(tiny_db):
    with pytest.raises(runner.QueryError, match="read"):
        runner.run_unchecked("DELETE FROM orders", tiny_db)
    con = sqlite3.connect(tiny_db)
    assert con.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 3


def test_guard_errors_and_sql_errors_come_back_as_query_errors(tiny_db):
    with pytest.raises(runner.QueryError, match="Only SELECT"):
        runner.run("DROP TABLE orders", tiny_db)
    with pytest.raises(runner.QueryError, match="no such column: nope"):
        runner.run("SELECT nope FROM orders", tiny_db)


def test_slow_queries_are_stopped(tiny_db):
    slow = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT COUNT(*) FROM n"
    with pytest.raises(runner.QueryError, match="too long"):
        runner.run(slow, tiny_db, seconds=0.3)


def test_schema_lists_tables_columns_and_counts(tiny_db):
    s = runner.schema(tiny_db)
    assert s["orders"]["rows"] == 3 and "order_status" in s["orders"]["columns"]
    text = runner.schema_text(tiny_db, ["orders", "customers"])
    assert text.startswith("orders(") and "customers(" in text and "sellers" not in text


def test_the_compressed_database_is_unpacked_once(tmp_path, tiny_db):
    import lzma
    import shutil
    packed = tmp_path / "data.db.xz"
    with open(tiny_db, "rb") as f, lzma.open(packed, "wb") as out:
        shutil.copyfileobj(f, out)
    target = tmp_path / "data.db"
    assert runner.ensure_db(target) is True and target.read_bytes() == tiny_db.read_bytes()
    assert runner.ensure_db(target) is False                      # already there: nothing to do
