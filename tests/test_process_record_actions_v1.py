"""E2: motivos que impedem uma ação num registo (regras puras)."""
from appgenesis.services.process_record_actions import record_action_reasons_v1


def _base(**over):
    args = dict(
        action="eliminar", menu_key="app_reporte", menu_visible=True,
        granted_actions={"exibir", "editar", "criar", "eliminar"}, record_scope="todos",
        record_owner_id=5, user_id=5, record_state="inativo", section_key="custom_reporte",
        hidden_tabs=set(),
    )
    args.update(over)
    return args


def _codes(reasons):
    return [r.code for r in reasons]


def test_sem_motivos_quando_permitido():
    assert record_action_reasons_v1(**_base()) == []


def test_eliminar_registo_ativo_recusa_com_motivo():
    assert _codes(record_action_reasons_v1(**_base(record_state="ativo"))) == ["REGISTO_ATIVO"]


def test_sem_permissao_de_eliminar_no_menu():
    reasons = record_action_reasons_v1(**_base(granted_actions={"exibir", "editar"}))
    assert _codes(reasons) == ["ACAO_NAO_CONCEDIDA"]
    assert reasons[0].source == {"menu": "app_reporte", "acao": "eliminar"}


def test_dois_motivos_ao_mesmo_tempo():
    reasons = record_action_reasons_v1(**_base(
        granted_actions={"exibir"}, record_state="ativo"))
    assert _codes(reasons) == ["ACAO_NAO_CONCEDIDA", "REGISTO_ATIVO"]


def test_registo_de_outro_com_perfil_proprio():
    reasons = record_action_reasons_v1(**_base(record_scope="proprio", record_owner_id=9, user_id=5))
    assert _codes(reasons) == ["REGISTO_DE_OUTRO"]


def test_registo_proprio_com_perfil_proprio_permitido():
    assert record_action_reasons_v1(**_base(record_scope="proprio", record_owner_id=5, user_id=5)) == []


def test_sem_perfil_com_exibir_devolve_sem_permissao():
    assert _codes(record_action_reasons_v1(**_base(record_scope=""))) == ["SEM_PERMISSAO"]


def test_menu_nao_visivel_e_aba_oculta():
    reasons = record_action_reasons_v1(**_base(menu_visible=False, hidden_tabs={"custom_reporte"}))
    assert _codes(reasons) == ["MENU_NAO_VISIVEL", "ABA_OCULTA"]


def test_editar_nao_depende_de_estado_inativo():
    assert record_action_reasons_v1(**_base(action="editar", record_state="ativo")) == []


def test_mensagem_do_motivo():
    reasons = record_action_reasons_v1(**_base(record_state="ativo"))
    assert reasons[0].message == "Só se eliminam registos inativos."
