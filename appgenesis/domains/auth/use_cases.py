from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from fastapi import Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.domains.auth.entity_login import (
    active_entity_users_for_email,
    authenticate_entity_login,
    resolve_legacy_user_for_entity_user,
    set_entity_user_password,
)
from appgenesis.domains.auth.repositories import resolve_invite_entity_for_member
from appgenesis.domains.auth.schemas import (
    InviteAcceptSubmitFormInput,
    LoginFormInput,
    SignupFormInput,
)
from appgenesis.models import (
    Entity,
    EntityUser,
    Member,
    User,
    UserAccountStatus,
)
from appgenesis.services.auth import (
    build_entity_login_choice_token,
    build_password_reset_link,
    build_password_reset_token,
    parse_entity_login_choice_token,
    get_signup_defaults,
    hash_password,
    is_admin_user,
    is_password_reset_token_valid_for_user,
    upsert_user_by_email,
)
from appgenesis.services.entity_scoped_sync import activate_entity_account
from appgenesis.services.i18n import resolve_user_language_after_auth
from appgenesis.services.login_directory import find_entity_by_login_directory_v1, normalize_login_directory_v1
from appgenesis.services.phone_country import (
    build_international_phone_value,
    normalize_country_code,
    normalize_phone_value,
)
from appgenesis.services.session import credential_version, get_current_user, get_entity_context_for_user
from appgenesis.shared.results import RedirectOutcome


@dataclass(frozen=True)
class LoginFailure:
    error: str
    email: str
    mode: str
    login_data: dict[str, Any]
    status_code: int


@dataclass(frozen=True)
class LoginSuccess:
    user: User
    user_full_name: str
    selected_entity_context: dict[str, Any]
    entity_credential: tuple[int, int, str]

    @property
    def entity_user_id(self) -> int:
        return self.entity_credential[1]


@dataclass(frozen=True)
class LoginChoiceRequired:
    email: str
    choices: list[dict[str, Any]]
    token: str


LoginResult = LoginSuccess | LoginFailure | LoginChoiceRequired | RedirectOutcome


def execute_login(session: Session, request: Request, form: LoginFormInput) -> LoginResult:
    clean_email = form.email.strip().lower()
    clean_password = form.password
    requested_mode = "admin" if form.login_mode.strip().lower() == "admin" else "login"
    clean_entity_id = form.entity_id.strip() if requested_mode == "admin" else ""
    login_data = {
        "entity_id": clean_entity_id,
        "login_directory": normalize_login_directory_v1(form.login_directory),
    }

    if not clean_email or not clean_password:
        return LoginFailure(
            error="Informe email e palavra-passe.",
            email=clean_email,
            mode=requested_mode,
            login_data=login_data,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    parsed_entity_id: int | None = None
    if requested_mode == "admin":
        if not clean_entity_id:
            return LoginFailure(
                error="Selecione a entidade para entrar como administrador.",
                email=clean_email,
                mode="admin",
                login_data=login_data,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            parsed_entity_id = int(clean_entity_id)
        except ValueError:
            return LoginFailure(
                error="Entidade selecionada inválida.",
                email=clean_email,
                mode="admin",
                login_data=login_data,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    current_user = get_current_user(request, session)
    if current_user is not None:
        return RedirectOutcome(url="/users/new", status_code=status.HTTP_302_FOUND)

    # Login so por entidade (senha definida em entity_users). Sem login legado.
    if requested_mode == "admin":
        return _execute_entity_admin_login(session, clean_email, clean_password, login_data, parsed_entity_id)
    return _execute_entity_login(session, clean_email, clean_password, login_data)


def _entity_login_success(session: Session, entity_user: EntityUser) -> LoginResult:
    legacy_user = resolve_legacy_user_for_entity_user(session, entity_user)
    if legacy_user is None or legacy_user.account_status != UserAccountStatus.ACTIVE.value:
        return LoginFailure(
            error="Credenciais inválidas.",
            email=entity_user.login_email,
            mode="login",
            login_data={"entity_id": ""},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    entity_context = get_entity_context_for_user(
        session,
        legacy_user.id,
        legacy_user.login_email,
        int(entity_user.entity_id),
    )
    if entity_context is None:
        return LoginFailure(
            error="Não tem permissão para entrar na entidade selecionada.",
            email=entity_user.login_email,
            mode="login",
            login_data={"entity_id": ""},
            status_code=status.HTTP_403_FORBIDDEN,
        )

    full_name = session.scalar(select(Member.full_name).where(Member.id == legacy_user.member_id)) or ""
    return LoginSuccess(
        user=legacy_user,
        user_full_name=str(full_name),
        selected_entity_context=entity_context,
        entity_credential=(entity_user.entity_id, entity_user.id, credential_version(entity_user.password_hash)),
    )


def _execute_entity_admin_login(
    session: Session,
    clean_email: str,
    clean_password: str,
    login_data: dict[str, Any],
    entity_id: int,
) -> LoginResult:
    """Entrada admin: senha da propria entidade escolhida, e so se for administrador nessa entidade."""
    result = authenticate_entity_login(session, clean_email, clean_password)
    candidates = [result.user] if result.user is not None else list(result.choices)
    entity_user = next((c for c in candidates if int(c.entity_id) == int(entity_id)), None)
    if entity_user is None:
        return LoginFailure(
            error="Credenciais inválidas.",
            email=clean_email,
            mode="admin",
            login_data=login_data,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    outcome = _entity_login_success(session, entity_user)
    if isinstance(outcome, LoginFailure):
        return LoginFailure(
            error=outcome.error,
            email=clean_email,
            mode="admin",
            login_data=login_data,
            status_code=outcome.status_code,
        )
    if not is_admin_user(session, outcome.user.id, outcome.user.login_email):
        return LoginFailure(
            error="Acesso administrativo disponível apenas para utilizadores administradores.",
            email=clean_email,
            mode="admin",
            login_data=login_data,
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return outcome


def _execute_entity_login(
    session: Session, clean_email: str, clean_password: str, login_data: dict[str, Any]
) -> LoginResult:
    failure = LoginFailure(
        error="Credenciais inválidas.",
        email=clean_email,
        mode="login",
        login_data=login_data,
        status_code=status.HTTP_401_UNAUTHORIZED,
    )
    entity_id: int | None = None
    if login_data.get("login_directory"):
        # Diretorio desconhecido da o mesmo erro da palavra-passe errada: nao revela que entidades existem.
        entity = find_entity_by_login_directory_v1(session, login_data["login_directory"])
        if entity is None:
            return failure
        entity_id = int(entity.id)

    result = authenticate_entity_login(session, clean_email, clean_password, entity_id)

    if result.user is not None:
        outcome = _entity_login_success(session, result.user)
        return replace(outcome, login_data=login_data) if isinstance(outcome, LoginFailure) else outcome

    if result.choices:
        choices = []
        for entity_user in result.choices:
            entity_name = session.scalar(select(Entity.name).where(Entity.id == entity_user.entity_id)) or ""
            choices.append(
                {
                    "entity_id": int(entity_user.entity_id),
                    "entity_user_id": int(entity_user.id),
                    "entity_name": str(entity_name),
                }
            )
        token = build_entity_login_choice_token(
            clean_email,
            [(user.entity_id, user.id, credential_version(user.password_hash)) for user in result.choices],
        )
        return LoginChoiceRequired(email=clean_email, choices=choices, token=token)

    return failure


def execute_entity_login_choice(
    session: Session, token: str, entity_id: int, entity_user_id: int
) -> LoginResult:
    payload = parse_entity_login_choice_token(token)
    option = (int(entity_id), int(entity_user_id))
    if payload is None or option not in payload["opts"]:
        return LoginFailure(
            error="Seleção de entidade inválida. Entre novamente.",
            email="",
            mode="login",
            login_data={"entity_id": ""},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    entity_user = session.get(EntityUser, (int(entity_id), int(entity_user_id)))
    entity = session.get(Entity, int(entity_id))
    if (
        entity_user is None
        or entity is None
        or not entity.is_active
        or not entity_user.is_active
        or entity_user.account_status != UserAccountStatus.ACTIVE.value
        or entity_user.login_email != payload["email"]
        or credential_version(entity_user.password_hash) != payload["opts"][option]
    ):
        return LoginFailure(
            error="Entidade indisponível para este utilizador.",
            email=payload["email"],
            mode="login",
            login_data={"entity_id": ""},
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return _entity_login_success(session, entity_user)


@dataclass(frozen=True)
class SignupFailure:
    errors: list[str]
    signup_data: dict[str, Any]
    status_code: int


@dataclass(frozen=True)
class SignupSuccess:
    user: User
    clean_full_name: str
    clean_email: str
    parsed_entity_id: int | None
    resolved_language: str = field(default="")


SignupResult = SignupSuccess | SignupFailure | RedirectOutcome


def execute_signup(session: Session, request: Request, form: SignupFormInput) -> SignupResult:
    errors: list[str] = []
    clean_full_name = form.full_name.strip()
    clean_country = form.country.strip().upper()
    clean_primary_phone = form.primary_phone.strip()
    clean_email = form.email.strip().lower()
    clean_entity_id = form.entity_id.strip()

    signup_data = {
        "full_name": clean_full_name,
        "country": clean_country,
        "primary_phone": clean_primary_phone,
        "email": clean_email,
        "entity_id": clean_entity_id,
        "entity_name": "",
        "entity_locked": "",
    }

    if not clean_full_name:
        errors.append("Nome completo é obrigatório.")
    full_primary_phone, phone_country_error = build_international_phone_value(clean_country, clean_primary_phone)
    if phone_country_error:
        errors.append(phone_country_error)
    if not clean_email:
        errors.append("Email é obrigatório.")
    if len(form.password) < 8:
        errors.append("A palavra-passe deve ter no minimo 8 caracteres.")
    if form.password != form.confirm_password:
        errors.append("A confirmação da palavra-passe não confere.")

    parsed_entity_id: int | None = None
    if clean_entity_id:
        try:
            parsed_entity_id = int(clean_entity_id)
        except ValueError:
            errors.append("Entidade inválida.")

    current_user = get_current_user(request, session)
    if current_user is not None:
        return RedirectOutcome(url="/users/new", status_code=status.HTTP_302_FOUND)

    # Por entidade: o mesmo email em outra entidade e outra pessoa (cadastro permitido).
    if parsed_entity_id is not None and session.scalar(
        select(EntityUser.id).where(
            EntityUser.entity_id == parsed_entity_id,
            EntityUser.login_email == clean_email,
        ).limit(1)
    ) is not None:
        errors.append("Já existe conta com este email nesta entidade. Use o login.")

    if parsed_entity_id is not None:
        existing_entity = session.get(Entity, parsed_entity_id)
        if existing_entity is None:
            errors.append("Entidade selecionada não existe.")
        elif existing_entity.is_active:
            signup_data["entity_name"] = existing_entity.name or ""
            signup_data["entity_locked"] = "1"

    if errors:
        return SignupFailure(
            errors=errors,
            signup_data=signup_data,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user = upsert_user_by_email(
        session=session,
        email=clean_email,
        full_name=clean_full_name,
        primary_phone=full_primary_phone,
        entity_id=parsed_entity_id,
    )
    user.password_hash = hash_password(form.password)
    user.account_status = UserAccountStatus.ACTIVE.value
    resolved_language, _ = resolve_user_language_after_auth(user, request)

    try:
        activate_entity_account(session, session.get(Member, user.member_id), user, parsed_entity_id)
        session.commit()
    except (IntegrityError, ValueError):
        session.rollback()
        return SignupFailure(
            errors=["Falha ao criar conta. Tente novamente."],
            signup_data=signup_data,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return SignupSuccess(
        user=user,
        clean_full_name=clean_full_name,
        clean_email=clean_email,
        parsed_entity_id=parsed_entity_id,
        resolved_language=resolved_language,
    )


def resolve_signup_entity_lock(session: Session, clean_entity_id: str) -> dict[str, Any]:
    signup_data = get_signup_defaults()
    linked_entity = session.get(Entity, int(clean_entity_id))
    if linked_entity is not None and linked_entity.is_active:
        signup_data["entity_id"] = clean_entity_id
        signup_data["entity_name"] = linked_entity.name or ""
        signup_data["entity_locked"] = "1"
    return signup_data


@dataclass(frozen=True)
class OAuthCallbackFailure:
    error: str


@dataclass(frozen=True)
class OAuthCallbackSuccess:
    user: User
    full_name: str
    clean_email: str
    resolved_language: str = field(default="")


OAuthCallbackResult = OAuthCallbackSuccess | OAuthCallbackFailure


def execute_oauth_callback(
    session: Session, request: Request, userinfo: dict[str, Any]
) -> OAuthCallbackResult:
    email = (
        userinfo.get("email")
        or userinfo.get("preferred_username")
        or userinfo.get("upn")
        or ""
    ).strip().lower()
    if not email:
        return OAuthCallbackFailure(error="O provedor não devolveu email.")

    full_name = (
        userinfo.get("name")
        or userinfo.get("given_name")
        or email.split("@")[0]
    )

    # Por entidade: o OAuth so entra numa conta ativa existente, de uma unica entidade.
    candidates = active_entity_users_for_email(session, email)
    if not candidates:
        return OAuthCallbackFailure(error="Conta não encontrada. Peça convite à sua entidade.")
    if len(candidates) > 1:
        return OAuthCallbackFailure(
            error="Este email tem contas em mais de uma entidade. Entre com email e senha da entidade."
        )
    entity_user = candidates[0]
    existing_legacy = resolve_legacy_user_for_entity_user(session, entity_user)
    if existing_legacy is not None and existing_legacy.account_status != UserAccountStatus.ACTIVE.value:
        return OAuthCallbackFailure(
            error=f"Conta com estado '{existing_legacy.account_status}'. Contacte o administrador."
        )

    try:
        user = upsert_user_by_email(
            session=session,
            email=email,
            full_name=full_name,
            primary_phone="N/D",
            entity_id=int(entity_user.entity_id),
        )
        user.account_status = UserAccountStatus.ACTIVE.value
        resolved_language, _ = resolve_user_language_after_auth(user, request)
        session.commit()
    except IntegrityError:
        session.rollback()
        return OAuthCallbackFailure(error="Falha ao concluir login externo.")

    return OAuthCallbackSuccess(
        user=user,
        full_name=full_name,
        clean_email=email,
        resolved_language=resolved_language,
    )


@dataclass(frozen=True)
class InvitePageInvalid:
    error: str
    status_code: int


@dataclass(frozen=True)
class InvitePageAlreadyActive:
    pass


@dataclass(frozen=True)
class InvitePageReady:
    form_data: dict[str, str]


InvitePageResult = InvitePageInvalid | InvitePageAlreadyActive | InvitePageReady


def resolve_invite_accept_page(
    session: Session, invite_payload: dict[str, Any]
) -> InvitePageResult:
    user = session.get(User, int(invite_payload["uid"]))
    if user is None or (user.login_email or "").strip().lower() != invite_payload["email"]:
        return InvitePageInvalid(
            error="Convite inválido. Utilizador não encontrado.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if user.account_status != UserAccountStatus.PENDING.value:
        return InvitePageAlreadyActive()

    member = session.get(Member, user.member_id)
    if member is None:
        return InvitePageInvalid(
            error="Membro associado ao convite não foi encontrado.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    _, entity_name = resolve_invite_entity_for_member(
        session,
        int(member.id),
        invite_payload.get("entity_id"),
    )

    return InvitePageReady(
        form_data={
            "full_name": member.full_name or "",
            "country": normalize_country_code(member.country or ""),
            "primary_phone": member.primary_phone or "",
            "entity_name": entity_name,
            "email": user.login_email or "",
        }
    )


@dataclass(frozen=True)
class InviteAcceptInvalid:
    error: str
    form_data: dict[str, str]
    status_code: int


@dataclass(frozen=True)
class InviteAcceptAlreadyActive:
    pass


@dataclass(frozen=True)
class InviteAcceptSuccess:
    user: User
    member: Member
    invite_entity_id: int | None


InviteAcceptResult = InviteAcceptInvalid | InviteAcceptAlreadyActive | InviteAcceptSuccess


def execute_invite_accept(
    session: Session,
    form: InviteAcceptSubmitFormInput,
    invite_payload: dict[str, Any],
) -> InviteAcceptResult:
    clean_full_name = form.full_name.strip()
    clean_primary_phone = normalize_phone_value(form.primary_phone)
    clean_country = normalize_country_code(form.country)

    form_data: dict[str, str] = {
        "full_name": clean_full_name,
        "country": clean_country,
        "primary_phone": clean_primary_phone,
        "entity_name": "",
        "email": invite_payload["email"],
    }

    errors: list[str] = []
    if not clean_full_name:
        errors.append("Nome completo é obrigatório.")
    full_primary_phone, phone_country_error = build_international_phone_value(clean_country, clean_primary_phone)
    if phone_country_error:
        errors.append(phone_country_error)
    if len(form.password) < 8:
        errors.append("A palavra-passe deve ter no mínimo 8 caracteres.")
    if form.password != form.confirm_password:
        errors.append("A confirmação da palavra-passe não confere.")

    user = session.get(User, int(invite_payload["uid"]))
    if user is None or (user.login_email or "").strip().lower() != invite_payload["email"]:
        return InviteAcceptInvalid(
            error="Convite inválido. Utilizador não encontrado.",
            form_data=form_data,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if user.account_status != UserAccountStatus.PENDING.value:
        return InviteAcceptAlreadyActive()

    member = session.get(Member, user.member_id)
    if member is None:
        return InviteAcceptInvalid(
            error="Membro associado ao convite não foi encontrado.",
            form_data=form_data,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    invite_entity_id, invite_entity_name = resolve_invite_entity_for_member(
        session,
        int(member.id),
        invite_payload.get("entity_id"),
    )
    form_data["entity_name"] = invite_entity_name
    form_data["email"] = user.login_email or ""
    if invite_entity_id is None:
        errors.append("A entidade deste convite não está ativa. Contacte o administrador.")

    if errors:
        return InviteAcceptInvalid(
            error=" ".join(errors),
            form_data=form_data,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    member.full_name = clean_full_name
    member.primary_phone = full_primary_phone
    member.country = clean_country or None
    user.password_hash = hash_password(form.password)
    user.account_status = UserAccountStatus.ACTIVE.value

    try:
        activate_entity_account(session, member, user, invite_entity_id)
        session.commit()
    except (IntegrityError, ValueError):
        session.rollback()
        return InviteAcceptInvalid(
            error="Não foi possível concluir a ativação da conta. Tente novamente.",
            form_data=form_data,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return InviteAcceptSuccess(user=user, member=member, invite_entity_id=invite_entity_id)


@dataclass(frozen=True)
class PasswordResetMessage:
    recipient_email: str
    recipient_name: str
    reset_link: str


def prepare_password_reset_messages(
    session: Session, base_url: str, clean_email: str, login_directory: str = ""
) -> list[PasswordResetMessage]:
    entity_id: int | None = None
    if normalize_login_directory_v1(login_directory):
        entity = find_entity_by_login_directory_v1(session, login_directory)
        if entity is None:
            return []
        entity_id = int(entity.id)
    messages = []
    for entity_user in active_entity_users_for_email(session, clean_email, entity_id):
        token = build_password_reset_token(
            int(entity_user.id),
            str(entity_user.login_email),
            str(entity_user.password_hash or ""),
            entity_id=int(entity_user.entity_id),
            entity_user_id=int(entity_user.id),
        )
        recipient_name = session.scalar(select(Member.full_name).where(Member.id == entity_user.member_id)) or ""
        messages.append(
            PasswordResetMessage(
                recipient_email=str(entity_user.login_email),
                recipient_name=str(recipient_name),
                reset_link=build_password_reset_link(base_url, token),
            )
        )
    return messages


@dataclass(frozen=True)
class PasswordResetTokenInvalid:
    error: str
    status_code: int


@dataclass(frozen=True)
class PasswordResetTokenValid:
    user: User | None = None
    entity_user: EntityUser | None = None


PasswordResetTokenResult = PasswordResetTokenInvalid | PasswordResetTokenValid


def _resolve_entity_password_token(
    session: Session, token_payload: dict[str, Any]
) -> PasswordResetTokenResult:
    entity_user = session.get(EntityUser, (int(token_payload["eid"]), int(token_payload["eu"])))
    entity = session.get(Entity, int(token_payload["eid"]))
    if (
        entity_user is None
        or entity is None
        or not entity.is_active
        or entity_user.login_email != token_payload["email"]
        or not is_password_reset_token_valid_for_user(token_payload, entity_user.password_hash or "")
    ):
        return PasswordResetTokenInvalid(
            error="Link invalido ou expirado. Solicite uma nova redefinicao.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if not entity_user.is_active or entity_user.account_status != UserAccountStatus.ACTIVE.value:
        return PasswordResetTokenInvalid(
            error="A conta nao esta ativa. Contacte o administrador.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return PasswordResetTokenValid(entity_user=entity_user)


def resolve_password_reset_token(
    session: Session, token_payload: dict[str, Any]
) -> PasswordResetTokenResult:
    if "eid" in token_payload and "eu" in token_payload:
        return _resolve_entity_password_token(session, token_payload)

    user = session.get(User, int(token_payload["uid"]))
    if (
        user is None
        or (user.login_email or "").strip().lower() != token_payload["email"]
        or not is_password_reset_token_valid_for_user(token_payload, user.password_hash)
    ):
        return PasswordResetTokenInvalid(
            error="Link invalido ou expirado. Solicite uma nova redefinicao.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if user.account_status != UserAccountStatus.ACTIVE.value:
        return PasswordResetTokenInvalid(
            error="A conta nao esta ativa. Contacte o administrador.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return PasswordResetTokenValid(user=user)


@dataclass(frozen=True)
class PasswordResetConfirmInvalid:
    error: str
    status_code: int
    keep_token: bool = False


@dataclass(frozen=True)
class PasswordResetConfirmSuccess:
    pass


PasswordResetConfirmResult = PasswordResetConfirmInvalid | PasswordResetConfirmSuccess


def execute_password_reset_confirm(
    session: Session,
    token_payload: dict[str, Any],
    password: str,
    confirm_password: str,
) -> PasswordResetConfirmResult:
    errors: list[str] = []
    if len(password or "") < 8:
        errors.append("A palavra-passe deve ter no minimo 8 caracteres.")
    if password != confirm_password:
        errors.append("A confirmacao da palavra-passe nao confere.")
    if errors:
        return PasswordResetConfirmInvalid(
            error=" ".join(errors),
            status_code=status.HTTP_400_BAD_REQUEST,
            keep_token=True,
        )

    token_result = resolve_password_reset_token(session, token_payload)
    if isinstance(token_result, PasswordResetTokenInvalid):
        return PasswordResetConfirmInvalid(
            error=token_result.error,
            status_code=token_result.status_code,
            keep_token=False,
        )

    if token_result.entity_user is not None:
        set_entity_user_password(
            session,
            int(token_payload["eid"]),
            int(token_payload["eu"]),
            password,
        )
    else:
        token_result.user.password_hash = hash_password(password)

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return PasswordResetConfirmInvalid(
            error="Nao foi possivel redefinir a palavra-passe. Tente novamente.",
            status_code=status.HTTP_400_BAD_REQUEST,
            keep_token=True,
        )

    return PasswordResetConfirmSuccess()
