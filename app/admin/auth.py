from __future__ import annotations

import secrets

from fastapi import Request
from fastapi.responses import RedirectResponse

from app.config import settings

SESSION_KEY = "authed"


def is_authed(request: Request) -> bool:
    return bool(request.session.get(SESSION_KEY))


def login(request: Request, username: str, password: str) -> bool:
    ok_user = secrets.compare_digest(username, settings.admin_login)
    ok_pass = secrets.compare_digest(password, settings.admin_password)
    if ok_user and ok_pass:
        request.session[SESSION_KEY] = True
        return True
    return False


def logout(request: Request) -> None:
    request.session.pop(SESSION_KEY, None)


def redirect_login() -> RedirectResponse:
    return RedirectResponse(url="/admin/login", status_code=303)
