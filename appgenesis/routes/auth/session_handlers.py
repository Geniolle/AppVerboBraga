from __future__ import annotations

from fastapi import Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from appgenesis.db.session import SessionLocal
from appgenesis.domains.auth.schemas import LoginFormInput, SignupFormInput
from appgenesis.domains.auth.use_cases import (
    LoginChoiceRequired,
    LoginFailure,
    LoginSuccess,
    SignupFailure,
    SignupSuccess,
    execute_entity_login_choice,
    execute_login,
    execute_signup,
)
from appgenesis.services.auth import render_login
from appgenesis.services.auth_attempts import reserve_auth_attempt
from appgenesis.web.templates import templates
from appgenesis.services.login_directory import remember_login_directory_v1
from appgenesis.services.i18n import persist_user_language_after_auth, persist_user_language_selection
from appgenesis.services.session import get_entity_context_for_user, set_authenticated_session, set_session_entity_context
from appgenesis.shared.results import RedirectOutcome

from appgenesis.routes.auth.router import router

@router.post("/login", response_class=HTMLResponse)
def login_v1(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    entity_id: str = Form(""),
    login_mode: str = Form("login"),
    login_directory: str = Form(""),
) -> HTMLResponse:
    form = LoginFormInput(
        email=email,
        password=password,
        entity_id=entity_id,
        login_mode=login_mode,
        login_directory=login_directory,
    )

    with SessionLocal() as session:
        reservation = reserve_auth_attempt(session, request, "login", email)
        retry_after = reservation.retry_after
        if retry_after is not None:
            response = render_login(
                request,
                error="Demasiadas tentativas. Aguarde antes de tentar novamente.",
                email=email.strip().lower(),
                mode="admin" if login_mode.strip().lower() == "admin" else "login",
                login_data={"entity_id": entity_id, "login_directory": login_directory},
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
            response.headers["Retry-After"] = str(retry_after)
            response.headers["Cache-Control"] = "no-store"
            return response
        result = execute_login(session, request, form)

        if isinstance(result, RedirectOutcome):
            reservation.release_account(session)
            return RedirectResponse(url=result.url, status_code=result.status_code)

        if isinstance(result, LoginFailure):
            return render_login(
                request,
                error=result.error,
                email=result.email,
                mode=result.mode,
                login_data=result.login_data,
                status_code=result.status_code,
            )

        if isinstance(result, LoginChoiceRequired):
            reservation.release_account(session)
            response = templates.TemplateResponse(
                request,
                "login_entity_choice.html",
                {"request": request, "choices": result.choices, "token": result.token, "error": ""},
            )
            remember_login_directory_v1(request, response, login_directory)
            return response

        assert isinstance(result, LoginSuccess)
        response = _finish_login(request, session, result)
        if login_mode.strip().lower() != "admin":
            remember_login_directory_v1(request, response, login_directory)
        reservation.release_account(session)
        return response


@router.post("/login/choose-entity", response_class=HTMLResponse)
def login_choose_entity_v1(
    request: Request,
    token: str = Form(...),
    entity_id: int = Form(...),
    entity_user_id: int = Form(...),
) -> HTMLResponse:
    with SessionLocal() as session:
        result = execute_entity_login_choice(session, token, entity_id, entity_user_id)

        if isinstance(result, LoginFailure):
            return render_login(
                request,
                error=result.error,
                email=result.email,
                mode=result.mode,
                login_data=result.login_data,
                status_code=result.status_code,
            )

        assert isinstance(result, LoginSuccess)
        return _finish_login(request, session, result)


def _finish_login(request: Request, session, result: LoginSuccess) -> RedirectResponse:
    response = RedirectResponse(url="/users/new", status_code=status.HTTP_303_SEE_OTHER)
    set_authenticated_session(request, result.user, result.user_full_name, result.entity_credential)
    resolved_language, should_commit_language = persist_user_language_after_auth(
        request,
        response,
        result.user,
    )
    if should_commit_language:
        session.commit()

    set_session_entity_context(request, result.selected_entity_context)
    return response

@router.post("/signup", response_class=HTMLResponse)
def signup(
    request: Request,
    full_name: str = Form(...),
    country: str = Form(...),
    primary_phone: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
    entity_id: str = Form(""),
) -> HTMLResponse:
    form = SignupFormInput(
        full_name=full_name,
        country=country,
        primary_phone=primary_phone,
        email=email,
        password=password,
        confirm_password=confirm_password,
        entity_id=entity_id,
    )

    with SessionLocal() as session:
        result = execute_signup(session, request, form)

        if isinstance(result, RedirectOutcome):
            return RedirectResponse(url=result.url, status_code=result.status_code)

        if isinstance(result, SignupFailure):
            return render_login(
                request,
                error=" ".join(result.errors),
                mode="signup",
                signup_data=result.signup_data,
                status_code=result.status_code,
            )

        assert isinstance(result, SignupSuccess)
        response = RedirectResponse(url="/users/new", status_code=status.HTTP_303_SEE_OTHER)
        persist_user_language_selection(request, response, result.resolved_language)

        set_authenticated_session(request, result.user, result.clean_full_name)
        set_session_entity_context(
            request,
            get_entity_context_for_user(
                session, result.user.id, result.user.login_email, result.parsed_entity_id
            ),
        )

    return response

@router.post("/logout")
def logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse(
        url="/login?success=Sessão encerrada com sucesso.",
        status_code=status.HTTP_303_SEE_OTHER,
    )
