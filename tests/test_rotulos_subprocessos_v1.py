from appgenesis.admin_subprocesses import rotulos as r
from appgenesis.admin_subprocesses.registry import ENTIDADE_CONFIG


def test_rotulos_gravados_substituem_o_padrao():
    form = {
        "rotulo::entidade::field.name": "Nome da igreja",
        "rotulo::entidade::option.status.active": "Aberta",
        "rotulo::entidade::label": ENTIDADE_CONFIG.label,
    }
    stored = r.parse_rotulos_form_v1(form, [ENTIDADE_CONFIG])
    assert stored == {"entidade": {"field.name": "Nome da igreja", "option.status.active": "Aberta"}}

    config = r.apply_rotulos_v1(ENTIDADE_CONFIG, stored)
    assert config.fields[0].label == "Nome da igreja"
    assert config.fields[1].options[0] == ("active", "Aberta")
    assert config.label == ENTIDADE_CONFIG.label


def test_sem_rotulos_gravados_fica_o_padrao():
    assert r.apply_rotulos_v1(ENTIDADE_CONFIG, {}) is ENTIDADE_CONFIG
    settings = [{"key": "administrativo", "menu_config": {"rotulos_subprocessos": {"menu": {"label": "X"}}}}]
    assert r.rotulos_from_settings_v1(settings) == {"menu": {"label": "X"}}
