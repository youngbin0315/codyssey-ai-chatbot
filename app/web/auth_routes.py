import sqlite3

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.auth.repository import create_user, get_user_by_username, is_duplicate_username_error
from app.auth.dependencies import require_session_user_id
from app.auth.security import csrf_token_for, hash_password, verify_csrf_token, verify_password


router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")
_USERNAME_MIN_LENGTH = 3
_USERNAME_MAX_LENGTH = 32
_PASSWORD_MIN_LENGTH = 8
_PASSWORD_MAX_LENGTH = 128


def _render_signup(
    request: Request,
    *,
    status_code: int = 200,
    username: str = "",
    error: str | None = None,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="signup.html",
        context={
            "csrf_token": csrf_token_for(request),
            "username": username,
            "error": error,
        },
        status_code=status_code,
    )


def _render_login(
    request: Request,
    *,
    status_code: int = 200,
    username: str = "",
    error: str | None = None,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"csrf_token": csrf_token_for(request), "username": username, "error": error},
        status_code=status_code,
    )


@router.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request) -> HTMLResponse:
    return _render_signup(request)


@router.get("/")
def home(request: Request) -> RedirectResponse:
    return RedirectResponse("/chat" if request.session.get("user_id") else "/login", status_code=303)


@router.get("/chat", response_class=HTMLResponse)
def chat_page(request: Request, user_id: int = Depends(require_session_user_id)) -> HTMLResponse:
    # The full chat SSR flow is added in the next A stage; keep this route protected now.
    return templates.TemplateResponse(
        request=request,
        name="chat.html",
        context={"csrf_token": csrf_token_for(request), "user_id": user_id},
    )


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    return _render_login(request)


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    csrf_token: str = Form(default=""),
) -> Response:
    clean_username = username.strip()
    if not verify_csrf_token(request.session.get("csrf_token"), csrf_token):
        return _render_login(request, status_code=403, username=clean_username,
                             error="요청을 확인할 수 없어요. 로그인 페이지를 새로고침해 주세요.")

    try:
        user = get_user_by_username(request.app.state.settings.database_path, clean_username)
    except sqlite3.Error:
        return _render_login(request, status_code=500, username=clean_username,
                             error="로그인할 수 없어요. 잠시 후 다시 시도해 주세요.")
    if user is None or not verify_password(password, str(user["password_hash"])):
        return _render_login(request, status_code=401, username=clean_username,
                             error="아이디 또는 비밀번호를 확인해 주세요.")

    request.session.clear()
    request.session["user_id"] = int(user["id"])
    csrf_token_for(request)
    return RedirectResponse("/chat", status_code=303)


@router.post("/logout")
def logout(request: Request, csrf_token: str = Form(default="")) -> Response:
    if not verify_csrf_token(request.session.get("csrf_token"), csrf_token):
        return Response("요청을 확인할 수 없어요.", status_code=403)
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.post("/signup", response_class=HTMLResponse)
def signup(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    csrf_token: str = Form(default=""),
) -> Response:
    clean_username = username.strip()
    if not verify_csrf_token(request.session.get("csrf_token"), csrf_token):
        return _render_signup(
            request,
            status_code=403,
            username=clean_username,
            error="요청을 확인할 수 없어요. 가입 페이지를 새로고침해 주세요.",
        )

    if not (
        _USERNAME_MIN_LENGTH <= len(clean_username) <= _USERNAME_MAX_LENGTH
        and clean_username.isascii()
        and all(char.isalnum() or char == "_" for char in clean_username)
    ):
        return _render_signup(
            request,
            status_code=422,
            username=clean_username,
            error="아이디는 영문, 숫자, 밑줄로 3~32자 입력해 주세요.",
        )
    if not (_PASSWORD_MIN_LENGTH <= len(password) <= _PASSWORD_MAX_LENGTH):
        return _render_signup(
            request,
            status_code=422,
            username=clean_username,
            error="비밀번호는 8~128자로 입력해 주세요.",
        )

    try:
        create_user(
            request.app.state.settings.database_path,
            clean_username,
            hash_password(password),
        )
    except sqlite3.IntegrityError as error:
        if is_duplicate_username_error(error):
            return _render_signup(
                request,
                status_code=409,
                username=clean_username,
                error="이미 사용 중인 아이디예요.",
            )
        return _render_signup(
            request,
            status_code=500,
            username=clean_username,
            error="계정을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.",
        )
    except sqlite3.Error:
        return _render_signup(
            request,
            status_code=500,
            username=clean_username,
            error="계정을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.",
        )

    return RedirectResponse("/login", status_code=303)
