from appgenesis.domains.adam import dialogue


def _relogio(valor):
    return lambda: valor["t"]


def test_guarda_e_le_estado_dentro_do_prazo():
    t = {"t": 0.0}
    dialogue.clear(1, 7)
    dialogue.put(1, 7, dialogue.DialogueState("function.create", {"name": "Líder"}, ["profile"]), _relogio(t))
    t["t"] = dialogue.TTL_SECONDS - 1
    state = dialogue.get(1, 7, _relogio(t))
    assert state is not None
    assert state.capability == "function.create"
    assert state.params == {"name": "Líder"}
    assert state.missing == ["profile"]


def test_expira_apos_dez_minutos_e_apaga():
    t = {"t": 0.0}
    dialogue.clear(1, 7)
    dialogue.put(1, 7, dialogue.DialogueState("department.delete"), _relogio(t))
    t["t"] = dialogue.TTL_SECONDS
    assert dialogue.get(1, 7, _relogio(t)) is None
    assert dialogue.get(1, 7, _relogio(t)) is None


def test_isola_utilizadores_e_entidades():
    t = {"t": 0.0}
    dialogue.clear(1, 7)
    dialogue.clear(2, 7)
    dialogue.clear(1, 8)
    dialogue.put(1, 7, dialogue.DialogueState("department.create"), _relogio(t))
    assert dialogue.get(2, 7, _relogio(t)) is None
    assert dialogue.get(1, 8, _relogio(t)) is None
    assert dialogue.get(1, 7, _relogio(t)).capability == "department.create"


def test_clear_remove_estado():
    t = {"t": 0.0}
    dialogue.put(3, 9, dialogue.DialogueState("menu.create"), _relogio(t))
    dialogue.clear(3, 9)
    assert dialogue.get(3, 9, _relogio(t)) is None


def test_put_renova_prazo():
    t = {"t": 0.0}
    dialogue.clear(4, 4)
    dialogue.put(4, 4, dialogue.DialogueState("role.list"), _relogio(t))
    t["t"] = dialogue.TTL_SECONDS - 1
    dialogue.put(4, 4, dialogue.DialogueState("role.list"), _relogio(t))
    t["t"] = dialogue.TTL_SECONDS + 100
    assert dialogue.get(4, 4, _relogio(t)) is not None


def test_gravar_apaga_os_estados_expirados():
    t = {"t": 0.0}
    dialogue.put(5, 1, dialogue.DialogueState("role.list"), _relogio(t))
    t["t"] = dialogue.TTL_SECONDS
    dialogue.put(5, 2, dialogue.DialogueState("role.list"), _relogio(t))
    assert (5, 1) not in dialogue._STATE
    dialogue.clear(5, 2)
