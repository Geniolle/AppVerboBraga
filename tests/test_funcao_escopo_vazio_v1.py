"""Departamento e cargo vazios na funcao: sem nada = todos; so cargo = esse cargo em qualquer departamento;
so departamento = todos os cargos desse departamento; ambos = o par exato."""

from appgenesis.admin_subprocesses.repositories.functions_repository import ALL_DEPARTMENTS_VALUE, ALL_ROLES_VALUE
from appgenesis.services.access_filter import functions_for_user_v1

USER = 7


def _fn(department, role):
    return {"key": "f", "status": "ativo", "base": False, "inherited": False, "all_menus": False,
            "system_profile": "default", "authorization_profiles": ["perfil"], "user_ids": [],
            "department_id": department, "role_id": role}


def _visible(row, pairs):
    return bool(functions_for_user_v1([row], user_id=USER, user_system_type="default", membership_pairs=pairs))


def test_sem_departamento_e_sem_cargo_vale_para_todos():
    assert _visible(_fn("", ""), frozenset())


def test_so_cargo_vale_para_quem_tem_o_cargo_em_qualquer_departamento():
    assert _visible(_fn("", "lider"), frozenset({("crianças", "lider")}) | frozenset({(ALL_DEPARTMENTS_VALUE, "lider")}))
    assert not _visible(_fn("", "lider"), frozenset({("crianças", "colaborador")}))


def test_so_departamento_vale_para_todos_os_cargos_do_departamento():
    assert _visible(_fn("crianças", ""), frozenset({("crianças", ALL_ROLES_VALUE)}))
    assert not _visible(_fn("crianças", ""), frozenset({("louvor", ALL_ROLES_VALUE)}))


def test_departamento_e_cargo_preenchidos_exigem_o_par_exato():
    assert _visible(_fn("crianças", "lider"), frozenset({("crianças", "lider")}))
    assert not _visible(_fn("crianças", "lider"), frozenset({("louvor", "lider")}))
