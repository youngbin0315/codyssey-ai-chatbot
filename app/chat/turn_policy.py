from collections.abc import Sequence

from app.chat.errors import ChatError
from app.chat.types import AIMessage, ChatTurn

MAX_QUESTION_LENGTH = 2_000


def validate_question(question: str) -> str:
    question = question.strip()
    if not 1 <= len(question) <= MAX_QUESTION_LENGTH:
        raise ChatError(
            "INVALID_QUESTION", "질문을 1자 이상 2,000자 이하로 입력해 주세요.", 422
        )
    return question


def build_messages(question: str, recent_turns: Sequence[ChatTurn]) -> list[AIMessage]:
    messages: list[AIMessage] = []
    for turn in reversed(recent_turns):
        messages.extend(
            [
                {"role": "user", "content": turn.question},
                {"role": "assistant", "content": turn.answer},
            ]
        )
    messages.append({"role": "user", "content": question})
    return messages
