"""Cookie-based authentication API for the Streamlit REE frontend."""

from __future__ import annotations

from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from backend.core.config import settings
from backend.services import auth_service


router = APIRouter(prefix="/auth", tags=["authentication"])


def _is_form(request: Request) -> bool:
    return request.headers.get("content-type", "").split(";", 1)[0].strip().lower() == "application/x-www-form-urlencoded"


async def _payload(request: Request) -> tuple[dict, bool]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "application/json":
        try:
            value = await request.json()
        except ValueError:
            return {}, False
        return (value if isinstance(value, dict) else {}), False
    if content_type == "application/x-www-form-urlencoded":
        form = await request.form()
        return dict(form), True
    return {}, False


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "1", "yes", "on", "accepted"}


def _theme(value: str | None) -> str:
    return "dark" if (value or "").strip().lower() == "dark" else "light"


def _redirect(page: str | None = None, notice: str | None = None, error: str | None = None, theme: str | None = None) -> RedirectResponse:
    values = {}
    if page:
        values["auth_page"] = page
    if notice:
        values["auth_notice"] = notice
    if error:
        values["auth_error"] = error
    if theme:
        values["auth_theme"] = _theme(theme)
    destination = settings.STREAMLIT_BASE_URL + ("/?" + urlencode(values) if values else "/")
    return RedirectResponse(destination, status_code=303)


def _check_form_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        raise auth_service.AuthError(403, "origin_missing", "This authentication request is missing its browser origin.")
    expected = urlsplit(settings.STREAMLIT_BASE_URL)
    received = urlsplit(origin)
    if (received.scheme, received.netloc) != (expected.scheme, expected.netloc):
        raise auth_service.AuthError(403, "origin_rejected", "This authentication request came from an untrusted page.")


def _set_auth_cookies(response, result: dict, remember: bool = False):
    shared = {
        "path": "/",
        "secure": settings.AUTH_COOKIE_SECURE,
        "samesite": "lax",
    }
    if remember:
        shared["max_age"] = result["max_age"]
    response.set_cookie(
        settings.AUTH_SESSION_COOKIE,
        result["session_token"],
        httponly=True,
        **shared,
    )
    response.set_cookie(
        settings.AUTH_CSRF_COOKIE,
        result["csrf_token"],
        httponly=False,
        **shared,
    )
    return response


def _error_response(error: auth_service.AuthError, form: bool, page: str, theme: str | None = None):
    if form:
        return _redirect(page=page, error=error.code, theme=theme)
    headers = {}
    if error.status_code == 429:
        headers["Retry-After"] = str(settings.AUTH_LOGIN_WINDOW_MINUTES * 60)
    return JSONResponse({"detail": error.message, "code": error.code}, status_code=error.status_code, headers=headers)


def _get_session(request: Request) -> dict:
    return auth_service.authenticate(request.cookies.get(settings.AUTH_SESSION_COOKIE))


async def require_user(request: Request) -> dict:
    session = _get_session(request)
    if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.headers.get("x-csrf-token")
        if not csrf and request.headers.get("content-type", "").split(";", 1)[0].lower() in {
            "application/x-www-form-urlencoded", "multipart/form-data"
        }:
            form = await request.form()
            csrf = form.get("csrf_token")
        auth_service.verify_csrf(session, csrf)
    return session


async def require_admin(request: Request) -> dict:
    session = await require_user(request)
    if session["user"]["role"] != "administrator":
        raise auth_service.AuthError(403, "administrator_required", "Administrator access is required for this action.")
    return session


@router.post("/register")
async def register(request: Request):
    data, form = await _payload(request)
    theme = data.get("theme")
    try:
        if form:
            _check_form_origin(request)
        user = auth_service.register_user(
            full_name=data.get("full_name", ""),
            email=data.get("email", ""),
            password=data.get("password", ""),
            confirm_password=data.get("confirm_password", ""),
            department=data.get("department", ""),
            terms_accepted=_truthy(data.get("terms_accepted")),
            privacy_accepted=_truthy(data.get("privacy_accepted")),
        )
        if form:
            return _redirect(page="login", notice="registration_complete", theme=theme)
        return JSONResponse({"success": True, "user": user, "message": "Account created. Sign in with your registered email and password."}, status_code=201)
    except auth_service.AuthError as error:
        return _error_response(error, form, "signup", theme)


@router.post("/login")
async def login(request: Request):
    data, form = await _payload(request)
    theme = data.get("theme")
    try:
        if form:
            _check_form_origin(request)
        result = auth_service.login(
            email=data.get("email", ""),
            password=data.get("password", ""),
            remember_me=_truthy(data.get("remember_me")),
            ip_address=request.client.host if request.client else "unknown",
            user_agent=request.headers.get("user-agent", ""),
        )
        if form:
            response = _redirect(notice="welcome", theme=theme)
        else:
            response = JSONResponse({"success": True, "user": result["user"], "expires_at": result["expires_at"]})
        return _set_auth_cookies(response, result, _truthy(data.get("remember_me")))
    except auth_service.AuthError as error:
        return _error_response(error, form, "login", theme)


@router.get("/me")
def me(request: Request):
    session = _get_session(request)
    return {"success": True, "user": session["user"], "expires_at": session["expires_at"]}


@router.post("/logout")
async def logout(request: Request):
    data, form = await _payload(request)
    theme = data.get("theme")
    try:
        if form:
            _check_form_origin(request)
        session = _get_session(request)
        auth_service.verify_csrf(session, request.headers.get("x-csrf-token") or data.get("csrf_token"))
        auth_service.logout(session["session_id"], session["user_id"])
        if form:
            response = _redirect(page="landing", notice="signed_out", theme=theme)
        else:
            response = JSONResponse({"success": True, "message": "Signed out."})
        response.delete_cookie(settings.AUTH_SESSION_COOKIE, path="/", secure=settings.AUTH_COOKIE_SECURE, httponly=True, samesite="lax")
        response.delete_cookie(settings.AUTH_CSRF_COOKIE, path="/", secure=settings.AUTH_COOKIE_SECURE, httponly=False, samesite="lax")
        return response
    except auth_service.AuthError as error:
        return _error_response(error, form, "login", theme)


@router.post("/forgot-password")
async def forgot_password(request: Request):
    data, form = await _payload(request)
    theme = data.get("theme")
    try:
        if form:
            _check_form_origin(request)
        auth_service.request_password_reset(data.get("email", ""))
        if form:
            return _redirect(page="forgot", notice="reset_sent", theme=theme)
        return JSONResponse({"success": True, "message": "If an active account matches that address, a reset email will be sent."}, status_code=202)
    except auth_service.AuthError as error:
        return _error_response(error, form, "forgot", theme)


@router.post("/reset-password")
async def reset_password(request: Request):
    data, form = await _payload(request)
    theme = data.get("theme")
    try:
        if form:
            _check_form_origin(request)
        auth_service.reset_password(
            data.get("token", ""), data.get("password", ""), data.get("confirm_password", "")
        )
        if form:
            return _redirect(page="login", notice="password_reset", theme=theme)
        return {"success": True, "message": "Password reset completed. Sign in with the new password."}
    except auth_service.AuthError as error:
        return _error_response(error, form, "reset", theme)


@router.post("/change-password")
async def change_password(request: Request):
    data, form = await _payload(request)
    try:
        session = await require_user(request)
        auth_service.change_password(
            session["user_id"],
            data.get("current_password", ""),
            data.get("new_password", ""),
            data.get("confirm_password", ""),
            session["session_id"],
        )
        return {"success": True, "message": "Password changed. Other active sessions have been revoked."}
    except auth_service.AuthError as error:
        return _error_response(error, form, "login", data.get("theme"))


@router.get("/sessions")
async def sessions(request: Request):
    session = await require_user(request)
    return {"sessions": auth_service.list_sessions(session["user_id"], session["session_id"])}


@router.get("/activity")
async def activity(request: Request, limit: int = 50):
    session = await require_user(request)
    return {"events": auth_service.list_activity(session["user_id"], limit)}


@router.delete("/sessions/{session_id}")
async def revoke_session(session_id: str, request: Request):
    session = await require_user(request)
    auth_service.revoke_session(session["user_id"], session_id, session["session_id"])
    return {"success": True}


@router.get("/admin/users")
async def admin_users(request: Request, status: str | None = None):
    await require_admin(request)
    return {"users": auth_service.list_users(status)}


@router.post("/admin/users/{user_id}/approve")
async def approve_user(user_id: int, request: Request):
    await require_admin(request)
    return {"user": auth_service.set_user_status(user_id, "active")}


@router.post("/admin/users/{user_id}/suspend")
async def suspend_user(user_id: int, request: Request):
    await require_admin(request)
    return {"user": auth_service.set_user_status(user_id, "suspended")}


@router.post("/admin/users/{user_id}/role")
async def change_user_role(user_id: int, request: Request):
    session = await require_admin(request)
    data, _ = await _payload(request)
    return {"user": auth_service.set_user_role(user_id, data.get("role", ""))}
