"""The Answer the chat UI draws; every field is optional so each day fills in a few more."""

from typing import Literal

from pydantic import BaseModel, Field


class Step(BaseModel):
    """Record one tool call and its result, whoever ran it."""

    tool: str
    input: str = ""
    result: str = ""
    ok: bool = True
    full_input: dict = Field(default_factory=dict)
    full_output: str = ""


class Usage(BaseModel):
    """Count tokens and cost for one answer."""

    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class Chart(BaseModel):
    """Describe a chart drawn from the answer's rows."""

    type: Literal["bar", "line"]
    x: str
    y: list[str]
    partial_last: bool = False


class Answer(BaseModel):
    """Hold everything the UI can show for one question."""

    text: str = ""
    usage: Usage | None = None
    steps: list[Step] = Field(default_factory=list)
    sql: str | None = None
    rows: list[dict] | None = None
    blocked: str | None = None
    choices: list[str] = Field(default_factory=list)
    definitions: list[str] = Field(default_factory=list)
    trace_url: str | None = None
    chart: Chart | None = None
