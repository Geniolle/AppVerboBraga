from __future__ import annotations

import json
from datetime import date

from appgenesis.services import dados_organizativos as do


class _FakeSession:
    # Responde a leitura de entity_menu_data (dados) e de sidebar_menu_settings (menu_config).
    def __init__(self, stored: str | None = None, menu_config: dict | None = None) -> None:
        self.stored = stored
        self.menu_config = json.dumps(menu_config) if menu_config is not None else None
        self.writes: list[dict] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        if "INSERT INTO entity_menu_data" in sql:
            self.writes.append(params)
            self.stored = params["data"]
            return None

        value = self.menu_config if "sidebar_menu_settings" in sql else self.stored

        class _Result:
            def __init__(self, inner):
                self._value = inner

            def scalar_one_or_none(self):
                return self._value

        return _Result(value)


def _config_with(**overrides):
    config = do.default_dados_empresa_config_v1()
    config.update(overrides)
    return config


def test_default_config_has_seven_visible_days_in_week_order():
    config = do.default_dados_empresa_config_v1()
    assert [dia["chave"] for dia in config["dias"]] == list(do.DIAS_CHAVES_V1)
    assert all(dia["visivel"] for dia in config["dias"])


def test_normalize_keeps_only_visible_days_in_configured_order():
    config = do.normalize_dados_empresa_config_v1(
        {
            "dias": [
                {"chave": "domingo", "rotulo": "Domingo", "visivel": True, "ordem": 1},
                {"chave": "segunda", "rotulo": "Segunda", "visivel": True, "ordem": 2},
                {"chave": "sabado", "rotulo": "Sábado", "visivel": False, "ordem": 3},
            ]
        }
    )
    raw = ["sabado", "segunda", "domingo", "invalido", "segunda"]
    assert do.normalize_dias_de_culto_v1(raw, config) == ["domingo", "segunda"]


def test_normalize_handles_empty_and_none():
    assert do.normalize_dias_de_culto_v1(None) == []
    assert do.normalize_dias_de_culto_v1([]) == []


def test_normalize_ignores_unknown_keys_and_bad_types():
    config = do.normalize_dados_empresa_config_v1({"dias": "lixo", "calendario": 3, "dados_organizativos": None})
    # Rotulos nao tem valor no codigo: vem sempre da configuracao gravada (seed na migracao).
    assert config["calendario"]["pergunta"] == ""
    assert config["dados_organizativos"]["rotulo"] == ""
    assert len(config["dias"]) == 7


def test_label_override_is_used():
    config = do.normalize_dados_empresa_config_v1(
        {"dados_organizativos": {"rotulo": "Organização", "visivel": False, "ordem": 2}}
    )
    assert config["dados_organizativos"] == {"rotulo": "Organização", "visivel": False, "ordem": 2}


def test_load_config_reads_menu_config_of_entity():
    session = _FakeSession(
        menu_config={"dados_empresa_config": {"calendario": {"pergunta": "Ativar?"}}}
    )
    config = do.load_dados_empresa_config_v1(session, 1)
    assert config["calendario"]["pergunta"] == "Ativar?"


def test_load_config_without_row_uses_defaults():
    config = do.load_dados_empresa_config_v1(_FakeSession(), 1)
    assert config == do.default_dados_empresa_config_v1()


def test_no_work_days_means_no_limit():
    assert do.date_allowed_by_entity_calendar_v1([], "2026-12-15") is True
    assert do.date_allowed_by_entity_calendar_v1(None, None) is True


def test_only_configured_weekdays_pass():
    # 2026-12-14 e segunda; 2026-12-15 e terca.
    assert do.date_allowed_by_entity_calendar_v1(["segunda"], "2026-12-14") is True
    assert do.date_allowed_by_entity_calendar_v1(["segunda"], "2026-12-15") is False


def test_hidden_day_is_not_allowed():
    config = _config_with(
        dias=[
            {"chave": "segunda", "rotulo": "Segunda", "visivel": False, "ordem": 1},
            {"chave": "terca", "rotulo": "Terça", "visivel": True, "ordem": 2},
        ]
    )
    assert do.date_allowed_by_entity_calendar_v1(["segunda", "terca"], "2026-12-14", config) is False
    assert do.date_allowed_by_entity_calendar_v1(["segunda", "terca"], "2026-12-15", config) is True


def test_invalid_or_none_date_is_rejected_when_limited():
    assert do.date_allowed_by_entity_calendar_v1(["segunda"], "nao-e-data") is False
    assert do.date_allowed_by_entity_calendar_v1(["segunda"], None) is False
    assert do.date_allowed_by_entity_calendar_v1(["segunda"], date(2026, 12, 14)) is True


def test_save_then_get_round_trip_when_calendar_on():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1, ["domingo", "quarta"], calendario_ativo=True)
    assert json.loads(session.writes[0]["data"]) == {
        "calendario_ativo": True,
        "dias_de_culto": ["quarta", "domingo"],
    }
    assert do.get_dados_organizativos_v1(session, 1) == {
        "calendario_ativo": True,
        "dias_de_culto": ["quarta", "domingo"],
    }


def test_save_with_calendar_off_clears_days():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1, ["domingo", "quarta"], calendario_ativo=False)
    assert do.get_dados_organizativos_v1(session, 1) == {
        "calendario_ativo": False,
        "dias_de_culto": [],
    }


def test_entity_work_days_empty_when_calendar_inactive():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1, ["segunda"], calendario_ativo=False)
    assert do.entity_work_days_v1(session, 1) == []


def test_entity_work_days_returned_when_calendar_active():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1, ["segunda", "quinta"], calendario_ativo=True)
    assert do.entity_work_days_v1(session, 1) == ["segunda", "quinta"]


def test_get_without_stored_value_returns_empty():
    assert do.get_dados_organizativos_v1(_FakeSession(), 1) == {
        "calendario_ativo": False,
        "dias_de_culto": [],
    }


def test_get_ignores_corrupted_stored_value():
    assert do.get_dados_organizativos_v1(_FakeSession("[1, 2]"), 1) == {
        "calendario_ativo": False,
        "dias_de_culto": [],
    }


def test_default_groups_order_is_empresa_morada_organizativos():
    grupos = do.grupos_visiveis_ordenados_v1(do.default_dados_empresa_config_v1())
    assert [g["chave"] for g in grupos] == ["dados_empresa", "dados_morada", "dados_organizativos"]


def test_hidden_and_reordered_groups_follow_config():
    config = do.normalize_dados_empresa_config_v1(
        {
            "dados_morada": {"rotulo": "Morada", "visivel": True, "ordem": 1},
            "dados_empresa": {"rotulo": "Empresa", "visivel": False, "ordem": 2},
            "dados_organizativos": {"rotulo": "Org", "visivel": True, "ordem": 3},
        }
    )
    grupos = do.grupos_visiveis_ordenados_v1(config)
    assert [(g["chave"], g["rotulo"]) for g in grupos] == [("dados_morada", "Morada"), ("dados_organizativos", "Org")]


def test_empty_group_label_has_no_code_fallback():
    config = do.normalize_dados_empresa_config_v1({"dados_morada": {"rotulo": "  "}})
    assert config["dados_morada"]["rotulo"] == ""


def test_hidden_organizativos_block_disables_calendar_limit():
    session = _FakeSession(
        stored=json.dumps({"calendario_ativo": True, "dias_de_culto": ["segunda"]}),
        menu_config={"dados_empresa_config": {"dados_organizativos": {"visivel": False}}},
    )
    assert do.entity_work_days_v1(session, 1) == []


class _Form(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def test_parse_form_hides_day_and_keeps_fixed_keys():
    form = _Form(
        {
            "grupo_dados_empresa_rotulo": "Empresa",
            "grupo_dados_empresa_visivel": "1",
            "grupo_dados_empresa_ordem": "2",
            "grupo_dados_morada_rotulo": "",
            "grupo_dados_morada_ordem": "xx",
            "grupo_dados_organizativos_visivel": "1",
            "grupo_dados_organizativos_ordem": "3",
            "dia_segunda_rotulo": "Dia de semana",
            "dia_segunda_visivel": "1",
            "dia_segunda_ordem": "5",
            "dia_terca_ordem": "1",
        }
    )
    config = do.parse_dados_empresa_config_form_v1(form)
    assert config["dados_empresa"]["rotulo"] == "Empresa"
    assert config["dados_morada"]["rotulo"] == ""  # vazio nao tem fallback no codigo
    assert config["dados_morada"]["visivel"] is False
    assert config["dados_morada"]["ordem"] == 2  # ordem invalida -> padrao
    dias = {dia["chave"]: dia for dia in config["dias"]}
    assert dias["segunda"]["rotulo"] == "Dia de semana" and dias["segunda"]["visivel"] is True
    assert dias["terca"]["visivel"] is False
    assert [dia["chave"] for dia in do.dias_visiveis_v1(config)] == ["segunda"]


def test_save_config_clears_hidden_days_from_stored_dates():
    session = _FakeSession(
        stored=json.dumps({"calendario_ativo": True, "dias_de_culto": ["segunda", "terca"]}),
        menu_config={},
    )
    config = do.normalize_dados_empresa_config_v1(
        {"dias": [{"chave": "terca", "visivel": False, "ordem": 2}]}
    )
    do.save_dados_empresa_config_v1(session, 1, config)
    saved = json.loads(session.writes[-1]["data"])
    assert saved["dias_de_culto"] == ["segunda"]
    assert saved["calendario_ativo"] is True


def test_campos_da_entidade_usam_configuracao_gravada():
    config = do.normalize_dados_empresa_config_v1(
        {"campos": [{"chave": "city", "rotulo": "Localidade", "visivel": False, "ordem": 1}]}
    )
    city = next(campo for campo in config["campos"] if campo["chave"] == "city")
    assert (city["rotulo"], city["visivel"], city["grupo"]) == ("Localidade", False, "dados_morada")
    assert len(config["campos"]) == len(do.ENTIDADE_CAMPOS_V1)
