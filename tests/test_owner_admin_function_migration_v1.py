"""Migracao owneradmin01: cria a funcao "Administrador (Owner)" e atribui-a aos Owners."""

import importlib.util
import json
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

MIGRATION_PATH = Path(__file__).resolve().parents[1] / "migrations/versions/owneradmin01_create_owner_admin_function.py"


def _load_migration():
    spec = importlib.util.spec_from_file_location("owneradmin01", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _setup(conn, *, with_admin_menu=True):
    conn.execute(sa.text("CREATE TABLE entities (id INTEGER PRIMARY KEY, entity_number INTEGER)"))
    conn.execute(sa.text("CREATE TABLE users (id INTEGER PRIMARY KEY, member_id INTEGER, system_type TEXT)"))
    conn.execute(sa.text("CREATE TABLE member_entities (id INTEGER PRIMARY KEY, member_id INTEGER, entity_id INTEGER, status TEXT)"))
    conn.execute(sa.text("CREATE TABLE sidebar_menu_settings (menu_key TEXT)"))
    conn.execute(sa.text(
        "CREATE TABLE entity_menu_data (entity_id INTEGER, menu_key TEXT, data_key TEXT, data TEXT,"
        " updated_at TIMESTAMP, PRIMARY KEY (entity_id, menu_key, data_key))"
    ))
    if with_admin_menu:
        conn.execute(sa.text("INSERT INTO sidebar_menu_settings VALUES ('administrativo')"))
    conn.execute(sa.text("INSERT INTO entities VALUES (1, 1000), (2, 1001)"))
    # 10: owner ativo na 1000; 11: owner com vinculo inativo; 12: membro comum; 13: owner na 1001.
    conn.execute(sa.text("INSERT INTO users VALUES (10, 100, 'owner'), (11, 101, 'owner'), (12, 102, 'default'), (13, 103, 'Owner')"))
    conn.execute(sa.text(
        "INSERT INTO member_entities VALUES (1, 100, 1, 'active'), (2, 101, 1, 'inactive'),"
        " (3, 102, 1, 'active'), (4, 103, 2, 'active')"
    ))


def _functions(conn, entity_id):
    raw = conn.execute(sa.text(
        "SELECT data FROM entity_menu_data WHERE entity_id = :e AND menu_key = 'administrativo'"
        " AND data_key = 'authorization_functions'"), {"e": entity_id}).scalar()
    return json.loads(raw) if raw else []


def _run(conn, fn):
    ctx = MigrationContext.configure(conn)
    migration = _load_migration()
    with Operations.context(ctx):
        getattr(migration, fn)()


def test_creates_function_per_owner_entity_with_active_owners_only():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn)
        conn.execute(sa.text(
            "INSERT INTO entity_menu_data VALUES (1, 'administrativo', 'authorization_functions', :d, CURRENT_TIMESTAMP)"
        ), {"d": json.dumps([{"key": "dados_basicos", "base": True, "status": "ativo"}])})
        _run(conn, "upgrade")

        owner_functions = _functions(conn, 1)
        assert [f["key"] for f in owner_functions] == ["dados_basicos", "administrador_owner"]
        admin = owner_functions[1]
        assert admin["all_menus"] is True
        assert admin["user_ids"] == [10]
        assert admin["visibility_scope_mode"] == "owner"
        assert admin["status"] == "ativo"

        other = _functions(conn, 2)
        assert [f["key"] for f in other] == ["administrador_owner"]
        assert other[0]["user_ids"] == [13]


def test_is_idempotent_and_keeps_existing_assignments():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn)
        _run(conn, "upgrade")
        functions = _functions(conn, 1)
        functions[0]["user_ids"] = [10, 99]
        functions[0]["status"] = "inativo"
        conn.execute(sa.text(
            "UPDATE entity_menu_data SET data = :d WHERE entity_id = 1"), {"d": json.dumps(functions)})
        _run(conn, "upgrade")
        again = _functions(conn, 1)
        assert len(again) == 1
        assert again[0]["user_ids"] == [10, 99]
        assert again[0]["status"] == "ativo"


def test_skips_without_administrativo_menu():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn, with_admin_menu=False)
        _run(conn, "upgrade")
        assert _functions(conn, 1) == []


def test_downgrade_removes_only_the_owner_admin_function():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn)
        conn.execute(sa.text(
            "INSERT INTO entity_menu_data VALUES (1, 'administrativo', 'authorization_functions', :d, CURRENT_TIMESTAMP)"
        ), {"d": json.dumps([{"key": "dados_basicos", "base": True}])})
        _run(conn, "upgrade")
        _run(conn, "downgrade")
        assert [f["key"] for f in _functions(conn, 1)] == ["dados_basicos"]
        assert _functions(conn, 2) == []


def test_service_matches_migration_and_reports_entities():
    from appgenesis.services.owner_admin_function import ensure_owner_admin_function_v1

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn)
        assert ensure_owner_admin_function_v1(conn) == 2
        assert _functions(conn, 1)[0]["user_ids"] == [10]
        assert ensure_owner_admin_function_v1(conn) == 2
        assert len(_functions(conn, 1)) == 1
