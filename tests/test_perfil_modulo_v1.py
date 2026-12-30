"""Perfil de autorizacao com Modulo (docs/specs/perfil-modulo-v1.md).

Perfil sem modulo aparece sempre. Perfil com modulo so aparece na entidade que o tem ativo.
So o Owner, com a entidade 1000 como contexto, liga e desliga processos adicionais.
"""

from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
    AUTH_PROFILE_MODULE_KEY,
    AUTH_PROFILE_TECHNICAL_KEY,
    AuthorizationProfileAdminRepository,
)
from appgenesis.services import entity_module_toggles as toggles


def test_perfil_sem_modulo_fica_visivel_sem_consultar_ativacao(monkeypatch):
    chamadas = []
    monkeypatch.setattr(toggles, "_tem_acesso_v1", lambda *a: chamadas.append(a) or False)
    assert toggles.module_active_v1(None, 1001, "") is True
    assert toggles.module_active_v1(None, 1001, None) is True
    assert chamadas == []


def test_perfil_com_modulo_so_visivel_se_entidade_tem_ativo(monkeypatch):
    monkeypatch.setattr(toggles, "_tem_acesso_v1", lambda session, entity_id, key: (entity_id, key) == (1001, "livraria"))
    assert toggles.module_active_v1(None, 1001, "livraria") is True
    assert toggles.module_active_v1(None, 1000, "livraria") is False
    assert toggles.module_active_v1(None, None, "livraria") is False


def test_so_owner_na_entidade_1000_gere_modulos(monkeypatch):
    monkeypatch.setattr(toggles, "owner_entity_id_v1", lambda session: 1000)
    assert toggles.pode_gerir_modulos_v1(None, 1000, True) is True
    # Owner noutra entidade ativa nao liga nem desliga processos.
    assert toggles.pode_gerir_modulos_v1(None, 1001, True) is False
    # Admin que nao e owner nunca liga, mesmo na 1000.
    assert toggles.pode_gerir_modulos_v1(None, 1000, False) is False
    assert toggles.pode_gerir_modulos_v1(None, None, True) is False


def test_modulo_fica_guardado_e_lido_na_linha_do_perfil():
    repo = AuthorizationProfileAdminRepository.__new__(AuthorizationProfileAdminRepository)
    records = [
        {
            "record_id": "r1",
            "created_at": "",
            "section_key": "custom_perfil_header",
            "values": {
                "custom_nome_do_perfil": "Vendedor da Livraria",
                AUTH_PROFILE_TECHNICAL_KEY: "vendedor_da_livraria",
                AUTH_PROFILE_MODULE_KEY: "livraria",
            },
        },
        {
            "record_id": "r2",
            "created_at": "",
            "section_key": "custom_perfil_header",
            "values": {"custom_nome_do_perfil": "Dados Básicos", AUTH_PROFILE_TECHNICAL_KEY: "dados_basicos"},
        },
    ]
    rows = repo._build_rows(records, default_scope_mode="all", default_scope_label="Default")
    by_key = {row["key"]: row for row in rows}
    assert by_key["vendedor_da_livraria"]["module_key"] == "livraria"
    assert by_key["dados_basicos"]["module_key"] == ""


def test_lista_do_campo_modulo_vem_da_configuracao_nao_do_codigo(monkeypatch):
    class Modulo:
        def __init__(self, key, name):
            self.module_key, self.module_name = key, name

    monkeypatch.setattr(
        toggles,
        "_modulos_configuraveis_v1",
        lambda session: [Modulo("livraria", "Livraria"), Modulo("cantina", "Cantina")],
    )
    assert toggles.list_configurable_modules_v1(None) == [("livraria", "Livraria"), ("cantina", "Cantina")]


def test_perfil_atribuido_ao_modulo_so_aparece_onde_o_modulo_esta_ativo(monkeypatch):
    # Atribuir o perfil ao modulo: o perfil com module_key so fica visivel na entidade com o modulo ativo.
    from appgenesis.admin_subprocesses.repositories import auth_profile_repository as repo_module

    ativos = {(1001, "livraria")}
    monkeypatch.setattr(toggles, "_tem_acesso_v1", lambda session, entity_id, key: (entity_id, key) in ativos)
    monkeypatch.setattr(repo_module, "resolve_entity_id_for_auth_profiles_v1", lambda session, ctx: ctx["selected_entity_id"])

    com_modulo = {"key": "vendedor_da_livraria", "module_key": "livraria"}
    sem_modulo = {"key": "dados_basicos", "module_key": ""}

    def visiveis(entity_id):
        ctx = {"selected_entity_id": entity_id}
        return [row["key"] for row in (com_modulo, sem_modulo) if repo_module._modulo_visivel_v1(None, ctx, row)]

    assert visiveis(1001) == ["vendedor_da_livraria", "dados_basicos"]
    assert visiveis(1002) == ["dados_basicos"]


def test_campo_modulo_so_aparece_na_entidade_owner():
    from dataclasses import dataclass

    from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_TECHNICAL_FIELDS
    from appgenesis.services.auth_profile_entity_scope import build_auth_profile_config_for_context_v1

    @dataclass(frozen=True)
    class Config:
        fields: tuple

    base = Config(fields=AUTHORIZATION_PROFILE_TECHNICAL_FIELDS)
    # Fora da entidade 1000: sem lista (module_options=None), o campo sai do formulario.
    fora = build_auth_profile_config_for_context_v1(base, {}, module_options=None)
    assert "module_key" not in [field.key for field in fora.fields]
    # Owner 1000: campo presente, com a opcao vazia primeiro e os modulos adicionais depois.
    owner = build_auth_profile_config_for_context_v1(
        base, {}, module_options=[("", "—"), ("livraria", "Livraria")]
    )
    campo = next(field for field in owner.fields if field.key == "module_key")
    assert campo.options == (("", "—"), ("livraria", "Livraria"))
