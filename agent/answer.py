"""Answer one question from the chat with the Agent SDK, working on the code in playground/."""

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

from agent.prompts import SYSTEM_PROMPT
from app.contract import Answer, Step, Usage

load_dotenv(find_dotenv(usecwd=True))

PLAYGROUND = Path(__file__).resolve().parent.parent / "playground"
TOOLS = ["Read", "Grep", "Glob", "Write", "Edit", "Bash"]
OUTPUT_LIMIT = 4000

# Chat id to its SDK session id and the cost so far, since the SDK reports a session's running total.
# It lives in memory, so restarting the server forgets every chat.
sessions: dict[str, tuple[str, float]] = {}


def options_for(chat_id: str) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model="claude-opus-5-5",
        system_prompt=SYSTEM_PROMPT,
        cwd=str(PLAYGROUND),
        tools=TOOLS,
        allowed_tools=TOOLS,
        permission_mode="dontAsk",
        setting_sources=[],
        resume=sessions[chat_id][0] if chat_id in sessions else None,
        max_budget_usd=0.50,
    )


def step_for(block: ToolUseBlock) -> Step:
    args = block.input
    target = args.get("command") or args.get("file_path") or args.get("pattern") or ""
    return Step(tool=block.name, input=Path(target).name if block.name != "Bash" else target, full_input=args)


def result_for(step: Step, block: ToolResultBlock) -> None:
    content = block.content
    text = content if isinstance(content, str) else "\n".join(c.get("text", "") for c in content or [])
    lines = [line for line in text.splitlines() if line.strip()]
    step.ok = not block.is_error
    step.full_output = text if len(text) <= OUTPUT_LIMIT else text[:OUTPUT_LIMIT] + "\n…"
    if step.tool == "Read" and step.ok:
        step.result = f"{len(lines)} lines"
    elif step.tool in ("Write", "Edit") and step.ok:
        step.result = "saved"
    elif step.tool == "Bash":
        step.result = lines[-1].strip("= ")[:100] if lines else "no output"
    else:
        step.result = lines[0][:100] if lines else "done"


def usage_from(result: ResultMessage, cost: float) -> Usage:
    u = result.usage or {}
    tokens_in = sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return Usage(input_tokens=tokens_in, output_tokens=u.get("output_tokens", 0) or 0, cost_usd=cost)


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    turn = Answer()
    pending: dict[str, Step] = {}
    try:
        async for message in query(prompt=question, options=options_for(chat_id)):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, ToolUseBlock):
                        pending[block.id] = step_for(block)
                        turn.steps.append(pending[block.id])
                yield turn
            elif isinstance(message, UserMessage) and isinstance(message.content, list):
                for block in message.content:
                    if isinstance(block, ToolResultBlock) and block.tool_use_id in pending:
                        result_for(pending.pop(block.tool_use_id), block)
                yield turn
            elif isinstance(message, ResultMessage):
                spent = message.total_cost_usd or 0.0
                before = sessions[chat_id][1] if chat_id in sessions else 0.0
                sessions[chat_id] = (message.session_id, spent)
                turn.text = (message.result or "").strip() or f"Stopped before an answer: {message.subtype}."
                turn.usage = usage_from(message, spent - before)
                yield turn
    except Exception as error:
        turn.text = f"Something went wrong: {str(error).splitlines()[0]}"
        yield turn
