"""Shared test setup: a tiny Olist-shaped database (same tables and columns, a handful of rows) so every
test runs offline in milliseconds, and a scripted stand-in for the AI model."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

TINY = """
CREATE TABLE customers (customer_id TEXT PRIMARY KEY, customer_unique_id TEXT, customer_zip_code_prefix TEXT,
    customer_city TEXT, customer_state TEXT);
CREATE TABLE orders (order_id TEXT PRIMARY KEY, customer_id TEXT, order_status TEXT, order_purchase_timestamp TEXT,
    order_approved_at TEXT, order_delivered_carrier_date TEXT, order_delivered_customer_date TEXT,
    order_estimated_delivery_date TEXT);
CREATE TABLE order_items (order_id TEXT, order_item_id INTEGER, product_id TEXT, seller_id TEXT,
    shipping_limit_date TEXT, price REAL, freight_value REAL);
CREATE TABLE products (product_id TEXT PRIMARY KEY, product_category TEXT, product_weight_g REAL);
CREATE TABLE sellers (seller_id TEXT PRIMARY KEY, seller_city TEXT, seller_state TEXT);
CREATE TABLE order_payments (order_id TEXT, payment_sequential INTEGER, payment_type TEXT,
    payment_installments INTEGER, payment_value REAL);
CREATE TABLE order_reviews (review_id TEXT, order_id TEXT, review_score INTEGER, review_creation_date TEXT);
INSERT INTO customers VALUES ('c1','u1','01000','sao paulo','SP'), ('c2','u2','20000','rio de janeiro','RJ'),
    ('c3','u3','30000','belo horizonte','MG');
INSERT INTO orders VALUES
    ('o1','c1','delivered','2017-11-24 10:00:00','2017-11-24 11:00:00','2017-11-25','2017-11-28','2017-12-05'),
    ('o2','c2','delivered','2018-01-10 09:00:00','2018-01-10 10:00:00','2018-01-12','2018-02-10','2018-01-30'),
    ('o3','c3','canceled','2018-03-01 12:00:00',NULL,NULL,NULL,'2018-03-20');
INSERT INTO order_items VALUES ('o1',1,'p1','s1','2017-11-27',100.0,10.0), ('o1',2,'p2','s2','2017-11-27',50.0,5.0),
    ('o2',1,'p1','s1','2018-01-15',100.0,20.0), ('o3',1,'p3','s2','2018-03-05',30.0,8.0);
INSERT INTO products VALUES ('p1','health_beauty',500), ('p2','bed_bath_table',1200), ('p3','toys',300);
INSERT INTO sellers VALUES ('s1','sao paulo','SP'), ('s2','curitiba','PR');
INSERT INTO order_payments VALUES ('o1',1,'credit_card',3,165.0), ('o2',1,'boleto',1,120.0), ('o3',1,'voucher',1,38.0);
INSERT INTO order_reviews VALUES ('r1','o1',5,'2017-11-29'), ('r2','o2',1,'2018-02-11');
"""


@pytest.fixture
def tiny_db(tmp_path):
    path = tmp_path / "tiny.db"
    con = sqlite3.connect(path)
    con.executescript(TINY)
    con.commit()
    con.close()
    return path


def call(i, name, args):
    return {"id": f"c{i}", "function": {"name": name, "arguments": json.dumps(args)}}


class ScriptedLLM:
    """Stands in for Groq: returns pre-written replies in order and records every prompt it was sent."""

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def __call__(self, messages, **kw):
        self.seen.append({"messages": [dict(m) for m in messages], **kw})
        r = self.replies.pop(0) if self.replies else "{}"
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r)
