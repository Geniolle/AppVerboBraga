import json

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from appgenesis.models import SidebarMenuSetting
from appgenesis.services import access_filter as access


def test_access_tracks_current_memberships_without_writing_manual_grants(monkeypatch):
    functions = [
        dict(key="base", base=True),
        dict(key="manual", user_ids=[7]),
        dict(key="leader", department_id="1", role_id="lead"),
        dict(key="both", department_id="1", role_id="lead", user_ids=[7]),
        dict(key="any", department_id="1", role_id=access.ALL_ROLES_VALUE),
        dict(key="second", department_id="2", role_id="helper"),
        dict(key="incomplete", department_id="1"),
        dict(key="owner", department_id="1", role_id="lead", all_menus=True),
        dict(key="admin", department_id="1", role_id="lead", system_profile="legado"),
        dict(key="all", department_id="1", role_id="lead"),
        dict(key="off", department_id="1", role_id="lead", status="inativo"),
    ]
    for row in functions:
        row.setdefault("status", "ativo")
        row.setdefault("system_profile", "default")
        row["label"] = row["key"]
        row["authorization_profiles"] = [access.ALL_PROFILES_VALUE if row["key"] == "all" else row["key"]]
    monkeypatch.setattr(access.FunctionsAdminRepository, "list_rows", lambda *a, **k: functions)
    with Session(create_engine("sqlite://")) as session:
        SidebarMenuSetting.__table__.create(session.get_bind())
        menu = SidebarMenuSetting(id=1, entity_id=10, menu_key="membresia", menu_label="Contactos")

        def set_roles(names):
            menu.menu_config = json.dumps({
                "process_quantity_fields": [{"key": "departamento_cargo", "repeated_field_keys": ["dep", "role"]}],
                "additional_fields": [{"key": "role", "field_type": "list", "manual_list_key": "funcao",
                                       "manual_list_items": names}],
            })
            session.add(menu)
            session.flush()

        set_roles(["Líder", "Auxiliar"])
        ids = {label: key for key, (_, label) in access.active_role_values(session, 10).items()}
        for row in functions:
            if row.get("role_id") in ("lead", "helper"):
                row["role_id"] = ids["Líder" if row["role_id"] == "lead" else "Auxiliar"]

        def run(sql):
            session.execute(text(sql))

        run("create table entities(id, entity_number)")
        run("insert into entities values (10,1001), (11,1000)")
        run("create table users(id, member_id, account_status)")
        run("create table entity_members(entity_id, id, legacy_member_id, deleted_at, profile_custom_fields JSON)")
        run("create table departments(entity_id, id, is_active)")
        run("create table entity_department_memberships(entity_id, entity_member_id, department_id, role_name, is_active)")
        run("insert into users values (7, 81, 'active'), (8, 82, 'active')")
        run("insert into entity_members values (10, 5, 81, null, '{}'), (11, 5, 82, null, '{}')")
        run("insert into departments values (10, 1, 1), (10, 2, 1), (11, 1, 1)")
        run("insert into entity_department_memberships values (10,5,1,'Líder',1),(10,5,2,'Auxiliar',1),(11,5,1,'Líder',1)")

        def profiles(entity=10, user=7):
            menus, all_profiles, keys = access._user_functions_v1(
                session, entity_id=entity, user_id=user, user_system_type="default"
            )
            assert not menus and not all_profiles
            return keys

        fixed = {"base", "manual", "both"}
        # "incomplete" (so departamento 1) vale para todos os cargos desse departamento.
        assert profiles() == fixed | {"leader", "any", "second", "incomplete"}
        assert access.automatic_user_functions_v1(session, 10, 7) == [
            ("base", "base", "Atribuída automaticamente"),
            ("leader", "leader", "Por departamento e cargo"),
            ("any", "any", "Por departamento e cargo"),
            ("second", "second", "Por departamento e cargo"),
            ("incomplete", "incomplete", "Por departamento e cargo"),
        ]
        run("update users set account_status='blocked' where id=7")
        assert profiles() == fixed
        run("update users set account_status='active' where id=7")
        # Sem numero de entidade fixo: o isolamento vem do entity_id do vinculo.
        assert profiles(11) == fixed
        # "manual" sem departamento nem cargo vale para todos do sistema.
        assert profiles(user=8) == {"base", "manual"}
        assert profiles(user=None) == {"base"}
        run("update entity_department_memberships set role_name='Auxiliar' where department_id=1")
        assert profiles() == fixed | {"any", "second", "incomplete"}
        run("update entity_department_memberships set department_id=2, role_name='Líder' where department_id=1")
        assert profiles() == fixed | {"second"}
        run("update departments set is_active=0 where id=2")
        assert profiles() == fixed
        run("update departments set is_active=1")
        run("update entity_department_memberships set is_active=0")
        assert profiles() == fixed
        run("update entity_department_memberships set is_active=1")
        set_roles([])
        assert profiles() == fixed
        set_roles(["Auxiliar"])
        assert profiles() == fixed | {"second"}
        run("""update entity_members set profile_custom_fields='{"contactos__estado":"inativo"}' """)
        assert profiles() == fixed
        assert "user_ids" not in functions[2]
