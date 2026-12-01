"""Unit tests: the safety guard. The AI writes SQL, so the app must only ever READ data, whatever it writes."""
import pytest

import guard


@pytest.mark.parametrize("sql", [
    "SELECT * FROM orders",
    "select count(*) from orders where order_status = 'delivered'",
    "WITH t AS (SELECT customer_state s, COUNT(*) n FROM customers GROUP BY 1) SELECT * FROM t ORDER BY n DESC",
    "SELECT 'drop table orders' AS note",                      # a dangerous word inside a string is fine
    "  SELECT 1;  ",                                            # one trailing semicolon is fine
    "-- top states\nSELECT customer_state FROM customers",
])
def test_reading_is_allowed(sql):
    assert guard.check(sql) is None


@pytest.mark.parametrize("sql, why", [
    ("DELETE FROM orders", "Only SELECT"),
    ("UPDATE orders SET order_status = 'x'", "Only SELECT"),
    ("DROP TABLE orders", "Only SELECT"),
    ("INSERT INTO sellers VALUES ('s9','x','SP')", "Only SELECT"),
    ("SELECT 1; DROP TABLE orders", "one statement"),
    ("ATTACH DATABASE 'x.db' AS x", "Only SELECT"),
    ("PRAGMA writable_schema = 1", "Only SELECT"),
    ("SELECT * FROM orders; SELECT * FROM customers", "one statement"),
    ("", "empty"),
    ("WITH x AS (DELETE FROM orders RETURNING *) SELECT * FROM x", "not allowed"),
    ("SELECT load_extension('evil')", "not allowed"),
])
def test_changing_anything_is_refused(sql, why):
    assert why in guard.check(sql)

