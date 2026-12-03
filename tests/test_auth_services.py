from dataclasses import replace
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

import appgenesis.services.auth as auth_service
import appgenesis.services.i18n as i18n_service
from appgenesis.models import (
    EntityMember,
    EntitySequence,
    EntityUser,
    Base,
    Entity,
    Member,
    MemberEntity,
    MemberEntityStatus,
    MemberStatus,
    User,
    UserAccountStatus,
)
from appgenesis.services.auth import (
    build_user_invite_token,
    get_signup_country_options,
    parse_user_invite_token,
    upsert_user_by_email,
    validate_signup_phone_country,
    verify_login_password_v1,
)
from appgenesis.services.phone_country import (
    normalize_country_code,
    normalize_phone_value,
)
from appgenesis.services.passwords import hash_password, verify_password
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.user_member import (
    ensure_user_for_member,
    member_status_for_user_account_status,
)


def _ensure_test_entity(session) -> int:
    if session.get(Entity, 1) is None:
        session.add(Entity(id=1, name="Entidade Teste"))
        session.flush()
    return 1


def _build_session_factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine,
        tables=[
            Entity.__table__,
            Member.__table__,
            MemberEntity.__table__,
            User.__table__,
            EntityMember.__table__,
            EntityUser.__table__,
            EntitySequence.__table__,
        ],
    )
    return sessionmaker(bind=engine, future=True)


def _build_request(
    path: str = "/login",
    query_string: str = "",
    session: dict[str, object] | None = None,
    cookie_header: str = "",
) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if cookie_header:
        headers.append((b"cookie", cookie_header.encode("utf-8")))

    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "query_string": query_string.encode("utf-8"),
            "headers": headers,
            "session": session or {},
        }
    )


def test_hash_password_and_verify() -> None:
    raw_password = "SenhaForte123!"
    stored_hash = hash_password(raw_password)
    assert stored_hash.startswith("pbkdf2_sha256$")
    assert verify_password(raw_password, stored_hash)
    assert not verify_password("SenhaErrada", stored_hash)


def test_verify_login_password_uses_env_password_for_admin_email(monkeypatch) -> None:
    monkeypatch.setattr(
        auth_service,
        "settings",
        replace(auth_service.settings, ADMIN_LOGIN_EMAIL="admin@appgenesis.local", ADMIN_LOGIN_PASSWORD="P@1internet"),
    )

    stored_hash = hash_password("OutraSenha123!")

    assert verify_login_password_v1(
        "admin@appgenesis.local",
        "P@1internet",
        stored_hash,
    )
    assert not verify_login_password_v1(
        "admin@appgenesis.local",
        "OutraSenha123!",
        stored_hash,
    )


def test_verify_login_password_falls_back_to_hash_for_other_users(monkeypatch) -> None:
    monkeypatch.setattr(
        auth_service,
        "settings",
        replace(auth_service.settings, ADMIN_LOGIN_EMAIL="admin@appgenesis.local", ADMIN_LOGIN_PASSWORD="P@1internet"),
    )

    stored_hash = hash_password("SenhaUtilizador123!")

    assert verify_login_password_v1(
        "membro@appgenesis.local",
        "SenhaUtilizador123!",
        stored_hash,
    )
    assert not verify_login_password_v1(
        "membro@appgenesis.local",
        "P@1internet",
        stored_hash,
    )


def test_verify_login_password_falls_back_to_hash_when_admin_env_password_is_empty(monkeypatch) -> None:
    monkeypatch.setattr(
        auth_service,
        "settings",
        replace(auth_service.settings, ADMIN_LOGIN_EMAIL="admin@appgenesis.local", ADMIN_LOGIN_PASSWORD=""),
    )

    stored_hash = hash_password("SenhaBD123!")

    assert verify_login_password_v1(
        "admin@appgenesis.local",
        "SenhaBD123!",
        stored_hash,
    )
    assert not verify_login_password_v1(
        "admin@appgenesis.local",
        "SenhaErrada",
        stored_hash,
    )


def test_resolve_request_language_prefers_query_for_anonymous_user() -> None:
    request = _build_request(
        query_string="lang=en",
        session={},
        cookie_header="appgenesis_lang=fr",
    )

    resolved_language = i18n_service.resolve_request_language(request)

    assert resolved_language == "en"
    assert request.session[i18n_service.LANGUAGE_SESSION_KEY] == "en"


def test_resolve_request_language_prefers_user_profile_for_authenticated_user(monkeypatch) -> None:
    SessionLocal = _build_session_factory()
    monkeypatch.setattr(i18n_service, "SessionLocal", SessionLocal)

    with SessionLocal() as session:
        member = Member(
            full_name="Idioma Perfil",
            primary_phone="912000000",
            email="idioma.perfil@example.com",
        )
        session.add(member)
        session.flush()
        user = User(
            member_id=member.id,
            login_email="idioma.perfil@example.com",
            password_hash=hash_password("SenhaSegura123!"),
            account_status=UserAccountStatus.ACTIVE.value,
            preferred_language="es",
        )
        session.add(user)
        session.commit()

        request = _build_request(
            session={
                "user_id": user.id,
                i18n_service.LANGUAGE_SESSION_KEY: "fr",
            },
            cookie_header="appgenesis_lang=en",
        )

        resolved_language = i18n_service.resolve_request_language(request)

        assert resolved_language == "es"
        assert request.session[i18n_service.LANGUAGE_SESSION_KEY] == "es"


def test_resolve_request_language_invalid_profile_falls_back_to_pt(monkeypatch) -> None:
    monkeypatch.setattr(
        i18n_service,
        "get_user_preferred_language_state",
        lambda user_id: ("invalid", "pt"),
    )

    request = _build_request(
        session={
            "user_id": 99,
            i18n_service.LANGUAGE_SESSION_KEY: "fr",
        },
        cookie_header="appgenesis_lang=en",
    )

    resolved_language = i18n_service.resolve_request_language(request)

    assert resolved_language == "pt"
    assert request.session[i18n_service.LANGUAGE_SESSION_KEY] == "pt"


def test_resolve_user_language_after_auth_persists_prelogin_selection_when_missing() -> None:
    request = _build_request(
        session={i18n_service.LANGUAGE_SESSION_KEY: "en"},
        cookie_header="appgenesis_lang=fr",
    )
    user = User(
        member_id=1,
        login_email="novo.idioma@example.com",
        password_hash=hash_password("SenhaSegura123!"),
        account_status=UserAccountStatus.ACTIVE.value,
        preferred_language="",
    )

    resolved_language, should_persist = i18n_service.resolve_user_language_after_auth(user, request)

    assert resolved_language == "en"
    assert should_persist is True
    assert user.preferred_language == "en"


def test_resolve_user_language_after_auth_normalizes_invalid_value_to_pt() -> None:
    request = _build_request(session={})
    user = User(
        member_id=1,
        login_email="idioma.normalizado@example.com",
        password_hash=hash_password("SenhaSegura123!"),
        account_status=UserAccountStatus.ACTIVE.value,
        preferred_language="de",
    )

    resolved_language, should_persist = i18n_service.resolve_user_language_after_auth(user, request)

    assert resolved_language == "pt"
    assert should_persist is True
    assert user.preferred_language == "pt"


def test_user_invite_token_roundtrip() -> None:
    token = build_user_invite_token(10, "user@example.com", 42)
    payload = parse_user_invite_token(token)
    assert payload is not None
    assert payload["uid"] == 10
    assert payload["email"] == "user@example.com"
    assert payload["entity_id"] == 42


def test_signup_country_options_include_supported_codes() -> None:
    options = get_signup_country_options()

    assert {
        "value": "PT",
        "label": "Portugal",
        "calling_code": "+351",
        "placeholder": "+351 910 000 000",
    } in options
    assert {
        "value": "BR",
        "label": "Brasil",
        "calling_code": "+55",
        "placeholder": "+55 11 99999-9999",
    } in options
    assert {
        "value": "US",
        "label": "Estados Unidos",
        "calling_code": "+1",
        "placeholder": "+1 202 555 0100",
    } in options


def test_normalize_country_code_accepts_code_and_legacy_label() -> None:
    assert normalize_country_code("pt") == "PT"
    assert normalize_country_code("Portugal") == "PT"
    assert normalize_country_code("Moçambique") == "MZ"
    assert normalize_country_code("Reino Unido") == "GB"


def test_normalize_phone_value_removes_visual_formatting() -> None:
    assert normalize_phone_value("+351 912 345 678") == "+351912345678"
    assert normalize_phone_value("+55 (11) 99999-9999") == "+5511999999999"


def test_validate_signup_phone_country_accepts_matching_calling_code() -> None:
    assert validate_signup_phone_country("PT", "+351 912 345 678") == ""
    assert validate_signup_phone_country("BR", "+55 11 99999-9999") == ""


def test_validate_signup_phone_country_rejects_wrong_calling_code() -> None:
    assert (
        validate_signup_phone_country("PT", "+55 11 99999-9999")
        == "O telefone deve começar com o prefixo internacional do país selecionado. Exemplo para Portugal: +351."
    )
    assert (
        validate_signup_phone_country("BR", "+351 912 345 678")
        == "O telefone deve começar com o prefixo internacional do país selecionado. Exemplo para Brasil: +55."
    )


def test_ensure_user_for_member_creates_and_reuses_user() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        member = Member(
            full_name="Ana Silva",
            primary_phone="912345678",
            email="Ana.Silva@Example.com",
            member_status=MemberStatus.ACTIVE.value,
        )
        session.add(member)
        session.flush()

        created_user = ensure_user_for_member(
            session,
            member,
            status=UserAccountStatus.PENDING.value,
            created_by_user_id=77,
        )
        session.commit()

        assert created_user.member_id == member.id
        assert created_user.login_email == "ana.silva@example.com"
        assert created_user.account_status == UserAccountStatus.PENDING.value
        assert created_user.created_by_user_id == 77
        assert created_user.password_hash.startswith("pbkdf2_sha256$")
        assert member.member_status == MemberStatus.ACTIVE.value

        reused_user = ensure_user_for_member(
            session,
            member,
            status=UserAccountStatus.ACTIVE.value,
            created_by_user_id=99,
        )
        session.commit()

        assert reused_user.id == created_user.id
        assert reused_user.account_status == UserAccountStatus.ACTIVE.value
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_users_member_id_unique_constraint_rejects_second_account() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        member = Member(
            full_name="Conta Unica",
            primary_phone="915111222",
            email="conta.unica@example.com",
        )
        session.add(member)
        session.flush()
        ensure_user_for_member(session, member)
        session.commit()

        session.add(
            User(
                member_id=member.id,
                login_email="segunda.conta@example.com",
                password_hash=hash_password("PasswordSegura123!"),
                account_status=UserAccountStatus.PENDING.value,
            )
        )

        try:
            session.flush()
        except IntegrityError:
            session.rollback()
        else:
            raise AssertionError("users.member_id deveria impedir uma segunda conta.")

        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_users_login_email_allows_same_email_in_other_row() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        first_member = Member(
            full_name="Primeira Conta",
            primary_phone="915333444",
            email="email.unico@example.com",
        )
        second_member = Member(
            full_name="Segunda Conta",
            primary_phone="915555666",
            email="outro.member@example.com",
        )
        session.add_all([first_member, second_member])
        session.flush()
        ensure_user_for_member(session, first_member)
        session.commit()

        session.add(
            User(
                member_id=second_member.id,
                login_email="email.unico@example.com",
                password_hash=hash_password("PasswordSegura123!"),
                account_status=UserAccountStatus.PENDING.value,
            )
        )

        session.flush()
        assert session.scalar(select(func.count()).select_from(User)) == 2


def test_ensure_user_for_member_creates_own_row_for_same_email() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        first_member = Member(
            full_name="Primeiro Membro",
            primary_phone="912000111",
            email="partilhado@example.com",
        )
        second_member = Member(
            full_name="Segundo Membro",
            primary_phone="912000222",
            email="segundo@example.com",
        )
        session.add_all([first_member, second_member])
        session.flush()
        first_user = ensure_user_for_member(session, first_member)
        session.commit()

        first_user.login_email = "segundo@example.com"
        session.flush()

        # Por entidade: o segundo member tem a sua propria linha de utilizador.
        second_user = ensure_user_for_member(session, second_member)
        assert second_user.id != first_user.id
        assert second_user.member_id == second_member.id
        assert second_user.login_email == "segundo@example.com"


def test_ensure_user_for_member_uses_supplied_password() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        member = Member(
            full_name="Joao Costa",
            primary_phone="912111222",
            email="joao.costa@example.com",
            member_status=MemberStatus.ACTIVE.value,
        )
        session.add(member)
        session.flush()

        user = ensure_user_for_member(
            session,
            member,
            status=UserAccountStatus.ACTIVE.value,
            password="SenhaForte123!",
        )
        session.commit()

        assert user.account_status == UserAccountStatus.ACTIVE.value
        assert member.member_status == MemberStatus.ACTIVE.value
        assert verify_password("SenhaForte123!", user.password_hash)
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_get_user_entity_permissions_keeps_admin_global_access_without_active_owner() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        inactive_owner = Entity(
            entity_number=1000,
            name="Owner Inativa",
            profile_scope="owner",
            is_active=False,
        )
        active_entity = Entity(
            entity_number=1001,
            name="Entidade Ativa",
            profile_scope="legado",
            is_active=True,
        )
        member = Member(
            full_name="Admin Global",
            primary_phone="912345678",
            email="admin.global@example.com",
            member_status=MemberStatus.ACTIVE.value,
        )
        session.add_all([inactive_owner, active_entity, member])
        session.flush()

        user = User(
            member_id=member.id,
            login_email="admin.global@example.com",
            password_hash=hash_password("SenhaForte123!"),
            account_status=UserAccountStatus.ACTIVE.value,
            system_type="owner",
        )
        session.add(user)
        session.commit()

        permissions = get_user_entity_permissions(session, user.id, user.login_email, None)

        assert permissions["is_admin"] is True
        assert permissions["has_owner_membership"] is False
        assert permissions["can_manage_all_entities"] is True
        assert permissions["selected_entity_id"] == active_entity.id
        assert permissions["allowed_entity_ids"] == {inactive_owner.id, active_entity.id}


def test_get_user_entity_permissions_stays_restricted_when_active_owner_exists() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        active_owner = Entity(
            entity_number=1000,
            name="Owner Ativa",
            profile_scope="owner",
            is_active=True,
        )
        active_entity = Entity(
            entity_number=1001,
            name="Entidade Ativa",
            profile_scope="legado",
            is_active=True,
        )
        member = Member(
            full_name="Admin Restrito",
            primary_phone="919999999",
            email="admin.restrito@example.com",
            member_status=MemberStatus.ACTIVE.value,
        )
        session.add_all([active_owner, active_entity, member])
        session.flush()

        user = User(
            member_id=member.id,
            login_email="admin.restrito@example.com",
            password_hash=hash_password("SenhaForte123!"),
            account_status=UserAccountStatus.ACTIVE.value,
            system_type="owner",
        )
        session.add(user)
        session.flush()
        session.add(
            MemberEntity(
                member_id=member.id,
                entity_id=active_entity.id,
                status=MemberEntityStatus.ACTIVE.value,
            )
        )
        session.commit()

        permissions = get_user_entity_permissions(session, user.id, user.login_email, None)

        assert permissions["is_admin"] is True
        assert permissions["has_owner_membership"] is False
        assert permissions["can_manage_all_entities"] is False
        assert permissions["selected_entity_id"] == active_entity.id
        assert permissions["allowed_entity_ids"] == {active_entity.id}


def test_upsert_user_by_email_creates_member_and_user_together() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        user = upsert_user_by_email(
            session=session,
            email="novo.utilizador@example.com",
            full_name="Novo Utilizador",
            primary_phone="912555666",
            entity_id=_ensure_test_entity(session),
        )
        session.commit()

        member = session.get(Member, user.member_id)

        assert member is not None
        assert member.user_account is not None
        assert member.user_account.id == user.id
        assert session.scalar(select(func.count()).select_from(Member)) == 1
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_upsert_user_by_email_creates_user_for_existing_member_without_account() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        entity = Entity(
            entity_number=1,
            name="Igreja Central",
            is_active=True,
        )
        session.add(entity)
        session.flush()

        member = Member(
            full_name="Joao Pereira",
            primary_phone="912000111",
            email="joao@example.com",
            member_status=MemberStatus.ACTIVE.value,
        )
        session.add(member)
        session.flush()
        session.commit()

        user = upsert_user_by_email(
            session=session,
            email="JOAO@example.com",
            full_name="Joao Pereira",
            primary_phone="912000111",
            entity_id=entity.id,
        )
        session.commit()

        assert user.member_id == member.id
        assert user.login_email == "joao@example.com"
        assert user.account_status == UserAccountStatus.ACTIVE.value
        assert user.password_hash.startswith("pbkdf2_sha256$")
        assert session.scalar(select(func.count()).select_from(User)) == 1
        assert session.scalar(select(func.count()).select_from(MemberEntity)) == 1
        assert member.member_status == MemberStatus.ACTIVE.value

        link = session.execute(
            select(MemberEntity).where(
                MemberEntity.member_id == member.id,
                MemberEntity.entity_id == entity.id,
                MemberEntity.status == MemberEntityStatus.ACTIVE.value,
            )
        ).scalar_one_or_none()
        assert link is not None


def test_member_status_mapping_for_account_status() -> None:
    assert (
        member_status_for_user_account_status(UserAccountStatus.ACTIVE.value)
        == MemberStatus.ACTIVE.value
    )
    assert (
        member_status_for_user_account_status(UserAccountStatus.PENDING.value)
        == MemberStatus.ACTIVE.value
    )
    assert (
        member_status_for_user_account_status(UserAccountStatus.INACTIVE.value)
        == MemberStatus.INACTIVE.value
    )
    assert (
        member_status_for_user_account_status(UserAccountStatus.BLOCKED.value)
        == MemberStatus.INACTIVE.value
    )


def test_login_password_flow_still_valid_after_activation() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        user = upsert_user_by_email(
            session=session,
            email="login.utilizador@example.com",
            full_name="Login Utilizador",
            primary_phone="913000111",
            entity_id=_ensure_test_entity(session),
        )
        user.password_hash = hash_password("LoginSeguro123!")
        user.account_status = UserAccountStatus.ACTIVE.value
        session.commit()

        stored_user = session.execute(
            select(User).where(func.lower(User.login_email) == "login.utilizador@example.com")
        ).scalar_one()

        assert stored_user.member_id == user.member_id
        assert verify_password("LoginSeguro123!", stored_user.password_hash)


def test_pending_user_invite_token_keeps_member_user_identity() -> None:
    SessionLocal = _build_session_factory()

    with SessionLocal() as session:
        member = Member(
            full_name="Marta Convite",
            primary_phone="913222333",
            email="marta.convite@example.com",
        )
        session.add(member)
        session.flush()
        user = ensure_user_for_member(session, member)
        session.commit()

        token = build_user_invite_token(user.id, user.login_email, 15)
        payload = parse_user_invite_token(token)

        assert payload is not None
        assert payload["uid"] == user.id
        assert payload["email"] == user.login_email
        assert payload["entity_id"] == 15
        assert user.account_status == UserAccountStatus.PENDING.value
        assert member.user_account.id == user.id

        activated_user = ensure_user_for_member(
            session,
            member,
            status=UserAccountStatus.ACTIVE.value,
            password="ConviteSeguro123!",
        )
        session.commit()

        assert activated_user.id == user.id
        assert verify_password("ConviteSeguro123!", activated_user.password_hash)
        assert activated_user.account_status == UserAccountStatus.ACTIVE.value
        assert member.member_status == MemberStatus.ACTIVE.value
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_build_international_phone_value_adds_country_prefix_to_national_number() -> None:
    from appgenesis.services.phone_country import build_international_phone_value

    assert build_international_phone_value("PT", "999999999") == ("+351999999999", "")
    assert build_international_phone_value("PT", "+351 912 345 678") == ("+351912345678", "")
    assert build_international_phone_value("PT", "") == ("", "Telefone principal é obrigatório.")
    assert build_international_phone_value("PT", "+55 11 99999-9999")[1] != ""
