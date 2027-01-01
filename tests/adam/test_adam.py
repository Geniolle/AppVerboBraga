import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from appgenesis.models import Entity, EntityMenuData, SidebarMenuSetting
from appgenesis.models.department import Department
from appgenesis.domains.adam import catalog, context, dialogue, service, execution


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Entity.__table__.create(engine)
    EntityMenuData.__table__.create(engine)
    SidebarMenuSetting.__table__.create(engine)
    Department.__table__.create(engine)
    from appgenesis.models.entity_scoped import EntityDepartmentMembership
    EntityDepartmentMembership.__table__.create(engine, checkfirst=True)
    from appgenesis.models.supplies import SuppliesDocument
    SuppliesDocument.__table__.create(engine, checkfirst=True)
    with Session(engine) as session:
        session.add_all([Entity(id=10, entity_number=1001, name="Teste A"), Entity(id=20, entity_number=1002, name="Teste B")])
        session.add(SidebarMenuSetting(entity_id=10, menu_key="administrativo", menu_label="Admin", menu_config="{}"))
        session.commit()
        yield session
    engine.dispose()


@pytest.fixture
def actor(monkeypatch):
    dialogue.clear(10, 7)
    monkeypatch.setattr(context, "can_act_on_menu_v1", lambda session, **kwargs: True)
    monkeypatch.setattr(execution, "transport_enabled", lambda: False)
    return context.Context(7, 10, "test@example.invalid", {"administrativo", "sessoes", "adam"}, True, False,
                           {"enabled": True, "execution": True})


def simulate(db, actor, name="Crianças"):
    return service.converse(db, actor, "", "department.create", {"name": name, "description": "Descrição de teste"})


def test_catalog_normalizes_and_rejects_unknown():
    assert catalog.interpret("Quero CRIAR um departamento")[0].key == "department.create"
    assert catalog.interpret("CRIAR departamento")[0].key == "department.create"
    assert catalog.interpret("EXECUTAR SQL") == (None, [])
    assert len(catalog.REGISTRY) == len(catalog.CAPABILITIES)


def test_department_create_is_real_idempotent_and_entity_scoped(db, actor):
    before = simulate(db, actor)
    assert before["state"] == "AGUARDANDO_CONFIRMACAO"
    assert db.query(Department).count() == 0
    db.commit()
    assert service.confirm(db, actor, before["confirmation"])["state"] == "CONCLUIDO"
    db.commit()
    row = db.query(Department).one()
    assert (row.entity_id, row.name, row.is_active) == (10, "Crianças", True)
    assert service.confirm(db, actor, before["confirmation"])["state"] == "BLOQUEADO"
    assert simulate(db, actor)["state"] == "SEM_ALTERACAO"
    actor.entity_id = 20
    assert service.confirm(db, actor, before["confirmation"])["state"] == "BLOQUEADO"
    assert service.converse(db, actor, "", "department.list", {})["evidence"] == []
    assert simulate(db, actor)["state"] == "AGUARDANDO_CONFIRMACAO"


def test_revalidation_and_cancellation(db, actor):
    response = simulate(db, actor)
    db.add(Department(entity_id=10, name="Crianças", is_active=True))
    db.commit()
    assert service.confirm(db, actor, response["confirmation"])["state"] == "BLOQUEADO"
    assert db.query(Department).count() == 1
    response = simulate(db, actor, "Música")
    assert service.confirm(db, actor, response["confirmation"], True)["state"] == "CANCELADO"
    assert service.confirm(db, actor, response["confirmation"])["state"] == "BLOQUEADO"


def test_permission_is_checked_on_confirmation_and_support_denied(db, actor, monkeypatch):
    response = simulate(db, actor)
    actor.settings["execution"] = False
    assert service.confirm(db, actor, response["confirmation"])["state"] == "SEM_PERMISSAO"
    assert db.query(Department).count() == 0
    actor.settings["execution"] = True
    actor.read_only = True
    with pytest.raises(HTTPException) as exc:
        simulate(db, actor)
    assert exc.value.status_code == 403
    actor.read_only = False
    actor.admin = False
    # Sem separador Adam no menu Administrativo (perfil sem essa aba): sem acesso.
    monkeypatch.setattr(context, "hidden_tab_keys_v1", lambda *a, **k: frozenset({"adam"}))
    with pytest.raises(HTTPException):
        simulate(db, actor)


def test_adam_tab_grants_access_without_admin(db, actor, monkeypatch):
    # Perfil com Administrativo e separador Adam visivel concede Exibir ao Adam, sem ser administrador.
    monkeypatch.setattr(context, "hidden_tab_keys_v1", lambda *a, **k: frozenset())
    # Sem a permissao propria do Adam (test_permissao_propria_v1): aqui conta so o separador.
    monkeypatch.setattr(context, "adam_permission_granted_v1", lambda *a: False)
    actor.admin = False
    actor.visible = {"administrativo"}
    assert context.can_use(db, actor) is True
    actor.visible = {"sessoes"}
    assert context.can_use(db, actor) is False


def test_arbitrary_operation_and_params_denied(db, actor):
    with pytest.raises(HTTPException):
        service.converse(db, actor, "SQL", "sql.execute", {})
    with pytest.raises(HTTPException):
        service.converse(db, actor, "", "department.create", {"name":"Música", "description":"Teste", "entity_id":"20"})
    assert service.converse(db, actor, "criar departamento", None, {})["fields"] == ["name", "description"]


def test_department_live_diagnosis(db, actor):
    db.add_all([Department(entity_id=10, name="Crianças", is_active=False),
                Department(entity_id=20, name="Som", is_active=True)])
    db.commit()
    assert service.converse(db, actor, "", "department.diagnose", {"department":"Crianças"})["state"] == "CONFIGURACAO_INCOMPLETA"
    assert service.converse(db, actor, "", "department.diagnose", {"department":"Som"})["state"] == "REFERENCIA_INVALIDA"
    db.query(Department).filter_by(entity_id=10).one().is_active = True
    db.flush()
    assert service.converse(db, actor, "", "department.diagnose", {"department":"Crianças"})["state"] == "VALIDADO"

def test_function_create_uses_official_repository(db, actor, monkeypatch):
    from appgenesis.domains.adam import diagnostics
    monkeypatch.setattr(execution, "profiles", lambda session, context: [("p1", "Reporte Infantil")])
    response = service.converse(db, actor, "", "function.create", {"name":"Infantil", "profile":"Reporte Infantil"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO"
    assert not diagnostics.functions(db, actor)
    assert service.confirm(db, actor, response["confirmation"])["state"] == "CONCLUIDO"
    db.commit()
    rows = diagnostics.functions(db, actor)
    assert len(rows) == 1
    assert rows[0]["label"] == "Infantil"
    assert rows[0]["authorization_profiles"] == ["p1"]
    assert rows[0]["system_profile"] == "default"
    assert not rows[0]["user_ids"]
    assert service.converse(db, actor, "", "function.create", {"name":"Infantil", "profile":"Reporte Infantil"})["state"] == "SEM_ALTERACAO"


def test_preventive_throttles_and_deduplicates(db, actor, monkeypatch):
    actor.settings["preventive"] = True
    monkeypatch.setattr(service, "diagnose", lambda *args: {"state":"INCONCLUSIVO", "message":"Perfil indisponível"})
    assert service.preventive(db, actor)["state"] == "INCONCLUSIVO"
    assert service.preventive(db, actor)["state"] == "SEM_ALTERACAO"
    assert len(service.status(db, actor)["history"]) == 1


def test_adam_postgres_lock_uses_entity_scoped_advisory_lock(actor):
    from types import SimpleNamespace

    class PostgresSession:
        def __init__(self):
            self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def get_bind(self):
            return self.bind

        def execute(self, statement, params):
            self.statement = str(statement)
            self.params = params

    session = PostgresSession()
    service._lock(session, actor)
    assert "pg_advisory_xact_lock" in session.statement
    assert session.params == {"namespace": 1094990157, "entity_id": 10}


def test_settings_are_entity_scoped(db, actor):
    from appgenesis.services.entity_menu_data import get_entity_menu_data
    service.configure(db, actor, {"enabled": True, "execution": False, "preventive": False})
    assert get_entity_menu_data(db, 10, "adam", "settings", {})["enabled"] is True
    assert get_entity_menu_data(db, 20, "adam", "settings", {}) == {}
    actor.admin = False
    with pytest.raises(HTTPException):
        service.configure(db, actor, {"enabled": True})


def test_voice_is_off_by_default_and_reaches_non_administrators(db, actor, monkeypatch):
    monkeypatch.setattr(service, "can_use", lambda *a: True)
    monkeypatch.setattr(service, "describe", lambda *a: [])
    assert service.status(db, actor)["voice"] is False
    actor.settings["voice"] = True
    actor.admin = False
    response = service.status(db, actor)
    assert response["voice"] is True and response["settings"] == {}


@pytest.mark.xfail(strict=True, reason="pendente: funcao criada sem departamento e cargo aplica-se ao proprio ator; obrigar departamento e cargo")
def test_assign_profile_preserves_manual_assignments(db, actor, monkeypatch):
    from appgenesis.domains.adam import diagnostics, function_assignment, configuration_changes
    from appgenesis.admin_subprocesses.repositories.functions_repository import set_user_function_keys_v1
    choices = [("p1", "Reporte Infantil"), ("p2", "Agenda")]
    monkeypatch.setattr(execution, "profiles", lambda *args: choices)
    monkeypatch.setattr(function_assignment, "profiles", lambda *args: choices)
    monkeypatch.setattr(configuration_changes, "profiles", lambda *args: choices)
    response = service.converse(db, actor, "", "function.create", {"name":"Infantil", "profile":"Reporte Infantil"})
    assert service.confirm(db, actor, response["confirmation"])["state"] == "CONCLUIDO"
    row = diagnostics.functions(db, actor)[0]
    assert set_user_function_keys_v1(db, 10, 81, [row["key"]], allowed_keys=[row["key"]])[0]
    db.commit()
    response = service.converse(db, actor, "", "function.assign_profile", {"function":"Infantil","profile":"Agenda"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO", response
    response = service.confirm(db, actor, response["confirmation"])
    assert response["state"] == "CONCLUIDO", response
    row = diagnostics.functions(db, actor)[0]
    assert row["authorization_profiles"] == ["p1", "p2"]
    assert row["user_ids"] == [81]
    response=service.converse(db,actor,"","function.remove_profile",{"function":"Infantil","profile":"Agenda"})
    assert service.confirm(db,actor,response["confirmation"])["state"]=="CONCLUIDO"
    assert diagnostics.functions(db,actor)[0]["authorization_profiles"]==["p1"]
    assert service.converse(db,actor,"","function.remove_profile",{"function":"Infantil","profile":"Agenda"})["state"]=="SEM_ALTERACAO"

def test_department_description_update_retains_other_values(db, actor):
    db.add(Department(entity_id=10, name="Crianças", description="Anterior", is_active=False,
                      dynamic_values='{"custom_outro":"conservar"}'))
    db.commit()
    response = service.converse(db, actor, "", "department.update_description",
                                {"department":"Crianças", "description":"Nova descrição"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO"
    response = service.confirm(db, actor, response["confirmation"])
    assert response["state"] == "CONCLUIDO", response
    db.commit()
    row = db.query(Department).one()
    assert row.description == "Nova descrição" and not row.is_active
    assert "conservar" in row.dynamic_values

def test_create_profile_via_official_repository(db, actor, monkeypatch):
    from appgenesis.domains.adam import profiles as profile_service
    from appgenesis.admin_subprocesses.repositories import auth_profile_repository
    settings = [{"key":"sessoes","label":"Definições","is_active":True,"is_deleted":False,
                 "sidebar_section_key":"sistema", "menu_config":{}, "process_field_options":[],
                 "process_visible_field_rows":[]}]
    monkeypatch.setattr(profile_service, "get_sidebar_menu_settings", lambda *a, **k: settings)
    monkeypatch.setattr(auth_profile_repository, "get_sidebar_menu_settings", lambda *a, **k: settings)
    monkeypatch.setattr(profile_service, "get_user_entity_permissions", lambda *a, **k: {"selected_entity_id":10})
    monkeypatch.setattr(profile_service, "hidden_tab_keys_v1", lambda *args, **kw: frozenset())
    monkeypatch.setattr(profile_service, "object_field_levels_v1", lambda *args, **kw: None)
    monkeypatch.setattr(profile_service, "record_scope_for_menu_v1", lambda *args, **kw: "todos")
    monkeypatch.setattr(profile_service, "resolve_active_session_options_v1", lambda rows: [{"value":"sistema"}])
    monkeypatch.setattr(profile_service, "resolve_active_menu_options_v1", lambda rows: [
        {"value":"sessoes","label":"Definições","section":"sistema"}])
    monkeypatch.setattr(profile_service, "resolve_active_tab_options_v1", lambda rows: [
        {"value":"sessoes:todos","label":"Todos os cabeçalhos","menu":"sessoes"}])
    response = service.converse(db, actor, "", "profile.create", {"name":"Consultar definições próprias",
        "menu":"Definições","tab":"Todos os cabeçalhos"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO", response
    response = service.confirm(db, actor, response["confirmation"])
    assert response["state"] == "CONCLUIDO", response
    rows = profile_service.profile_rows(db, actor)
    assert rows[0]["authorization_level"] == "v2:exibir"
    assert rows[0]["condicao"] == "registo_utilizador"
    plan=service.converse(db,actor,"","profile.set_status",{"profile":"Consultar definições próprias","status":"inativo"})
    assert plan["state"]=="AGUARDANDO_CONFIRMACAO",plan
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    assert profile_service.profile_rows(db,actor)[0]["status"]=="inativo"


def test_assign_user_function_keeps_other_manual_functions(db, actor, monkeypatch):
    from appgenesis.domains.adam import diagnostics, function_assignment
    from appgenesis.admin_subprocesses.repositories.functions_repository import set_user_function_keys_v1, get_user_function_keys_v1
    actor.visible.add("administrativo")
    monkeypatch.setattr(execution, "profiles", lambda *args: [("p1","Reporte")])
    monkeypatch.setattr(function_assignment, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(function_assignment, "_user", lambda *args: ((1, "person@example.invalid", "active", 19, "Pessoa", {}, 81, "default",
                                                                      "person@example.invalid", "active", True), None))
    for name in ("Infantil", "Comunicação"):
        plan = service.converse(db, actor, "", "function.create", {"name":name, "profile":"Reporte"})
        assert service.confirm(db, actor, plan["confirmation"])["state"] == "CONCLUIDO"
    rows = diagnostics.functions(db, actor)
    keys = {r["label"]: r["key"] for r in rows}
    assert set_user_function_keys_v1(db, 10, 81, [keys["Comunicação"]], allowed_keys=[keys["Comunicação"]])[0]
    db.commit()
    plan = service.converse(db, actor, "", "function.assign_user", {"user":"Pessoa","function":"Infantil"})
    assert plan["state"] == "AGUARDANDO_CONFIRMACAO", plan
    response = service.confirm(db, actor, plan["confirmation"])
    assert response["state"] == "CONCLUIDO", response
    assert set(get_user_function_keys_v1(db, 10, 81)) == set(keys.values())
    plan=service.converse(db,actor,"","function.remove_user",{"user":"Pessoa","function":"Infantil"})
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    assert get_user_function_keys_v1(db,10,81)==[keys["Comunicação"]]
    assert service.converse(db,actor,"","function.remove_user",{"user":"Pessoa","function":"Infantil"})["state"]=="SEM_ALTERACAO"


def test_assign_membership_and_confirm_additively(db, actor, monkeypatch):
    from appgenesis.domains.adam import membership
    from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntitySequence
    from appgenesis.services.department_memberships import list_member_departments, replace_member_departments
    EntityDepartmentMembership.__table__.create(db.get_bind(), checkfirst=True)
    EntitySequence.__table__.create(db.get_bind())
    actor.visible.add("membresia")
    db.add_all([Department(entity_id=10, name="Crianças", is_active=True),Department(entity_id=10, name="Louvor", is_active=True)])
    db.flush()
    replace_member_departments(db, entity_id=10, entity_member_id=19, pairs=[("Louvor", "Auxiliar")],
                               actor_entity_member_id=None, can_manage_all=True)
    monkeypatch.setattr(membership, "_simple_edit_rule", lambda *args: ({"max_items":5}, [{},{}]))
    monkeypatch.setattr(membership, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(membership, "_user", lambda *args: ((1, "person@example.invalid", "active", 19, "Pessoa", {}, 81, "default",
                                                            "person@example.invalid", "active", True), None))
    monkeypatch.setattr(membership, "active_role_values", lambda *args: {"lead": ("Líder", "Líder")})
    params = {"user":"Pessoa", "department":"Crianças", "role":"Líder"}
    response = service.converse(db, actor, "", "user.assign_department", params)
    assert response["state"] == "AGUARDANDO_CONFIRMACAO", response
    assert service.confirm(db, actor, response["confirmation"])["state"] == "CONCLUIDO"
    assert list_member_departments(db, entity_id=10, entity_member_id=19) == [("Crianças", "Líder"), ("Louvor", "Auxiliar")]
    assert service.converse(db, actor, "", "user.assign_department", params)["state"] == "SEM_ALTERACAO"
    response=service.converse(db,actor,"","user.remove_department",params)
    assert service.confirm(db,actor,response["confirmation"])["state"]=="CONCLUIDO"
    assert list_member_departments(db,entity_id=10,entity_member_id=19)==[("Louvor","Auxiliar")]
    assert service.converse(db,actor,"","user.remove_department",params)["state"]=="SEM_ALTERACAO"

def test_record_diagnosis_is_scoped_and_uses_actual_rules(actor, monkeypatch):
    from appgenesis.domains.adam import record_diagnostics as diag
    menu = {"key":"membresia", "config":{
        "process_field_options":[{"key":"status","label":"Estado"},{"key":"custom_detail","label":"Detalhe"}],
        "process_visible_fields":["status","custom_detail"], "process_subsequent_fields":[
            {"key":"r1","trigger_field_key":"status","field_key":"custom_detail","operator":"equals",
             "trigger_value":"Ativo","effect":"show"}]}}
    record={"state":"ativo","section_key":"a","created_by_user_id":7,"values":{"status":"Inativo"}}
    monkeypatch.setattr(diag,"record_scope_for_menu_v1",lambda *a, **k:"proprio")
    monkeypatch.setattr(diag,"get_process_record",lambda *a, **k:record)
    monkeypatch.setattr(diag,"hidden_tab_keys_v1",lambda *a, **k:frozenset())
    monkeypatch.setattr(diag,"object_field_levels_v1",lambda *a, **k:{"status":True,"custom_detail":True})
    monkeypatch.setattr(diag,"function_hide_rules_by_menu_v1",lambda *a,**k:{})
    params={"field":"Detalhe","record":"p1"}
    response=diag.diagnose_record_field(None,actor,menu,params)
    assert response["state"]=="CONFIGURACAO_INCOMPLETA", response
    record["created_by_user_id"]=81
    assert diag.diagnose_record_field(None,actor,menu,params)["state"]=="SEM_PERMISSAO"
    record["created_by_user_id"]=7
    monkeypatch.setattr(diag,"object_field_levels_v1",lambda *a,**k:{"custom_detail":True})
    assert diag.diagnose_record_field(None,actor,menu,params)["state"]=="SEM_PERMISSAO"

def test_module_diagnosis_is_entity_scoped(db, actor):
    from appgenesis.models.modules.app_module import AppModule
    from appgenesis.models.modules.entity_module_entitlement import EntityModuleEntitlement
    AppModule.__table__.create(db.get_bind())
    EntityModuleEntitlement.__table__.create(db.get_bind())
    db.add(AppModule(module_key="modulo_teste", module_name="Módulo teste", is_core=False, is_active=True))
    db.add(EntityModuleEntitlement(entity_id=20, module_key="modulo_teste", status="active"))
    db.flush()
    assert service.converse(db,actor,"","module.diagnose",{"module":"Módulo teste"})["state"]=="INDISPONIVEL"
    actor.entity_id=20
    assert service.converse(db,actor,"","module.diagnose",{"module":"Módulo teste"})["state"]=="VALIDADO"


def test_list_diagnosis_uses_manual_options(actor, monkeypatch):
    from appgenesis.domains.adam import configuration_diagnostics as diag, diagnostics
    definition={"key":"custom_cargo","label":"Cargo","field_type":"list",
                "list_source_type":"manual","manual_list_key":"cargos","manual_list_items":["Líder","Auxiliar"]}
    menu={"key":"sessoes","label":"Definições","config":{
        "key":"sessoes","process_field_options":[definition],"additional_fields":[definition]}}
    monkeypatch.setattr(diagnostics,"menu_rows",lambda *a, **k:[menu])
    monkeypatch.setattr(diag,"object_field_levels_v1",lambda *a,**k:None)
    params={"menu":"Definições","field":"Cargo","value":"Líder"}
    response=diag.diagnose_configuration(None,actor,"list.diagnose",params)
    assert response["state"]=="VALIDADO", response
    definition["list_source_type"]="automatic"
    assert diag.diagnose_configuration(None,actor,"list.diagnose",params)["state"]=="INCONCLUSIVO"

def test_capability_catalog_knowledge_only_exposes_permitted(db, actor):
    response=service.converse(db,actor,"","knowledge.explain",{"topic":"autorizações"})
    assert response["state"]=="VALIDADO"
    assert any(c["key"]=="function.create" for c in response["capabilities"])
    actor.settings["execution"]=False
    response=service.converse(db,actor,"","knowledge.explain",{"topic":"autorizações"})
    assert all(not c["writes"] for c in response["capabilities"])


def test_menu_and_session_inventory_uses_authorized_menus(actor, monkeypatch):
    from appgenesis.domains.adam import configuration_diagnostics as diag, diagnostics
    rows=[{"key":"sessoes","label":"Definições","config":{"sidebar_section_key":"sistema","is_list_process":False}}]
    monkeypatch.setattr(diagnostics,"menu_rows",lambda *a,**k:rows)
    monkeypatch.setattr(diag,"get_sidebar_menu_settings",lambda *a,**k:[])
    monkeypatch.setattr(diag,"resolve_active_session_options_v1",lambda *a:[
        {"value":"sistema","label":"Sistema"},{"value":"privado","label":"Privado"}])
    assert diag.diagnose_configuration(None,actor,"menu.list",{})["evidence"]==[{"menu":"Definições","process":False}]
    assert diag.diagnose_configuration(None,actor,"session.list",{})["evidence"]==[{"session":"Sistema"}]


def test_authorization_diagnosis_proves_absence_of_grant(actor, monkeypatch):
    from appgenesis.domains.adam import diagnostics as diag
    menu={"key":"report","label":"Reporte","config":{}}
    monkeypatch.setattr(diag,"_user",lambda *a:((2,"target@example.invalid","active",19,"Pessoa",{},81,"default",
                                               "target@example.invalid","active",True),None))
    monkeypatch.setattr(diag,"_menu",lambda *a:(menu,None))
    monkeypatch.setattr(diag,"list_member_departments",lambda *a,**k:[("Crianças","Líder")])
    monkeypatch.setattr(diag,"resolve_visible_menu_keys_v1",lambda *a:set())
    monkeypatch.setattr(diag,"effective_functions_v1",lambda *a,**k:[])
    monkeypatch.setattr(diag,"functions",lambda *a:[])
    monkeypatch.setattr(diag,"profiles",lambda *a:[])
    monkeypatch.setattr(diag,"resolve_menu_actions_v1",lambda *a,**k:frozenset())
    monkeypatch.setattr(diag,"hidden_tab_keys_v1",lambda *a,**k:frozenset())
    monkeypatch.setattr(diag,"resolve_allowed_menu_keys_v1",lambda *a,**k:set())
    response=diag.diagnose(None,actor,"authorization.diagnose",{"user":"Pessoa","menu":"Reporte"})
    assert response["state"]=="SEM_PERMISSAO"
    assert "não concedem Exibir" in response["message"]
    assert diag.diagnose(None,actor,"user.diagnose",{"user":"Pessoa"})["state"]=="VALIDADO"
    monkeypatch.setattr(diag,"resolve_visible_menu_keys_v1",lambda *a:{"sessoes","secret"})
    monkeypatch.setattr(diag,"resolve_menu_actions_map_v1",lambda *a,**k:{"sessoes":{"exibir"},"secret":{"exibir"}})
    monkeypatch.setattr(diag,"menu_rows",lambda *a:[{"key":"sessoes","label":"Definições"}])
    response=diag.diagnose(None,actor,"authorization.list",{"user":"Pessoa"})
    assert response["evidence"][-1] == {"menus":[{"menu":"Definições","actions":["exibir"]}]}


def _leader_diagnosis_setup(monkeypatch, *, full_scope, led, target_departments):
    from appgenesis.domains.adam import diagnostics as diag
    menu={"key":"report","label":"Reporte","config":{}}
    monkeypatch.setattr(diag,"_actor_member_id",lambda *a:3)
    monkeypatch.setattr(diag,"led_department_ids",lambda *a,**k:set(led))
    monkeypatch.setattr(diag,"_member_department_ids",lambda *a:set(target_departments))
    monkeypatch.setattr(diag,"_user",lambda *a:((2,"target@example.invalid","active",19,"Pessoa",{},81,"default",
                                               "target@example.invalid","active",True),None))
    monkeypatch.setattr(diag,"_menu",lambda *a:(menu,None))
    monkeypatch.setattr(diag,"list_member_departments",lambda *a,**k:[("Crianças","Líder")])
    monkeypatch.setattr(diag,"resolve_visible_menu_keys_v1",lambda *a:{"report"})
    monkeypatch.setattr(diag,"effective_functions_v1",lambda *a,**k:[])
    monkeypatch.setattr(diag,"functions",lambda *a:[])
    monkeypatch.setattr(diag,"profiles",lambda *a:[])
    monkeypatch.setattr(diag,"resolve_menu_actions_v1",lambda *a,**k:frozenset({"exibir","criar","editar","eliminar"}))
    monkeypatch.setattr(diag,"hidden_tab_keys_v1",lambda *a,**k:frozenset())
    return diag


def test_leader_diagnoses_only_people_in_led_departments(actor, monkeypatch):
    from appgenesis.domains.adam import context
    leader = context.Context(7, 10, "lider@example.invalid", {"report"}, False, False, {"enabled": True})
    diag = _leader_diagnosis_setup(monkeypatch, full_scope=False, led={5}, target_departments={5})
    assert diag.diagnose(None, leader, "authorization.diagnose", {"user": "Pessoa", "menu": "Reporte"})["state"] == "VALIDADO"
    assert diag.diagnose(None, leader, "user.diagnose", {"user": "Pessoa"})["state"] == "SEM_PERMISSAO"
    diag = _leader_diagnosis_setup(monkeypatch, full_scope=False, led={5}, target_departments={6})
    response = diag.diagnose(None, leader, "authorization.diagnose", {"user": "Pessoa", "menu": "Reporte"})
    assert response["state"] == "SEM_PERMISSAO"
    assert "departamentos que lidera" in response["message"]


def test_diagnosis_message_names_missing_actions(actor, monkeypatch):
    from appgenesis.domains.adam import context
    leader = context.Context(7, 10, "lider@example.invalid", {"report"}, False, False, {"enabled": True})
    diag = _leader_diagnosis_setup(monkeypatch, full_scope=False, led={5}, target_departments={5})
    monkeypatch.setattr(diag, "resolve_menu_actions_v1", lambda *a, **k: frozenset({"exibir", "criar", "editar"}))
    response = diag.diagnose(None, leader, "authorization.diagnose", {"user": "Pessoa", "menu": "Reporte"})
    assert response["message"] == "Sem permissão de eliminar neste menu."
    assert response["state"] == "SEM_PERMISSAO"
    monkeypatch.setattr(diag, "resolve_menu_actions_v1", lambda *a, **k: frozenset({"exibir", "criar", "editar", "eliminar"}))
    response = diag.diagnose(None, leader, "authorization.diagnose", {"user": "Pessoa", "menu": "Reporte"})
    assert response["message"] == "Todas as ações padrão estão concedidas neste menu."


def test_collaborator_list_for_diagnosis_is_limited_to_led_departments(monkeypatch):
    from appgenesis.domains.adam import diagnostics as diag
    monkeypatch.setattr(diag, "_actor_member_id", lambda *a: 3)
    monkeypatch.setattr(diag, "led_department_ids", lambda *a, **k: {5})

    class Rows:
        def __init__(self, values): self.values = values
        def all(self): return self.values

    class FakeSession:
        def scalars(self, stmt): return Rows([11, 12])

    from appgenesis.domains.adam import context
    leader = context.Context(7, 10, "lider@example.invalid", set(), False, False, {"enabled": True})
    assert diag.diagnosis_member_ids(FakeSession(), leader) == {11, 12}
    admin = context.Context(7, 10, "admin@example.invalid", set(), True, False, {"enabled": True})
    assert diag.diagnosis_member_ids(FakeSession(), admin) is None


def test_non_leader_non_admin_cannot_diagnose_others(actor, monkeypatch):
    from appgenesis.domains.adam import context
    member = context.Context(7, 10, "membro@example.invalid", {"report"}, False, False, {"enabled": True})
    diag = _leader_diagnosis_setup(monkeypatch, full_scope=False, led=set(), target_departments={5})
    response = diag.diagnose(None, member, "authorization.diagnose", {"user": "Pessoa", "menu": "Reporte"})
    assert response["state"] == "SEM_PERMISSAO"
    assert "escopo administrativo completo" in response["message"]


def test_rate_limit_does_not_execute(db, actor):
    for _ in range(60):
        assert service.converse(db,actor,"","department.list",{})["state"]=="VALIDADO"
    assert simulate(db,actor)["state"]=="BLOQUEADO"
    assert db.query(Department).count()==0

def test_ambiguous_reference_does_not_choose_first():
    from appgenesis.domains.adam.diagnostics import _pick
    rows=[{"label":"Maria ( #1)"},{"label":"Maria ( #2)"}]
    picked, error=_pick(rows,"Maria",option_field="user")
    assert picked is None and error["state"]=="INCONCLUSIVO"
    assert len(error["options"])==2 and error["option_field"]=="user"

def test_department_state_and_function_binding_use_official_repository(db,actor,monkeypatch):
    import json
    from appgenesis.domains.adam import diagnostics, configuration_changes, authorization_safety
    monkeypatch.setattr(authorization_safety,"effective_functions_v1",lambda session,rows,**k:[r for r in rows if k["user_id"] in r.get("user_ids",[])])
    from appgenesis.admin_subprocesses.repositories.functions_repository import set_user_function_keys_v1
    dept=Department(entity_id=10,name="Crianças",description="Conservar",is_active=False,dynamic_values='{"custom_outro":"x"}')
    db.add(dept)
    db.add(SidebarMenuSetting(entity_id=10,menu_key="membresia",menu_label="Contactos",menu_config=json.dumps({
        "process_quantity_fields":[{"key":"departamento_cargo","repeated_field_keys":["a","b"]}],
        "additional_fields":[{"key":"b","field_type":"list","manual_list_key":"funcao","manual_list_items":["Líder","Auxiliar"]}]
    })))
    db.commit()
    plan=service.converse(db,actor,"","department.set_status",{"department":"Crianças","status":"Ativo"})
    assert plan["state"]=="AGUARDANDO_CONFIRMACAO",plan
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    assert dept.is_active and dept.description=="Conservar" and "custom_outro" in dept.dynamic_values
    choices=[("p1","Reporte")]
    monkeypatch.setattr(execution,"profiles",lambda *a:choices)
    monkeypatch.setattr(configuration_changes,"profiles",lambda *a:choices)
    plan=service.converse(db,actor,"","function.create",{"name":"Infantil","profile":"Reporte"})
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    row=diagnostics.functions(db,actor)[0]
    assert set_user_function_keys_v1(db,10,81,[row["key"]],allowed_keys=[row["key"]])[0]
    db.commit()
    plan=service.converse(db,actor,"","function.bind_department_role",{"function":"Infantil","department":"Crianças","role":"Líder"})
    assert plan["state"]=="AGUARDANDO_CONFIRMACAO",plan
    response=service.confirm(db,actor,plan["confirmation"])
    assert response["state"]=="CONCLUIDO",response
    row=diagnostics.functions(db,actor)[0]
    assert row["department_id"]==str(dept.id) and row["role_label"]=="Líder"
    assert row["user_ids"]==[81]
    plan=service.converse(db,actor,"","function.clear_binding",{"function":"Infantil"})
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    row=diagnostics.functions(db,actor)[0]
    assert not row["department_id"] and not row["role_id"] and row["user_ids"]==[81]
    plan=service.converse(db,actor,"","function.set_status",{"function":"Infantil","status":"Inativo"})
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    assert diagnostics.functions(db,actor)[0]["status"]=="inativo"


def test_transport_requests_are_own_and_local(db,actor,monkeypatch):
    from appgenesis.models.support import SupportTicketCounter
    from appgenesis.models.transport import TransportRequest,TransportCurrentRequest
    from appgenesis.domains.adam import transports as adam_transport
    from appgenesis.services.transport_requests import get_current_request
    for table in (SupportTicketCounter.__table__,TransportRequest.__table__,TransportCurrentRequest.__table__):
        table.create(db.get_bind())
    monkeypatch.setenv("APP_ENVIRONMENT","staging")
    monkeypatch.setattr(adam_transport,"can_use_transports_v1",lambda *a:True)
    actor.actor={"id":7,"full_name":"Admin","login_email":"admin@example.invalid"}
    for desc in ("Primeira","Segunda"):
        plan=service.converse(db,actor,"","transport.create",{"description":desc})
        assert plan["state"]=="AGUARDANDO_CONFIRMACAO",plan
        assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    rows=service.converse(db,actor,"","transport.list",{})["evidence"]
    first=next(r for r in rows if r["description"]=="Primeira")
    plan=service.converse(db,actor,"","transport.select",{"request":first["request"]})
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    assert get_current_request(db,user_id=7,entity_id=10).description=="Primeira"
    actor.entity_id=20
    assert service.converse(db,actor,"","transport.list",{})["evidence"]==[]
    assert service.converse(db,actor,"","transport.select",{"request":first["request"]})["state"]=="INCONCLUSIVO"


def test_adam_state_never_enters_transport_snapshots_or_imports(db):
    import json
    from appgenesis.services.entity_menu_data import set_entity_menu_data
    from appgenesis.services import transport_requests,transport_imports
    set_entity_menu_data(db,10,"adam","actor_7",{"plan":"private-plan"})
    set_entity_menu_data(db,10,"adam","settings",{"enabled":True})
    set_entity_menu_data(db,10,"administrativo","tracked_test",{"value":True})
    snapshot=transport_requests.take_config_snapshot(db)
    keys=set(snapshot["entity_menu_data"])
    assert (10,"administrativo","tracked_test") in keys
    assert all(key[1]!="adam" for key in keys)
    item={"object_type":"menu_data","object_key":"administrativo/tracked_test","owner_entity_number":1001,
          "payload":{"rows":[{"menu_key":"adam","data_key":"actor_7","data":"private-plan"}]}}
    plan=transport_imports._plan(db,{"objects":[item]},user_entity_number=1001,is_owner_admin=True,is_entity_admin=True)
    assert not plan[0]["can_apply"] and not plan[0]["rows"]
    body={"format":transport_imports.TRANSPORT_FILE_FORMAT_V1,"environment":"staging","objects":[item]}
    raw=json.dumps({**body,"sha256":transport_imports._sha256(body)}).encode()
    with pytest.raises(transport_requests.TransportError,match="Adam"):
        transport_imports.parse_transport_file(raw)

def test_actor_cannot_expand_own_function(db,actor,monkeypatch):
    from appgenesis.domains.adam import diagnostics, configuration_changes, function_assignment
    from appgenesis.admin_subprocesses.repositories.functions_repository import set_user_function_keys_v1
    choices=[("p1","Reporte"),("p2","Agenda")]
    for module in (execution,configuration_changes,function_assignment):
        monkeypatch.setattr(module,"profiles",lambda *a:choices)
    plan=service.converse(db,actor,"","function.create",{"name":"Própria","profile":"Reporte"})
    assert service.confirm(db,actor,plan["confirmation"])["state"]=="CONCLUIDO"
    row=diagnostics.functions(db,actor)[0]
    assert set_user_function_keys_v1(db,10,actor.user_id,[row["key"]],allowed_keys=[row["key"]])[0]
    db.commit()
    assert service.converse(db,actor,"","function.assign_profile",{"function":"Própria","profile":"Agenda"})["state"]=="SEM_PERMISSAO"
    assert service.converse(db,actor,"","function.set_status",{"function":"Própria","status":"inativo"})["state"]=="SEM_PERMISSAO"
    assert diagnostics.functions(db,actor)[0]["authorization_profiles"]==["p1"]

def test_owner_menu_creation_and_manual_lists_are_transactional(db, actor, monkeypatch):
    from appgenesis.domains.adam import menu_configuration as menus
    from appgenesis.menu_settings import get_sidebar_menu_settings
    from appgenesis.services.process_settings.normalizers import _parse_menu_config
    db.get(Entity, 10).profile_scope = "owner"
    db.commit()
    monkeypatch.setattr(menus, "get_user_entity_permissions", lambda *args: {"can_manage_tenant_structure":True})
    get_sidebar_menu_settings(db, active_entity_id=10)
    db.commit()
    response = service.converse(db, actor, "", "menu.create", {"name":"Adam Teste"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO"
    assert db.query(SidebarMenuSetting).filter_by(menu_key="adam_teste").count() == 0
    assert service.confirm(db, actor, response["confirmation"])["state"] == "CONCLUIDO"
    db.commit()
    actor.visible.add("adam_teste")
    response = service.converse(db, actor, "", "list.create_manual",
                                {"menu":"adam_teste", "name":"Turnos", "value":"Manha"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO"
    assert service.confirm(db, actor, response["confirmation"])["state"] == "CONCLUIDO"
    db.commit()
    response = service.converse(db, actor, "", "list.add_option",
                                {"menu":"adam_teste", "list":"Turnos", "value":"Tarde"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO"
    assert service.confirm(db, actor, response["confirmation"])["state"] == "CONCLUIDO"
    db.commit()
    row = db.query(SidebarMenuSetting).filter_by(menu_key="adam_teste").one()
    assert row.entity_id == 10
    assert _parse_menu_config(row.menu_config)["process_lists"][0]["items"] == ["Manha", "Tarde"]
    assert service.converse(db, actor, "", "list.add_option",
                            {"menu":"adam_teste", "list":"Turnos", "value":"Tarde"})["state"] == "SEM_ALTERACAO"
    from appgenesis.models import EntityMember
    from appgenesis.models.process_record import ProcessRecord
    EntityMember.__table__.create(db.get_bind())
    ProcessRecord.__table__.create(db.get_bind())
    for name in ("Estado", "Observacao"):
        planned = service.converse(db, actor, "", "field.create_text", {"menu":"adam_teste", "name":name})
        assert planned["state"] == "AGUARDANDO_CONFIRMACAO", planned
        saved = service.confirm(db, actor, planned["confirmation"])
        assert saved["state"] == "CONCLUIDO", saved
        db.commit()
    planned = service.converse(db, actor, "", "condition.create_readonly",
                               {"menu":"adam_teste", "trigger":"Estado", "field":"Observacao", "value":"Fechado"})
    assert planned["state"] == "AGUARDANDO_CONFIRMACAO", planned
    saved = service.confirm(db, actor, planned["confirmation"])
    assert saved["state"] == "CONCLUIDO", saved
    db.commit()
    config = _parse_menu_config(db.query(SidebarMenuSetting).filter_by(menu_key="adam_teste").one().menu_config)
    assert set(config["process_visible_fields"]) == {"custom_estado", "custom_observacao"}
    assert config["subsequent_fields"][0]["effect"] == "readonly"
    assert config["process_lists"][0]["items"] == ["Manha", "Tarde"]
    from appgenesis.services.process_settings.hidden_data_purge import PurgePlan
    monkeypatch.setattr(menus, "purge_hidden_process_data", lambda *args, **kwargs: PurgePlan(record_keys={1:["custom_antigo"]}))
    planned = service.converse(db, actor, "", "field.create_text", {"menu":"adam_teste", "name":"Sem perda"})
    assert planned["state"] == "AGUARDANDO_CONFIRMACAO"
    assert service.confirm(db, actor, planned["confirmation"])["state"] == "BLOQUEADO"
    db.commit()
    assert _parse_menu_config(db.query(SidebarMenuSetting).filter_by(menu_key="adam_teste").one().menu_config) == config
    actor.entity_id = 20
    with pytest.raises(HTTPException):
        service.converse(db, actor, "", "list.add_option",
                         {"menu":"adam_teste", "list":"Turnos", "value":"Noite"})


def test_adam_cannot_reactivate_existing_menu(db, actor, monkeypatch):
    from appgenesis.domains.adam import menu_configuration as menus
    db.get(Entity, 10).profile_scope = "owner"
    db.add(SidebarMenuSetting(entity_id=20, menu_key="reservado", menu_label="Reservado", is_deleted=True))
    db.commit()
    monkeypatch.setattr(menus, "get_user_entity_permissions", lambda *args: {"can_manage_tenant_structure":True})
    assert service.converse(db, actor, "", "menu.create", {"name":"Reservado"})["state"] == "BLOQUEADO"


def test_contactos_com_campos_subsequentes_continua_gravavel_pelo_adam(monkeypatch):
    from appgenesis.domains.adam import membership
    rule = {"key": "departamento_cargo", "mode": "multiply", "repeated_field_keys": ["dep", "car"]}
    menu = {"key": "membresia", "menu_config": {"process_quantity_fields": [rule]},
            "process_field_options": [{"key": "dep"}, {"key": "car"}],
            "process_subsequent_fields": [{"trigger": "x"}]}
    monkeypatch.setattr(membership, "menu_rows", lambda *a, **k: [{"key": "membresia", "config": menu}])
    monkeypatch.setattr(membership, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    assert membership._simple_edit_rule(None, type("C", (), {"entity_id": 1, "user_id": 1})())[0] is rule


def test_contactos_com_regra_so_leitura_continua_recusada_pelo_adam(monkeypatch):
    from appgenesis.domains.adam import membership
    rule = {"key": "departamento_cargo", "mode": "multiply", "repeated_field_keys": ["dep", "car"], "read_only_fields": ["dep"]}
    menu = {"key": "membresia", "menu_config": {"process_quantity_fields": [rule]},
            "process_field_options": [{"key": "dep"}, {"key": "car"}]}
    monkeypatch.setattr(membership, "menu_rows", lambda *a, **k: [{"key": "membresia", "config": menu}])
    monkeypatch.setattr(membership, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    assert membership._simple_edit_rule(None, type("C", (), {"entity_id": 1, "user_id": 1})()) is None


def test_contactos_com_mais_campos_repetidos_e_so_leitura_no_extra_continua_gravavel(monkeypatch):
    from appgenesis.domains.adam import membership
    rule = {"key": "departamento_cargo", "mode": "multiply", "repeated_field_keys": ["dep", "car", "disp", "lig"],
            "read_only_fields": ["disp", "lig"]}
    menu = {"key": "membresia", "menu_config": {"process_quantity_fields": [rule]}, "process_field_options": []}
    monkeypatch.setattr(membership, "menu_rows", lambda *a, **k: [{"key": "membresia", "config": menu}])
    monkeypatch.setattr(membership, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    assert membership._simple_edit_rule(None, type("C", (), {"entity_id": 1, "user_id": 1})())[0] is rule


def test_department_update_and_delete_through_adam(db, actor):
    from appgenesis.models.entity_scoped import EntityDepartmentMembership
    EntityDepartmentMembership.__table__.create(db.get_bind(), checkfirst=True)
    from appgenesis.models.department import DepartmentMembership
    DepartmentMembership.__table__.create(db.get_bind())
    db.add(Department(entity_id=10, name="Crianças", description="Anterior", is_active=False, dynamic_values='{"custom_outro":"conservar"}'))
    db.add(Department(entity_id=10, name="Louvor", description="", is_active=True, dynamic_values='{}'))
    db.commit()
    response = service.converse(db, actor, "", "department.update_description",
                                {"department":"Crianças", "description":"Nova"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO", response
    response = service.confirm(db, actor, response["confirmation"])
    assert response["state"] == "CONCLUIDO", response
    db.commit()
    row = db.query(Department).filter_by(entity_id=10, name="Crianças").one()
    assert row.description == "Nova" and not row.is_active and "conservar" in row.dynamic_values
    # ativo não pode ser eliminado
    active = service.converse(db, actor, "", "department.delete", {"department":"Louvor"})
    assert active["state"] == "BLOQUEADO"
    # inativo sem vínculos elimina
    response = service.converse(db, actor, "", "department.delete", {"department":"Crianças"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO", response
    response = service.confirm(db, actor, response["confirmation"])
    assert response["state"] == "CONCLUIDO", response
    db.commit()
    assert db.query(Department).filter_by(entity_id=10, name="Crianças").count() == 0


def test_department_memberships_lists_active_links_and_marks_blocked_delete(db, actor):
    from appgenesis.models import EntityMember
    from appgenesis.models.entity_scoped import EntityDepartmentMembership
    EntityMember.__table__.create(db.get_bind())
    EntityDepartmentMembership.__table__.create(db.get_bind(), checkfirst=True)
    dept = Department(entity_id=10, name="Louvor", description="", is_active=False, dynamic_values='{}')
    db.add(dept)
    db.flush()
    db.add(EntityMember(id=1, entity_id=10, full_name="Ana Silva", deleted_at=None, legacy_member_id=1))
    db.add(EntityDepartmentMembership(entity_id=10, id=1, entity_member_id=1, department_id=dept.id,
                                      role_name="Líder", is_active=True))
    db.commit()
    response = service.converse(db, actor, "", "department.memberships", {"department": "Louvor"})
    assert response["state"] == "VALIDADO", response
    assert response["evidence"] == [{"member": "Ana Silva", "role": "Líder"}]
    blocked = service.converse(db, actor, "", "department.delete", {"department": "Louvor"})
    assert blocked["state"] == "BLOQUEADO"
    assert "Retire primeiro os vínculos" in blocked["message"]
    assert blocked["evidence"] == [{"department": "Louvor"}]


def test_department_delete_removes_inactive_history_but_blocks_active_links(db, actor):
    from appgenesis.models import EntityMember
    from appgenesis.models.entity_scoped import EntityDepartmentMembership
    from appgenesis.models.department import DepartmentMembership
    EntityMember.__table__.create(db.get_bind(), checkfirst=True)
    EntityDepartmentMembership.__table__.create(db.get_bind(), checkfirst=True)
    DepartmentMembership.__table__.create(db.get_bind(), checkfirst=True)
    dept = Department(entity_id=10, name="Teste Histórico", description="", is_active=False, dynamic_values='{}')
    db.add(dept)
    db.flush()
    db.add(EntityMember(id=1, entity_id=10, full_name="Ana Silva", deleted_at=None, legacy_member_id=1))
    db.add(EntityMember(id=2, entity_id=10, full_name="Bruno Lima", deleted_at=None, legacy_member_id=2))
    db.add(EntityDepartmentMembership(entity_id=10, id=1, entity_member_id=1, department_id=dept.id,
                                      role_name="Líder", is_active=False))
    db.commit()
    # só histórico inativo: não bloqueia e avisa quantos vínculos saem
    response = service.converse(db, actor, "", "department.delete", {"department": "Teste Histórico"})
    assert response["state"] == "AGUARDANDO_CONFIRMACAO", response
    assert "1 vínculos inativos" in response["message"]
    response = service.confirm(db, actor, response["confirmation"])
    assert response["state"] == "CONCLUIDO", response
    db.commit()
    assert db.query(Department).filter_by(entity_id=10, name="Teste Histórico").count() == 0
    assert db.query(EntityDepartmentMembership).filter_by(entity_id=10, id=1).count() == 0


def test_corpus_frases_identificam_a_capacidade_esperada():
    import json
    from pathlib import Path

    casos = json.loads((Path(__file__).parent / "data" / "frases.json").read_text(encoding="utf-8"))
    assert len(casos) >= 150
    falhas = []
    for caso in casos:
        escolhida, opcoes = catalog.interpret(caso["frase"])
        esperado = caso["capacidade"]
        if esperado is None:
            if escolhida is not None:
                falhas.append((caso["frase"], escolhida.key, "esperava sem escolha"))
        elif escolhida is None or escolhida.key != esperado:
            falhas.append((caso["frase"], escolhida and escolhida.key, esperado))
        if len(opcoes) > catalog.MAX_OPTIONS:
            falhas.append((caso["frase"], "mais de 3 opções"))
    assert not falhas, falhas


def test_escrita_sem_verbo_de_acao_nao_e_escolhida():
    escolhida, opcoes = catalog.interpret("departamento Música")
    assert escolhida is None
    assert all(not item.writes or item.key for item in opcoes)


def test_conversa_pede_e_junta_os_campos_em_falta(db, actor):
    first = service.converse(db, actor, "Crie um departamento", None, {})
    assert (first["capability"], first["fields"]) == ("department.create", ["name", "description"])
    second = service.converse(db, actor, "Música", None, {})
    assert (second["capability"], second["fields"]) == ("department.create", ["description"])
    third = service.converse(db, actor, "Equipa de louvor", None, {})
    # Escrita: nunca grava sem confirmação, e a conversa termina aqui.
    assert third["state"] == "AGUARDANDO_CONFIRMACAO"
    assert db.query(Department).count() == 0
    assert dialogue.get(10, 7) is None


def test_conversa_cancela_e_muda_de_assunto(db, actor):
    service.converse(db, actor, "Crie um departamento", None, {})
    assert service.converse(db, actor, "Cancelar", None, {})["state"] == "CANCELADO"
    assert dialogue.get(10, 7) is None
    service.converse(db, actor, "Crie um departamento", None, {})
    assert service.converse(db, actor, "Liste os departamentos", None, {})["evidence"] == []
    assert dialogue.get(10, 7) is None


def test_frase_sem_escolha_mostra_so_as_opcoes_provaveis(db, actor):
    response = service.converse(db, actor, "Nova função Leitor", None, {})
    assert response["state"] == "INCONCLUSIVO"
    assert [item["key"] for item in response["capabilities"]] == ["function.create"]


def test_frase_de_acao_sem_permissao_e_recusada(db, actor, monkeypatch):
    monkeypatch.setattr(service, "permitted", lambda session, ctx, capability: not capability.writes)
    assert service.converse(db, actor, "Crie um departamento", None, {})["state"] == "SEM_PERMISSAO"
