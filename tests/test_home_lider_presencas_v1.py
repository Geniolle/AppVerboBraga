"""Home do líder: quem está escalado nos departamentos que lidera e ainda não confirmou."""

from __future__ import annotations

import json
from datetime import date

import pytest
from jinja2 import Environment, FileSystemLoader
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from appgenesis.models import EntityMember, SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services import leader_home as lh

TODAY = date(2026, 12, 24)
SCALE = "escala_x"
LINK = {"menu": SCALE, "person": "quem", "date": "dia", "department": "dep", "answer": "presenca", "confirmed": "Sim",
        "title": "Assunto da escala"}
MENUS = [{"key": SCALE, "menu_config": {}}, {"key": "minhas", "menu_config": {"own_records_view": LINK}}]


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for model in (User, Department, EntityMember, EntityDepartmentMembership, ProcessRecord, SidebarMenuSetting):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add_all([Department(id=key, entity_id=1, name=name, is_active=True)
                         for key, name in ((1, "Crianças"), (2, "Louvor"), (3, "Diaconato"))])
        for key, name in ((1, "Lia Líder"), (2, "Rui Líder"), (3, "Ana")):
            session.add(EntityMember(entity_id=1, id=key, full_name=name, legacy_member_id=key))
            session.add(User(id=100 + key, member_id=key, login_email=f"u{key}@x.pt", password_hash="x"))
        for person, department, role in ((1, 1, "Líder"), (2, 1, "Líder"), (2, 2, "Líder"), (3, 1, "Colaborador")):
            session.add(EntityDepartmentMembership(
                entity_id=1, id=person * 10 + department, entity_member_id=person, department_id=department,
                role_name=role, is_active=True,
            ))
        session.flush()
        yield session


def _add(db, record_id, who, day, *, answer="", department="Crianças", state="ativo", entity_id=1, menu=SCALE):
    db.add(ProcessRecord(entity_id=entity_id, menu_key=menu, record_id=record_id, state=state, values_json=json.dumps(
        {"quem": who, "dia": day, "dep": department, "presenca": answer, "nota": "Nota interna"}
    )))
    db.flush()


def _home(db, user_id=101, menus=MENUS, **kwargs):
    return lh.build_leader_home_v1(
        db, entity_id=1, user_id=user_id, today=TODAY, sidebar_menu_settings=menus, **kwargs
    )


def _block(home, key="equipa"):
    # Aguardando confirmação vive em "A minha equipa" (subsecção "waiting").
    return next((block for block in home["blocks"] if block["key"] == key), None)


def _html(home):
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    return env.get_template("partials/home_leader_blocks_v1.html").render(leader_home=home)


def test_so_quem_nao_confirmou_de_hoje_em_diante_nos_meus_departamentos(db):
    _add(db, "a", "Ana", "2027-01-10")
    _add(db, "b", "Ana", "2026-12-24")
    _add(db, "b2", "Ana", "2026-12-24")
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    _add(db, "confirmou", "Caio", "2027-01-03", answer="Sim")
    _add(db, "passou", "Dora", "2026-12-23")
    _add(db, "inativo", "Dora", "2027-01-03", state="inativo")
    _add(db, "sem_data", "Dora", "")
    _add(db, "vazio", "", "2027-01-03")
    _add(db, "outro_departamento", "Dora", "2027-01-03", department="Louvor")
    _add(db, "outra_entidade", "Dora", "2027-01-03", entity_id=2)
    _add(db, "outro_menu", "Dora", "2027-01-03", menu="rascunho")
    _add(db, "proprio", "Lia Líder", "2027-01-03")
    home = _home(db)
    block = _block(home)
    assert block["waiting"] == [{"name": "Ana", "department": "", "dates": "24/12, 10/01"}]
    assert [(r["name"], r["date"], r["answer"], r["can_open"]) for r in _block(home, "pendencias")["rows"]] == [
        ("Bruno", "03/01", "Não posso", False)
    ]


def test_com_mais_de_um_departamento_diz_qual(db):
    _add(db, "a", "Ana", "2027-01-10")
    _add(db, "b", "Ana", "2027-01-17", department="Louvor")
    _add(db, "c", "Ana", "2027-01-17", department="Diaconato")
    block = _block(_home(db, user_id=102))
    assert [(r["department"], r["dates"]) for r in block["waiting"]] == [("Crianças", "10/01"), ("Louvor", "17/01")]


@pytest.mark.parametrize("visible, shown, can_open", [
    ([SCALE], ["c"], True), ([], ["c"], False), ([SCALE], ["outro"], False),
])
def test_abrir_so_o_que_o_perfil_ja_mostra(db, visible, shown, can_open):
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    home = _home(db, visible_menu_keys=visible, history_map={
        SCALE: [{"record_id": key, "section_key": "aba"} for key in shown]
    })
    assert _block(home, "pendencias")["rows"][0]["can_open"] is can_open
    html = _html(home)
    assert ("open_record=c" in html) is can_open and "<strong>Assunto da escala</strong>" in html
    assert '<span class="home-row-nome-v1">Bruno</span><span class="home-row-data-v1">03/01</span>' in html
    # Só o ícone da linha abre o registo, e só se o perfil já o mostra.
    assert ("home-row-open-v1" in html) is can_open and "Abrir" not in html.split('data-leader-block="pendencias"')[1].split("</article>")[0].split("<li>")[0]
    assert "Não posso" not in html
    # O sino só leva o que o líder pode abrir; no Home não se repete num card à parte.
    bell = lh.refused_pending_blocks_v1(home)
    assert [row["cells"] for block in bell for row in block["rows"]] == (
        [["Bruno", "03/01", "Não posso"]] if can_open else []
    )
    assert [block["title"] for block in bell] == (["Assunto da escala"] if can_open else [])
    assert lh.dedupe_pending_blocks_v1(bell, home) == []
    assert "Nota interna" not in html


def test_quem_nao_lidera_nao_ve_e_sem_escala_nao_ha_bloco(db):
    _add(db, "a", "Ana", "2027-01-10")
    assert _home(db, user_id=103) is None
    assert _block(_home(db, menus=[]))["waiting"] is None
    # Menu partilhado pelo Owner numa entidade que não tem a Escala.
    assert _block(_home(db, menus=MENUS[1:]))["waiting"] is None


def test_sem_opcao_que_confirma_qualquer_resposta_serve(db):
    _add(db, "a", "Ana", "2027-01-10")
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    link = {key: value for key, value in LINK.items() if key != "confirmed"}
    home = _home(db, menus=[MENUS[0], {"key": "minhas", "menu_config": {"own_records_view": link}}])
    assert (home["refused"], [r["name"] for r in _block(home)["waiting"]]) == ([], ["Ana"])


def test_para_resolver_agrupa_por_assunto():
    rows = [{"label": label, "name": name, "date": "03/01", "can_open": False}
            for label, name in (("Escala", "Ana"), ("Reporte", "Bruno"), ("Escala", "Caio"), ("Escala", "Dora"),
                                ("Escala", "Eva"))]
    html = _html({"blocks": [{"key": "pendencias", "title": "Para resolver", "rows": rows}]})
    assert html.count("<strong>Escala</strong>") == html.count("<strong>Reporte</strong>") == 1
    assert html.count("home-process-icon-amarelo-v1") == 2
    order = [html.index(text) for text in ("Escala", "Ana", "Caio", "Dora", "Eva", "Ver mais (1)", "Reporte", "Bruno")]
    assert order == sorted(order) and html.count("Ver mais") == 1
    # Um card por processo: nome do processo e contagem ao lado; sem o nome "Para resolver".
    assert html.count('data-leader-block="pendencias"') == 2 and "Para resolver" not in html
    # Cada card tem o ícone do processo, como o card de pendências do Home.
    assert html.count('class="home-process-icon-v1 home-process-icon-amarelo-v1"') == 2
    assert '<p class="home-process-count-v1">4</p>' in html and '<p class="home-process-count-v1">1</p>' in html
    assert "Nada pendente" not in html


def test_recusada_a_vermelho_e_outras_pendencias_a_amarelo(db):
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    db.add(ProcessRecord(entity_id=1, menu_key="reporte", record_id="r", state="ativo", created_by_user_id=103,
                         values_json=json.dumps({"caso": "Sim"})))
    db.flush()
    rule = {"title": "Reporte", "field_key": "caso", "value": "Sim", "done_field_key": "feito",
            "done_value": "Sim"}
    menus = [*MENUS, {"key": "reporte", "menu_config": {lh.PENDING_RULE_KEY: rule}}]
    home = _home(db, menus=menus, visible_menu_keys=["reporte"])
    assert [(r["label"], r["tone"]) for r in _block(home, "pendencias")["rows"]] == [
        ("Assunto da escala", "vermelho"), ("Reporte", "amarelo"),
    ]
    html = _html(home)
    assert html.count("home-process-icon-vermelho-v1") == html.count("home-process-icon-amarelo-v1") == 1


def test_sem_titulo_o_assunto_e_o_nome_do_menu(db):
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    link = {key: value for key, value in LINK.items() if key != "title"}
    home = _home(db, menus=[{**MENUS[0], "label": "Escala"}, {"key": "minhas", "menu_config": {"own_records_view": link}}])
    assert _block(home, "pendencias")["rows"][0]["label"] == "Escala"


def test_trocar_a_pessoa_ou_mudar_a_resposta_resolve(db):
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    assert len(_block(_home(db), "pendencias")["rows"]) == 1
    record = db.query(ProcessRecord).one()
    for values in ({"quem": "Ana"}, {"quem": "Bruno", "presenca": "Sim"}):
        record.values_json = json.dumps({"dia": "2027-01-03", "dep": "Crianças", **values})
        db.flush()
        assert _block(_home(db), "pendencias")["rows"] == []


def test_com_o_bloco_desligado_a_troca_aparece_num_card(db):
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    off = {"leader_blocks": [{"key": key, "enabled": False} for key in lh.DEFAULT_TITLES]}
    home = _home(db, menus=[*MENUS, {"key": "home", "menu_config": off}], visible_menu_keys=[SCALE],
                 history_map={SCALE: [{"record_id": "c", "section_key": "aba"}]})
    assert home["blocks"] == []
    assert len(lh.dedupe_pending_blocks_v1(lh.refused_pending_blocks_v1(home), home)) == 1
    assert lh.refused_pending_blocks_v1(None) == []


@pytest.mark.parametrize("people, more", [(3, False), (6, True)])
def test_lista_comprida_tem_ver_mais_logo_a_seguir(db, people, more):
    for number in range(people):
        _add(db, f"r{number}", f"Pessoa {number}", "2027-01-10")
    html = " ".join(_html(_home(db)).split())
    assert ("Ver mais (3)" in html) is more and ("Ver menos" in html) is more
    # "Ver mais" fica no rodapé do card; o CSS esconde as linhas a partir do seletor ul + rodapé.
    assert ('<div class="home-process-foot-v1"> <details class="home-process-more-v1 home-list-more-v1">' in html) is more
    assert html.count("Pessoa ") == people


def test_ecra_vazio_e_com_nomes(db):
    assert "Ninguém por confirmar." in _html(_home(db))
    _add(db, "a", "Ana", "2027-01-10")
    html = _html(_home(db))
    assert "Escalas por confirmar" in html and '<span class="home-row-nome-v1">Ana</span><span class="home-row-data-v1">10/01</span>' in html and "Ninguém por confirmar." not in html
    assert "Responderam que não" not in html and "Sem resposta" not in html
    assert "Nada pendente da sua equipa." in html
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    assert "Nada pendente da sua equipa." not in _html(_home(db))


def test_escala_recusada_leva_o_perfil_da_escala_automatica(db):
    _add(db, "c", "Bruno", "2027-01-03", answer="Não posso")
    row = db.query(ProcessRecord).filter_by(record_id="c").one()
    values = json.loads(row.values_json)
    values["fun"] = "Professor"
    row.values_json = json.dumps(values)
    db.flush()
    menus = [
        {"key": SCALE, "menu_config": {"auto_scale": {"scale": {"role": "fun"}}}},
        {"key": "minhas", "menu_config": {"own_records_view": LINK}},
    ]
    refused = _block(_home(db, menus=menus), "pendencias")["rows"][0]
    assert refused["role"] == "Professor"
