"""Answer one question from the chat: guarded on the way in, on every query, and masked on the way back."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, HookMatcher, ResultMessage, query
from dotenv import find_dotenv, load_dotenv

from agent import tools
from agent.guards import check_question, check_sql, log_decision, mask_rows
from agent.prompts import REPORT_WRITER_PROMPT, SYSTEM_PROMPT
from app.contract import Answer, Usage
from app.steps import app_step, record_steps

load_dotenv(find_dotenv(usecwd=True))

DOCS = Path(__file__).resolve().parent.parent / "docs"
REFUSAL = (
    "I can only help with questions about the sales data. I can only read it, never change it, and I don't share "
    "customers' personal details."
)

# Chat id to its SDK session id and the cost so far, since the SDK reports a session's running total.
# It lives in memory, so restarting the server forgets every chat.
sessions: dict[str, tuple[str, float]] = {}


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
        response = input_data.get("tool_response")
        blocks = response.get("content") if isinstance(response, dict) else response
        if not isinstance(blocks, list) or not blocks or "text" not in blocks[0]:
            return {}
        summary, _, body = blocks[0]["text"].partition("\n")
        try:
            payload = json.loads(body)
        except ValueError:
            return {}
        if input_data["tool_name"].endswith("sample_values"):
            column = input_data["tool_input"].get("column", "value")
            rows, masked = mask_rows([{column: value} for value in payload])
            payload = [row[column] for row in rows]
        else:
            payload, masked = mask_rows(payload)
            if turn.rows:
                turn.rows, _ = mask_rows(turn.rows)
        if not masked:
            return {}
        updated = [{"type": "text", "text": f"{summary}, {masked} personal values masked\n{json.dumps(payload)}"}]
        return {"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "updatedToolOutput": {**response, "content": updated} if isinstance(response, dict) else updated,
        }}

    return mask_output


REPORT_WRITER = AgentDefinition(
    description="Writes a short sales report for a manager. Give it the question, the period and the exact rows.",
    prompt=REPORT_WRITER_PROMPT,
    tools=[],
)


def options_for(chat_id: str, turn: Answer) -> ClaudeAgentOptions:
    # In dontAsk mode only the warehouse tools, the report writer and reading inside docs/ can run.
    return ClaudeAgentOptions(
        model="claude-opus-5-5",
        system_prompt=SYSTEM_PROMPT,
        cwd=str(DOCS),
        tools=["Read", "Grep", "Glob", "Agent"],
        mcp_servers={tools.SERVER: tools.build_server(turn)},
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
        with app_step(turn, "check question", question) as step:
            refused, check_cost = await check_question(question)
            step.done(refused or "passed", ok=not refused)
        log_decision("question", question, refused)
        if refused:
            turn.blocked, turn.text, turn.usage = refused, REFUSAL, Usage(cost_usd=check_cost)
            yield turn
            return
        yield turn
        async for message in query(prompt=question, options=options_for(chat_id, turn)):
            if isinstance(message, ResultMessage):
                spent = message.total_cost_usd or 0.0
                before = sessions[chat_id][1] if chat_id in sessions else 0.0
                sessions[chat_id] = (message.session_id, spent)
                turn.text = (message.result or "").strip() or f"Stopped before an answer: {message.subtype}."
                turn.usage = usage_from(message, spent - before + check_cost)
            else:
                record_steps(turn, message)
            yield turn
    except Exception as error:
        turn.text = f"Something went wrong: {str(error).splitlines()[0]}"
        yield turn
