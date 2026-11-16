"""The warehouse tools Claude calls itself, served by an MCP server inside the app."""

import json
import re
from typing import Annotated

import psycopg
from claude_agent_sdk import ToolAnnotations, create_sdk_mcp_server, tool

from agent import db
from app.contract import Answer

SERVER = "warehouse"
TABLE = re.compile(r"^\w+(\.\w+)?$")
COLUMN = re.compile(r"^\w+$")
# A hint Claude sees, not a lock: nothing here stops run_query from running a DELETE.
READ_ONLY = ToolAnnotations(readOnlyHint=True)


def _reply(summary: str, payload: object) -> dict:
    """Start the output with a one-line summary, which the chat shows as the step's result."""
    return {"content": [{"type": "text", "text": f"{summary}\n{json.dumps(payload)}"}]}


def _error(kind: str, message: str, hint: str) -> dict:
    """Return a typed error Claude can act on: its kind, what went wrong, and what to try instead."""
    return {"content": [{"type": "text", "text": f"Error ({kind}): {message}\nHint: {hint}"}], "is_error": True}


def _db_error(error: psycopg.Error, hint: str) -> dict:
    """Type a database error, since a timeout or a missing permission needs a different fix from a typo."""
    if isinstance(error, psycopg.errors.QueryCanceled):
        return _error("timeout", "the query took too long", "Aggregate more in SQL, or narrow the period.")
    if isinstance(error, psycopg.errors.InsufficientPrivilege):
        return _error("permission", _first_line(error), "Only the gold tables and etl.load_runs can be read.")
    return _error("validation", _first_line(error), hint)


def _first_line(error: Exception) -> str:
    return str(error).strip().splitlines()[0]


def build_server(turn: Answer):
    """Build this question's tools; run_query records the main query and its rows on `turn` for the chat."""

    @tool(
        "describe_table",
        "List the warehouse's tables, or one table's columns and types. Call it with no table to see what "
        "exists, then with a table before writing SQL against it.",
        {
            "type": "object",
            "properties": {
                "table": {"type": "string", "description": "A table such as gold.fact_sales; leave it out to list every table."},
            },
        },
        READ_ONLY,
    )
    async def describe_table(args):
        table = (args.get("table") or "").strip()
        if not table:
            _, rows, _ = db.run(
                "SELECT table_schema || '.' || table_name AS name FROM information_schema.tables "
                "WHERE table_schema IN ('gold', 'etl') ORDER BY 1"
            )
            return _reply(f"{len(rows)} tables", [row["name"] for row in rows])
        schema, _, name = table.rpartition(".")
        _, rows, _ = db.run(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
            (schema or "gold", name),
        )
        if not rows:
            return _error("validation", f"there is no table called {table}", "Call describe_table with no table to list the tables.")
        return _reply(f"{len(rows)} columns", rows)

    @tool(
        "sample_values",
        "Show up to 20 distinct values of a column, to check how a label is spelled before filtering on it.",
        {"table": Annotated[str, "A table such as gold.dim_item"], "column": Annotated[str, "A column in that table"]},
        READ_ONLY,
    )
    async def sample_values(args):
        table, column = args["table"].strip(), args["column"].strip()
        # Both names go into the SQL text, so only plain identifiers are let through.
        if not TABLE.match(table) or not COLUMN.match(column):
            return _error("validation", "table and column must be plain names", "Use names exactly as describe_table lists them.")
        try:
            _, rows, _ = db.run(f"SELECT DISTINCT {column} AS value FROM {table} ORDER BY 1 LIMIT 20")
        except psycopg.Error as error:
            return _db_error(error, "Check the table and column with describe_table.")
        return _reply(f"{len(rows)} values", [row["value"] for row in rows])

    @tool(
        "run_query",
        "Run one read-only SELECT on the warehouse and get back at most 50 rows. Use it for every number in "
        "your answer, and aggregate in SQL instead of fetching raw rows.",
        {"sql": Annotated[str, "One PostgreSQL SELECT, naming tables with their schema, such as gold.fact_sales"]},
        READ_ONLY,
    )
    async def run_query(args):
        sql = args["sql"]
        try:
            _, rows, capped = db.run(sql)
        except psycopg.Error as error:
            return _db_error(error, "Fix the SQL; describe_table shows the real tables and columns.")
        # Claude often runs a small check query after the main one, so the chat keeps the last one on sales.
        if "fact_sales" in sql.lower():
            turn.sql, turn.rows = sql, rows
        summary = f"{len(rows)} rows" + (", cut off at the row cap; aggregate in SQL to see everything" if capped else "")
        return _reply(summary, rows)

    @tool(
        "ask_user",
        "Ask the manager a short clarifying question with 2 or 3 choices, when the question could mean "
        "different things. Then end your turn and wait for their choice.",
        {
            "question": Annotated[str, "The clarifying question"],
            "choices": Annotated[list[str], "2 or 3 short choices the manager can click"],
        },
    )
    async def ask_user(args):
        turn.choices = [str(choice) for choice in args["choices"]][:3]
        return {"content": [{"type": "text", "text": "The choices are shown. End your turn with the question as your reply."}]}

    return create_sdk_mcp_server(SERVER, tools=[describe_table, sample_values, run_query, ask_user])
