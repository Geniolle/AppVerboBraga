from urllib.parse import parse_qs, urlsplit

from appgenesis.routes.profile.handlers.profile_common import _sanitize_users_new_return_url_post_save_v6


def test_guardar_nao_repete_mensagens_do_pedido_anterior():
    url = _sanitize_users_new_return_url_post_save_v6(
        "/users/new?menu=app_reporte&profile_error=Antigo&success=Antigo&entity_error=Antigo",
        {"profile_success": "Novo"},
    )
    query = parse_qs(urlsplit(url).query)
    assert query == {"menu": ["app_reporte"], "profile_success": ["Novo"], "appgenesis_after_save": ["1"]}
