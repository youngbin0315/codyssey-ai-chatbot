from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.auth.security import csrf_token_for, verify_csrf_token
from app.auth.exceptions import AuthError, AuthFailure
from app.auth.service import authenticate_user, register_user


router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")
_AUTH_ERROR_STATUS = {
    AuthFailure.INVALID_INPUT: 422,
    AuthFailure.INVALID_CREDENTIALS: 401,
    AuthFailure.DUPLICATE_USERNAME: 409,
    AuthFailure.STORAGE_FAILURE: 500,
}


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
        user_id = authenticate_user(request.app.state.settings.database_path, username, password)
    except AuthError as error:
        return _render_login(
            request, status_code=_AUTH_ERROR_STATUS[error.reason], username=clean_username, error=str(error)
        )

    request.session.clear()
    request.session["user_id"] = user_id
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

    try:
        register_user(request.app.state.settings.database_path, username, password)
    except AuthError as error:
        return _render_signup(
            request, status_code=_AUTH_ERROR_STATUS[error.reason], username=clean_username, error=str(error)
        )

    return RedirectResponse("/login", status_code=303)
