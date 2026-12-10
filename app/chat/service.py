from collections.abc import Callable

from app.chat.repository import ChatRepository
from app.chat.telemetry import ChatRequestLog
from app.chat.turn_policy import build_messages, validate_question
from app.chat.types import AIMessage, ChatTurn

# 화면과 기록 API가 한 번에 읽을 수 있는 최대 건수. AI 문맥에 보내는 건 설정의 history_turns다.
MAX_HISTORY_LENGTH = 50


# 질문 처리 순서를 관리한다. 실제 AI 호출과 DB 저장은 주입받은 함수와 저장소에 맡긴다.
class ChatService:
    def __init__(
        self,
        repository: ChatRepository,
        complete: Callable[[list[AIMessage]], str],
        *,
        history_turns: int,
    ) -> None:
        self.repository = repository
        self.complete = complete
        self.history_turns = max(0, min(history_turns, MAX_HISTORY_LENGTH))

    # 웹 화면과 조회 API가 공통으로 사용하는 사용자별 조회. 조회 한도를 넘겨도 최대 50건만 가져온다.
    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]:
        with ChatRequestLog(user_id).db_operation("read"):
            return self.repository.history(
                user_id=user_id, limit=max(0, min(limit, MAX_HISTORY_LENGTH))
            )

    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn:
        log = ChatRequestLog(user_id, request_id)
        log.received()
        question = validate_question(question)

        # 세션에서 받은 사용자 ID로 최근 대화를 읽는다. 저장소의 읽기 세션은 이 조회가 끝나면 닫힌다.
        with log.db_operation("read"):
            recent_turns = self.repository.history(user_id=user_id, limit=self.history_turns)
        messages = build_messages(question, recent_turns)

        # DB 연결을 놓은 상태에서 외부 AI를 기다린다. 호출이 실패하면 예외가 위로 올라간다.
        with log.ai_call():
            answer = self.complete(messages)

        # 답변을 받은 뒤에만 저장을 시도한다. 트랜잭션이 성공적으로 끝나면 저장 성공 로그를 남긴다.
        with log.db_operation("save"):
            turn = self.repository.save(user_id=user_id, question=question, answer=answer)
        log.saved(turn.id)
        return turn
