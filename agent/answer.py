"""Answer one question from the chat: Claude explores the warehouse and queries it with its own tools."""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, create_sdk_mcp_server, query

from agent import tools
from agent.prompts import SYSTEM_PROMPT
from app.contract import Answer, Usage
from app.steps import record_steps

DOCS = Path(__file__).parent.parent / "docs"


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    turn = Answer()
    server = create_sdk_mcp_server(tools.SERVER, tools=tools.make_tools(turn))
    # In dontAsk mode only the warehouse tools and reading inside docs/ can run; everything else is refused.
    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        cwd=DOCS,
        tools=["Read", "Grep", "Glob"],
        mcp_servers={tools.SERVER: server},
        allowed_tools=[f"mcp__{tools.SERVER}__*"],
        permission_mode="dontAsk",
        setting_sources=[],
        max_turns=20,
        max_budget_usd=0.50,
    )
    async for message in query(prompt=question, options=options):
        record_steps(turn, message)
        if isinstance(message, ResultMessage):
            turn.text = message.result or f"Stopped before an answer: {message.subtype}."
            turn.usage = Usage(cost_usd=message.total_cost_usd)
        yield turn
