SAFE_FAILURE_CODES = frozenset({
    "AI_UNCONFIGURED", "AI_TIMEOUT", "AI_FAILURE",
    "DB_READ_FAILURE", "DB_SAVE_FAILURE", "INTERNAL_FAILURE",
})


class ChatError(Exception):
    """A safe error that can be shown to the user."""

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
