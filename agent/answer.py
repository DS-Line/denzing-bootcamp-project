"""Answer one question from the chat: guarded on the way in, and on every query Claude runs."""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, HookMatcher, ResultMessage, create_sdk_mcp_server, query

from agent import tools
from agent.guards import check_question, check_sql, log_decision
from agent.prompts import SYSTEM_PROMPT
from app.contract import Answer, Usage
from app.steps import record_steps

DOCS = Path(__file__).parent.parent / "docs"
REFUSAL = "I can only help with questions about the sales data, and I can only read it, never change it."


async def deny_unsafe_sql(input_data, tool_use_id, context):
    """Refuse a run_query call before it runs unless its SQL passes the SQL guard."""
    sql = input_data["tool_input"].get("sql", "")
    reason = check_sql(sql)
    log_decision("sql", sql, reason)
    if reason is None:
        return {}
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": f"Refused: {reason}.",
    }}


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    turn = Answer()
    refused, check_cost = await check_question(question)
    log_decision("question", question, refused)
    if refused:
        turn.blocked, turn.text, turn.usage = refused, REFUSAL, Usage(cost_usd=check_cost)
        yield turn
        return

    server = create_sdk_mcp_server(tools.SERVER, tools=tools.make_tools(turn))
    # In dontAsk mode only the warehouse tools and reading inside docs/ can run; everything else is refused.
    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        cwd=DOCS,
        tools=["Read", "Grep", "Glob"],
        mcp_servers={tools.SERVER: server},
        allowed_tools=[f"mcp__{tools.SERVER}__*"],
        permission_mode="dontAsk",
        hooks={"PreToolUse": [HookMatcher(matcher=f"mcp__{tools.SERVER}__run_query", hooks=[deny_unsafe_sql])]},
        setting_sources=[],
        max_turns=20,
        max_budget_usd=0.50,
    )
    async for message in query(prompt=question, options=options):
        record_steps(turn, message)
        if isinstance(message, ResultMessage):
            turn.text = message.result or f"Stopped before an answer: {message.subtype}."
            turn.usage = Usage(cost_usd=message.total_cost_usd + check_cost)
        yield turn
