"""Answer one question from the chat with SQL written from the warehouse docs, checked but not run."""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

from agent.prompts import SYSTEM_PROMPT
from agent.reply import SqlReply, check_reply
from app.contract import Answer, Usage
from app.steps import record_steps

DOCS = Path(__file__).parent.parent / "docs"


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    # Nothing is pre-approved: in dontAsk mode the read tools work inside docs/ and are refused anywhere else.
    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        cwd=DOCS,
        tools=["Read", "Grep", "Glob"],
        permission_mode="dontAsk",
        setting_sources=[],
        max_budget_usd=0.50,
        output_format={"type": "json_schema", "schema": SqlReply.model_json_schema()},
    )
    turn, out = Answer(), SqlReply()
    async for message in query(prompt=question, options=options):
        record_steps(turn, message)
        if isinstance(message, ResultMessage):
            turn.usage = Usage(cost_usd=message.total_cost_usd)
            out = SqlReply(**(message.structured_output or {}))
        yield turn

    if problem := check_reply(out):
        turn.text = f"I couldn't write a query that passes the checks: {problem}."
    elif out.reply:
        turn.text = out.reply
    else:
        turn.text = f"{out.explanation}\n\n```sql\n{out.sql}\n```"
    yield turn
