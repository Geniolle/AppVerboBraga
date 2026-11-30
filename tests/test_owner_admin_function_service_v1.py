"""Servico ensure_owner_admin_function_v1: mesma regra da migracao, idempotente, devolve n.o de entidades."""

import sqlalchemy as sa

from appgenesis.services.owner_admin_function import ensure_owner_admin_function_v1
from test_owner_admin_function_migration_v1 import _functions, _setup


def test_creates_assigns_and_is_idempotent():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn)
        assert ensure_owner_admin_function_v1(conn) == 2
        first = (_functions(conn, 1), _functions(conn, 2))
        assert [(f["key"], f["all_menus"], f["user_ids"]) for f in first[0]] == [("administrador_owner", True, [10])]
        assert [f["user_ids"] for f in first[1]] == [[13]]
        # Segunda corrida: nada duplicado, mesmo resultado.
        assert ensure_owner_admin_function_v1(conn) == 2
        assert (_functions(conn, 1), _functions(conn, 2)) == first


def test_adds_missing_owner_without_removing_others():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn)
        ensure_owner_admin_function_v1(conn)
        conn.execute(sa.text("UPDATE member_entities SET status = 'active' WHERE id = 2"))
        ensure_owner_admin_function_v1(conn)
        assert _functions(conn, 1)[0]["user_ids"] == [10, 11]


def test_no_admin_menu_does_nothing():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _setup(conn, with_admin_menu=False)
        assert ensure_owner_admin_function_v1(conn) == 0
        assert _functions(conn, 1) == []
