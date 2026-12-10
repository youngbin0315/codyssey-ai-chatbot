import logging
from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter
from typing import Literal

from app.chat.errors import ChatError

logger = logging.getLogger("uvicorn.error.chat")


class ChatRequestLog:
    def __init__(self, user_id: int, request_id: str | None = None) -> None:
        self.user_id = user_id
        self.request_id = request_id

    def received(self) -> None:
        logger.info("request_received request_id=%s user_id=%s", self.request_id, self.user_id)

    @contextmanager
    def ai_call(self) -> Iterator[None]:
        logger.info("ai_call_start request_id=%s user_id=%s", self.request_id, self.user_id)
        started = perf_counter()
        try:
            yield
        except ChatError as error:
            logger.warning(
                "ai_call_failure request_id=%s user_id=%s latency_ms=%.0f code=%s",
                self.request_id,
                self.user_id,
                (perf_counter() - started) * 1_000,
                error.code,
            )
            raise

        logger.info(
            "ai_call_success request_id=%s user_id=%s latency_ms=%.0f",
            self.request_id,
            self.user_id,
            (perf_counter() - started) * 1_000,
        )

    @contextmanager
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
