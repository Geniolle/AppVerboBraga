"""A3: o Adam explica um processo com a configuração real, só com o que a pessoa vê no ecrã."""
import pytest

from appgenesis.domains.adam import context, diagnostics, process_guide, service
from appgenesis.domains.adam.catalog import interpret
from appgenesis.services import page
import test_conversation_a1
import test_scope_v1

church = test_scope_v1.church
talk = test_conversation_a1.talk


def _field(key, label, kind="text", required=False, **extra):
    return {"key": key, "label": label, "field_type": kind, "is_required": required, **extra}


def _setting(**extra):
    fields = [
        _field("aba_aula", "Aula", "header"), _field("aba_fim", "Incidentes", "header"),
        _field("data", "Data", "date", True), _field("sala", "Sala", "list", True), _field("notas", "Notas"),
        _field("incidente", "Houve incidente", "flag"), _field("resolucao", "Resolução", "text", True),
        _field("segredo", "Avaliação interna", "text", True), _field("autor", "Criado por", "createdby"),
        _field("crianca", "Criança", "text"),
    ]
    tabs = {"data": "aba_aula", "sala": "aba_aula", "notas": "aba_aula", "autor": "aba_aula", "crianca": "aba_aula",
            "incidente": "aba_fim", "resolucao": "aba_fim", "segredo": "aba_fim"}
    return {
        "key": "reporte", "label": "Reporte Infantil", "menu_config": {}, "is_list_process": True,
        "uses_record_history": True, "process_record_create_title": "Criar Reporte",
        "process_field_options": fields,
        "process_visible_field_rows": [{"field_key": key, "header_key": tab} for key, tab in tabs.items()],
        "process_subsequent_fields": [{"key": "r1", "trigger_field": "incidente", "field_key": "resolucao",
                                       "operator": "equals", "trigger_value": "1", "effect": "show"}],
        "process_quantity_fields": [{"key": "m1", "mode": "multiply", "header_key": "aba_aula", "repeated_field_keys": ["crianca"]}],
        **extra,
    }


@pytest.fixture
def ask(talk, monkeypatch):
    """Conversa com o filtro oficial da página; só as permissões de cada pessoa são simuladas."""
    state = {"setting": _setting(), "levels": None, "hidden": frozenset(), "rules": {}, "scope": "todos",
             "actions": {"exibir", "criar", "editar", "eliminar"}}
    monkeypatch.setattr(diagnostics, "menu_rows", lambda session, ctx: [
        {"key": item["key"], "label": item["label"], "config": item} for item in [state["setting"]] if item["key"] in ctx.visible])
    monkeypatch.setattr(page, "object_field_levels_v1",
                        lambda *a, menu_key, **k: state["levels"] if menu_key == state["setting"]["key"] else None)
    monkeypatch.setattr(page, "function_hide_rules_by_menu_v1", lambda *a, **k: state["rules"])
    monkeypatch.setattr(page, "resolve_allowed_menu_keys_v1", lambda *a, **k: None)
    for module in (page, process_guide):
        monkeypatch.setattr(module, "hidden_tab_keys_v1", lambda *a, **k: state["hidden"])
    monkeypatch.setattr(process_guide, "can_act_on_menu_v1", lambda *a, action, **k: action in state["actions"])
    monkeypatch.setattr(process_guide, "record_scope_for_menu_v1", lambda *a, **k: state["scope"])

    def run(message="Como faço para lançar um reporte?", ctx=None, **changes):
        state.update(changes)
        return talk(ctx or talk.member, message)

    return run


def test_steps_use_the_real_configuration(ask):
    out = ask()
    assert out["state"] == "VALIDADO"
    assert "«+» (Criar Reporte)" in out["message"] and "Reporte Infantil" in out["message"]
    assert out["evidence"][0] == {"tab": "Aula", "required": ["Data", "Sala"], "optional": ["Notas"],
                                  "repeated": ["Criança"], "automatic": ["Criado por"]}
    assert out["evidence"][1] == {"tab": "Incidentes",
                                  "required": ["Resolução (só aparece com Houve incidente igual a Sim)", "Avaliação interna"],
                                  "optional": ["Houve incidente"]}
    assert {"remove": "Só se eliminam registos inativos."} in out["evidence"]


def test_field_outside_the_profile_is_never_named(ask):
    levels = {"data": True, "sala": False, "resolucao": True}
    out = ask(levels=levels)
    text = str(out)
    assert not any(name in text for name in ("Avaliação interna", "Notas", "Houve incidente", "Criança"))
    assert out["evidence"][0] == {"tab": "Aula", "required": ["Data"], "view_only": ["Sala"]}
    # O acionador não é visível: a condição não o revela.
    assert out["evidence"][1]["required"] == ["Resolução (consoante outros dados)"]


def test_hidden_tab_is_never_named(ask):
    text = str(ask(hidden=frozenset({"aba_fim"})))
    assert "Incidentes" not in text and "Resolução" not in text and "Aula" in text


def test_function_rule_that_hides_a_field_is_explained(ask):
    rule = {"key": "fn", "trigger_field": "sala", "field_key": "notas", "operator": "equals", "trigger_value": "Bebés", "effect": "hide"}
    out = ask(rules={"reporte": [rule]})
    assert out["evidence"][0]["optional"] == ["Notas (não aparece com Sala igual a Bebés)"]
    rule = {**rule, "trigger_value": "17"}
    assert ask(rules={"reporte": [rule]})["evidence"][0]["optional"] == ["Notas (consoante Sala)"]


def test_without_create_permission_shows_no_form(ask):
    out = ask(actions={"exibir", "editar"}, scope="proprio")
    assert out["state"] == "SEM_PERMISSAO"
    assert out["message"] == "Não pode criar registos em Reporte Infantil. Pode exibir, editar."
    assert out["evidence"] == [{"change": "Na lista, use a ação Editar do registo. Só nos registos que criou."}]
    assert ask(actions=set())["evidence"] == []


def test_action_turned_off_in_every_tab_is_not_offered(ask):
    off = {"list_actions_off": {"aba_aula": ["eliminar", "editar"], "aba_fim": ["eliminar"]}}
    evidence = ask(setting=_setting(menu_config=off))["evidence"]
    assert any("change" in item for item in evidence) and not any("remove" in item for item in evidence)


def test_menu_out_of_reach_answers_like_a_menu_that_does_not_exist(ask, talk):
    talk.member.visible.discard("reporte")
    known = ask()
    unknown = ask("Como faço para lançar uma fatura?")
    assert known == unknown
    assert "Reporte Infantil" not in str(known)
    assert ask("reporte")["state"] == "SEM_PERMISSAO"


def test_contacts_never_promises_to_create_people(ask):
    out = ask("Como faço para criar um registo em Contactos?", setting=_setting(key="membresia", label="Contactos"))
    assert "entram por conta ou convite" in out["message"]
    assert not any("remove" in item or "tab" in item for item in out["evidence"])


def test_application_screens_list_only_the_allowed_tabs(ask, talk, monkeypatch):
    setting = _setting(key="administrativo", label="Administrativo")
    setting["process_additional_fields"] = [_field("custom_utilizador", "Utilizador", "header"), _field("custom_adam", "Adam", "header")]
    monkeypatch.setattr(process_guide, "administrativo_allowed_tabs_v1", lambda *a, **k: frozenset({"adam"}))
    monkeypatch.setattr(service, "can_use", lambda *a: True)
    monkeypatch.setattr(context, "can_use", lambda *a: True)
    out = ask("Como posso usar o Administrativo?", setting=setting)
    assert out["evidence"] == [{"tabs": ["Adam"]}]


def test_guide_never_changes_the_configuration(ask):
    setting = _setting()
    ask(setting=setting, levels={"data": True}, hidden=frozenset({"aba_fim"}))
    assert setting == _setting()


def test_how_does_a_process_work_goes_to_the_process(ask):
    assert "«+» (Criar Reporte)" in ask("Como funciona o Reporte Infantil?")["message"]
    assert ask("Como funciona isto?")["capability"] == "knowledge.explain"


@pytest.mark.parametrize("message,key", [
    ("Como faço para criar um departamento?", "department.create"),
    ("Como faço para eliminar um departamento?", "department.delete"),
    ("Como faço para lançar um reporte?", "process.guide"),
    ("Como registo uma ausência?", "process.guide"),
    ("Como preencho a Agenda?", "process.guide"),
    ("Não consigo criar um reporte, como faço?", "menu.check_visibility"),
])
def test_a_concrete_request_wins_over_the_guide(message, key):
    assert interpret(message)[0].key == key


def test_role_is_not_asked_when_the_person_has_only_one(talk, monkeypatch):
    calls = []

    def prepare(session, ctx, key, params):
        calls.append(params)
        return {"state": "AGUARDANDO_CONFIRMACAO", "message": "Confirme", "evidence": [], "payload": {}, "fingerprint": "x"}

    monkeypatch.setattr(service, "prepare", prepare)
    out = talk(talk.admin, "Retirar Ana Dentro do departamento Crianças")
    assert out["state"] == "AGUARDANDO_CONFIRMACAO" and out["confirmation"]
    assert calls == [{"user": "#2", "department": "Crianças", "role": "Colaborador"}]


def test_role_is_asked_when_there_are_several_or_none(talk, church, monkeypatch):
    from appgenesis.models.entity_scoped import EntityDepartmentMembership
    church.db.add(EntityDepartmentMembership(entity_id=10, id=999, entity_member_id=2, department_id=1, role_name="Líder", is_active=True))
    church.db.commit()
    monkeypatch.setattr(service, "prepare", lambda *a: pytest.fail("ainda falta o cargo"))
    assert talk(talk.admin, "Retirar Ana Dentro do departamento Crianças")["fields"] == ["role"]
    assert talk(talk.admin, "Retirar Ana Fora do departamento Crianças")["fields"] == ["role"]


@pytest.mark.parametrize("message", ["Como funciona o Reporte Financeiro?", "Como faço para lançar um Reporte Financeiro?"])
def test_guide_never_explains_another_process(ask, message):
    out = ask(message)
    assert out["message"].startswith("Não encontrei exatamente esse nome.") and out["options"] == ["Reporte Infantil"]
    assert not out["evidence"]
