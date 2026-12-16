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


def test_estado_do_subprocesso_usa_os_rotulos_recebidos():
    from appgenesis.admin_subprocesses.service import build_admin_subprocess_state

    state = build_admin_subprocess_state(
        config=ENTIDADE_CONFIG, rows=[], rotulos={"entidade": {"active_title": "Abertas"}}
    )
    assert state.config.active_title == "Abertas"
