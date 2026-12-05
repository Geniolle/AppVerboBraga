"""Presencas: rotas de administracao (Cultos, Dispositivos, Configuracao, Consentimentos)."""

from __future__ import annotations

import dataclasses
import importlib
from datetime import time
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.middleware.sessions import SessionMiddleware

from appgenesis.config.settings import settings
from appgenesis.models import Base, Entity
from appgenesis.models.attendance import (
    AttendanceDevice,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
    FaceConsent,
    FaceEmbedding,
)
from appgenesis.models.member import Member, MemberEntity
from appgenesis.services import attendance_crypto
from appgenesis.services.attendance_face_engine import MultipleFacesError, NoFaceError
from appgenesis.services.attendance_page import build_attendance_context, take_device_token

router_module = importlib.import_module("appgenesis.routes.attendance.router")

USER = {"id": 10, "full_name": "Ana", "login_email": "ana@x.pt"}


class FakeEngine:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls: list[bytes] = []

    def embed_single(self, image_bytes: bytes) -> list[float]:
        self.calls.append(image_bytes)
        if self.error is not None:
            raise self.error
        return [0.1] * 128


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(
        attendance_crypto,
        "settings",
        dataclasses.replace(attendance_crypto.settings, ATTENDANCE_DATA_KEY=Fernet.generate_key().decode()),
    )


def _seed(factory):
    with factory() as s:
        s.add_all([Entity(id=1, name="A", is_active=True), Entity(id=2, name="B", is_active=True)])
        for mid, name in ((1, "Bruno"), (2, "Carla"), (3, "Outra entidade"), (4, "Inativo")):
            s.add(Member(id=mid, full_name=name, primary_phone="1", email=f"m{mid}@x.pt"))
        s.flush()
        s.add_all(
            [
                MemberEntity(member_id=1, entity_id=1, status="active"),
                MemberEntity(member_id=2, entity_id=1, status="active"),
                MemberEntity(member_id=3, entity_id=2, status="active"),
                MemberEntity(member_id=4, entity_id=1, status="inactive"),
            ]
        )
        s.add(AttendanceSettings(entity_id=1, consent_term_text="Termo v1", consent_term_version=1))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    _seed(factory)
    state = {"user": dict(USER), "entity_id": 1, "is_admin": True, "read_only": False, "engine": FakeEngine()}
    monkeypatch.setattr(router_module, "SessionLocal", factory)
    monkeypatch.setattr(router_module, "get_current_user", lambda request, session: state["user"])
    monkeypatch.setattr(router_module, "get_session_entity_id", lambda request: state["entity_id"])
    monkeypatch.setattr(router_module, "is_entity_admin_v1", lambda session, uid, email, eid: state["is_admin"])
    monkeypatch.setattr(
        router_module,
        "get_user_entity_permissions",
        lambda session, uid, email, eid: {"support_read_only": state["read_only"]},
    )
    monkeypatch.setattr(router_module, "get_face_engine", lambda: state["engine"])

    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test")
    app.include_router(router_module.router)

    @app.get("/peek-token")
    def peek(request: Request) -> dict:
        return {"token": take_device_token(request.session)}

    client = TestClient(app, follow_redirects=False)
    yield type("E", (), {"client": client, "factory": factory, "state": state})
    engine.dispose()


def _query(response) -> dict[str, list[str]]:
    assert response.status_code == 303, response.text
    return parse_qs(urlparse(response.headers["location"]).query)


def test_non_admin_cannot_post(env):
    env.state["is_admin"] = False
    response = env.client.post("/users/attendance/devices", data={"name": "Sala"})
    assert "administrador" in _query(response)["attendance_error"][0]
    response = env.client.post("/users/attendance/settings", data={"enabled": "1", "absence_streak_threshold": "3"})
    assert "attendance_error" in _query(response)
    with env.factory() as s:
        assert s.query(AttendanceDevice).count() == 0
        assert s.get(AttendanceSettings, 1).enabled is False


def test_anonymous_redirects_to_login(env):
    env.state["user"] = None
    response = env.client.post("/users/attendance/devices", data={"name": "Sala"})
    assert response.status_code == 302
    assert response.headers["location"].startswith("/login")


def test_read_only_support_link_cannot_post(env):
    env.state["read_only"] = True
    response = env.client.post(
        "/users/attendance/services",
        data={"name": "Culto", "weekday": "6", "start_time": "10:00", "end_time": "12:00",
              "capture_start": "09:45", "capture_end": "12:00"},
    )
    assert "leitura" in _query(response)["attendance_error"][0]
    with env.factory() as s:
        assert s.query(AttendanceService).count() == 0


def test_save_service_create_edit_and_toggle(env):
    data = {"name": "Culto de domingo", "weekday": "6", "service_date": "", "start_time": "10:00",
            "end_time": "12:00", "capture_start": "09:45", "capture_end": "12:00"}
    q = _query(env.client.post("/users/attendance/services", data=data))
    assert q["attendance_success"] == ["Culto guardado."]
    assert q["target"] == ["presencas-cultos-card"]
    with env.factory() as s:
        service_id = s.query(AttendanceService).one().id
    q = _query(env.client.post("/users/attendance/services", data={**data, "service_id": str(service_id), "name": "Novo"}))
    assert q["attendance_success"] == ["Culto guardado."]
    q = _query(env.client.post("/users/attendance/services", data={**data, "end_time": "09:00"}))
    assert q["attendance_error"] == ["A hora de início tem de ser anterior à hora de fim."]
    q = _query(env.client.post(f"/users/attendance/services/{service_id}/estado"))
    assert q["attendance_success"] == ["Culto desativado."]
    with env.factory() as s:
        row = s.query(AttendanceService).one()
        assert (row.name, row.active, s.query(AttendanceService).count()) == ("Novo", False, 1)


def test_service_of_other_entity_is_not_found(env):
    with env.factory() as s:
        s.add(AttendanceService(id=50, entity_id=2, name="X", weekday=1, start_time=time(10),
                                end_time=time(11), capture_start=time(10),
                                capture_end=time(11)))
        s.commit()
    q = _query(env.client.post("/users/attendance/services/50/estado"))
    assert q["attendance_error"] == ["Culto não encontrado."]
    with env.factory() as s:
        assert s.get(AttendanceService, 50).active is True


def test_create_device_shows_token_once(env):
    response = env.client.post("/users/attendance/devices", data={"name": "Sala principal"})
    q = _query(response)
    assert q["attendance_success"] == ["Dispositivo criado."]
    with env.factory() as s:
        device = s.query(AttendanceDevice).one()
    first = env.client.get("/peek-token").json()["token"]
    assert len(first) > 20
    assert first not in response.headers["location"]
    assert device.token_hash != first
    assert env.client.get("/peek-token").json()["token"] == ""
    q = _query(env.client.post(f"/users/attendance/devices/{device.id}/revogar"))
    assert q["attendance_success"] == ["Dispositivo revogado."]
    with env.factory() as s:
        assert s.query(AttendanceDevice).one().active is False


def _upload(env, member_id: int, content: bytes = b"jpeg-bytes"):
    return env.client.post(
        "/users/attendance/consents",
        data={"member_id": str(member_id)},
        files={"photo": ("rosto.jpg", content, "image/jpeg")},
    )


def test_consent_with_photo_creates_embedding_without_storing_photo(env, tmp_path, monkeypatch):
    static_before = {p for p in settings.STATIC_DIR.rglob("*")}
    q = _query(_upload(env, 1))
    assert q["attendance_success"] == ["Consentimento registado com foto."]
    assert q["target"] == ["presencas-consentimentos-card"]
    assert env.state["engine"].calls == [b"jpeg-bytes"]
    with env.factory() as s:
        consent = s.query(FaceConsent).one()
        assert (consent.member_id, consent.source, consent.granted_by_user_id) == (1, "admin", USER["id"])
        emb = s.query(FaceEmbedding).one()
        assert (emb.member_id, emb.source) == (1, "cadastro")
        assert b"jpeg-bytes" not in emb.vector_encrypted
    assert {p for p in settings.STATIC_DIR.rglob("*")} == static_before


@pytest.mark.parametrize(
    "error,message",
    [(NoFaceError("x"), "Nenhum rosto detetado"), (MultipleFacesError("x"), "Mais de um rosto detetado")],
)
def test_consent_photo_engine_errors_store_nothing(env, error, message):
    env.state["engine"] = FakeEngine(error)
    q = _query(_upload(env, 1))
    assert message in q["attendance_error"][0]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 0
        assert s.query(FaceEmbedding).count() == 0


def test_consent_photo_too_large_is_rejected(env):
    q = _query(_upload(env, 1, b"x" * (router_module.MAX_PHOTO_BYTES + 1)))
    assert "10 MB" in q["attendance_error"][0]
    assert env.state["engine"].calls == []
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 0


def test_consent_for_member_of_other_entity_is_refused(env):
    q = _query(_upload(env, 3))
    assert q["attendance_error"] == ["Membro não encontrado nesta entidade."]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 0


def test_consent_without_term_is_refused(env):
    with env.factory() as s:
        s.get(AttendanceSettings, 1).consent_term_text = ""
        s.commit()
    q = _query(_upload(env, 1))
    assert "termo" in q["attendance_error"][0].lower()


def test_settings_term_edit_bumps_version(env):
    base = {"enabled": "1", "absence_streak_threshold": "3", "alert_member_ids": ["2", "3"]}
    q = _query(env.client.post("/users/attendance/settings", data={**base, "consent_term_text": "Termo v1"}))
    assert q["attendance_success"] == ["Configuração guardada."]
    with env.factory() as s:
        cfg = s.get(AttendanceSettings, 1)
        # Membro 3 e de outra entidade: descartado.
        assert (cfg.enabled, cfg.absence_streak_threshold, cfg.alert_member_ids, cfg.consent_term_version) == (
            True, 3, "[2]", 1
        )
    _query(env.client.post("/users/attendance/settings", data={**base, "consent_term_text": "Termo v2"}))
    with env.factory() as s:
        cfg = s.get(AttendanceSettings, 1)
        assert (cfg.consent_term_text, cfg.consent_term_version) == ("Termo v2", 2)
    q = _query(env.client.post("/users/attendance/settings", data={**base, "absence_streak_threshold": "0"}))
    assert "attendance_error" in q


def test_settings_row_created_lazily(env):
    env.state["entity_id"] = 2
    _query(env.client.post("/users/attendance/settings", data={"absence_streak_threshold": "2", "consent_term_text": "T"}))
    with env.factory() as s:
        cfg = s.get(AttendanceSettings, 2)
        assert (cfg.enabled, cfg.consent_term_version) == (False, 1)


def test_bulk_consent_for_selected_members(env):
    q = _query(env.client.post("/users/attendance/consents/bulk", data={"member_ids": ["1", "2", "3", "4"]}))
    assert q["attendance_success"] == ["Consentimento registado para 2 membro(s)."]
    with env.factory() as s:
        rows = s.query(FaceConsent).order_by(FaceConsent.member_id).all()
        assert [(r.member_id, r.source) for r in rows] == [(1, "admin"), (2, "admin")]
        assert s.query(FaceEmbedding).count() == 0
    q = _query(env.client.post("/users/attendance/consents/bulk", data={}))
    assert q["attendance_error"] == ["Selecione pelo menos um membro."]


def test_revoke_consent_and_toggle_tracking(env):
    _query(_upload(env, 1))
    q = _query(env.client.post("/users/attendance/members/1/revogar"))
    assert q["attendance_success"] == ["Consentimento revogado."]
    q = _query(env.client.post("/users/attendance/members/1/acompanhamento"))
    assert q["attendance_success"] == ["Contagem de presença atualizada."]
    with env.factory() as s:
        assert s.query(FaceConsent).one().revoked_at is not None
        assert s.query(FaceEmbedding).count() == 0
        assert s.query(MemberEntity).filter_by(member_id=1, entity_id=1).one().track_attendance is False
    q = _query(env.client.post("/users/attendance/members/3/acompanhamento"))
    assert q["attendance_error"] == ["Membro não encontrado nesta entidade."]


def test_erase_member_data_requires_confirmation(env):
    _query(_upload(env, 1))
    q = _query(env.client.post("/users/attendance/members/1/apagar", data={}))
    assert "Confirme" in q["attendance_error"][0]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 1
    q = _query(env.client.post("/users/attendance/members/1/apagar", data={"confirm": "sim"}))
    assert q["attendance_success"] == ["Dados de presença do membro apagados."]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 0
        assert s.query(FaceEmbedding).count() == 0
        assert s.query(AttendanceRecord).count() == 0


def test_context_lists_members_by_name_and_email(env):
    _query(_upload(env, 2))
    _query(env.client.post("/users/attendance/devices", data={"name": "Sala"}))
    with env.factory() as s:
        ctx = build_attendance_context(s, entity_id=1, is_admin=True)
        assert [(m["name"], m["email"]) for m in ctx["attendance_members"]] == [
            ("Bruno", "m1@x.pt"), ("Carla", "m2@x.pt")
        ]
        carla = ctx["attendance_members"][1]
        assert (carla["has_consent"], carla["embeddings"], carla["track_attendance"]) == (True, 1, True)
        assert "member_number" not in carla
        assert ctx["attendance_settings"]["consent_term_version"] == 1
        assert [d["name"] for d in ctx["attendance_devices"]] == ["Sala"]
        assert build_attendance_context(s, entity_id=1, is_admin=False) == {"attendance_is_admin": False}


PRESENCAS_TARGETS = [
    "#presencas-relatorio-card",
    "#presencas-rostos-card",
    "#presencas-cultos-card",
    "#presencas-consentimentos-card",
    "#presencas-dispositivos-card",
    "#presencas-configuracao-card",
]


def test_presencas_menu_tabs_and_js_wiring():
    from pathlib import Path

    from appgenesis.services.process_tabs import resolve_process_tabs_v1

    tabs = resolve_process_tabs_v1("presencas", [])
    assert [t.target for t in tabs] == PRESENCAS_TARGETS
    assert {t.layout_type for t in tabs} == {"custom"}
    root = Path(__file__).resolve().parents[1]
    builder = (root / "static/js/modules/process_menu_config_builder_v1.js").read_text(encoding="utf-8")
    runtime = (root / "static/js/modules/process_menu_runtime_v1.js").read_text(encoding="utf-8")
    for target in PRESENCAS_TARGETS:
        assert f'target: "{target}"' in builder
        assert f'"{target}"' in runtime
    template = (root / "templates/new_user.html").read_text(encoding="utf-8")
    for name in ("relatorio", "rostos", "cultos", "consentimentos", "dispositivos", "configuracao"):
        assert f'{{% include "partials/attendance/{name}.html" %}}' in template
    for partial in (root / "templates/partials/attendance").glob("*.html"):
        assert "Ex.:" not in partial.read_text(encoding="utf-8")


def test_partials_render_admin_and_read_only(env):
    from appgenesis.web.templates import templates

    _query(_upload(env, 1))
    _query(env.client.post("/users/attendance/devices", data={"name": "Sala"}))
    with env.factory() as s:
        ctx = build_attendance_context(s, entity_id=1, is_admin=True)
    base = {**ctx, "initial_menu": "presencas", "initial_menu_target": "#presencas-consentimentos-card",
            "attendance_device_token": "tok-123", "attendance_success": "", "attendance_error": ""}
    names = ("relatorio", "rostos", "cultos", "consentimentos", "dispositivos", "configuracao")

    def render(can_edit: bool) -> str:
        return "".join(
            templates.get_template(f"partials/attendance/{n}.html").render(base, attendance_can_edit=can_edit)
            for n in names
        )

    html = render(True)
    assert 'id="presencas-consentimentos-table"' in html and 'id="presencas-consentimentos-limiter"' in html
    assert 'form="presencas-bulk-consent-form"' in html and "Bruno (m1@x.pt)" in html
    assert "tok-123" in html and "placeholder" not in html
    read_only = render(False)
    assert 'action="/users/attendance/members/1/apagar"' not in read_only
    assert 'action="/users/attendance/devices"' not in read_only
    assert "Bruno" in read_only
