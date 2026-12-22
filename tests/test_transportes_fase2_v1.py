"""Transportes de configuracao (fase 2): ficheiro com SHA-256, importacao com diff, aplicar e desfazer."""

import asyncio
import json
import hashlib
import hmac
import time

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from appgenesis.models import (
    Base,
    Department,
    Entity,
    EntityMenuData,
    Role,
    SidebarMenuSetting,
    TransportCurrentRequest,
    TransportImport,
    TransportRequest,
    TransportRequestObject,
)
from appgenesis.models.support import SupportTicketCounter
from appgenesis.services import transport_imports as imports
from appgenesis.services import transport_requests as transports
from appgenesis.services.process_settings import hidden_data_purge

ADMIN = {"id": 1, "full_name": "Admin Teste", "login_email": "admin@teste.invalid"}
OWNER_RIGHTS = {"user_entity_number": 1000, "is_owner_admin": True, "is_entity_admin": True}
ENTITY_ADMIN_RIGHTS = {"user_entity_number": 1001, "is_owner_admin": False, "is_entity_admin": True}


class _FakePlan:
    affected_people = 2
    affected_records = 3


@pytest.fixture
def Session(monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine,
        tables=[
            Entity.__table__,
            SidebarMenuSetting.__table__,
            EntityMenuData.__table__,
            Department.__table__,
            Role.__table__,
            SupportTicketCounter.__table__,
            TransportRequest.__table__,
            TransportRequestObject.__table__,
            TransportCurrentRequest.__table__,
            TransportImport.__table__,
        ],
    )
    factory = sessionmaker(bind=engine, future=True)
    with factory() as session:
        session.add(Entity(id=1, entity_number=1000, name="Owner", profile_scope="owner"))
        session.add(Entity(id=2, entity_number=1001, name="Igreja", profile_scope="legado"))
        session.add(
            SidebarMenuSetting(entity_id=1, menu_key="app_reporte", menu_label="Reporte", menu_config=json.dumps({"a": 1}))
        )
        session.add(
            SidebarMenuSetting(entity_id=2, menu_key="app_local", menu_label="Local", menu_config=json.dumps({"b": 1}))
        )
        session.commit()
    purged = []

    def fake_purge(session, menu_key, *, apply, **_kwargs):
        purged.append((menu_key, apply))
        return _FakePlan()

    monkeypatch.setattr(hidden_data_purge, "purge_hidden_process_data", fake_purge)
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    factory.purged = purged
    return factory


def _file(objects, *, environment="staging", code="STGK000001"):
    body = {
        "format": imports.TRANSPORT_FILE_FORMAT_V1,
        "code": code,
        "environment": environment,
        "description": "Teste",
        "entity_number": 1000,
        "created_by_name": "Admin",
        "released_at": "",
        "released_by_name": "Admin",
        "objects": objects,
    }
    return json.dumps({**body, "sha256": imports._sha256(body)}).encode("utf-8")


def _menu_object(menu_key="app_reporte", number=1000, config=None, label="Reporte novo"):
    row = {"menu_key": menu_key, "menu_label": label, "menu_config": json.dumps(config or {"a": 2})}
    return {
        "object_type": "menu",
        "object_key": menu_key,
        "owner_entity_number": number,
        "label": label,
        "payload": {"rows": [row]},
    }


def _menu_row(session, entity_id, menu_key):
    return session.execute(
        select(SidebarMenuSetting).where(SidebarMenuSetting.entity_id == entity_id, SidebarMenuSetting.menu_key == menu_key)
    ).scalar_one_or_none()


def _preview(session, raw, rights=OWNER_RIGHTS, entity_id=1):
    return imports.preview_import(session, raw=raw, entity_id=entity_id, user=ADMIN, **rights)


def test_released_request_file_round_trip_and_checksum(Session, monkeypatch):
    monkeypatch.setenv("APP_ENVIRONMENT", "staging")
    with Session() as session:
        transport = transports.create_request(session, entity_id=1, user=ADMIN, description="Menus")
        transports.register_objects(
            session, transport, [transports.ObjectRef("menu", "app_reporte", 1000, "Reporte")], ADMIN["id"]
        )
        session.commit()
        with pytest.raises(transports.TransportError, match="ainda não foi liberada"):
            imports.build_transport_file(session, request_id=transport.id, entity_id=1)
        transports.release_request(session, request_id=transport.id, user=ADMIN, entity_id=1, can_release=True)
        assert transport.destination_environment == "production"
        assert transport.delivery_id
        filename, content = imports.build_transport_file(session, request_id=transport.id, entity_id=1)
    assert filename == "STGK000001.json"
    with pytest.raises(transports.TransportError, match="já é deste ambiente"):
        imports.parse_transport_file(content.encode("utf-8"))
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    body = imports.parse_transport_file(content.encode("utf-8"))
    assert body["objects"][0]["payload"]["rows"][0]["menu_config"] == json.dumps({"a": 1})
    tampered = content.replace('\\"a\\": 1', '\\"a\\": 9')
    assert tampered != content
    with pytest.raises(transports.TransportError, match="SHA-256"):
        imports.parse_transport_file(tampered.encode("utf-8"))


def test_direct_delivery_is_signed_idempotent_and_requires_admin_review(Session, monkeypatch):
    from appgenesis.services import transport_delivery as delivery

    monkeypatch.setenv("TRANSPORT_SHARED_SECRET", "test-shared-secret-that-is-long-enough-123")
    body = json.loads(_file([_menu_object()]).decode("utf-8"))
    envelope = {"delivery_id": "4e37f05a-ae93-456d-9f4b-8663a8722c55", "destination": "production", "file": body}
    raw = imports._canonical(envelope).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(
        b"test-shared-secret-that-is-long-enough-123", timestamp.encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    with Session() as session:
        received = delivery.receive_delivery(session, raw=raw, timestamp=timestamp, signature=signature)
        assert received.status == "recebida"
        record_id = received.id
        session.commit()
        duplicate = delivery.receive_delivery(session, raw=raw, timestamp=timestamp, signature=signature)
        assert duplicate.id == record_id
        assert duplicate.status == "recebida"
        reviewed = imports.preview_import(
            session, raw=received.content.encode("utf-8"), entity_id=1, user=ADMIN,
            existing_import_id=record_id, **OWNER_RIGHTS,
        )
        assert reviewed.id == record_id
        assert reviewed.status == imports.IMPORT_PENDING
        assert session.execute(select(TransportImport)).scalars().all().__len__() == 1
        session.commit()
    with Session() as session:
        with pytest.raises(transports.TransportError, match="Assinatura"):
            delivery.receive_delivery(session, raw=raw, timestamp=timestamp, signature="0" * 64)


def test_receive_route_returns_status_after_closing_session(Session, monkeypatch):
    from appgenesis.routes.profile.handlers import transports as routes

    secret = "test-shared-secret-that-is-long-enough-123"
    monkeypatch.setenv("TRANSPORT_SHARED_SECRET", secret)
    body = json.loads(_file([_menu_object()]).decode("utf-8"))
    envelope = {"delivery_id": "5f53caf7-71a2-42e5-b07d-c422264997b9", "destination": "production", "file": body}
    raw = imports._canonical(envelope).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    request = Request(
        {"type": "http", "method": "POST", "path": "/internal/transportes/receive-v1", "headers": [
            (b"x-transport-timestamp", timestamp.encode()),
            (b"x-transport-signature", signature.encode()),
        ]},
        receive=receive,
    )
    monkeypatch.setattr(routes, "SessionLocal", Session)
    response = asyncio.run(routes.receive_transport_delivery_handler(request))

    assert response.status_code == 202
    assert json.loads(response.body) == {"status": "recebida"}
    with Session() as session:
        record = session.execute(select(TransportImport)).scalar_one()
        assert record.status == "recebida"


def test_release_delivers_directly_without_applying_destination_config(Session, monkeypatch):
    from appgenesis.services import transport_delivery as delivery

    monkeypatch.setenv("APP_ENVIRONMENT", "staging")
    monkeypatch.setenv("TRANSPORT_SHARED_SECRET", "test-shared-secret-that-is-long-enough-123")
    monkeypatch.setenv("TRANSPORT_PEER_URL_PRODUCTION", "https://production.test")

    class _Response:
        status = 202

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _Opener:
        def open(self, request, timeout):
            self.request = request
            self.timeout = timeout
            return _Response()

    opener = _Opener()
    monkeypatch.setattr(delivery.urllib.request, "build_opener", lambda *_args: opener)
    with Session() as session:
        transport = transports.create_request(session, entity_id=1, user=ADMIN, description="Entrega direta")
        transports.register_objects(
            session, transport, [transports.ObjectRef("menu", "app_reporte", 1000, "Reporte")], ADMIN["id"]
        )
        transports.release_request(
            session, request_id=transport.id, user=ADMIN, entity_id=1, can_release=True,
            destination_environment="production",
        )
        session.commit()
        delivery.deliver_request(session, request_id=transport.id, entity_id=1, destination="production")
        assert transport.delivery_status == "recebida"
        assert opener.timeout == 12
        assert "x-transport-signature" in {key.lower() for key in opener.request.headers}
        assert session.execute(select(TransportImport)).scalars().all() == []


def test_preview_shows_diff_without_changing_config(Session):
    with Session() as session:
        record = _preview(session, _file([_menu_object()]))
        session.commit()
        assert record.status == imports.IMPORT_PENDING
        result = json.loads(record.result)
        item = result["preview"][0]
        assert item["status"] == "alterado"
        assert "menu_label" in item["changes"] and "menu_config.a" in item["changes"]
        assert item["can_apply"] is True
        assert result["purge"] == {"people": 2, "records": 3}
        assert json.loads(_menu_row(session, 1, "app_reporte").menu_config) == {"a": 1}
    assert Session.purged == [("app_reporte", False)]


def test_apply_then_undo_restores_previous_config(Session):
    with Session() as session:
        record = _preview(session, _file([_menu_object(), _menu_object("app_novo", label="Novo")]))
        imports.apply_import(session, import_id=record.id, entity_id=1, **OWNER_RIGHTS)
        session.commit()
        assert json.loads(_menu_row(session, 1, "app_reporte").menu_config) == {"a": 2}
        assert _menu_row(session, 1, "app_novo") is not None
        assert record.status == imports.IMPORT_APPLIED
        assert ("app_reporte", True) in Session.purged
        with pytest.raises(transports.TransportError, match="já está aplicada"):
            imports.apply_import(session, import_id=record.id, entity_id=1, **OWNER_RIGHTS)
        imports.undo_import(session, import_id=record.id, entity_id=1, can_import=True)
        session.commit()
        row = _menu_row(session, 1, "app_reporte")
        assert json.loads(row.menu_config) == {"a": 1} and row.menu_label == "Reporte"
        assert _menu_row(session, 1, "app_novo") is None
        assert record.status == imports.IMPORT_UNDONE


def test_global_object_needs_owner_and_own_entity_is_allowed(Session):
    raw = _file([_menu_object(), _menu_object("app_local", number=1001, config={"b": 2}, label="Local")])
    with Session() as session:
        record = _preview(session, raw, rights=ENTITY_ADMIN_RIGHTS, entity_id=2)
        preview = {item["object_key"]: item for item in json.loads(record.result)["preview"]}
        assert "só o owner do sistema" in preview["app_reporte"]["blocked_reason"]
        assert preview["app_local"]["can_apply"] is True
        imports.apply_import(session, import_id=record.id, entity_id=2, **ENTITY_ADMIN_RIGHTS)
        session.commit()
        assert json.loads(_menu_row(session, 1, "app_reporte").menu_config) == {"a": 1}
        assert json.loads(_menu_row(session, 2, "app_local").menu_config) == {"b": 2}
        assert json.loads(record.result)["skipped"][0]["label"] == "Reporte novo"


def test_object_in_open_request_at_destination_is_blocked(Session):
    with Session() as session:
        transport = transports.create_request(session, entity_id=1, user=ADMIN, description="Em curso")
        transports.register_objects(
            session, transport, [transports.ObjectRef("menu", "app_reporte", 1000, "Reporte")], ADMIN["id"]
        )
        record = _preview(session, _file([_menu_object()]))
        item = json.loads(record.result)["preview"][0]
        assert "PRDK000001" in item["blocked_reason"] and item["can_apply"] is False


def test_missing_entity_and_non_admin_are_refused(Session):
    with Session() as session:
        record = _preview(session, _file([_menu_object("app_x", number=4242)]))
        assert "Nº 4242 não existe" in json.loads(record.result)["preview"][0]["blocked_reason"]
        with pytest.raises(transports.TransportError, match="administrador"):
            _preview(
                session, _file([_menu_object()]), rights={"user_entity_number": 1000, "is_owner_admin": False, "is_entity_admin": False}
            )


def test_departments_upsert_by_name_and_undo_removes_new_ones(Session):
    with Session() as session:
        session.add(Department(entity_id=2, name="Louvor", description="velho", is_active=True))
        session.add(Department(entity_id=2, name="Só aqui", is_active=True))
        session.commit()
        objects = [
            {
                "object_type": "departments",
                "object_key": "departments",
                "owner_entity_number": 1001,
                "label": "Departamentos",
                "payload": {
                    "rows": [
                        {"name": "Louvor", "description": "novo", "is_active": True, "dynamic_values": None},
                        {"name": "Infantil", "description": None, "is_active": True, "dynamic_values": None},
                    ]
                },
            }
        ]
        record = _preview(session, _file(objects), rights=ENTITY_ADMIN_RIGHTS, entity_id=2)
        changes = json.loads(record.result)["preview"][0]["changes"]
        assert "alterado: Louvor" in changes and "novo: Infantil" in changes
        assert "só no destino (mantido): Só aqui" in changes
        imports.apply_import(session, import_id=record.id, entity_id=2, **ENTITY_ADMIN_RIGHTS)
        session.commit()
        names = {d.name: d.description for d in session.execute(select(Department)).scalars()}
        assert names == {"Louvor": "novo", "Só aqui": None, "Infantil": None}
        imports.undo_import(session, import_id=record.id, entity_id=2, can_import=True)
        session.commit()
        session.expire_all()
        names = {d.name: d.description for d in session.execute(select(Department)).scalars()}
        assert names == {"Louvor": "velho", "Só aqui": None}


def test_menu_change_outside_menu_config_is_detected_and_applied(Session):
    obj = _menu_object(config={"a": 1}, label="Reporte")
    obj["payload"]["rows"][0]["is_active"] = False
    with Session() as session:
        record = _preview(session, _file([obj]))
        item = json.loads(record.result)["preview"][0]
        assert item["status"] == "alterado" and item["changes"] == ["is_active"]
        imports.apply_import(session, import_id=record.id, entity_id=1, **OWNER_RIGHTS)
        session.commit()
        assert _menu_row(session, 1, "app_reporte").is_active is False


def test_undo_refused_after_later_edit_or_open_request(Session):
    with Session() as session:
        record = _preview(session, _file([_menu_object()]))
        imports.apply_import(session, import_id=record.id, entity_id=1, **OWNER_RIGHTS)
        session.commit()
        transport = transports.create_request(session, entity_id=1, user=ADMIN, description="Depois")
        transports.register_objects(
            session, transport, [transports.ObjectRef("menu", "app_reporte", 1000, "Reporte")], ADMIN["id"]
        )
        session.commit()
        with pytest.raises(transports.TransportError, match="PRDK000001"):
            imports.undo_import(session, import_id=record.id, entity_id=1, can_import=True)
        session.rollback()
        transports.delete_request(session, request_id=transport.id, user_id=ADMIN["id"], entity_id=1)
        _menu_row(session, 1, "app_reporte").menu_label = "Editado depois"
        session.commit()
        with pytest.raises(transports.TransportError, match="alterado depois da importação"):
            imports.undo_import(session, import_id=record.id, entity_id=1, can_import=True)


def test_real_purge_preview_sees_new_config_and_apply_purges(monkeypatch):
    """Sem limpeza falsa: a simulacao le a configuracao nova na mesma sessao e o aplicar apaga o campo oculto."""
    from appgenesis.models import EntityMember

    engine = create_engine(
        "sqlite+pysqlite:///:memory:", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, future=True)
    old_setting = {
        "process_additional_fields": [{"key": "custom_a", "field_type": "text"}, {"key": "custom_b", "field_type": "text"}],
        "process_visible_fields": ["custom_a", "custom_b"],
    }
    new_setting = {**old_setting, "process_visible_fields": ["custom_a"], "process_additional_fields": old_setting["process_additional_fields"][:1]}

    def menu_setting_from_row(session, menu_key):
        raw = session.execute(
            select(SidebarMenuSetting.menu_config).where(SidebarMenuSetting.entity_id == 1, SidebarMenuSetting.menu_key == menu_key)
        ).scalar_one_or_none()
        return {**json.loads(raw), "key": menu_key} if raw else None

    monkeypatch.setattr(hidden_data_purge, "_menu_setting", menu_setting_from_row)
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    with factory() as session:
        session.add(Entity(id=1, entity_number=1000, name="Owner", profile_scope="owner"))
        session.add(SidebarMenuSetting(entity_id=1, menu_key="meu_perfil", menu_label="Meus dados", menu_config=json.dumps(old_setting)))
        session.add(
            EntityMember(entity_id=1, id=1, legacy_member_id=1, full_name="P", profile_custom_fields={"custom_a": "1", "custom_b": "2"})
        )
        session.commit()
        obj = _menu_object("meu_perfil", config=new_setting, label="Meus dados")
        record = _preview(session, _file([obj]))
        session.commit()
        assert json.loads(record.result)["purge"]["people"] == 1
        assert session.get(EntityMember, (1, 1)).profile_custom_fields == {"custom_a": "1", "custom_b": "2"}
        imports.apply_import(session, import_id=record.id, entity_id=1, **OWNER_RIGHTS)
        session.commit()
        session.expire_all()
        assert session.get(EntityMember, (1, 1)).profile_custom_fields == {"custom_a": "1"}


# --- Fase 3: estado, comparacao e request de alinhamento ---


def test_state_file_compares_without_applying(Session, monkeypatch):
    monkeypatch.setenv("APP_ENVIRONMENT", "staging")
    with Session() as session:
        _menu_row(session, 1, "app_reporte").menu_label = "Reporte STG"
        session.commit()
        filename, content = imports.build_state_file(session)
        session.rollback()
        _menu_row(session, 1, "app_reporte").menu_label = "Reporte"
        session.add(SidebarMenuSetting(entity_id=1, menu_key="app_so_prd", menu_label="Só PRD", menu_config="{}"))
        session.commit()
    assert filename.startswith("estado-staging-")
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    with Session() as session:
        record = _preview(session, content.encode("utf-8"))
        session.commit()
        assert record.status == imports.IMPORT_COMPARISON
        result = json.loads(record.result)
        preview = {item["object_key"]: item for item in result["preview"]}
        assert preview["app_reporte"]["status"] == "alterado" and preview["app_local"]["status"] == "igual"
        assert [o["object_key"] for o in result["only_here"]] == ["app_so_prd"]
        with pytest.raises(transports.TransportError, match="comparação não se aplica"):
            imports.apply_import(session, import_id=record.id, entity_id=1, **OWNER_RIGHTS)
        imports.cancel_import(session, import_id=record.id, entity_id=1)
        assert record.status == imports.IMPORT_CANCELLED
        assert _menu_row(session, 1, "app_reporte").menu_label == "Reporte"
    assert Session.purged == []


def test_alignment_request_takes_free_objects_by_rights(Session):
    with Session() as session:
        other = transports.create_request(session, entity_id=1, user=ADMIN, description="Em curso")
        transports.register_objects(session, other, [transports.ObjectRef("menu", "app_local", 1001, "Local")], ADMIN["id"])
        session.commit()
        transport, skipped = imports.create_alignment_request(
            session, entity_id=1, user=ADMIN, description="Alinhamento", **OWNER_RIGHTS
        )
        session.commit()
        keys = {(o.object_key, o.owner_entity_number) for o in transports.request_objects(session, transport.id)}
        assert keys == {("app_reporte", 1000)} and skipped == 1
        with pytest.raises(transports.TransportError, match="Não há objetos livres"):
            imports.create_alignment_request(session, entity_id=2, user=ADMIN, description="X", **ENTITY_ADMIN_RIGHTS)
        with pytest.raises(transports.TransportError, match="administrador"):
            imports.create_alignment_request(
                session, entity_id=1, user=ADMIN, description="X",
                user_entity_number=1000, is_owner_admin=False, is_entity_admin=False,
            )


def _render(template, **context):
    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda key: ""
    return env.get_template(template).render(**context)


def test_transport_card_is_always_on_home_and_shows_current_request_when_present():
    state = {"enabled": True, "environment_label": "Produção", "current": None, "open_requests": []}
    home = _render(
        "partials/home_summary_card_v1.html", initial_menu="home", show_system_summary=False,
        dashboard_data={"totals": {}}, transport_state=state,
        transport_imports=[{"status": "pendente"}, {"status": "aplicada"}],
    )
    assert 'id="home-transport-card"' in home and "Por resolver" in home
    assert "Sem request atual" in home and "1 importação(ões) por aplicar" in home
    current = {**state, "current": {"code": "PRDK000001", "description": "Teste"}, "open_requests": [{}]}
    home = _render("partials/home_summary_card_v1.html", initial_menu="home", show_system_summary=False,
                   dashboard_data={"totals": {}}, transport_state=current)
    assert 'id="home-transport-card"' in home and "Por resolver" in home and "Request atual: PRDK000001" in home
    clean = {**state, "current": None, "open_requests": []}
    home = _render("partials/home_summary_card_v1.html", initial_menu="home", show_system_summary=False,
                   dashboard_data={"totals": {}}, transport_state=clean, transport_imports=[])
    assert 'id="home-transport-card"' in home
    assert "Sem request atual" in home
    process_template = open("templates/new_user.html", encoding="utf-8").read()
    assert 'include "partials/transportes_bar_v1.html"' not in process_template
    off = _render("partials/home_summary_card_v1.html", initial_menu="home", show_system_summary=False,
                  dashboard_data={"totals": {}}, transport_state={"enabled": False})
    assert "home-transport-card" not in off


def test_authorization_data_never_travels(Session):
    with Session() as session:
        for key in ("authorization_functions", "authorization_profile_fields", "outro_dado"):
            session.add(EntityMenuData(entity_id=2, menu_key="administrativo", data_key=key, data="[]"))
        session.commit()
        keys = {pk[2] for pk in transports.take_config_snapshot(session)["entity_menu_data"]}
        assert keys == {"outro_dado"}
        payload = {"object_type": "menu_data", "object_key": "administrativo/authorization_functions",
                   "owner_entity_number": 1001, "label": "x", "payload": {"rows": [{"data": "[]"}]}}
        [item] = json.loads(_preview(session, _file([payload])).result)["preview"]
        assert item["blocked_reason"] == "Autorizações são de cada ambiente: não se importam."
