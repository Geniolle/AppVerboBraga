"""Lista de Menu mostra so os menus criados pela entidade atual (Default da 1000 ficam so no menu lateral)."""

import sqlalchemy as sa
from unittest.mock import patch

from appgenesis.admin_subprocesses.repositories.menu_repository import MenuAdminRepository


def _session():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE entities (id INTEGER PRIMARY KEY, entity_number INTEGER)"))
        conn.execute(sa.text("CREATE TABLE sidebar_menu_settings (id INTEGER PRIMARY KEY, entity_id INTEGER, menu_key TEXT, is_deleted BOOLEAN)"))
        conn.execute(sa.text("INSERT INTO entities VALUES (1, 1001), (2, 1000)"))
        conn.execute(sa.text("INSERT INTO sidebar_menu_settings VALUES (1, 2, 'sistema', 0), (2, 2, 'home', 0), (3, 1, 'ensaio', 0)"))
    return sa.orm.Session(engine)


RAW = [{"key": "home", "is_active": True}, {"key": "sistema", "is_active": True}, {"key": "ensaio", "is_active": True}]


def test_legado_list_has_only_its_own_menus():
    with patch("appgenesis.menu_settings.get_sidebar_menu_settings", return_value=RAW):
        rows = MenuAdminRepository(None).list_rows(_session(), context={"entity_number": 1001})
    assert [r["key"] for r in rows] == ["ensaio"]


def test_owner_list_has_default_menus_only():
    with patch("appgenesis.menu_settings.get_sidebar_menu_settings", return_value=RAW):
        rows = MenuAdminRepository(None).list_rows(_session(), context={"entity_number": 1000})
    assert sorted(r["key"] for r in rows) == ["home", "sistema"]
