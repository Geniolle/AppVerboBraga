"""Presencas: rotas de administracao (Cultos, Dispositivos, Configuracao, Consentimentos)."""

from __future__ import annotations

import dataclasses
import importlib
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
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
from appgenesis.models import Base, Entity, User
from appgenesis.models.attendance import (
    AttendanceDevice,
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
    FaceConsent,
    FaceEmbedding,
    OpenFace,
)
from appgenesis.models.member import Member, MemberEntity
from appgenesis.services import attendance_alerts, attendance_crypto
from appgenesis.services.attendance_face_engine import MultipleFacesError, NoFaceError
from appgenesis.services.attendance_open_faces import store_open_face
from appgenesis.services import attendance_page
from appgenesis.services.attendance_page import build_attendance_context, build_attendance_page_context, take_device_token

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
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    _seed(factory)
    state = {"user": dict(USER), "entity_id": 1, "is_admin": True, "read_only": False, "engine": FakeEngine(),
             "admin_user_ids": set()}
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
    monkeypatch.setattr(
        attendance_alerts, "is_entity_admin_v1", lambda session, uid, email, eid: uid in state["admin_user_ids"]
    )

    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test")
    app.include_router(router_module.router)

    @app.get("/peek-token")
    def peek(request: Request) -> dict:
        return {"token": take_device_token(request.session)}

    @app.get("/set-support-link")
    def set_support_link(request: Request) -> dict:
        request.session["support_link_entity_id"] = 2
        return {}

    client = TestClient(app, follow_redirects=False)
    yield type("E", (), {"client": client, "factory": factory, "state": state})
    engine.dispose()


def _admins(env, *member_ids: int) -> None:
    """Da a cada membro um utilizador admin da entidade (os unicos destinatarios validos do alerta)."""
    with env.factory() as s:
        for mid in member_ids:
            s.add(User(id=100 + mid, member_id=mid, login_email=f"m{mid}@x.pt", password_hash="x",
                       system_type="owner", account_status="active"))
            env.state["admin_user_ids"].add(100 + mid)
        s.commit()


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
    _admins(env, 2)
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


def test_alert_recipients_only_entity_admins(env):
    _admins(env, 1, 2)
    with env.factory() as s:
        s.add_all([Member(id=5, full_name="Sem admin", primary_phone="1", email="m5@x.pt"),
                   Member(id=6, full_name="Utilizador comum", primary_phone="1", email="m6@x.pt")])
        s.flush()
        s.add_all([MemberEntity(member_id=5, entity_id=1, status="active"),
                   MemberEntity(member_id=6, entity_id=1, status="active"),
                   User(id=106, member_id=6, login_email="m6@x.pt", password_hash="x", system_type="default",
                        account_status="active")])
        s.commit()
    env.state["admin_user_ids"].add(106)  # mesmo que a verificacao de menu passasse, 'default' nunca e admin
    env.state["admin_user_ids"].discard(102)  # owner sem o menu Administrativo nesta entidade
    data = {"enabled": "1", "absence_streak_threshold": "2", "alert_member_ids": ["1", "2", "5", "6"]}
    _query(env.client.post("/users/attendance/settings", data=data))
    with env.factory() as s:
        assert s.get(AttendanceSettings, 1).alert_member_ids == "[1]"
        ctx = build_attendance_context(s, entity_id=1, is_admin=True)
    assert [m["id"] for m in ctx["attendance_alert_candidates"]] == [1]
    html = _render(ctx, "configuracao", target="#presencas-configuracao-card")
    assert '<option value="1"' in html and "Carla" not in html and "Sem admin" not in html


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
    # As abas chegam ao browser pelo servidor (process_tabs), sem lista propria no JS.
    assert 'configuredTabItemsV1("presencas")' in builder
    menu_settings = (root / "appgenesis/menu_settings.py").read_text(encoding="utf-8")
    assert '"servicos_e_suporte", "presencas"}' in menu_settings
    for target in PRESENCAS_TARGETS:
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


# ###################################################################################
# Task 10: Relatorio, Rostos em aberto, validacao de ids e ex-membros
# ###################################################################################

CROP = b"\xff\xd8crop-bytes"


def _occurrence(s, *, entity_id=1, days_ago=0, status="em_revisao", service_id=None) -> int:
    if service_id is None:
        service = AttendanceService(entity_id=entity_id, name=f"Culto {entity_id}", weekday=6, start_time=time(10),
                                    end_time=time(12), capture_start=time(9, 45), capture_end=time(12))
        s.add(service)
        s.flush()
        service_id = service.id
    day = date.today() - timedelta(days=days_ago)
    start = datetime.combine(day, time(9, 45), tzinfo=timezone.utc)
    occ = AttendanceOccurrence(entity_id=entity_id, service_id=service_id, occurrence_date=day, capture_start_at=start,
                               capture_end_at=start + timedelta(hours=2), ends_at=start + timedelta(hours=2),
                               status=status)
    s.add(occ)
    s.commit()
    return occ.id


def _open_face(s, occurrence_id: int, entity_id: int = 1) -> int:
    now = datetime.now(timezone.utc)
    face = store_open_face(s, entity_id=entity_id, occurrence_id=occurrence_id, crop=CROP, vector=[0.2] * 128,
                           capture_count=4, first_seen_at=now, last_seen_at=now)
    return face.id


def _face_env(env):
    with env.factory() as s:
        occ_id = _occurrence(s)
        face_id = _open_face(s, occ_id)
    return occ_id, face_id


def test_associate_by_member_choice(env):
    occ_id, face_id = _face_env(env)
    _query(env.client.post("/users/attendance/consents/bulk", data={"member_ids": ["1"]}))
    q = _query(env.client.post(f"/users/attendance/open-faces/{face_id}/associate", data={"member_id": "1"}))
    assert q["attendance_success"] == ["Rosto associado ao membro."]
    assert (q["target"], q["occurrence"]) == (["presencas-rostos-card"], [str(occ_id)])
    with env.factory() as s:
        face = s.get(OpenFace, face_id)
        assert (face.status, face.resolved_member_id, face.crop_encrypted) == ("associado", 1, None)
        record = s.query(AttendanceRecord).one()
        assert (record.member_id, record.occurrence_id, record.source) == (1, occ_id, "associacao")
        assert s.query(FaceEmbedding).filter_by(member_id=1, source="associacao").count() == 1
    # Ja resolvido, membro de outra entidade e id invalido: mensagens, nunca 500.
    q = _query(env.client.post(f"/users/attendance/open-faces/{face_id}/associate", data={"member_id": "1"}))
    assert q["attendance_error"] == ["Rosto em aberto não encontrado."]
    with env.factory() as s:
        other_face = _open_face(s, occ_id)
    q = _query(env.client.post(f"/users/attendance/open-faces/{other_face}/associate", data={"member_id": "3"}))
    assert q["attendance_error"] == ["Membro não encontrado nesta entidade."]
    q = _query(env.client.post(f"/users/attendance/open-faces/{other_face}/associate", data={"member_id": "x"}))
    assert q["attendance_error"] == ["Escolha o membro."]
    q = _query(env.client.post(f"/users/attendance/open-faces/{other_face}/ignore"))
    assert q["attendance_success"] == ["Rosto ignorado."]
    with env.factory() as s:
        assert s.get(OpenFace, other_face).status == "ignorado"


def test_open_face_of_other_entity_is_not_found(env):
    with env.factory() as s:
        occ_id = _occurrence(s, entity_id=2)
        face_id = _open_face(s, occ_id, entity_id=2)
    q = _query(env.client.post(f"/users/attendance/open-faces/{face_id}/ignore"))
    assert q["attendance_error"] == ["Rosto em aberto não encontrado."]
    q = _query(env.client.post(f"/users/attendance/open-faces/{face_id}/associate", data={"member_id": "1"}))
    assert q["attendance_error"] == ["Rosto em aberto não encontrado."]
    with env.factory() as s:
        assert s.get(OpenFace, face_id).status == "aberto"


def test_associate_without_consent_shows_warning_and_keeps_open(env):
    occ_id, face_id = _face_env(env)
    q = _query(env.client.post(f"/users/attendance/open-faces/{face_id}/associate", data={"member_id": "2"}))
    assert q["attendance_error"] == [router_module.CONSENT_MISSING]
    assert "continua em aberto" in router_module.CONSENT_MISSING
    assert q["occurrence"] == [str(occ_id)]
    with env.factory() as s:
        assert s.get(OpenFace, face_id).status == "aberto"
        assert s.query(AttendanceRecord).count() == 0
        assert s.query(FaceEmbedding).count() == 0


def test_review_completed_sets_timestamp(env):
    with env.factory() as s:
        occ_id = _occurrence(s)
        open_id = _occurrence(s, status="aberto", days_ago=1)
        other_id = _occurrence(s, entity_id=2)
    url = "/users/attendance/occurrences/{}/review-completed"
    q = _query(env.client.post(url.format(occ_id)))
    assert q["attendance_success"] == ["Revisão concluída."]
    assert (q["target"], q["occurrence"]) == (["presencas-relatorio-card"], [str(occ_id)])
    with env.factory() as s:
        first = s.get(AttendanceOccurrence, occ_id).review_completed_at
        assert first is not None
    q = _query(env.client.post(url.format(occ_id)))
    assert "attendance_error" in q
    q = _query(env.client.post(url.format(open_id)))
    assert "attendance_error" in q
    q = _query(env.client.post(url.format(other_id)))
    assert q["attendance_error"] == ["Ocorrência não encontrada."]
    with env.factory() as s:
        assert s.get(AttendanceOccurrence, occ_id).review_completed_at == first
        assert s.get(AttendanceOccurrence, open_id).review_completed_at is None
        assert s.get(AttendanceOccurrence, other_id).review_completed_at is None


def _render(ctx, name: str, can_edit: bool = True, target: str = "#presencas-relatorio-card") -> str:
    from appgenesis.web.templates import templates

    base = {**ctx, "initial_menu": "presencas", "initial_menu_target": target, "attendance_device_token": "",
            "attendance_success": "", "attendance_error": "", "attendance_can_edit": can_edit}
    return templates.get_template(f"partials/attendance/{name}.html").render(base)


def test_report_shows_open_faces_count_and_flagged(env):
    with env.factory() as s:
        older = _occurrence(s, days_ago=7)
        service_id = s.get(AttendanceOccurrence, older).service_id
        latest = _occurrence(s, days_ago=0, service_id=service_id)
        _occurrence(s, days_ago=-7, status="aberto", service_id=service_id)
        s.add_all([
            AttendanceRecord(entity_id=1, occurrence_id=older, member_id=1, source="facial",
                             detected_at=datetime.now(timezone.utc)),
            AttendanceRecord(entity_id=1, occurrence_id=latest, member_id=1, source="facial",
                             detected_at=datetime.now(timezone.utc)),
        ])
        s.commit()
        _open_face(s, latest)
        # Por omissao: a ocorrencia mais recente que nao esta "aberto".
        ctx = build_attendance_context(s, entity_id=1, is_admin=True)
        assert ctx["attendance_selected_occurrence_id"] == latest
        report = ctx["attendance_report"]
        assert report["open_faces_count"] == 1
        assert [(f["name"], f["streak"]) for f in report["flagged"]] == [("Carla", 2)]
        assert [p["name"] for p in report["present"]] == ["Bruno"]
        assert report["can_complete_review"] is True
        assert len(ctx["attendance_occurrences"]) == 3
        assert [f["capture_count"] for f in ctx["attendance_open_faces"]] == [4]
        # Selecao explicita e ids invalidos (cai para a omissao).
        assert build_attendance_context(s, entity_id=1, is_admin=True, occurrence_id=str(older))[
            "attendance_selected_occurrence_id"] == older
        for bad in ("abc", "99999999999999999999", "²"):
            assert build_attendance_context(s, entity_id=1, is_admin=True, occurrence_id=bad)[
                "attendance_selected_occurrence_id"] == latest
        no_crops = build_attendance_context(s, entity_id=1, is_admin=True, include_open_faces=False)
        assert no_crops["attendance_open_faces"] == []

    html = _render(ctx, "relatorio")
    assert "1 rosto(s) em aberto" in html
    assert f"occurrence={latest}" in html and "presencas-rostos-card" in html
    assert "Carla" in html and "2 cultos seguidos" in html
    assert f'action="/users/attendance/occurrences/{latest}/review-completed"' in html
    assert 'id="presencas-ocorrencias-table"' in html and 'id="presencas-ocorrencias-limiter"' in html
    assert 'action="/users/attendance/occurrences' not in _render(ctx, "relatorio", can_edit=False)

    rostos = _render(ctx, "rostos", target="#presencas-rostos-card")
    assert 'src="data:image/jpeg;base64,' in rostos and 'alt="Rosto por identificar"' in rostos
    assert "Carla (m2@x.pt) (sem consentimento)" in rostos
    assert "/ignore" in rostos and "data-appgenesis-confirm" in rostos
    assert "placeholder" not in html + rostos
    read_only = _render(ctx, "rostos", can_edit=False, target="#presencas-rostos-card")
    assert "/associate" not in read_only and "/ignore" not in read_only


SILENT_WARNING = "Nenhuma deteção neste culto: verifique a câmara e o agente."


def test_report_warns_when_occurrence_has_no_detections(env):
    with env.factory() as s:
        silent = _occurrence(s, days_ago=7)
        service_id = s.get(AttendanceOccurrence, silent).service_id
        detected = _occurrence(s, days_ago=0, service_id=service_id)
        s.add(AttendanceRecord(entity_id=1, occurrence_id=detected, member_id=1, source="facial",
                               detected_at=datetime.now(timezone.utc)))
        live = _occurrence(s, days_ago=-7, status="aberto", service_id=service_id)
        s.commit()
        ctx = {o: build_attendance_context(s, entity_id=1, is_admin=True, occurrence_id=str(o))
               for o in (silent, detected, live)}
    assert SILENT_WARNING in _render(ctx[silent], "relatorio")
    assert SILENT_WARNING not in _render(ctx[detected], "relatorio")
    assert SILENT_WARNING not in _render(ctx[live], "relatorio")  # captura ainda a decorrer


def test_service_name_length_and_numeric_ids_never_500(env):
    _admins(env, 1)
    data = {"name": "x" * 121, "weekday": "6", "service_date": "", "start_time": "10:00",
            "end_time": "12:00", "capture_start": "09:45", "capture_end": "12:00"}
    q = _query(env.client.post("/users/attendance/services", data=data))
    assert q["attendance_error"] == ["O nome do culto pode ter até 120 caracteres."]
    huge, sup = "99999999999999999999", "²"
    for bad in (huge, sup, "2147483648"):
        q = _query(env.client.post("/users/attendance/services", data={**data, "name": "Ok", "service_id": bad}))
        assert q["attendance_error"] == ["Culto não encontrado."]
        q = _query(env.client.post(f"/users/attendance/services/{bad}/estado"))
        assert q["attendance_error"] == ["Culto não encontrado."]
        q = _query(env.client.post(f"/users/attendance/devices/{bad}/revogar"))
        assert q["attendance_error"] == ["Dispositivo não encontrado."]
        for action in ("revogar", "acompanhamento"):
            q = _query(env.client.post(f"/users/attendance/members/{bad}/{action}"))
            assert q["attendance_error"] == ["Membro não encontrado nesta entidade."]
        q = _query(env.client.post(f"/users/attendance/members/{bad}/apagar", data={"confirm": "sim"}))
        assert q["attendance_error"] == ["Membro não encontrado nesta entidade."]
        q = _query(env.client.post(f"/users/attendance/open-faces/{bad}/associate", data={"member_id": "1"}))
        assert q["attendance_error"] == ["Rosto em aberto não encontrado."]
        q = _query(env.client.post(f"/users/attendance/open-faces/{bad}/ignore"))
        assert q["attendance_error"] == ["Rosto em aberto não encontrado."]
        q = _query(env.client.post(f"/users/attendance/occurrences/{bad}/review-completed"))
        assert q["attendance_error"] == ["Ocorrência não encontrada."]
        q = _query(env.client.post("/users/attendance/consents/bulk", data={"member_ids": [bad]}))
        assert q["attendance_error"] == ["Selecione pelo menos um membro."]
        q = _query(_upload(env, bad))
        assert q["attendance_error"] == ["Membro não encontrado nesta entidade."]
        q = _query(env.client.post("/users/attendance/settings", data={"absence_streak_threshold": bad}))
        assert "attendance_error" in q
        q = _query(env.client.post("/users/attendance/settings",
                                   data={"absence_streak_threshold": "2", "alert_member_ids": [bad, "1"]}))
        assert q["attendance_success"] == ["Configuração guardada."]
    q = _query(env.client.post("/users/attendance/services", data={**data, "name": "Ok", "weekday": sup}))
    assert q["attendance_error"] == ["Dia da semana inválido."]
    with env.factory() as s:
        assert s.get(AttendanceSettings, 1).alert_member_ids == "[1]"


def test_former_members_with_data_listed_with_erase_only(env):
    with env.factory() as s:
        occ_id = _occurrence(s)
        s.add_all([
            FaceConsent(entity_id=1, member_id=4, term_version=1, source="admin"),
            AttendanceRecord(entity_id=1, occurrence_id=occ_id, member_id=4, source="facial",
                             detected_at=datetime.now(timezone.utc)),
        ])
        s.add(Member(id=5, full_name="Sem dados", primary_phone="1", email="m5@x.pt"))
        s.flush()
        s.add(MemberEntity(member_id=5, entity_id=1, status="inactive"))
        s.commit()
        ctx = build_attendance_context(s, entity_id=1, is_admin=True)
    former = ctx["attendance_former_members"]
    assert [(m["id"], m["name"], m["has_consent"]) for m in former] == [(4, "Inativo", True)]
    assert 4 not in {m["id"] for m in ctx["attendance_members"]}
    html = _render(ctx, "consentimentos", target="#presencas-consentimentos-card")
    assert "ex-membro" in html and 'action="/users/attendance/members/4/apagar"' in html
    assert "/users/attendance/members/4/revogar" not in html
    assert "/users/attendance/members/4/acompanhamento" not in html
    assert 'name="member_ids" value="4"' not in html
    q = _query(env.client.post("/users/attendance/members/4/apagar", data={"confirm": "sim"}))
    assert q["attendance_success"] == ["Dados de presença do membro apagados."]
    with env.factory() as s:
        assert s.query(FaceConsent).filter_by(member_id=4).count() == 0
        assert s.query(AttendanceRecord).filter_by(member_id=4).count() == 0
        assert build_attendance_context(s, entity_id=1, is_admin=True)["attendance_former_members"] == []


def _page_ctx(s, *, menu_key="presencas", read_only=False, query=None, has_menu=True, request_session=None):
    return build_attendance_page_context(
        s, query=query or {}, request_session=request_session if request_session is not None else {},
        entity_id=1, is_admin=True, has_menu=has_menu, menu_key=menu_key, support_read_only=read_only,
    )


def test_page_context_forwards_occurrence_and_hides_crops_from_read_only_support(env):
    with env.factory() as s:
        older = _occurrence(s, days_ago=7)
        latest = _occurrence(s)
        _open_face(s, latest)
        admin = _page_ctx(s, query={"occurrence": str(older), "attendance_success": "ok"},
                          request_session={"attendance_device_token": "tok"})
        assert admin["attendance_selected_occurrence_id"] == older
        assert (admin["attendance_can_edit"], admin["attendance_success"], admin["attendance_device_token"]) == (
            True, "ok", "tok")
        assert _page_ctx(s)["attendance_open_faces"] != []
        support = _page_ctx(s, read_only=True, query={"occurrence": str(latest)})
        assert support["attendance_selected_occurrence_id"] == latest
        assert support["attendance_open_faces"] == [] and support["attendance_can_edit"] is False
        assert support["attendance_report"]["open_faces_count"] == 1
        assert _page_ctx(s, has_menu=False)["attendance_can_edit"] is False
    assert "data:image" not in _render(support, "rostos", can_edit=False, target="#presencas-rostos-card")


def test_other_menu_does_not_build_report_or_decrypt_crops(env, monkeypatch):
    with env.factory() as s:
        occ_id = _occurrence(s)
        _open_face(s, occ_id)

        def boom(*args, **kwargs):
            raise AssertionError("nao deve ser chamado fora do menu Presencas")

        monkeypatch.setattr(attendance_page, "build_occurrence_report", boom)
        monkeypatch.setattr(attendance_page, "list_open_faces", boom)
        ctx = _page_ctx(s, menu_key="home")
    assert ctx["attendance_report_built"] is False
    assert [m["name"] for m in ctx["attendance_members"]] == ["Bruno", "Carla"]
    relatorio = _render(ctx, "relatorio", target="#presencas-relatorio-card")
    rostos = _render(ctx, "rostos", target="#presencas-rostos-card")
    assert 'href="/users/new?menu=presencas#presencas-relatorio-card"' in relatorio
    assert 'href="/users/new?menu=presencas#presencas-rostos-card"' in rostos
    assert 'data-attendance-needs-reload="1"' in relatorio + rostos
    assert "data:image" not in rostos and "<select" not in rostos


def test_sidebar_click_reloads_presencas_when_report_not_built():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    runtime = (root / "static/js/modules/process_menu_runtime_v1.js").read_text(encoding="utf-8")
    assert "data-attendance-needs-reload" in runtime
    assert 'location.assign("/users/new?menu=presencas#presencas-relatorio-card")' in runtime


# ###################################################################################
# Task 11: consentimento do proprio membro em "Meu perfil"
# ###################################################################################

SELF_USER = {"id": 20, "full_name": "Carla", "login_email": "m2@x.pt"}


def _as_member(env, *, member_id: int = 2, enabled: bool = True) -> None:
    with env.factory() as s:
        s.add(User(id=SELF_USER["id"], member_id=member_id, login_email=SELF_USER["login_email"], password_hash="x"))
        s.get(AttendanceSettings, 1).enabled = enabled
        s.commit()
    env.state.update(user=dict(SELF_USER), is_admin=False)


def _my_consent(env, content: bytes = b"", data: dict | None = None):
    # Sem selfie o browser envia a parte do ficheiro vazia (filename "").
    filename = "selfie.jpg" if content else ""
    return env.client.post(
        "/users/attendance/my-consent", data=data or {}, files={"photo": (filename, content, "image/jpeg")}
    )


def _profile_query(response) -> dict[str, list[str]]:
    assert response.status_code == 303, response.text
    location = urlparse(response.headers["location"])
    assert (location.path, location.fragment) == ("/users/new", "perfil-reconhecimento-facial")
    q = parse_qs(location.query)
    assert q["menu"] == ["meu_perfil"]
    return q


def test_member_grants_own_consent_source_self(env):
    _as_member(env)
    q = _profile_query(_my_consent(env))
    assert q["attendance_success"] == ["Consentimento registado."]
    assert env.state["engine"].calls == []
    with env.factory() as s:
        consent = s.query(FaceConsent).one()
        assert (consent.member_id, consent.source, consent.granted_by_user_id, consent.term_version) == (
            2, "self", SELF_USER["id"], 1)
    q = _profile_query(_my_consent(env, b"selfie-bytes"))
    assert q["attendance_success"] == ["Consentimento registado com selfie."]
    assert env.state["engine"].calls == [b"selfie-bytes"]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 1
        emb = s.query(FaceEmbedding).one()
        assert (emb.member_id, emb.source) == (2, "cadastro")


def test_member_cannot_target_other_member(env):
    _as_member(env)
    _profile_query(_my_consent(env, b"selfie", data={"member_id": "1"}))
    with env.factory() as s:
        assert [c.member_id for c in s.query(FaceConsent)] == [2]
        assert [e.member_id for e in s.query(FaceEmbedding)] == [2]
    # Sem vinculo ativo na entidade da sessao: nada e gravado.
    env.state["entity_id"] = 2
    q = _profile_query(_my_consent(env))
    assert "membro ativo" in q["attendance_error"][0]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 1


def _embedding(s, member_id: int) -> None:
    s.add(FaceEmbedding(entity_id=1, member_id=member_id, vector_encrypted=b"v", model_version="sface", source="cadastro"))


def test_member_revoke_deletes_embeddings(env):
    _as_member(env)
    with env.factory() as s:
        s.add(FaceConsent(entity_id=1, member_id=1, term_version=1, source="admin", granted_by_user_id=10))
        _embedding(s, 1)
        s.commit()
    _profile_query(_my_consent(env, b"selfie"))
    with env.factory() as s:
        assert s.query(FaceEmbedding).filter_by(member_id=2).count() == 1
    q = _profile_query(env.client.post("/users/attendance/my-consent/revoke", data={"member_id": "1"}))
    assert q["attendance_success"] == ["Consentimento revogado. As suas assinaturas faciais foram apagadas."]
    with env.factory() as s:
        assert s.query(FaceConsent).filter_by(member_id=2).one().revoked_at is not None
        assert s.query(FaceConsent).filter_by(member_id=1).one().revoked_at is None
        assert s.query(FaceEmbedding).filter_by(member_id=2).count() == 0
        assert s.query(FaceEmbedding).filter_by(member_id=1).count() == 1


def test_revoke_with_nothing_shows_neutral_message(env):
    _as_member(env)
    q = _profile_query(env.client.post("/users/attendance/my-consent/revoke"))
    assert q["attendance_error"] == ["Não existe consentimento ativo."]
    assert "attendance_success" not in q


def test_inactive_link_can_revoke_but_not_accept(env):
    _as_member(env)
    with env.factory() as s:
        s.query(MemberEntity).filter_by(member_id=2, entity_id=1).one().status = "inactive"
        s.add(FaceConsent(entity_id=1, member_id=2, term_version=1, source="self", granted_by_user_id=20))
        _embedding(s, 2)
        s.commit()
        ctx = _my_ctx(s)
    assert ctx["mode"] == "revoke"
    html = _render_my(ctx)
    assert "/users/attendance/my-consent/revoke" in html and 'action="/users/attendance/my-consent"' not in html
    assert "membro ativo" in _profile_query(_my_consent(env))["attendance_error"][0]
    q = _profile_query(env.client.post("/users/attendance/my-consent/revoke"))
    assert q["attendance_success"] == ["Consentimento revogado. As suas assinaturas faciais foram apagadas."]
    with env.factory() as s:
        assert s.query(FaceConsent).one().revoked_at is not None
        assert s.query(FaceEmbedding).count() == 0
        assert _my_ctx(s) is None
    from appgenesis.web.templates import templates

    message_only = templates.get_template("partials/attendance/meu_perfil_consentimento.html").render(
        attendance_my_consent=None, initial_menu="meu_perfil", attendance_success=q["attendance_success"][0],
        attendance_error="",
    )
    assert "Consentimento revogado." in message_only and "/my-consent/revoke" not in message_only


@pytest.mark.parametrize("enabled,term", [(False, "Termo v1"), (True, "  ")])
def test_revoke_only_block_when_module_off_or_term_blank(env, enabled, term):
    _as_member(env, enabled=enabled)
    with env.factory() as s:
        cfg = s.get(AttendanceSettings, 1)
        cfg.consent_term_text = term
        s.commit()
        assert _my_ctx(s) is None
        _embedding(s, 2)  # assinaturas sem consentimento ativo tambem dao direito a revogar
        s.commit()
        assert _my_ctx(s)["mode"] == "revoke"
        s.add(FaceConsent(entity_id=1, member_id=2, term_version=1, source="self", granted_by_user_id=20))
        s.commit()
        ctx = _my_ctx(s)
    assert (ctx["mode"], ctx["active"], ctx["embeddings"]) == ("revoke", True, 1)
    html = _render_my(ctx)
    assert "/users/attendance/my-consent/revoke" in html and 'data-appgenesis-confirm="1"' in html
    assert 'action="/users/attendance/my-consent"' not in html and 'type="file"' not in html
    assert "Termo v1" not in html
    q = _profile_query(env.client.post("/users/attendance/my-consent/revoke"))
    assert q["attendance_success"] == ["Consentimento revogado. As suas assinaturas faciais foram apagadas."]
    with env.factory() as s:
        assert s.query(FaceEmbedding).count() == 0


def test_my_consent_selfie_failure_stores_nothing(env):
    _as_member(env)
    env.state["engine"] = FakeEngine(NoFaceError("x"))
    q = _profile_query(_my_consent(env, b"selfie"))
    assert "Nenhum rosto detetado" in q["attendance_error"][0]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 0
        assert s.query(FaceEmbedding).count() == 0


def test_my_consent_blocked_for_support_session(env):
    _as_member(env)
    env.state["read_only"] = True
    for response in (_my_consent(env), env.client.post("/users/attendance/my-consent/revoke")):
        assert "suporte" in _profile_query(response)["attendance_error"][0]
    env.state["read_only"] = False
    env.client.get("/set-support-link")
    assert "suporte" in _profile_query(_my_consent(env))["attendance_error"][0]
    with env.factory() as s:
        assert s.query(FaceConsent).count() == 0
    env.state["user"] = None
    assert env.client.post("/users/attendance/my-consent/revoke").status_code == 302


def _my_ctx(s, request_session=None):
    return build_attendance_page_context(
        s, query={}, request_session=request_session or {}, entity_id=1, is_admin=False, has_menu=False,
        menu_key="meu_perfil", support_read_only=False, user_id=SELF_USER["id"],
    )["attendance_my_consent"]


def _render_my(ctx) -> str:
    from appgenesis.web.templates import templates

    return templates.get_template("partials/attendance/meu_perfil_consentimento.html").render(
        attendance_my_consent=ctx, attendance_success="", attendance_error=""
    )


def test_block_hidden_when_module_disabled(env):
    _as_member(env, enabled=False)
    q = _profile_query(_my_consent(env))
    assert q["attendance_error"] == ["O reconhecimento facial não está ativo nesta entidade."]
    with env.factory() as s:
        cfg = s.get(AttendanceSettings, 1)
        cfg.consent_term_text = "Linha 1\n<b>Linha 2</b>"
        s.commit()
        assert _my_ctx(s) is None
        assert "Reconhecimento facial" not in _render_my(None)
        cfg.enabled = True
        s.commit()
        ctx = _my_ctx(s)
        assert (ctx["active"], ctx["term_version"]) == (False, 1)
        assert _my_ctx(s, {"support_link_entity_id": 2}) is None
        html = _render_my(ctx)
        assert "Reconhecimento facial" in html and "&lt;b&gt;Linha 2&lt;/b&gt;" in html
        assert 'capture="user"' in html and 'accept="image/*"' in html
        assert "/my-consent/revoke" not in html and "placeholder" not in html
        s.add(FaceConsent(entity_id=1, member_id=2, term_version=1, source="self", granted_by_user_id=20,
                          granted_at=datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc)))
        cfg.consent_term_version = 2
        s.commit()
        ctx = _my_ctx(s)
        assert (ctx["active"], ctx["since"], ctx["consent_version"], ctx["newer_term"]) == (True, "02/07/2026", 1, True)
        html = _render_my(ctx)
        assert "/my-consent/revoke" in html and 'data-appgenesis-confirm="1"' in html
        assert "versão mais recente" in html
        assert ctx["mode"] == "full"
        cfg.consent_term_text = "  "
        s.commit()
        assert _my_ctx(s)["mode"] == "revoke"
    template = (Path(__file__).resolve().parents[1] / "templates/new_user.html").read_text(encoding="utf-8")
    assert '{% include "partials/attendance/meu_perfil_consentimento.html" %}' in template


def test_partials_form_controls_have_accessible_names():
    from html.parser import HTMLParser

    class Controls(HTMLParser):
        def __init__(self):
            super().__init__()
            self.depth, self.ids_for, self.unnamed = 0, set(), []

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "label":
                self.depth += 1
                if a.get("for"):
                    self.ids_for.add(a["for"])
            elif tag in ("input", "select", "textarea") and a.get("type") != "hidden":
                assert "placeholder" not in a, a
                if not (self.depth or a.get("aria-label") or a.get("aria-labelledby")):
                    self.unnamed.append((tag, a))

        def handle_endtag(self, tag):
            if tag == "label":
                self.depth -= 1

    root = Path(__file__).resolve().parents[1] / "templates/partials/attendance"
    for partial in sorted(root.glob("*.html")):
        parser = Controls()
        parser.feed(partial.read_text(encoding="utf-8"))
        missing = [c for c in parser.unnamed if c[1].get("id") not in parser.ids_for]
        assert missing == [], (partial.name, missing)
