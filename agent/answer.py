"""Answer one question from the chat: guarded on the way in, on every query, and masked on the way back."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, HookMatcher, ResultMessage, create_sdk_mcp_server, query

from agent import tools
from agent.guards import check_question, check_sql, log_decision, mask_rows
from agent.prompts import REPORT_WRITER_PROMPT, SYSTEM_PROMPT
from app.contract import Answer, Usage
from app.steps import record_steps

DOCS = Path(__file__).parent.parent / "docs"
REFUSAL = (
    "I can only help with questions about the sales data. I can only read it, never change it, and I don't share "
    "customers' personal details."
)
REPORT_WRITER = AgentDefinition(
    description="Writes a short sales report for a manager. Give it the question, the period and the exact rows.",
    prompt=REPORT_WRITER_PROMPT,
    tools=[],
)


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


def masking_hook(turn: Answer):
    """Build a PostToolUse hook that masks personal data in a tool's output before Claude reads it."""

    async def mask_output(input_data, tool_use_id, context):
        summary, _, body = input_data["tool_response"][0]["text"].partition("\n")
        if summary.startswith("Error"):
            return {}
        payload = json.loads(body)
        if input_data["tool_name"].endswith("sample_values"):
            column = input_data["tool_input"]["column"]
            rows, masked = mask_rows([{column: value} for value in payload])
            payload = [row[column] for row in rows]
        else:
            payload, masked = mask_rows(payload)
            if turn.rows:
                turn.rows, _ = mask_rows(turn.rows)
        if not masked:
            return {}
        text = f"{summary}, {masked} personal values masked\n{json.dumps(payload)}"
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": [{"type": "text", "text": text}]}}

    return mask_output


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
    # In dontAsk mode only the warehouse tools, the report writer and reading inside docs/ can run.
    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        cwd=DOCS,
        tools=["Read", "Grep", "Glob", "Agent"],
        mcp_servers={tools.SERVER: server},
        agents={"report-writer": REPORT_WRITER},
        allowed_tools=["Agent", f"mcp__{tools.SERVER}__*"],
        permission_mode="dontAsk",
        hooks={
            "PreToolUse": [HookMatcher(matcher=f"mcp__{tools.SERVER}__run_query", hooks=[deny_unsafe_sql])],
            "PostToolUse": [HookMatcher(
                matcher=f"mcp__{tools.SERVER}__run_query|mcp__{tools.SERVER}__sample_values", hooks=[masking_hook(turn)],
            )],
        },
        setting_sources=[],
        # Claude Code runs subagents in the background by default; then the main agent gets a launch notice
        # instead of the report and writes its own.
        env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"},
        max_turns=20,
        max_budget_usd=0.50,
    )
    async for message in query(prompt=question, options=options):
        record_steps(turn, message)
        if isinstance(message, ResultMessage):
            turn.text = message.result or f"Stopped before an answer: {message.subtype}."
            turn.usage = Usage(cost_usd=message.total_cost_usd + check_cost)
        yield turn
