import logging
from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter
from typing import Literal

from app.chat.exceptions import ChatError, SAFE_FAILURE_CODES
from app.chat.schemas import ChatStatus

# Uvicorn 로그 계층을 이용해 실행 중인 서버의 로그에서 채팅 사건을 함께 확인할 수 있게 한다.
logger = logging.getLogger("uvicorn.error.chat")


# 사용자 ID와 요청 ID로 사건을 연결한다. 질문·답변 본문이나 API 키는 로그에 넣지 않는다.
class ChatRequestLog:
    def __init__(self, user_id: int, request_id: str | None = None) -> None:
        self.user_id = user_id
        self.request_id = request_id

    def received(self) -> None:
        logger.info("request_received request_id=%s user_id=%s", self.request_id, self.user_id)

    @contextmanager
    def ai_call(self) -> Iterator[None]:
        logger.info("ai_call_start request_id=%s user_id=%s", self.request_id, self.user_id)
        # AI 호출에 걸린 시간만 측정한다. 성공과 예상 실패를 각각 다른 로그 사건으로 기록한다.
        started = perf_counter()
        try:
            yield
        except Exception as error:
            code = error.code if isinstance(error, ChatError) and error.code in SAFE_FAILURE_CODES else "INTERNAL_FAILURE"
            logger.warning(
                "ai_call_failure request_id=%s user_id=%s latency_ms=%.0f code=%s",
                self.request_id,
                self.user_id,
                (perf_counter() - started) * 1_000,
                code,
            )
            raise

        logger.info(
            "ai_call_success request_id=%s user_id=%s latency_ms=%.0f",
            self.request_id,
            self.user_id,
            (perf_counter() - started) * 1_000,
        )

    @contextmanager
    # DB 읽기·쓰기 실패에 처리 단계와 예외 종류를 남긴다. 원래 채팅 오류는 호출자에게 전달한다.
    def db_operation(self, operation: Literal["read", "save"]) -> Iterator[None]:
        try:
            yield
        except ChatError as error:
            logger.error(
                "db_%s_failure request_id=%s user_id=%s error_type=%s",
                operation,
                self.request_id,
                self.user_id,
                type(error.__cause__ or error).__name__,
            )
            raise

    def saved(self, chat_id: int) -> None:
        logger.info(
            "db_save_success request_id=%s user_id=%s chat_id=%s",
            self.request_id,
            self.user_id,
            chat_id,
        )

    def status_changed(self, chat_id: int, status: ChatStatus) -> None:
        logger.info("chat_status request_id=%s user_id=%s chat_id=%s status=%s",
                    self.request_id, self.user_id, chat_id, status.value)

    def status_update_failed(self, chat_id: int) -> None:
        logger.error("chat_status_update_failure request_id=%s user_id=%s chat_id=%s",
                     self.request_id, self.user_id, chat_id)
