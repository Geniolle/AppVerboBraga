"""Cards "Aguardando confirmação" e "A minha equipa" da Home do líder têm o ícone do seu processo no menu lateral."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from appgenesis.services import leader_home as lh

ROOT = Path(__file__).resolve().parents[1]


def _render(blocks):
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    template = env.get_template("partials/home_leader_blocks_v1.html")
    return template.render(leader_home={"absences": [], "departments": ["Crianças"], "blocks": blocks})


def _card(html, key):
    return html.split(f'data-leader-block="{key}"', 1)[1].split("</article>", 1)[0]


def test_menu_icon_vem_do_menu_lateral_ou_fica_vazio():
    settings = [{"key": "escala_de_trabalho", "menu_config": {"sidebar_icon": "escala"}}]
    assert lh._menu_icon(settings, "escala_de_trabalho") == {"icon_menu_key": "escala_de_trabalho", "icon_key": "escala"}
    assert lh._menu_icon(settings, "meu_perfil") == {"icon_menu_key": "", "icon_key": ""}


def test_a_minha_equipa_tem_icone_do_seu_processo():
    html = _render([
        {"key": "equipa", "title": "A minha equipa", "total": 1, "missing": [], "waiting": [],
         "waiting_title": "Aguardando confirmação", "icon_menu_key": "meu_perfil", "icon_key": ""},
    ])
    assert 'class="home-process-icon-v1"' in _card(html, "equipa")
    assert "presencas" not in html


def test_sem_processo_no_menu_nao_ha_icone():
    html = _render([
        {"key": "equipa", "title": "A minha equipa", "total": 0, "missing": [], "icon_menu_key": "", "icon_key": ""},
    ])
    assert "home-process-icon-v1" not in _card(html, "equipa")


def test_cards_sem_contagem_de_pessoas_e_datas_abaixo_do_nome():
    html = _render([
        {"key": "equipa", "title": "A minha equipa", "total": 1, "missing": [],
         "waiting": [{"name": "Ana", "department": "", "dates": "27/12, 30/12"}],
         "waiting_title": "Aguardando confirmação", "icon_menu_key": "meu_perfil", "icon_key": ""},
    ])
    assert "pessoa" not in html
    assert '<span>Ana<span class="home-row-dates-v1 home-row-dates-abaixo-v1">27/12, 30/12</span></span>' in html
