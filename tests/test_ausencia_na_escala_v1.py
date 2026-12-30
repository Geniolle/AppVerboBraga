"""Ausência em dias de escala: grava-se, aguarda o líder, e fica confirmada quando outra pessoa fica no lugar."""

from __future__ import annotations

import json
from datetime import timedelta
from urllib.parse import unquote_plus

import pytest
from starlette.datastructures import FormData

import test_solicitar_troca_v1 as base
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.routes.profile.handlers.scale_absence import apply_scale_absence_v1
from appgenesis.services import leader_home as lh
from appgenesis.services import scale_absences as absences
from appgenesis.services.process_records_service import create_process_record

access, db = base.access, base.db
ANA, BRUNO, DORA, LIA, EVA, NAMES = base.ANA, base.BRUNO, base.DORA, base.LIA, base.EVA, base.NAMES
SCALE, YES, NO, _add, _day = base.SCALE, base.YES, base.NO, base._add, base._day
ABSENCES = "ausencias"
FIELDS = [
    {"key": "aba", "label": "Ausência", "field_type": "header"}, {"key": "de", "label": "Início", "field_type": "date"},
    {"key": "ate", "label": "Fim", "field_type": "date"}, {"key": "motivo", "label": "Motivo", "field_type": "text"},
]

MENUS = [
    {"key": base.MENU, "menu_config": base.VIEW}, {"key": SCALE, "label": "Escala", "menu_config": {"auto_scale": base.AUTO}},
    {"key": ABSENCES, "menu_config": {"additional_fields": FIELDS}},
]


@pytest.fixture(autouse=True)
def menus(monkeypatch):
    monkeypatch.setattr(base, "MENUS", MENUS)
    monkeypatch.setattr(process_record_save, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(process_record_save, "object_field_levels_v1", lambda *a, **k: None)


def _post(db, person, start, end, *, action="create", record_id="", why="Férias", **form):
    values = {"de": _day(start), "ate": _day(end), "motivo": why}
    config = {"additional_fields": FIELDS}
    response = process_data._save_entity_process_record(
        session=db, submitted_form=FormData([*((f"process_field__{k}", v) for k, v in values.items()), *form.items()]),
        process_setting={"key": ABSENCES, "menu_config": config, "process_field_options": FIELDS,
                         "process_subsequent_fields": None, "process_record_status_field_key": "__estado"},
        menu_key=ABSENCES, section_key="aba", section_field_keys=["de", "ate", "motivo"], history_action=action,
        record_id=record_id, entity_id=1, user_id=100 + person, menu_settings=MENUS,
    )
    return unquote_plus(response.headers["location"])


def _absence(db):
    db.expire_all()
    return db.query(ProcessRecord).filter_by(menu_key=ABSENCES).order_by(ProcessRecord.id.desc()).first()


def _own(db, person):
    return absences.own_absence_blocks(db, entity_id=1, user_id=100 + person, menu_settings=MENUS)


def _leader(db, person=LIA, **kwargs):
    return absences.list_leader_absences(db, entity_id=1, user_id=100 + person, menu_settings=MENUS, **kwargs)


def _row(db):
    row = _absence(db)
    history = {ABSENCES: [{"record_id": row.record_id, "state": row.state, "created_by_user_id": row.created_by_user_id}]}
    absences.mark_absences(db, entity_id=1, history_map=history, menu_settings=MENUS)
    return history[ABSENCES][0]


def _badge(db):
    return _row(db).get("badge", {}).get("label")


def _leader_ok(db):
    """O líder grava o lugar da escala com outra pessoa (o registo da escala já tem a troca)."""
    stored = json.loads(json.loads(_absence(db).values_json)["scale_absence__places"])
    for record_id in stored["records"]:
        absences.mark_leader_saved(db, entity_id=1, menu_key=SCALE, record_id=record_id, user_id=100 + LIA, menu_settings=MENUS)
    db.commit()


def _seen(db, person):
    return apply_scale_absence_v1(
        db, entity_id=1, user_id=100 + person, menu_key=ABSENCES, action="seen", record_id=_absence(db).record_id,
        menu_settings=MENUS,
    )


def _change(db, record_id, **change):
    """O líder altera a escala no menu Escala."""
    row = db.query(ProcessRecord).filter_by(record_id=record_id).one()
    row.values_json = json.dumps({**json.loads(row.values_json), **change})
    db.commit()


# ###################################################################################
# (1) MARCAR A AUSÊNCIA
# ###################################################################################
@pytest.mark.parametrize("answer", ["", YES, NO])
@pytest.mark.parametrize("start, end", [(5, 9), (7, 9), (5, 7), (7, 7)])
def test_com_escala_nesses_dias_grava_e_aguarda_o_lider(db, start, end, answer):
    record_id = _add(db, ANA, 7, answer=answer)
    where = _post(db, ANA, start, end)
    when = base.TODAY + timedelta(7)
    assert "profile_success=Ausência registada. Aguarde a confirmação do seu líder" in where
    assert f"{when:%d/%m} · Professor · Crianças" in where and "Não precisa de a marcar outra vez" in where
    confirmed, waiting, covered = _own(db, ANA)
    assert confirmed == [] and covered == {record_id}
    assert waiting[0]["rows"][0]["cells"][1] == f"escala em {when:%d/%m}"
    assert _badge(db) == "Aguarda o líder"
    assert [(a["name"], a["places"][0]["record_id"]) for a in _leader(db)] == [("Ana Exemplo", record_id)]


def test_sem_escala_nesses_dias_fica_logo_confirmada(db):
    _add(db, BRUNO, 7)
    _add(db, ANA, 4)
    _add(db, ANA, 10)
    assert "Registo criado com sucesso" in _post(db, ANA, 5, 9)
    assert _own(db, ANA) == ([], [], set()) and _leader(db) == [] and _badge(db) == "Confirmada"


def test_escala_que_ja_passou_e_ausencia_acabada_nao_contam(db):
    _add(db, ANA, -2)
    _post(db, ANA, -3, 3)
    assert _own(db, ANA)[1] == [] and _badge(db) == "Confirmada"
    _post(db, ANA, -9, -1)
    assert _badge(db) is None


def test_editar_reavalia_as_datas_e_reativar_tambem(db):
    _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    record_id = _absence(db).record_id
    # Outra pessoa a editar: conta a escala de quem se ausenta.
    assert "Aguarde a confirmação" in _post(db, BRUNO, 6, 8, action="update", record_id=record_id)
    assert absences.WAITING_KEY in _absence(db).values_json
    assert "Registo atualizado" in _post(db, ANA, 8, 9, action="update", record_id=record_id)
    assert absences.WAITING_KEY not in _absence(db).values_json and _leader(db) == []
    _post(db, ANA, 5, 9, action="update", record_id=record_id)
    _post(db, ANA, 5, 9, action="toggle_status", record_id=record_id, history_record_state="inativo")
    assert _leader(db) == [] and _own(db, ANA) == ([], [], set())
    assert "Aguarde" in _post(db, ANA, 5, 9, action="toggle_status", record_id=record_id, history_record_state="ativo")
    assert len(_leader(db)) == 1


# ###################################################################################
# (2) LÍDER
# ###################################################################################
def test_aviso_de_confirmada_sai_com_ok_so_de_quem_pediu(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    assert "profile_error" in _seen(db, ANA)
    _change(db, record_id, quem=NAMES[EVA])
    assert "profile_error" in _seen(db, ANA)  # sem lugar: aguarda o líder
    _leader_ok(db)
    assert "profile_error" in _seen(db, BRUNO)
    assert _seen(db, ANA) == {} and _own(db, ANA) == ([], [], set())
    assert json.loads(_absence(db).values_json)["motivo"] == "Férias" and _badge(db) == "Confirmada"


@pytest.mark.parametrize("change", [{"quem": NAMES[EVA]}, {"quem": NAMES[BRUNO]}])
def test_alterar_no_menu_escala_so_confirma_com_o_lider(db, change):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    _change(db, record_id, **change)
    assert _own(db, ANA)[0] == [] and len(_leader(db)) == 1
    _leader_ok(db)
    confirmed, waiting, covered = _own(db, ANA)
    assert confirmed[0]["title"] == "Ausência confirmada" and not waiting and not covered
    assert _badge(db) == "Confirmada" and _leader(db) == []


def test_varias_escalas_so_confirma_quando_todas_estiverem_resolvidas(db):
    first, second = _add(db, ANA, 6), _add(db, ANA, 20)
    _post(db, ANA, 1, 25)
    _change(db, first, quem=NAMES[BRUNO])
    assert _own(db, ANA)[0] == [] and _own(db, ANA)[2] == {second}
    _change(db, second, quem=NAMES[BRUNO])
    _leader_ok(db)
    assert _badge(db) == "Confirmada"


def test_so_o_lider_do_departamento_ve_a_ausencia(db):
    _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    assert len(_leader(db)) == 1
    assert all(_leader(db, person) == [] for person in (BRUNO, ANA, DORA))


def test_escala_de_outro_departamento_fica_para_o_lider_dele(db):
    _add(db, BRUNO, 7, role="Baixo", department="Louvor")
    _post(db, BRUNO, 5, 9)
    assert _leader(db) == [] and _own(db, BRUNO)[1]


# ###################################################################################
# (3) ECRÃ
# ###################################################################################
def test_home_do_lider_tem_o_cartao_e_nao_repete_a_escala(db):
    record_id = _add(db, ANA, 7, answer=NO)
    assert len(base._leader(db)["refused"]) == 1
    _post(db, ANA, 5, 9)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id}]})
    assert home["refused"] == [] and len(home["absences"]) == 1
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    assert "Ausências por confirmar" in html and f"open_record={record_id}#" in html
    # Só a seta para a escala desse dia: nada se troca no card.
    assert f'<span class="home-row-funcao-v1">Professor</span><span class="home-row-data-v1">' in html and "Férias" not in html
    assert "<select" not in html and "<form" not in html
    bell = absences.leader_absence_blocks(home["absences"])
    assert bell[0]["rows"][0]["cells"][0] == "Ana Exemplo" and lh.dedupe_pending_blocks_v1(bell, home) == []


def test_home_de_quem_se_ausenta_mostra_em_aberto_e_depois_confirmada(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    html = base._render("partials/home_summary_card_v1.html", pending_blocks=_own(db, ANA)[1])
    assert "<h2>Ausência em aberto</h2>" in html and "Aguarda o líder" in html and "<form" not in html
    _change(db, record_id, quem=NAMES[BRUNO])
    html = base._render("partials/home_summary_card_v1.html", pending_blocks=_own(db, ANA)[1])
    assert "Aguarda o líder" in html and ">OK</button>" not in html
    _leader_ok(db)
    html = base._render("partials/home_summary_card_v1.html", pending_blocks=_own(db, ANA)[0])
    assert "<h2>Ausência confirmada</h2>" in html and 'value="seen"' in html and ">OK</button>" in html


def test_lista_mostra_o_estado_e_a_rota_existe():
    lists = open("static/js/new_user/04_dynamic_process_lists.js", encoding="utf-8").read()
    assert "row.badge.field === column.key" in lists
    from appgenesis.routes.profile.router import router

    assert any(getattr(route, "path", "") == "/users/profile/scale-absence" for route in router.routes)


def test_registo_aberto_diz_porque_aguarda_o_lider(db):
    first, second = _add(db, ANA, 6), _add(db, ANA, 20)
    _post(db, ANA, 1, 25)
    days = [f"{base.TODAY + timedelta(day):%d/%m} · Crianças · Professor" for day in (6, 20)]
    assert _row(db)["notice"] == f"{absences.WAITING_REASON} {'; '.join(days)}."
    _change(db, first, quem=NAMES[BRUNO])
    assert _row(db)["notice"] == f"{absences.WAITING_REASON} {days[1]}."
    _change(db, second, quem=NAMES[BRUNO])
    assert "notice" not in _row(db)
    _leader_ok(db)
    assert _badge(db) == "Confirmada" and "notice" not in _row(db)


def test_aviso_fica_por_baixo_dos_campos_e_sai_ao_criar_copiar_ou_fechar():
    page = open("templates/new_user.html", encoding="utf-8").read()
    grid = page.index('id="dynamic-process-edit-grid"')
    assert grid < page.index('id="dynamic-process-record-notice"') < page.index('id="dynamic-process-submit-btn"')
    lists = open("static/js/new_user/04_dynamic_process_lists.js", encoding="utf-8").read()
    assert 'setRecordNoticeV1(options && options.asCopy ? "" : row && row.notice);' in lists
    for name in ("openDynamicProcessCreateInlineV2", "closeDynamicProcessInlineFormV1"):
        assert 'setRecordNoticeV1("");' in lists.split(f"function {name}(")[1].split("\n}\n")[0]


def test_ausencias_tem_card_proprio_com_o_para_resolver_ligado(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id}]})
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    card = html.split('data-leader-block="ausencias"')[1].split("</article>")[0]
    assert html.count("Ausências por confirmar") == 1 and 'data-leader-block="pendencias"' not in html
    assert f'<p class="home-process-count-v1">{len(home["absences"])}</p>' in card and f"open_record={record_id}#" in card
    assert "Nada pendente" not in html


def test_com_o_para_resolver_desligado_as_ausencias_tem_card_proprio(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id}]})
    home["blocks"] = [block for block in home["blocks"] if block["key"] != "pendencias"]
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    assert 'data-leader-block="ausencias"' in html and f"open_record={record_id}#" in html


def test_mais_de_tres_ausencias_ficam_em_ver_mais(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id}]})
    home["absences"] = home["absences"] * 5
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    # Cada linha tem o seu ícone (abre o registo); o rodapé só traz "Ver mais".
    assert "Ver mais (2)" in html and "Ver as 5 " not in html and html.count("home-row-open-v1") == 5


def test_sem_ver_a_escala_nao_ha_seta(db):
    _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=base._leader(db))
    assert "Ana Exemplo" in html and 'class="home-row-data-v1">' in html and "ausente" not in html and "open_record" not in html


def test_ver_mais_fica_no_rodape_do_card(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id}]})
    home["absences"] = home["absences"] * 5
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    # O "Ver mais" está dentro do rodapé, ao lado do botão, e não logo a seguir à lista.
    assert '<div class="home-process-foot-v1"> <details class="home-process-more-v1' in html


def test_troca_pedida_por_quem_esta_ausente_aparece_nas_solicitacoes_do_home(db):
    # A pessoa ausente pede troca: o pedido tem de aparecer no cartão "Solicitações de troca", não só no da ausência.
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    base._do(db, ANA, "request", record_id)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id, "section_key": "aba"}]})
    trocas = next(block for block in home["blocks"] if block["key"] == "trocas")
    assert [row["record_id"] for row in trocas["rows"]] == [record_id]
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    assert "<strong>Solicitações de troca</strong>" in html


# ###################################################################################
# (4) SEM LUGAR NA ESCALA: AGUARDA O LÍDER ATÉ CONFIRMAR
# ###################################################################################
def test_sem_lugar_na_escala_aguarda_o_lider_ate_gravar(db):
    escala = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    _change(db, escala, quem="Outra Pessoa")  # a troca tirou a Ana da escala: fica para o líder
    confirmed, waiting, _ = _own(db, ANA)
    assert confirmed == [] and any("aguarda o líder" in str(block["rows"]) for block in waiting)
    rows = _leader(db)
    assert len(rows) == 1 and rows[0]["places"][0]["record_id"] == escala
    _leader_ok(db)
    assert _leader(db) == []
    confirmed, waiting, _ = _own(db, ANA)
    assert waiting == [] and len(confirmed) == 1


def test_sem_lugar_so_o_lider_do_departamento_resolve(db):
    escala = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    _change(db, escala, quem="Outra Pessoa")
    absences.mark_leader_saved(db, entity_id=1, menu_key=SCALE, record_id=escala, user_id=100 + BRUNO, menu_settings=MENUS)
    assert "scale_absence__leader_ok" not in _absence(db).values_json


def test_lugar_da_ausencia_em_aberto_deixa_simular_mesmo_sem_pessoa(db):
    escala = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    _change(db, escala, quem="Outra Pessoa")
    assert escala in absences.waiting_place_ids(db, entity_id=1, menu_settings=MENUS)
    _leader_ok(db)
    assert escala not in absences.waiting_place_ids(db, entity_id=1, menu_settings=MENUS)


# ###################################################################################
# ELIMINAR (app: deslizar a linha)
# ###################################################################################
def test_ausencia_ativa_que_nao_acabou_elimina_se(db):
    _post(db, ANA, 0, 0)  # acaba hoje: ainda conta
    record = _absence(db)
    assert record.state == "ativo"
    assert "eliminado" in _post(db, ANA, 0, 0, action="delete", record_id=record.record_id)
    assert _absence(db) is None


def test_ausencia_ativa_que_ja_acabou_nao_se_elimina(db):
    create_process_record(
        db, entity_id=1, menu_key=ABSENCES, created_by_user_id=100 + ANA,
        values={"de": _day(-3), "ate": _day(-1), "motivo": "Férias"},
    )
    db.commit()
    record = _absence(db)
    assert "Só se eliminam registos inativos" in _post(db, ANA, -3, -1, action="delete", record_id=record.record_id)
    assert _absence(db) is not None


def test_so_o_menu_das_ausencias_deixa_eliminar_ativos():
    values = {"de": _day(1), "ate": _day(2)}
    assert absences.is_open_absence(MENUS, entity_id=1, menu_key=ABSENCES, values=values)
    assert not absences.is_open_absence(MENUS, entity_id=1, menu_key=SCALE, values=values)
    assert not absences.is_open_absence(MENUS, entity_id=1, menu_key=ABSENCES, values={})
