"""Modulo na funcao administrativa (ver docs/specs/perfil-modulo-v1.md).

A funcao com Modulo preenchido so da acesso se o modulo estiver ativo na entidade. Essa verificacao e a
primeira: a funcao inativa sai antes de se ler o perfil de autorizacao. So o Owner, na entidade 1000,
escolhe o Modulo; a lista vem de app_modules.
"""

from dataclasses import dataclass

from appgenesis.admin_subprocesses.registry import (
    AUTHORIZATION_PROFILE_TECHNICAL_FIELDS,
    FUNCTIONS_ADMIN_CONFIG,
    FUNCTIONS_ADMIN_TECHNICAL_FIELDS,
)
from appgenesis.admin_subprocesses.repositories import functions_repository as funcoes
from appgenesis.services import access_filter
from appgenesis.services import entity_module_toggles as toggles
from appgenesis.services.auth_profile_entity_scope import build_auth_profile_config_for_context_v1


def test_funcao_sem_modulo_fica_sempre_ativa(monkeypatch):
    monkeypatch.setattr(access_filter, "module_active_v1", lambda *a: False)
    funcao = {"key": "dados_basicos", "module_key": ""}
    assert access_filter._functions_with_active_module_v1(None, [funcao], entity_id=1001) == [funcao]


def test_funcao_com_modulo_inativo_sai_antes_dos_perfis(monkeypatch):
    chamadas = []

    def ativo(session, entity_id, key):
        chamadas.append((entity_id, key))
        return (entity_id, key) == (1000, "livraria")

    monkeypatch.setattr(access_filter, "module_active_v1", ativo)
    livraria = {"key": "livraria_admin", "module_key": "livraria"}
    # Na 1001 a Livraria esta inativa: a funcao sai e o modulo so e consultado uma vez.
    assert access_filter._functions_with_active_module_v1(None, [livraria, livraria], entity_id=1001) == []
    assert chamadas == [(1001, "livraria")]
    assert access_filter._functions_with_active_module_v1(None, [livraria], entity_id=1000) == [livraria]


def test_modulo_da_funcao_e_validado_contra_app_modules(monkeypatch):
    monkeypatch.setattr(funcoes, "list_configurable_modules_v1", lambda session: [("livraria", "Livraria")])
    owner = {"pode_gerir_modulos": True}
    assert funcoes._module_key_from_payload_v1(None, {"module_key": "livraria"}, owner) == "livraria"
    assert funcoes._module_key_from_payload_v1(None, {"module_key": ""}, owner) == ""
    assert funcoes._module_key_from_payload_v1(None, {"module_key": "fantasma"}, owner) is False


def test_so_owner_na_1000_altera_o_modulo_da_funcao():
    # Sem permissao: pedir um modulo e recusado; sem o campo no payload, nao mexe no que esta gravado.
    assert funcoes._module_key_from_payload_v1(None, {"module_key": "livraria"}, {"pode_gerir_modulos": False}) is False
    assert funcoes._module_key_from_payload_v1(None, {"label": "x"}, {"pode_gerir_modulos": False}) is None


def test_campo_modulo_e_o_primeiro_da_funcao_e_some_fora_da_1000():
    assert FUNCTIONS_ADMIN_TECHNICAL_FIELDS[0].key == "module_key"

    @dataclass(frozen=True)
    class Config:
        fields: tuple

    base = Config(fields=FUNCTIONS_ADMIN_TECHNICAL_FIELDS)
    fora = build_auth_profile_config_for_context_v1(base, {}, module_options=None)
    assert "module_key" not in [field.key for field in fora.fields]
    owner = build_auth_profile_config_for_context_v1(base, {}, module_options=[("", "—"), ("livraria", "Livraria")])
    campo = next(field for field in owner.fields if field.key == "module_key")
    assert campo.options == (("", "—"), ("livraria", "Livraria"))


def test_perfil_deixou_de_ter_modulo():
    assert "module_key" not in [field.key for field in AUTHORIZATION_PROFILE_TECHNICAL_FIELDS]


def test_lista_do_modulo_vem_da_configuracao(monkeypatch):
    class Modulo:
        def __init__(self, key, name):
            self.module_key, self.module_name = key, name

    monkeypatch.setattr(
        toggles, "_modulos_configuraveis_v1", lambda session: [Modulo("livraria", "Livraria"), Modulo("cantina", "Cantina")]
    )
    assert toggles.list_configurable_modules_v1(None) == [("livraria", "Livraria"), ("cantina", "Cantina")]


def test_lista_nao_mostra_funcao_com_modulo_inativo_na_entidade(monkeypatch):
    itens = [
        {"key": "livraria_admin", "label": "Livraria (Admin)", "module_key": "livraria", "status": "ativo"},
        {"key": "dados_basicos", "label": "Dados Básicos", "module_key": "", "status": "ativo"},
    ]
    monkeypatch.setattr(funcoes, "_load_functions", lambda session, context: ({}, [dict(i) for i in itens]))
    monkeypatch.setattr(funcoes, "_add_organization_labels_v1", lambda session, context, rows: None)
    monkeypatch.setattr(funcoes, "module_active_v1", lambda session, entity_id, key: entity_id == 1000)
    na_1001 = funcoes.FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(None, {"entity_id": 1001})
    assert [row["key"] for row in na_1001] == ["dados_basicos"]
    na_1000 = funcoes.FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(None, {"entity_id": 1000})
    assert [row["key"] for row in na_1000] == ["livraria_admin", "dados_basicos"]
