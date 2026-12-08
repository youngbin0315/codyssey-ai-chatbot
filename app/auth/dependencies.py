from fastapi import HTTPException, Request, status


def require_session_user_id(request: Request) -> int:
    """Return the authenticated user ID from the signed server session."""
    user_id = request.session.get("user_id")
    if isinstance(user_id, int) and not isinstance(user_id, bool) and user_id > 0:
        return user_id
    raise HTTPException(
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Location": "/login"},
    )
