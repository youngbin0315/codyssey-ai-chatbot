from enum import Enum, auto


class AuthFailure(Enum):
    INVALID_INPUT = auto()
    INVALID_CREDENTIALS = auto()
    DUPLICATE_USERNAME = auto()
    STORAGE_FAILURE = auto()


class AuthError(Exception):
    def __init__(self, reason: AuthFailure, message: str) -> None:
        super().__init__(message)
        self.reason = reason
