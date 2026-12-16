from collections.abc import Sequence

from app.chat.exceptions import ChatError
from app.chat.schemas import AIMessage, ChatStatus, ChatTurn

MAX_QUESTION_LENGTH = 2_000


# 앞뒤 공백을 제거한 질문을 검사한다. 공백만 입력했거나 길이 제한을 넘으면 AI 호출 전에 거절한다.
def validate_question(question: str) -> str:
    question = question.strip()
    if not 1 <= len(question) <= MAX_QUESTION_LENGTH:
        raise ChatError(
            "INVALID_QUESTION", "질문을 1자 이상 2,000자 이하로 입력해 주세요.", 422
        )
    return question


def build_messages(question: str, recent_turns: Sequence[ChatTurn]) -> list[AIMessage]:
    messages: list[AIMessage] = []
    # DB 조회 결과는 최신순이다. AI에는 오래된 질문·답변부터 전달해 대화 순서를 보존한다.
    for turn in reversed(recent_turns):
        if turn.status != ChatStatus.COMPLETED or turn.answer is None:
            continue
        messages.extend(
            [
                {"role": "user", "content": turn.question},
                {"role": "assistant", "content": turn.answer},
            ]
        )
    # 이전 대화 뒤에 새 질문을 하나 붙인다. 최종 메시지가 AI가 이번에 답할 내용이다.
    messages.append({"role": "user", "content": question})
    return messages
