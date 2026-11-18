"""Define the reply Claude must give and the checks it must pass."""

import re
from pathlib import Path

from pydantic import BaseModel

SCHEMA_DOC = Path(__file__).resolve().parent.parent / "docs" / "schema.md"


class SqlReply(BaseModel):
    """Hold a query and what it computes, or a plain reply when no query is needed."""

    sql: str | None = None
    explanation: str | None = None
    reply: str | None = None


def known_tables() -> set[str]:
    return set(re.findall(r"^## ((?:gold|etl)\.\w+)", SCHEMA_DOC.read_text(), re.M))


def check_reply(out: SqlReply) -> str | None:
    """Return what is wrong with the reply, or None when it passes."""
    if bool(out.sql) == bool(out.reply):
        return "give either sql with an explanation, or reply, not both or neither"
    if out.reply:
        return None
    if not out.explanation:
        return "the sql needs a one-sentence explanation"
    sql = out.sql.strip().rstrip(";")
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
