from types import SimpleNamespace

from appgenesis.services import entity_menu_template_v1 as tpl


class _Result:
    def __init__(self, value=None, rows=None):
        self._value = value
        self._rows = rows or []

    def scalar(self):
        return self._value

    def first(self):
        return self._rows[0] if self._rows else None

    def mappings(self):
        return self

    def __getattr__(self, name):
        raise AttributeError(name)


class _Session:
    def __init__(self, existing=()):
        self.existing = set(existing)
        self.inserts = []
        self.model_rows = {
            "administrativo": {"menu_label": "Administrativo", "is_active": True, "is_deleted": False, "menu_config": "{}"},
            "sessoes": {"menu_label": "Definições", "is_active": True, "is_deleted": False, "menu_config": "{}"},
        }

    def execute(self, stmt, params=None):
        sql = str(stmt)
        if "SELECT id FROM entities" in sql:
            return _Result(value=7)
        if "SELECT menu_label" in sql:
            row = self.model_rows.get(params["k"])
            return _Result(rows=[row] if row else [])
        if "SELECT 1 FROM sidebar_menu_settings" in sql:
            return _Result(rows=[1] if (params["e"], params["k"]) in self.existing else [])
        if "INSERT INTO sidebar_menu_settings" in sql:
            self.inserts.append(params)
            return _Result()
        raise AssertionError(sql)


def test_copies_template_menus_to_new_entity(monkeypatch):
    monkeypatch.setattr(tpl, "settings", SimpleNamespace(MODEL_ENTITY_NUMBER=1000))
    session = _Session()
    assert tpl.copy_menu_template_to_entity_v1(session, 9) == 2
    assert sorted(p["k"] for p in session.inserts) == ["administrativo", "sessoes"]
    assert all(p["e"] == 9 for p in session.inserts)


def test_never_overwrites_existing_menu_row(monkeypatch):
    monkeypatch.setattr(tpl, "settings", SimpleNamespace(MODEL_ENTITY_NUMBER=1000))
    session = _Session(existing={(9, "administrativo")})
    assert tpl.copy_menu_template_to_entity_v1(session, 9) == 1
    assert [p["k"] for p in session.inserts] == ["sessoes"]


def test_model_entity_itself_is_not_copied(monkeypatch):
    monkeypatch.setattr(tpl, "settings", SimpleNamespace(MODEL_ENTITY_NUMBER=1000))
    session = _Session()
    assert tpl.copy_menu_template_to_entity_v1(session, 7) == 0
    assert session.inserts == []
