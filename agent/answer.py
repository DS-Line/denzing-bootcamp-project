"""Answer one question from the chat with the Agent SDK, working on the code in playground/."""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from dotenv import load_dotenv

from app.contract import Answer, Usage
from app.steps import record_steps

load_dotenv()

PLAYGROUND = Path(__file__).parent.parent / "playground"


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    options = ClaudeAgentOptions(
        cwd=PLAYGROUND,
        allowed_tools=["Read", "Edit", "Glob"],
        permission_mode="acceptEdits",
    )
    turn = Answer()
    async for message in query(prompt=question, options=options):
        if isinstance(message, ResultMessage):
            turn.text = message.result
            turn.usage = Usage(cost_usd=message.total_cost_usd)
        else:
            record_steps(turn, message)
        yield turn
