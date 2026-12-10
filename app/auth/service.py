import sqlite3
from enum import Enum, auto
from pathlib import Path

from app.auth.repository import create_user, get_user_by_username, is_duplicate_username_error
from app.auth.security import hash_password, verify_password


class AuthFailure(Enum):
    INVALID_INPUT = auto()
    INVALID_CREDENTIALS = auto()
    DUPLICATE_USERNAME = auto()
    STORAGE_FAILURE = auto()


class AuthError(Exception):
    def __init__(self, reason: AuthFailure, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def register_user(database_path: Path, username: str, password: str) -> None:
    username = username.strip()
    if not (
        3 <= len(username) <= 32
        and username.isascii()
        and all(char.isalnum() or char == "_" for char in username)
    ):
        raise AuthError(AuthFailure.INVALID_INPUT, "아이디는 영문, 숫자, 밑줄로 3~32자 입력해 주세요.")
    if not 8 <= len(password) <= 128:
        raise AuthError(AuthFailure.INVALID_INPUT, "비밀번호는 8~128자로 입력해 주세요.")

    password_hash = hash_password(password)
    try:
        create_user(database_path, username, password_hash)
    except sqlite3.Error as error:
        if isinstance(error, sqlite3.IntegrityError) and is_duplicate_username_error(error):
            raise AuthError(AuthFailure.DUPLICATE_USERNAME, "이미 사용 중인 아이디예요.") from error
        raise AuthError(
            AuthFailure.STORAGE_FAILURE,
            "계정을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.",
        ) from error


def authenticate_user(database_path: Path, username: str, password: str) -> int:
    try:
        user = get_user_by_username(database_path, username.strip())
    except sqlite3.Error as error:
        raise AuthError(
            AuthFailure.STORAGE_FAILURE, "로그인할 수 없어요. 잠시 후 다시 시도해 주세요."
        ) from error
    if user is None or not verify_password(password, str(user["password_hash"])):
        raise AuthError(AuthFailure.INVALID_CREDENTIALS, "아이디 또는 비밀번호를 확인해 주세요.")
    return int(user["id"])
