from collections.abc import Callable

from app.chat.exceptions import ChatError
from app.chat.repository import ChatRepository
from app.chat.telemetry import ChatRequestLog
from app.chat.turn_policy import build_messages, validate_question
from app.chat.schemas import AIMessage, ChatStatus, ChatTurn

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

        # AI 호출 전에 질문을 커밋한다. 저장 자체가 실패하면 AI를 호출하지 않는다.
        with log.db_operation("save"):
            pending = self.repository.create_pending(user_id=user_id, question=question)
        log.status_changed(pending.id, ChatStatus.PENDING)

        try:
            # 문맥에는 완료된 대화만 포함한다. 모든 DB 연결은 AI를 기다리기 전에 닫힌다.
            with log.db_operation("read"):
                recent_turns = self.repository.history(
                    user_id=user_id, limit=self.history_turns, completed_only=True,
                )
            messages = build_messages(question, recent_turns)
            with log.ai_call():
                answer = self.complete(messages)
                if not isinstance(answer, str) or not answer.strip():
                    raise ChatError("AI_FAILURE", "AI 답변이 비어 있어요. 다시 시도해 주세요.", 502)
            with log.db_operation("save"):
                turn = self.repository.complete(user_id=user_id, chat_id=pending.id, answer=answer.strip())
        except Exception as error:
            code = error.code if isinstance(error, ChatError) else "INTERNAL_FAILURE"
            try:
                with log.db_operation("save"):
                    self.repository.fail(user_id=user_id, chat_id=pending.id, error_code=code)
                log.status_changed(pending.id, ChatStatus.FAILED)
            except Exception:
                # DB 장애가 지속되면 최초 커밋된 pending 기록을 보존하고 원래 오류를 전달한다.
                log.status_update_failed(pending.id)
            if isinstance(error, ChatError):
                raise
            raise ChatError("INTERNAL_FAILURE", "질문 처리에 실패했어요. 다시 시도해 주세요.", 500) from error
        log.saved(turn.id)
        return turn
