"""Run one query on the warehouse through a read-only role, with a row cap and a time limit."""

import os
from decimal import Decimal

import psycopg

# Claude reads every row it gets back, so a large result would swamp its context.
MAX_ROWS = 50
TIMEOUT_MS = 10_000


def run(sql: str, params: tuple | None = None) -> tuple[list[dict], bool]:
    """Run one query and return at most MAX_ROWS rows, and whether more were cut off."""
    with psycopg.connect(os.environ["DATABASE_URL"], options=f"-c statement_timeout={TIMEOUT_MS}") as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description is None:
                return [], False
            columns = [c.name for c in cur.description]
            rows = [dict(zip(columns, map(plain, row))) for row in cur.fetchmany(MAX_ROWS + 1)]
    return rows[:MAX_ROWS], len(rows) > MAX_ROWS


def plain(value):
    """Turn a database value into one JSON can carry."""
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def last_loaded_at() -> str:
    """Return when the warehouse last loaded successfully, from the ETL load log."""
    _, rows, _ = run("SELECT max(loaded_at) AS loaded_at FROM etl.load_runs WHERE status = 'success'")
    return str(rows[0]["loaded_at"])
