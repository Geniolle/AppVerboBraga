"""Home do líder: os cards com status vermelho vêm primeiro, antes das ausências e dos amarelos."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]


def _render(blocks, absences=()):
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    template = env.get_template("partials/home_leader_blocks_v1.html")
    return template.render(leader_home={"absences": list(absences), "departments": [], "blocks": blocks})


def _row(label, name, tone=""):
    return {"label": label, "name": name, "detail": "", "date": "17/02", "tone": tone, "icon_key": "",
            "menu_key": "escala_de_trabalho", "can_open": False, "record_id": "", "section_key": ""}


def test_card_vermelho_vem_antes_do_amarelo_e_das_ausencias():
    html = _render(
        [{"key": "pendencias", "title": "Para resolver", "rows": [
            _row("Reporte ocorrência", "Ana"),
            _row("Escala recusada", "Bruno", tone="vermelho"),
        ]}],
        absences=[{"places": [{"name": "Carla", "detail": "", "period": "10/01 a 17/01", "menu_key": "", "record_id": "",
                               "section_key": "", "can_open": False}]}],
    )
    assert html.index("Escala recusada") < html.index("data-leader-block=\"ausencias\"") < html.index("Reporte ocorrência")


def test_escala_recusada_mostra_o_perfil_ao_lado_do_nome():
    row = _row("Escala recusada", "Patrícia Lopes", tone="vermelho")
    row["role"] = "Professor(a)"
    html = _render([{"key": "pendencias", "title": "Para resolver", "rows": [row]}])
    assert '<span class="home-row-nome-v1">Patrícia Lopes</span><span class="home-row-funcao-v1">Professor(a)</span><span class="home-row-data-v1">17/02</span>' in html
