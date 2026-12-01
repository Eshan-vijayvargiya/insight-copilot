"""Runs the AI's SQL safely: guard check, read-only connection, a row cap and a time cap."""
import lzma
import shutil
import sqlite3
import time
from pathlib import Path

import guard

ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, getattr(sqlite3, "SQLITE_RECURSIVE", 33)}


class QueryError(Exception):
    """A message that is safe to show the user and to send back to the AI so it can fix its SQL."""


def _authorizer(action, arg1, arg2, dbname, source):
    if action == sqlite3.SQLITE_FUNCTION and str(arg2).lower() in ("load_extension", "writefile", "readfile"):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in ALLOWED else sqlite3.SQLITE_DENY


def run(sql, db_path, max_rows=500, seconds=5.0):
    reason = guard.check(sql)
    if reason:
        raise QueryError(reason)
    return run_unchecked(sql, db_path, max_rows, seconds)


def run_unchecked(sql, db_path, max_rows=500, seconds=5.0):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.set_authorizer(_authorizer)
    deadline = time.monotonic() + seconds
    con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    start = time.monotonic()
    try:
        cur = con.execute(sql)
        columns = [d[0] for d in cur.description or []]
        rows = [list(r) for r in cur.fetchmany(max_rows + 1)]
    except sqlite3.Error as e:
        msg = str(e)
        if "interrupted" in msg:
            raise QueryError(f"The query took too long (over {seconds:g} s). Try a narrower question.") from None
        if "not authorized" in msg or "readonly" in msg:
            raise QueryError("The database is read-only: the copilot can read data, not change it.") from None
        raise QueryError(msg) from None
    finally:
        con.close()
    truncated = len(rows) > max_rows
    rows = [[round(v, 4) if isinstance(v, float) else v for v in r] for r in rows[:max_rows]]
    return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated,
            "ms": round((time.monotonic() - start) * 1000)}


_schema_cache = {}


def schema(db_path):
    """{table: {"columns": [...], "types": [...], "rows": n}} for every table."""
    key = str(db_path)
    if key not in _schema_cache:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        out = {}
        for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            cols = con.execute(f'PRAGMA table_info("{t}")').fetchall()
            out[t] = {"columns": [c[1] for c in cols], "types": [c[2] or "TEXT" for c in cols],
                      "rows": con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]}
        con.close()
        _schema_cache[key] = out
    return _schema_cache[key]


def schema_text(db_path, tables=None):
    """Compact schema for the AI's prompt: one line per table."""
    s = schema(db_path)
    names = [t for t in (tables or s) if t in s]
    return "\n".join(f"{t}(" + ", ".join(f"{c} {ty}" for c, ty in zip(s[t]["columns"], s[t]["types"])) +
                     f") -- {s[t]['rows']:,} rows" for t in names)


def ensure_db(path):
    """The repo ships the database xz-compressed (GitHub-friendly). Unpack it on first start; True if it did."""
    path, packed = Path(path), Path(str(path) + ".xz")
    if path.exists() or not packed.exists():
        return False
    tmp = path.with_suffix(".part")
    with lzma.open(packed, "rb") as f, open(tmp, "wb") as out:
        shutil.copyfileobj(f, out)
    tmp.replace(path)
    return True
