"""Foto de perfil na app: o perfil devolve o URL e há rotas de envio e remoção.

Regras: a mesma foto do site (save_profile_photo_upload), gravada na pessoa e espelhada na entidade.
"""

from appgenesis.routes import mobile_routes
from appgenesis.services.mobile_sessions import MobileActor


def _actor() -> MobileActor:
    return MobileActor(
        session_id="s1",
        user_id=1,
        login_email="ana@example.pt",
        full_name="Ana",
        entity_id=1,
        entity_name="Um",
        entity_logo_url="",
        entity_user_id=7,
    )


def test_perfil_sem_foto_devolve_url_vazio():
    profile = mobile_routes._profile(_actor())
    assert profile["user"]["photo_url"] == ""


def test_perfil_devolve_url_da_foto_do_site():
    url = "/static/profile_photos/profile_abc.png"
    profile = mobile_routes._profile(_actor(), url)
    assert profile["user"]["photo_url"] == url


def test_rotas_de_foto_existem():
    paths = {(route.path, tuple(sorted(route.methods))) for route in mobile_routes.router.routes if hasattr(route, "methods")}
    assert any(path.endswith("/me/photo") and "POST" in methods for path, methods in paths)
    assert any(path.endswith("/me/photo") and "DELETE" in methods for path, methods in paths)
