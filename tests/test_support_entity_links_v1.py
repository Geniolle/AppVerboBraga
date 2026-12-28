"""Ligacoes de suporte: legado libera acesso por prazo (1-15 dias); Owner ve so entidades ligadas e ativas."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity
from appgenesis.models.support_link import SupportEntityLinkEvent
from appgenesis.services.support_entity_links import (
    active_link_entity_ids,
    build_entity_links_context,
    close_entity_link,
    create_entity_link,
    get_active_entity_link,
    list_entity_links,
    list_owner_entity_links,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Verbo Braga", is_active=True), Entity(id=2, name="Outra", is_active=True)])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def test_days_must_be_between_1_and_15(db):
    for bad in (0, 16, "abc"):
        with pytest.raises(ValueError):
            create_entity_link(db, entity_id=1, days=bad, actor_user_id=5, actor_name="Adm", now=NOW)
    row = create_entity_link(db, entity_id=1, days=15, actor_user_id=5, actor_name="Adm", now=NOW)
    assert row.expires_at == NOW + timedelta(days=15)


def test_only_one_active_link_per_entity(db):
    create_entity_link(db, entity_id=1, days=3, actor_user_id=5, actor_name="Adm", now=NOW)
    with pytest.raises(ValueError):
        create_entity_link(db, entity_id=1, days=3, actor_user_id=5, actor_name="Adm", now=NOW)


def test_link_expires_automatically_and_removes_owner_access(db):
    create_entity_link(db, entity_id=1, days=2, actor_user_id=5, actor_name="Adm", now=NOW)
    assert active_link_entity_ids(db, now=NOW + timedelta(days=1)) == {1}
    later = NOW + timedelta(days=2)
    assert active_link_entity_ids(db, now=later) == set()
    events = db.query(SupportEntityLinkEvent).all()
    assert [e.action for e in events] == ["criada", "expirada"]


def test_legacy_can_close_early_and_access_ends_at_once(db):
    row = create_entity_link(db, entity_id=1, days=10, actor_user_id=5, actor_name="Adm", now=NOW)
    close_entity_link(db, entity_id=1, link_id=row.id, actor_user_id=5, actor_name="Adm", now=NOW)
    assert active_link_entity_ids(db, now=NOW) == set()
    with pytest.raises(ValueError):
        close_entity_link(db, entity_id=1, link_id=row.id, actor_user_id=5, actor_name="Adm", now=NOW)


def test_legacy_cannot_close_link_of_another_entity(db):
    row = create_entity_link(db, entity_id=1, days=10, actor_user_id=5, actor_name="Adm", now=NOW)
    with pytest.raises(ValueError):
        close_entity_link(db, entity_id=2, link_id=row.id, actor_user_id=5, actor_name="Adm", now=NOW)


def test_legacy_list_shows_only_own_entity(db):
    create_entity_link(db, entity_id=1, days=3, actor_user_id=5, actor_name="Adm", now=NOW)
    create_entity_link(db, entity_id=2, days=4, actor_user_id=6, actor_name="Outro", now=NOW)
    own = list_entity_links(db, entity_id=1, now=NOW)
    assert len(own) == 1 and own[0]["state"] == "ativa" and own[0]["days"] == 3


def test_owner_list_has_every_entity_with_state(db):
    create_entity_link(db, entity_id=1, days=3, actor_user_id=5, actor_name="Adm", now=NOW)
    rows = {r["entity_id"]: r for r in list_owner_entity_links(db, now=NOW)}
    assert set(rows) == {1, 2}
    assert rows[1]["can_open"] is True
    assert rows[2]["link"] is None and rows[2]["can_open"] is False


def test_owner_cannot_open_entity_after_expiry(db):
    create_entity_link(db, entity_id=1, days=1, actor_user_id=5, actor_name="Adm", now=NOW)
    rows = {r["entity_id"]: r for r in list_owner_entity_links(db, now=NOW + timedelta(days=1))}
    assert rows[1]["can_open"] is False
    assert rows[1]["link"]["state"] == "expirada"


def test_context_for_legacy_admin_allows_manage(db):
    create_entity_link(db, entity_id=1, days=3, actor_user_id=5, actor_name="Adm", now=NOW)
    ctx = build_entity_links_context(db, entity_id=1, is_owner=False, can_manage_links=True, now=NOW)
    assert ctx["links_is_owner"] is False
    assert ctx["links_active"]["state"] == "ativa"
    assert ctx["links_can_manage"] is True
    assert ctx["links_owner_entities"] == []


def test_get_active_link_none_when_empty(db):
    assert get_active_entity_link(db, entity_id=1, now=NOW) is None


def _owner_user_with_membership(session: Session):
    from appgenesis.models import Member, MemberEntity, MemberEntityStatus, MemberStatus, User, UserAccountStatus

    owner_entity = session.get(Entity, 1000) or Entity(id=1000, entity_number=1000, name="Owner", profile_scope="owner", is_active=True)
    session.add(owner_entity)
    session.flush()
    member = Member(
        full_name="Suporte Owner",
        primary_phone="919999999",
        email="suporte@example.com",
        member_status=MemberStatus.ACTIVE.value,
    )
    session.add(member)
    session.flush()
    user = User(
        member_id=member.id,
        login_email="suporte@example.com",
        password_hash="x",
        account_status=UserAccountStatus.ACTIVE.value,
        system_type="owner",
    )
    session.add(user)
    session.flush()
    session.add(MemberEntity(member_id=member.id, entity_id=owner_entity.id, status=MemberEntityStatus.ACTIVE.value))
    session.flush()
    return user


def test_owner_with_active_link_gets_read_only_access_to_that_entity(db, monkeypatch):
    from appgenesis.services import permissions

    import appgenesis.services.auth as auth_module

    monkeypatch.setattr(auth_module, "is_admin_user", lambda *_args, **_kw: True)
    user = _owner_user_with_membership(db)
    db.commit()

    perms_without = permissions.get_user_entity_permissions(db, user.id, user.login_email, 1)
    assert perms_without["support_read_only"] is False

    create_entity_link(db, entity_id=1, days=3, actor_user_id=5, actor_name="Adm", now=datetime.now(timezone.utc))
    db.commit()
    perms = permissions.get_user_entity_permissions(db, user.id, user.login_email, 1)
    assert perms["support_read_only"] is True
    assert perms["selected_entity_id"] == 1
    assert perms["can_manage_tenant_structure"] is False
    assert perms["allowed_data_entity_ids"] == {1}


def test_js_tab_builder_lists_ligacoes_for_servicos_e_suporte():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "static" / "js" / "modules"
    builder = (root / "process_menu_config_builder_v1.js").read_text(encoding="utf-8")
    assert 'configuredTabItemsV1("servicos_e_suporte")' in builder
    runtime = (root / "process_menu_runtime_v1.js").read_text(encoding="utf-8")
    assert '"#suporte-ligacoes-card"' in runtime
    nav = (root / "process_navigation_state_v1.js").read_text(encoding="utf-8")
    assert '"#suporte-ligacoes-card"' in nav


def test_support_read_only_owner_sees_all_menus_with_view_only(db, monkeypatch):
    import appgenesis.services.auth as auth_module
    from appgenesis.services import access_filter

    monkeypatch.setattr(auth_module, "is_admin_user", lambda *_args, **_kw: True)
    user = _owner_user_with_membership(db)
    db.commit()
    keys = ["servicos_e_suporte", "relatorios_infantil"]
    monkeypatch.setattr(access_filter, "_menu_section_by_key_v1", lambda _s, _e: {"servicos_e_suporte": "sistema", "relatorios_infantil": "relatorios"})
    monkeypatch.setattr(access_filter, "_user_functions_v1", lambda *_a, **_k: (False, False, set()))

    assert access_filter.resolve_allowed_menu_keys_v1(db, entity_id=1, user_system_type="owner", user_id=user.id) == set(access_filter.CORE_MENU_KEYS_V1)
    create_entity_link(db, entity_id=1, days=3, actor_user_id=5, actor_name="Adm", now=datetime.now(timezone.utc))
    db.commit()
    assert access_filter.resolve_allowed_menu_keys_v1(db, entity_id=1, user_system_type="owner", user_id=user.id) == set(keys) | set(access_filter.CORE_MENU_KEYS_V1)
    actions = access_filter.resolve_menu_actions_map_v1(db, entity_id=1, user_system_type="owner", menu_keys=keys, user_id=user.id)
    assert all(actions[k] == frozenset({"exibir"}) for k in keys)


def test_read_only_owner_can_open_another_linked_entity_without_leaving():
    from appgenesis.services.access_write_guard import _support_link_write_allowed

    assert _support_link_write_allowed("/users/support/links/2/abrir") is True
    assert _support_link_write_allowed("/users/support/links/sair") is True
    assert _support_link_write_allowed("/users/support/links/2/encerrar") is False
    assert _support_link_write_allowed("/users/profile/process-data") is False
