# Campos "Criado por" / "Criado em": calculados do registo, so para quem os tem no Objeto.
from pathlib import Path

from appgenesis.services import access_filter as af
from appgenesis.services import system_fields as sf
from appgenesis.services.process_settings.normalizers import _normalize_additional_field_type

FIELDS = [
    {"key": "custom_titulo", "field_type": "text"},
    {"key": "custom_criado_por", "field_type": "createdby", "is_required": True},
    {"key": "custom_criado_em", "field_type": "createdat"},
]


def _apply(monkeypatch, granted):
    monkeypatch.setattr(sf, "granted_object_fields_v1", lambda *a, **k: set(granted))
    monkeypatch.setattr(sf, "_creator_label", lambda session, entity_id, user_id: "7 - Ana")
    setting = {"key": "agenda", "process_field_options": [dict(item) for item in FIELDS]}
    row = {"created_at": "2026-07-01T11:30:00+00:00", "created_by_user_id": 9, "values": {"custom_titulo": "x"}}
    sf.apply_system_fields_v1(None, [setting], {"agenda": [row]}, entity_id=1, user_id=2)
    return setting, row["values"]


def test_tipos_sao_aceites_na_configuracao():
    assert _normalize_additional_field_type("createdby") == "createdby"
    assert _normalize_additional_field_type("createdat") == "createdat"


def test_com_o_campo_no_objeto_ve_o_valor_so_de_leitura(monkeypatch):
    setting, values = _apply(monkeypatch, {"custom_criado_por", "custom_criado_em"})
    assert values["custom_criado_por"] == "7 - Ana"
    assert values["custom_criado_em"] == "01/07/2026 12:30"  # hora de Lisboa (verao)
    item = setting["process_field_options"][1]
    assert item["field_type"] == "text" and item["object_readonly"] and not item["is_required"]
    assert setting["_objeto_full"]["process_field_options"] == FIELDS  # configuracao intacta
    js = (Path(__file__).resolve().parents[1] / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert "copyRowWithoutSystemValuesV2(row), layoutConfig" in js  # a copia nao leva o criador


def test_sem_atribuicao_o_campo_e_o_valor_nao_vao_para_o_browser(monkeypatch):
    setting, values = _apply(monkeypatch, set())
    assert [item["key"] for item in setting["process_field_options"]] == ["custom_titulo"]
    assert values == {"custom_titulo": "x"}


def test_atribuido_so_o_que_esta_escrito_no_objeto(monkeypatch):
    class _Session:
        def execute(self, *a, **k):
            class _Result:
                def scalar_one_or_none(self):
                    return ""

                def scalar(self):
                    return 1000

            return _Result()

    rows = [
        {"key": "audit", "status": "ativo", "authorization_level": "v2:exibir", "objeto": "agenda.a:v,outro.b"},
        {"key": "sem_objeto", "status": "ativo", "authorization_level": "v2:exibir", "objeto": ""},
        {"key": "nao_atribuido", "status": "ativo", "authorization_level": "v2:exibir", "objeto": "agenda.c"},
    ]

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return rows

    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Repo)
    # Mesmo quem ve todos os menus so ve o que esta atribuido.
    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (True, False, {"audit", "sem_objeto"}))
    assert af.granted_object_fields_v1(_Session(), entity_id=1, user_id=2, menu_key="agenda") == {"a"}
