"""First line of defence: the AI writes the SQL, so only a single read-only SELECT may run.
(The database connection is also opened read-only, so this is defence in depth, not the only check.)"""
import re

FORBIDDEN = ("insert", "update", "delete", "drop", "alter", "create", "replace", "attach", "detach", "pragma",
             "vacuum", "reindex", "analyze", "load_extension", "writefile", "readfile", "fts3_tokenizer")


def _strip(sql):
    """Remove comments and the contents of string literals, so words inside them don't count."""
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"--[^\n]*", " ", sql)
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def check(sql):
    """None when the query is a single read-only SELECT, otherwise a short reason it was refused."""
    body = _strip(sql or "").strip()
    if not body:
        return "The query is empty."
    body = body[:-1].strip() if body.endswith(";") else body
    if ";" in body:
        return "Use one statement only."
    first = re.match(r"[a-z]+", body.lower())
    if not first or first.group() not in ("select", "with"):
        return "Only SELECT queries are allowed: the copilot can read data, not change it."
    for word in FORBIDDEN:
        if re.search(rf"\b{word}\b", body, re.I):
            return f"{word.upper()} is not allowed: the copilot can read data, not change it."
    return None
