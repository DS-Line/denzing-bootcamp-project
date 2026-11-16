"""Answer one question from the chat with SQL written from the warehouse docs, checked but not run."""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    query,
)
from dotenv import find_dotenv, load_dotenv
from pydantic import ValidationError

from agent.prompts import SYSTEM_PROMPT
from agent.reply import SqlReply, check_reply
from app.contract import Answer, Step, Usage

load_dotenv(find_dotenv(usecwd=True))

DOCS = Path(__file__).resolve().parent.parent / "docs"
TOOLS = ["Read", "Grep", "Glob"]
OUTPUT_LIMIT = 4000

# Chat id to its SDK session id and the cost so far, since the SDK reports a session's running total.
# It lives in memory, so restarting the server forgets every chat.
sessions: dict[str, tuple[str, float]] = {}


def options_for(chat_id: str) -> ClaudeAgentOptions:
    # Nothing is pre-approved: in dontAsk mode the read tools work inside docs/ and are refused anywhere else.
    return ClaudeAgentOptions(
        model="claude-opus-5-5",
        system_prompt=SYSTEM_PROMPT,
        cwd=str(DOCS),
        tools=TOOLS,
        permission_mode="dontAsk",
        output_format={"type": "json_schema", "schema": SqlReply.model_json_schema()},
        setting_sources=[],
        resume=sessions[chat_id][0] if chat_id in sessions else None,
        max_budget_usd=0.50,
    )


def step_for(block: ToolUseBlock) -> Step:
    args = block.input
    target = args.get("file_path") or args.get("pattern") or ""
    return Step(tool=block.name, input=Path(target).name if "/" in target else target, full_input=args)


def result_for(step: Step, block: ToolResultBlock) -> None:
    content = block.content
    text = content if isinstance(content, str) else "\n".join(c.get("text", "") for c in content or [])
    lines = [line for line in text.splitlines() if line.strip()]
    step.ok = not block.is_error
    step.full_output = text if len(text) <= OUTPUT_LIMIT else text[:OUTPUT_LIMIT] + "\n…"
    if step.tool == "Read" and step.ok:
        step.result = f"{len(lines)} lines"
    else:
        step.result = lines[0][:100] if lines else "nothing found"


def add_usage(total: Usage | None, result: ResultMessage, cost: float) -> Usage:
    u = result.usage or {}
    tokens_in = sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    total = total or Usage()
    return Usage(
        input_tokens=total.input_tokens + tokens_in,
        output_tokens=total.output_tokens + (u.get("output_tokens", 0) or 0),
        cost_usd=total.cost_usd + cost,
    )


def read_reply(result: ResultMessage | None) -> tuple[SqlReply | None, str | None]:
    """Turn the run's structured output into a checked reply, or say what is wrong with it."""
    if result is None or result.structured_output is None:
        return None, "the reply wasn't JSON in the required format"
    try:
        reply = SqlReply.model_validate(result.structured_output)
    except ValidationError as error:
        return None, str(error).splitlines()[0]
    return reply, check_reply(reply)


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    turn = Answer()
    prompt, reply, problem = question, None, None
    try:
        for attempt in (1, 2):
            pending: dict[str, Step] = {}
            result = None
            async for message in query(prompt=prompt, options=options_for(chat_id)):
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        # The SDK delivers output_format through a StructuredOutput tool call; check reply covers it.
                        if isinstance(block, ToolUseBlock) and block.name != "StructuredOutput":
                            pending[block.id] = step_for(block)
                            turn.steps.append(pending[block.id])
                    yield turn
                elif isinstance(message, UserMessage) and isinstance(message.content, list):
                    for block in message.content:
                        if isinstance(block, ToolResultBlock) and block.tool_use_id in pending:
                            result_for(pending.pop(block.tool_use_id), block)
                    yield turn
                elif isinstance(message, ResultMessage):
                    result = message
                    spent = message.total_cost_usd or 0.0
                    before = sessions[chat_id][1] if chat_id in sessions else 0.0
                    sessions[chat_id] = (message.session_id, spent)
                    turn.usage = add_usage(turn.usage, message, spent - before)
            reply, problem = read_reply(result)
            turn.steps.append(Step(
                tool="check reply", input=f"attempt {attempt}", result=problem or "passed", ok=not problem,
                full_input=(result.structured_output if result and isinstance(result.structured_output, dict) else {}),
            ))
            if not problem:
                break
            prompt = f"Your reply failed a check: {problem}. Fix it and reply again in the same format."
            yield turn
    except Exception as error:
        turn.text = f"Something went wrong: {str(error).splitlines()[0]}"
        yield turn
        return
    if problem:
        turn.text = f"I couldn't write a query that passes the checks: {problem}."
    elif reply.cannot_answer:
        turn.text = reply.cannot_answer
    else:
        turn.text = f"{reply.explanation}\n\n_The query is checked but not run yet; open Show SQL to see it._"
        turn.sql = reply.sql
    yield turn
