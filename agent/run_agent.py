"""The one way in: every question, from the chat, the checker or the command line, goes through run_agent."""

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, HookMatcher, ResultMessage, query
from dotenv import find_dotenv, load_dotenv

from agent import db, session, tools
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


def options_for(resume: str | None, turn: Answer) -> ClaudeAgentOptions:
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
        resume=resume,
        max_turns=20,
        max_budget_usd=0.50,
    )


def usage_from(result: ResultMessage, cost: float) -> Usage:
    u = result.usage or {}
    tokens_in = sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return Usage(input_tokens=tokens_in, output_tokens=u.get("output_tokens", 0) or 0, cost_usd=cost)


async def run_agent(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Guard, answer and mask one question, yielding the answer as it grows."""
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
        loaded_at = db.last_loaded_at()
        try:
            resume, before, notice = session.lookup(chat_id, user, loaded_at)
        except session.NotOwner:
            turn.blocked, turn.text = "chat not found", "There is no chat with that id. Start a new chat to ask your question."
            yield turn
            return
        yield turn
        async for message in query(prompt=question, options=options_for(resume, turn)):
            if isinstance(message, ResultMessage):
                # The SDK reports the session's running cost, so this answer's cost is the rise since the last save.
                spent = message.total_cost_usd or 0.0
                session.save(chat_id, user, loaded_at, message.session_id, spent)
                text = (message.result or "").strip() or f"Stopped before an answer: {message.subtype}."
                turn.text = f"_{notice}_\n\n{text}" if notice else text
                turn.usage = usage_from(message, spent - before + check_cost)
            else:
                record_steps(turn, message)
            yield turn
    except Exception as error:
        turn.text = f"Something went wrong: {str(error).splitlines()[0]}"
        yield turn


async def _ask_once(question: str) -> None:
    last = Answer()
    async for last in run_agent(question, "command-line", "command-line"):
        pass
    print(last.text)
    if last.usage:
        print(f"\n{len(last.steps)} steps · ${last.usage.cost_usd:.3f}")


if __name__ == "__main__":
    asyncio.run(_ask_once(" ".join(sys.argv[1:]) or "What was ABV in Q3 2026?"))
