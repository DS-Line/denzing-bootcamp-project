"""Run one query on the warehouse."""

import os
from decimal import Decimal

import psycopg

SEEDED_COPY = "postgresql://postgres:bootcamp@localhost:5544/warehouse"
# Claude reads every row it gets back, so a large result would swamp its context.
MAX_ROWS = 100


def run(sql: str, params: tuple | None = None) -> tuple[list[str], list[dict]]:
    """Run one query and return its columns and at most MAX_ROWS rows."""
    with psycopg.connect(os.environ.get("DATABASE_URL") or SEEDED_COPY) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        if cur.description is None:
            return [], []
        columns = [c.name for c in cur.description]
        rows = [dict(zip(columns, map(_plain, row))) for row in cur.fetchmany(MAX_ROWS)]
    return columns, rows


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value
