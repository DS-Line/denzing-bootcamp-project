"""Answer one question from the chat: Claude writes the SQL, our code runs it, and Claude answers from the rows."""

from collections.abc import AsyncIterator
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from dotenv import find_dotenv, load_dotenv
from pydantic import ValidationError

from agent import pipeline
from agent.prompts import SYSTEM_PROMPT
from agent.reply import SqlReply, check_reply
from app.contract import Answer, Usage
from app.steps import app_step, record_steps

load_dotenv(find_dotenv(usecwd=True))

DOCS = Path(__file__).resolve().parent.parent / "docs"
TOOLS = ["Read", "Grep", "Glob"]

# Chat id to its SDK session id and the cost so far, since the SDK reports a session's running total.
# It lives in memory, so restarting the server forgets every chat.
sessions: dict[str, tuple[str, float]] = {}


def options_for(chat_id: str, json_reply: bool) -> ClaudeAgentOptions:
    # Nothing is pre-approved: in dontAsk mode the read tools work inside docs/ and are refused anywhere else.
    return ClaudeAgentOptions(
        model="claude-opus-5-5",
        system_prompt=SYSTEM_PROMPT,
        cwd=str(DOCS),
        tools=TOOLS,
        permission_mode="dontAsk",
        output_format={"type": "json_schema", "schema": SqlReply.model_json_schema()} if json_reply else None,
        setting_sources=[],
        resume=sessions[chat_id][0] if chat_id in sessions else None,
        max_budget_usd=0.50,
    )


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


async def ask_claude(turn: Answer, chat_id: str, prompt: str, json_reply: bool) -> AsyncIterator[Answer | ResultMessage]:
    """Send one message in the chat's session, yielding the turn as steps arrive and the ResultMessage last."""
    async for message in query(prompt=prompt, options=options_for(chat_id, json_reply)):
        if isinstance(message, ResultMessage):
            spent = message.total_cost_usd or 0.0
            before = sessions[chat_id][1] if chat_id in sessions else 0.0
            sessions[chat_id] = (message.session_id, spent)
            turn.usage = add_usage(turn.usage, message, spent - before)
            yield message
        else:
            record_steps(turn, message)
            yield turn


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    turn = Answer()
    prompt, failed_checks, runs = question, 0, 0
    try:
        while True:
            result = None
            async for update in ask_claude(turn, chat_id, prompt, json_reply=True):
                if isinstance(update, ResultMessage):
                    result = update
                else:
                    yield update
            shown = result.structured_output if result and isinstance(result.structured_output, dict) else None
            with app_step(turn, "check reply", f"attempt {failed_checks + 1}", shown) as step:
                reply, problem = read_reply(result)
                step.done(problem or "passed", ok=not problem)
            if problem:
                failed_checks += 1
                if failed_checks == 2:
                    turn.text = f"I couldn't write a query that passes the checks: {problem}."
                    break
                prompt = f"Your reply failed a check: {problem}. Fix it and reply again in the same format."
                yield turn
                continue
            if reply.cannot_answer:
                turn.text = reply.cannot_answer
                break
            turn.sql = reply.sql
            rows, prompt = pipeline.run_sql(turn, reply.sql)
            runs += 1
            yield turn
            if rows is None:
                if runs > pipeline.MAX_RETRIES:
                    turn.text = f"The query still failed after {pipeline.MAX_RETRIES} retries, so there's no answer."
                    break
                continue
            turn.rows = rows
            async for update in ask_claude(turn, chat_id, prompt, json_reply=False):
                if isinstance(update, ResultMessage):
                    turn.text = (update.result or "").strip()
                else:
                    yield update
            break
    except Exception as error:
        turn.text = f"Something went wrong: {str(error).splitlines()[0]}"
    yield turn
