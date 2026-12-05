"""Lista Menus ativos: ordem A-Z por Definicao e, dentro dela, por Menu lateral (regra global)."""

from appgenesis.admin_subprocesses.repositories.menu_repository import sort_menu_rows_az_v1


def _row(label: str, section: str) -> dict:
    return {"label": label, "sidebar_section_label": section}


def test_rows_sorted_by_definicao_then_menu_lateral_az():
    rows = [
        _row("Definições", "Sistema"),
        _row("Home", "Geral"),
        _row("Administrativo", "Sistema"),
        _row("Meus dados", "Geral"),
        _row("Agenda", "Geral"),
        _row("Serviços e suporte", "Sistema"),
        _row("Ausências", "Geral"),
    ]
    labels = [row["label"] for row in sort_menu_rows_az_v1(rows)]
    assert labels == [
        "Agenda",
        "Ausências",
        "Home",
        "Meus dados",
        "Administrativo",
        "Definições",
        "Serviços e suporte",
    ]


def test_sort_ignores_case_and_accents():
    rows = [_row("zeta", "geral"), _row("Émile", "geral"), _row("bravo", "geral")]
    labels = [row["label"] for row in sort_menu_rows_az_v1(rows)]
    assert labels == ["bravo", "Émile", "zeta"]


def test_sort_handles_missing_values():
    rows = [_row("A", "Geral"), _row("B", None)]
    assert [row["label"] for row in sort_menu_rows_az_v1(rows)] == ["B", "A"]
