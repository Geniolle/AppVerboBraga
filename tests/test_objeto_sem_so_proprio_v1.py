from pathlib import Path

from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
    normalize_auth_profile_object_tokens_v1,
)
from appgenesis.routes.profile.handlers.auth_profile import compose_objeto_tokens_v1

ROOT = Path(__file__).resolve().parents[1]


def test_composer_guarda_apenas_visualizar_e_alterar():
    assert compose_objeto_tokens_v1(view=["m.a", "m.b"], edit=["m.a"]) == "m.a,m.b:v"


def test_normaliza_tokens_legados_sem_perder_niveis_de_acesso():
    assert normalize_auth_profile_object_tokens_v1(
        "v2:m.a:c,m.b:p,m.c:v,m.d:v,m.d,m.e:c"
    ) == "m.a,m.b,m.c:v,m.d,m.e"


def test_popup_nao_renderiza_coluna_ou_campos_legados():
    macro = (ROOT / "templates/macros/admin_subprocess.html").read_text(encoding="utf-8")
    assert 'data-object-view' in macro and 'data-object-edit' in macro
    assert "Só no próprio" not in macro
    assert "data-object-own" not in macro
    assert "auth_profile_objeto_proprio" not in macro
    assert "auth_profile_objeto_outros" not in macro


def test_condicao_de_registo_proprio_continua_separada_do_objeto():
    source = (ROOT / "appgenesis/services/access_filter.py").read_text(encoding="utf-8")
    assert "def record_scope_for_menu_v1(" in source
    assert '"registo_utilizador"' in source
