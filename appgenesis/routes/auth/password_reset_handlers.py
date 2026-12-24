from __future__ import annotations

import logging

from fastapi import BackgroundTasks, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.exc import SQLAlchemyError

from appgenesis.db.session import SessionLocal
from appgenesis.domains.auth.use_cases import (
    PasswordResetConfirmInvalid,
    PasswordResetConfirmSuccess,
    PasswordResetTokenInvalid,
    execute_password_reset_confirm,
    prepare_password_reset_messages,
    resolve_password_reset_token,
)
from appgenesis.routes.auth.router import router
from appgenesis.services.auth import parse_password_reset_token, send_password_reset_email
from appgenesis.services.auth_attempts import reserve_auth_attempt
from appgenesis.services.login_directory import normalize_login_directory_v1, remembered_login_directory_v1
from appgenesis.web.templates import templates


logger = logging.getLogger(__name__)


def _send_password_reset(base_url: str, email: str, login_directory: str = "") -> None:
    try:
        with SessionLocal() as session:
            messages = prepare_password_reset_messages(session, base_url, email, login_directory)
    except SQLAlchemyError:
        logger.error("Password reset request failed while accessing the database")
        return
    for message in messages:
        sent, _ = send_password_reset_email(message.recipient_email, message.recipient_name, message.reset_link)
        if not sent:
            logger.warning("Password reset email delivery failed")


def render_password_reset_request_v1(
    request: Request,
    email: str = "",
    error: str = "",
    success: str = "",
    status_code: int = status.HTTP_200_OK,
    login_directory: str | None = None,
) -> HTMLResponse:
    if login_directory is None:
        login_directory = remembered_login_directory_v1(request)
    return templates.TemplateResponse(
        request,
        "password_reset_request.html",
        {
            "request": request,
            "email": email,
            "login_directory": normalize_login_directory_v1(login_directory),
            "error": error,
            "success": success,
        },
        status_code=status_code,
    )


def render_password_reset_confirm_v1(
    request: Request,
    token: str = "",
    error: str = "",
    success: str = "",
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "password_reset_confirm.html",
        {
            "request": request,
            "token": token,
            "error": error,
            "success": success,
        },
        status_code=status_code,
    )


@router.get("/password/forgot", response_class=HTMLResponse)
def password_reset_request_page_v1(
    request: Request,
    email: str = Query(""),
) -> HTMLResponse:
    return render_password_reset_request_v1(
        request,
        email=(email or "").strip().lower(),
    )


@router.post("/password/forgot", response_class=HTMLResponse)
def password_reset_request_submit_v1(
    request: Request,
    background_tasks: BackgroundTasks,
    email: str = Form(...),
    login_directory: str = Form(""),
) -> HTMLResponse:
    clean_email = (email or "").strip().lower()

    if not clean_email or "@" not in clean_email:
        return render_password_reset_request_v1(
            request,
            email=clean_email,
            error="Informe um email valido.",
            status_code=status.HTTP_400_BAD_REQUEST,
            login_directory=login_directory,
        )

    with SessionLocal() as session:
        retry_after = reserve_auth_attempt(session, request, "password_reset", clean_email).retry_after
    if retry_after is not None:
        response = render_password_reset_request_v1(
            request,
            error="Demasiados pedidos. Aguarde antes de tentar novamente.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            login_directory=login_directory,
        )
        response.headers["Retry-After"] = str(retry_after)
        response.headers["Cache-Control"] = "no-store"
        return response

    background_tasks.add_task(_send_password_reset, str(request.base_url), clean_email, login_directory)
    return render_password_reset_request_v1(
        request,
        email="",
        success=(
            "Se existir uma conta ativa com este email, "
            "foi enviado um link para redefinir a palavra-passe."
        ),
    )


@router.get("/password/reset", response_class=HTMLResponse)
def password_reset_confirm_page_v1(
    request: Request,
    token: str = Query(""),
) -> HTMLResponse:
    clean_token = (token or "").strip()
    token_payload = parse_password_reset_token(clean_token)

    if token_payload is None:
        return render_password_reset_confirm_v1(
            request,
            token="",
            error="Link invalido ou expirado. Solicite uma nova redefinicao.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    with SessionLocal() as session:
        token_result = resolve_password_reset_token(session, token_payload)

    if isinstance(token_result, PasswordResetTokenInvalid):
        return render_password_reset_confirm_v1(
            request,
            token="",
            error=token_result.error,
            status_code=token_result.status_code,
        )

    return render_password_reset_confirm_v1(request, token=clean_token)


@router.post("/password/reset", response_class=HTMLResponse)
def password_reset_confirm_submit_v1(
    request: Request,
    token: str = Form(""),
    password: str = Form(...),
    confirm_password: str = Form(...),
) -> HTMLResponse:
    clean_token = (token or "").strip()
    token_payload = parse_password_reset_token(clean_token)

    if token_payload is None:
        return render_password_reset_confirm_v1(
            request,
            token="",
            error="Link invalido ou expirado. Solicite uma nova redefinicao.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    with SessionLocal() as session:
        result = execute_password_reset_confirm(
            session, token_payload, password, confirm_password
        )

    if isinstance(result, PasswordResetConfirmInvalid):
        return render_password_reset_confirm_v1(
            request,
            token=clean_token if result.keep_token else "",
            error=result.error,
            status_code=result.status_code,
        )

    assert isinstance(result, PasswordResetConfirmSuccess)
    request.session.clear()

    return RedirectResponse(
        url="/login?success=Palavra-passe redefinida com sucesso. Entre com a nova palavra-passe.",
        status_code=status.HTTP_303_SEE_OTHER,
    )
