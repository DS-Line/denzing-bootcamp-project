"""Run Claude's SQL on the warehouse and turn the outcome into the next message for Claude."""

import json

import psycopg

from agent import db
from app.contract import Answer
from app.steps import app_step

MAX_RETRIES = 3


def run_sql(turn: Answer, sql: str) -> tuple[list[dict] | None, str]:
    """Run the query as a step, and return its rows (None on an error) with the message to send Claude."""
    try:
        with app_step(turn, "run SQL", sql, {"sql": sql}) as step:
            _, rows = db.run(sql)
            step.done(f"{len(rows)} rows", rows)
    except psycopg.Error as error:
        message = str(error).strip().splitlines()[0]
        return None, f"The query failed with this error: {message}. Fix the SQL and reply again in the same format."
    return rows, (
        f"The query returned these rows:\n{json.dumps(rows)}\n"
        "Answer the question in one to three sentences, using only numbers from these rows."
    )
