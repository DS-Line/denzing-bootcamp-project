"""Define the reply Claude must give."""

from pydantic import BaseModel


class SqlReply(BaseModel):
    """Hold a query and what it computes, or a plain reply when no query is needed."""

    sql: str | None = None
    explanation: str | None = None
    reply: str | None = None
