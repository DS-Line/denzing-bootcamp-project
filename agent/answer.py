"""Answer one question from the chat with SQL written from the warehouse docs, checked but not run."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

from agent.prompts import SYSTEM_PROMPT
from agent.reply import SqlReply, check_reply
from app.contract import Answer, Usage
from app.steps import app_step, record_steps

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
    turn = Answer()
    prompt, session_id = question, None
    for attempt in [1, 2]:
        # The retry resumes the first attempt's session, so Claude sees its own reply and the error.
        options.resume = session_id
        async for message in query(prompt=prompt, options=options):
            record_steps(turn, message)
            if isinstance(message, ResultMessage):
                session_id = message.session_id
                turn.usage = Usage(cost_usd=message.total_cost_usd)
                arrived = message.structured_output or {}
                out = SqlReply(**arrived)
            yield turn

        with app_step(turn, "check reply", f"attempt {attempt}", out.model_dump()) as step:
            problem = check_reply(out)
            step.done(problem or "passed", ok=not problem)
        if not problem:
            break
        prompt = f"Your reply failed a check: {problem}. Fix it and reply again in the same format."

    if problem:
        turn.text = f"I couldn't write a query that passes the checks: {problem}."
    else:
        turn.text = f"```json\n{json.dumps(arrived, indent=2, ensure_ascii=False)}\n```"
    yield turn
