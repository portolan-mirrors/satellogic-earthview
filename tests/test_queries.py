#!/usr/bin/env python3
"""Every ```sql recipe in a published Markdown file must run and return rows,
and every claim check must return none.

A claim check is an HTML comment that holds a SELECT. Rows it returns
disprove the claim beside it, which is the convention the catalog grader
reads.

The recipes read the published URLs. With EARTHVIEW_QUERY_LOCAL=1 the
published prefixes are rewritten to the staging tree (data_dir), so the
same text is tested before the data is uploaded. In CI (CI_LIGHT=1) the
test skips unless EARTHVIEW_QUERY_REMOTE=1, which the scheduled workflow
sets to test the live bucket.

Mark a fence that should not run with <!-- no-test --> on the line before it.

Run: python3 tests/test_queries.py
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from publish import load_config  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]
PUBLIC = config["public_base"].rstrip("/")
S3 = "s3://us-west-2.opendata.source.coop/portolan-mirrors/satellogic-earthview"
DATA = (ROOT / config["data_dir"]).resolve()

FENCE = re.compile(r"(<!--\s*no-test\s*-->\s*\n)?```sql\n(.*?)```", re.S)
CLAIM = re.compile(r"<!--(.*?)-->", re.S)

remote = os.environ.get("EARTHVIEW_QUERY_REMOTE") == "1"
local = os.environ.get("EARTHVIEW_QUERY_LOCAL") == "1"
if os.environ.get("CI_LIGHT") == "1" and not remote:
    print("skip: CI_LIGHT is set and EARTHVIEW_QUERY_REMOTE is not; no data to query")
    raise SystemExit(0)

try:
    import duckdb
except ImportError:
    print("error  duckdb is not installed: pip install duckdb")
    raise SystemExit(1)


def localise(sql: str) -> str:
    if not local:
        return sql
    return sql.replace(PUBLIC, DATA.as_posix()).replace(S3, DATA.as_posix())


def run(sql: str) -> list:
    """Run every statement and return the rows of the last one.

    Only the setup statements before the last one may return no result set.
    An error anywhere, including while fetching the last result, propagates,
    so a failed read never counts as an empty, passing claim check.
    """
    con = duckdb.connect()
    try:
        con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region = 'us-west-2'")
        statements = duckdb.extract_statements(sql)
        if not statements:
            raise duckdb.Error("no SQL statement found")
        for stmt in statements[:-1]:
            con.execute(stmt)
        return con.execute(statements[-1]).fetchall()
    finally:
        con.close()


errors: list[str] = []
ran = claims = 0
for doc in sorted(BASE.rglob("*.md")):
    text = doc.read_text()
    where = doc.relative_to(ROOT)
    for m in FENCE.finditer(text):
        if m.group(1):
            continue
        sql = localise(m.group(2))
        try:
            if not run(sql):
                errors.append(f"{where}: query returned no rows:\n{sql.strip()[:300]}")
            ran += 1
        except duckdb.Error as exc:
            errors.append(f"{where}: query failed: {exc}\n{sql.strip()[:300]}")
    for m in CLAIM.finditer(text):
        body = m.group(1)
        # The SQL starts at the first line that begins with SELECT or WITH, in
        # any case, so a CTE keeps its WITH, a lowercase query is not skipped,
        # and a "with" in the claim's prose is not taken for SQL.
        sel = re.search(r"^\s*(SELECT|WITH)\b", body, re.IGNORECASE | re.MULTILINE)
        if not sel:
            continue
        sql = localise(body[sel.start():])
        try:
            rows = run(sql)
            claims += 1
            if rows:
                errors.append(f"{where}: claim check returned rows {rows[:3]}:\n{sql.strip()[:300]}")
        except duckdb.Error as exc:
            errors.append(f"{where}: claim check failed: {exc}\n{sql.strip()[:300]}")

if errors:
    print("\n\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
mode = "live bucket" if remote or not local else "local staging"
print(f"OK: {ran} documented queries returned rows and {claims} claim checks held ({mode})")
