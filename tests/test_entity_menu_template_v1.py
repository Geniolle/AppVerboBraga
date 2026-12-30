import json
from types import SimpleNamespace

from appgenesis.services import entity_menu_template_v1 as tpl

OWNER_VISIBILITY = {"visibility_scopes": ["owner"]}
DEFAULT_VISIBILITY = {"visibility_scopes": ["owner", "legado"]}


def _cfg(visibility, **extra):
    return json.dumps({**visibility, **extra}, ensure_ascii=False)


class _Result:
    def __init__(self, rows=None, value=None):
        self._rows = rows or []
        self._value = value

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)

    def scalar(self):
        return self._value

    def scalars(self):
        return self

    def __getattr__(self, name):
        raise AttributeError(name)


class _Session:
    """Entidade modelo = 1000 (id 7). Entidades: 7, 9 (existente), 11 (existente)."""

    def __init__(self, target_rows=None):
        self.target_rows = dict(target_rows or {})  # (entity_id, menu_key) -> menu_config str
        self.inserts = []
        self.updates = []
        self.model = {
            "administrativo": _cfg(DEFAULT_VISIBILITY, sidebar_sections=[
                {"key": "sistema", "label": "Sistema", **DEFAULT_VISIBILITY},
                {"key": "geral", "label": "Geral", **DEFAULT_VISIBILITY},
                {"key": "tesouraria", "label": "Tesouraria", **OWNER_VISIBILITY},
            ]),
            "sessoes": _cfg(DEFAULT_VISIBILITY),
            "minhas_escalas": _cfg(DEFAULT_VISIBILITY),
            "meu_perfil": _cfg(OWNER_VISIBILITY),
            "livraria_pos": _cfg(OWNER_VISIBILITY),
        }

    def execute(self, stmt, params=None):
        sql = str(stmt)
        if "SELECT id FROM entities WHERE entity_number" in sql:
            return _Result(value=7)
        if "SELECT id FROM entities WHERE id <>" in sql:
            return _Result(rows=[9, 11])
        if "is_active = TRUE" in sql:
            rows = [
                {"menu_key": k, "menu_label": k, "is_active": True, "is_deleted": False, "menu_config": c}
                for k, c in self.model.items()
            ]
            return _Result(rows=rows)
        if "menu_key = :k" in sql and sql.startswith("SELECT menu_config"):
            config = self.target_rows.get((params["e"], params["k"]))
            return _Result(rows=[{"menu_config": config}] if config is not None else [])
        if sql.startswith("INSERT INTO sidebar_menu_settings"):
            self.inserts.append(params)
            return _Result()
        if sql.startswith("UPDATE sidebar_menu_settings"):
            self.updates.append(params)
            return _Result()
        raise AssertionError(sql)


def _patch(monkeypatch):
    monkeypatch.setattr(tpl, "settings", SimpleNamespace(MODEL_ENTITY_NUMBER=1000))


def test_nova_entidade_recebe_so_o_default_do_owner(monkeypatch):
    _patch(monkeypatch)
    session = _Session()
    assert tpl.copy_menu_template_to_entity_v1(session, 9) == 3
    assert sorted(p["k"] for p in session.inserts) == ["administrativo", "minhas_escalas", "sessoes"]
    assert all(p["e"] == 9 for p in session.inserts)


def test_nunca_copia_menu_so_owner(monkeypatch):
    _patch(monkeypatch)
    session = _Session()
    tpl.copy_menu_template_to_entity_v1(session, 9)
    assert "meu_perfil" not in [p["k"] for p in session.inserts]
    assert "livraria_pos" not in [p["k"] for p in session.inserts]


def test_nunca_sobrescreve_linha_existente(monkeypatch):
    _patch(monkeypatch)
    session = _Session(target_rows={(9, "sessoes"): _cfg(DEFAULT_VISIBILITY, mudado=True)})
    tpl.copy_menu_template_to_entity_v1(session, 9)
    assert "sessoes" not in [p["k"] for p in session.inserts]
    assert all(u["k"] != "sessoes" for u in session.updates)


def test_entidade_existente_recebe_secao_default_em_falta(monkeypatch):
    _patch(monkeypatch)
    target = _cfg(DEFAULT_VISIBILITY, sidebar_sections=[{"key": "sistema", "label": "Sistema", **DEFAULT_VISIBILITY}])
    session = _Session(target_rows={(9, "administrativo"): target})
    tpl.copy_menu_template_to_entity_v1(session, 9)
    assert len(session.updates) == 1
    saved = json.loads(session.updates[0]["c"])
    keys = [s["key"] for s in saved["sidebar_sections"]]
    assert keys == ["sistema", "geral"]  # 'tesouraria' e so Owner: nao entra


def test_entidade_existente_sem_falta_nao_atualiza(monkeypatch):
    _patch(monkeypatch)
    target = _cfg(DEFAULT_VISIBILITY, sidebar_sections=[
        {"key": "sistema", "label": "Sistema", **DEFAULT_VISIBILITY},
        {"key": "geral", "label": "Geral", **DEFAULT_VISIBILITY},
    ])
    session = _Session(target_rows={(9, "administrativo"): target})
    tpl.copy_menu_template_to_entity_v1(session, 9)
    assert session.updates == []
    assert sorted(p["k"] for p in session.inserts) == ["minhas_escalas", "sessoes"]


def test_entidade_modelo_nao_se_copia(monkeypatch):
    _patch(monkeypatch)
    session = _Session()
    assert tpl.copy_menu_template_to_entity_v1(session, 7) == 0
    assert session.inserts == [] and session.updates == []


def test_propagacao_percorre_todas_as_entidades_exceto_o_owner(monkeypatch):
    _patch(monkeypatch)
    session = _Session()
    result = tpl.copy_default_to_all_entities_v1(session)
    assert sorted(result) == [9, 11]
    assert all(v == 3 for v in result.values())
