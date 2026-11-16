"""The reply Claude must give: a query with its explanation, or why the question can't be answered."""

import re
from pathlib import Path

from pydantic import BaseModel

SCHEMA_DOC = Path(__file__).resolve().parent.parent / "docs" / "schema.md"


class SqlReply(BaseModel):
    """Hold a query and what it computes, or the reason the question can't be answered."""

    sql: str | None = None
    explanation: str | None = None
    cannot_answer: str | None = None


def known_tables() -> set[str]:
    return set(re.findall(r"^## ((?:gold|etl)\.\w+)", SCHEMA_DOC.read_text(), re.M))


def check_reply(reply: SqlReply) -> str | None:
    """Return what is wrong with the reply, or None when it passes."""
    if bool(reply.sql) == bool(reply.cannot_answer):
        return "give either sql with an explanation, or cannot_answer, not both or neither"
    if reply.cannot_answer:
        return None
    if not reply.explanation:
        return "the sql needs a one-sentence explanation"
    sql = reply.sql.strip().rstrip(";")
    if ";" in sql:
        return "write one statement only"
    if not re.match(r"(select|with)\b", sql, re.I):
        return "the query must be a SELECT"
    tables = known_tables()
    named = {f"{schema}.{table}".lower() for schema, table in re.findall(r"\b(gold|etl)\.(\w+)", sql, re.I)}
    if unknown := sorted(named - tables):
        return f"these tables aren't in schema.md: {', '.join(unknown)}"
    if not named:
        return f"name the tables with their schema, as schema.md does: {', '.join(sorted(tables))}"
    return None
