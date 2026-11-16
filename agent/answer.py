"""Answer one question from the chat; day 1 connects Claude here."""

from collections.abc import AsyncIterator

from app.contract import Answer


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""
    yield Answer(text="No model is connected yet, so I can't answer. On day 1 you'll replace this reply in "
                      "`agent/answer.py` with a call to Claude.")
