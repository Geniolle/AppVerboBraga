"""Menus que abrem o ecra de um modulo pago, em vez de um processo de /users/new.

A chave, o modulo e a rota sao internos e ficam aqui. O nome, o icone, a ordem e a seccao sao do menu em
Definicoes > Menu e podem mudar. O acesso continua a vir das funcoes e perfis de autorizacao.
"""

from __future__ import annotations

from typing import Any, NamedTuple

BOOKSTORE_MODULE_KEY = "livraria"
CANTEEN_MODULE_KEY = "cantina"
SUPPLIES_MODULE_KEY = "mercadorias"


class ModuleMenu(NamedTuple):
    module_key: str
    route: str


# ###################################################################################
# (1) MENUS DOS MODULOS
# ###################################################################################
MODULE_MENUS: dict[str, ModuleMenu] = {
    "livraria_pos": ModuleMenu(BOOKSTORE_MODULE_KEY, "/livraria/pos"),
    "livraria_catalogo": ModuleMenu(BOOKSTORE_MODULE_KEY, "/livraria/catalogo"),
    "livraria_compras": ModuleMenu(BOOKSTORE_MODULE_KEY, "/livraria/compras"),
    "livraria_caixa": ModuleMenu(BOOKSTORE_MODULE_KEY, "/livraria/caixa"),
    "livraria_relatorios": ModuleMenu(BOOKSTORE_MODULE_KEY, "/livraria/relatorios"),
    "cantina_pos": ModuleMenu(CANTEEN_MODULE_KEY, "/cantina/pos"),
    "cantina_catalogo": ModuleMenu(CANTEEN_MODULE_KEY, "/cantina/catalogo"),
    "cantina_compras": ModuleMenu(CANTEEN_MODULE_KEY, "/cantina/compras"),
    "cantina_caixa": ModuleMenu(CANTEEN_MODULE_KEY, "/cantina/caixa"),
    "cantina_relatorios": ModuleMenu(CANTEEN_MODULE_KEY, "/cantina/relatorios"),
    "mercadorias_produtos": ModuleMenu(SUPPLIES_MODULE_KEY, "/mercadorias/produtos"),
    "mercadorias_movimentos": ModuleMenu(SUPPLIES_MODULE_KEY, "/mercadorias/movimentos"),
    "mercadorias_relatorios": ModuleMenu(SUPPLIES_MODULE_KEY, "/mercadorias/relatorios"),
}


def module_menu_route_v1(menu_key: Any) -> str:
    """Rota do modulo que o menu abre, ou "" quando e um menu normal."""
    menu = MODULE_MENUS.get(str(menu_key or "").strip().lower())
    return menu.route if menu else ""
