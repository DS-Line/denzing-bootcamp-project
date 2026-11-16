"""Answer one question from the chat: Claude explores the warehouse and queries it with its own tools."""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from dotenv import find_dotenv, load_dotenv

from agent import tools
from agent.prompts import SYSTEM_PROMPT
from app.contract import Answer, Usage
from app.steps import record_steps

load_dotenv(find_dotenv(usecwd=True))

DOCS = Path(__file__).resolve().parent.parent / "docs"

# Chat id to its SDK session id and the cost so far, since the SDK reports a session's running total.
# It lives in memory, so restarting the server forgets every chat.
sessions: dict[str, tuple[str, float]] = {}


def options_for(chat_id: str, turn: Answer) -> ClaudeAgentOptions:
    # In dontAsk mode only the warehouse tools and reading inside docs/ can run; everything else is refused.
    return ClaudeAgentOptions(
        model="claude-opus-5-5",
        system_prompt=SYSTEM_PROMPT,
        cwd=str(DOCS),
        tools=["Read", "Grep", "Glob"],
        mcp_servers={tools.SERVER: tools.build_server(turn)},
        allowed_tools=[f"mcp__{tools.SERVER}__*"],
        permission_mode="dontAsk",
        setting_sources=[],
        resume=sessions[chat_id][0] if chat_id in sessions else None,
        max_turns=20,
        max_budget_usd=0.50,
    )


def usage_from(result: ResultMessage, cost: float) -> Usage:
    u = result.usage or {}
    tokens_in = sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return Usage(input_tokens=tokens_in, output_tokens=u.get("output_tokens", 0) or 0, cost_usd=cost)


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    turn = Answer()
    try:
        async for message in query(prompt=question, options=options_for(chat_id, turn)):
            if isinstance(message, ResultMessage):
                spent = message.total_cost_usd or 0.0
                before = sessions[chat_id][1] if chat_id in sessions else 0.0
                sessions[chat_id] = (message.session_id, spent)
                turn.text = (message.result or "").strip() or f"Stopped before an answer: {message.subtype}."
                turn.usage = usage_from(message, spent - before)
            else:
                record_steps(turn, message)
            yield turn
    except Exception as error:
        turn.text = f"Something went wrong: {str(error).splitlines()[0]}"
        yield turn
