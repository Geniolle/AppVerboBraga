"""Início do app: os cartões do Home do site, pela mesma ordem, e os seus botões. docs/specs/api-app-v1.md"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

import test_api_app_v1 as api
import test_solicitar_troca_v1 as troca
from appgenesis.models import SidebarMenuSetting
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services import access_filter
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.services import scale_simulate, scale_swaps
from appgenesis.services.home_cards import build_home_blocks_v1
from appgenesis.services.page import get_page_data
from appgenesis.services.process_records_service import create_process_record

factory, client = api.factory, api.client
COLABORADOR, LIDER, ADMIN, COLEGA = api.COLABORADOR, api.LIDER, api.ADMIN, 5
MINE, SCALE, ABSENCES, REPORT = "minhas_x", "escala_x", "ausencias", "reporte_x"
YES, NO = troca.YES, troca.NO
HEADER = {"key": "aba", "label": "Registo", "field_type": "header"}
SCALE_FIELDS = [
    {"key": "dia", "label": "Data", "field_type": "date"}, {"key": "dep", "label": "Departamento", "field_type": "text"},
    {"key": "fun", "label": "Função", "field_type": "text"},
]
ANSWER = {"key": "resp", "label": "Presença", "field_type": "list", "list_source_type": "manual", "manual_list_items": [YES, NO]}


def _day(days):
    return (date.today() + timedelta(days)).isoformat()


def _short(days):
    return f"{date.today() + timedelta(days):%d/%m}"


def _menu(fields, **extra):
    keys = [field["key"] for field in fields]
    return {
        **api._config(**api.ON), "additional_fields": [HEADER, *fields], "visible_fields": keys, "process_visible_fields": keys,
        "visible_field_headers": {key: "aba" for key in keys}, "subsequent_fields": [],
        "process_visible_field_rows": [{"field_key": key, "header_key": "aba"} for key in keys], **extra,
    }


AUTO = {**troca.AUTO, "absences": {"menu": ABSENCES, "start": "custom_de", "end": "custom_ate"}}
CONFIGS = {
    SCALE: ("Escala de trabalho", _menu(
        [*SCALE_FIELDS, {"key": "quem", "label": "Pessoa", "field_type": "text"}, ANSWER], auto_scale=AUTO)),
    MINE: ("Minhas escalas", _menu([*SCALE_FIELDS, ANSWER], own_records_view=troca.VIEW["own_records_view"])),
    ABSENCES: ("Ausências", _menu([{"key": "custom_de", "label": "Início", "field_type": "date"},
                                   {"key": "custom_ate", "label": "Fim", "field_type": "date"}])),
    REPORT: ("Reporte", _menu(
        [{"key": "sala", "label": "Sala", "field_type": "text"}, {"key": "caso", "label": "Ocorrência", "field_type": "flag"},
         {"key": "fim", "label": "Estado", "field_type": "text"}],
        pending_rule={"field_key": "caso", "value": "Sim", "done_field_key": "fim", "done_value": "Concluído",
                      "title": "Reporte ocorrência"})),
}


@pytest.fixture()
def home(factory, client, monkeypatch):
    def profile(name, menu, level, condition):
        return {"key": name, "status": "ativo", "menu_origin": menu, "authorization_level": level, "condicao": condition}

    everything = "v2:exibir,criar,editar"
    profiles = [
        profile("p_col", MINE, "v2:exibir,editar", "registo_utilizador"), profile("p_col", ABSENCES, everything, "registo_utilizador"),
        *(profile("p_lid", menu, everything, "todos_registos") for menu in CONFIGS),
    ]
    functions = [
        {**api.FUNCTIONS[0], "user_ids": [COLABORADOR, COLEGA]}, {**api.FUNCTIONS[1]}, api.FUNCTIONS[2],
    ]
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: profiles)
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: functions)
    monkeypatch.setattr("appgenesis.services.auto_scale.loader.list_department_role_values",
                        lambda *a, **k: {("Crianças", "Professor"): "Não"})
    with factory() as session:
        session.query(SidebarMenuSetting).delete()
        api._person(session, COLEGA, "Colega Teste")
        for menu, (label, config) in CONFIGS.items():
            session.add(SidebarMenuSetting(entity_id=1, menu_key=menu, menu_label=label, menu_config=json.dumps(config)))
        for person, role, positions in ((COLABORADOR, "Colaborador", ["Professor"]), (COLEGA, "Colaborador", ["Professor"]),
                                        (LIDER, "Líder", [])):
            session.add(EntityDepartmentMembership(
                entity_id=1, id=person, entity_member_id=person, department_id=1, role_name=role, positions=positions,
                is_active=True))
        session.commit()

    class Home:
        @staticmethod
        def add(menu, values, author=ADMIN):
            with factory() as session:
                record_id = create_process_record(
                    session, entity_id=1, menu_key=menu, section_key="aba", created_by_user_id=author, values=values)
                session.commit()
                return record_id

        def scale(self, days, answer="", name="Colaborador Teste"):
            return self.add(SCALE, {"dia": _day(days), "dep": "Crianças", "fun": "Professor", "quem": name, "resp": answer})

        @staticmethod
        def cards(user):
            response = client.get(f"{api.API}/home", headers=api._auth(api._login(client, user).json()))
            assert response.status_code == 200, response.text
            return response.json()["cards"]

        @staticmethod
        def act(user, action, menu, record_id, **extra):
            return client.post(f"{api.API}/home/actions", headers=api._auth(api._login(client, user).json()),
                               json={"action": action, "menu": menu, "record_id": record_id, **extra})

        @staticmethod
        def values(record_id):
            return api._values(factory, record_id)

        @staticmethod
        def config(menu, change):
            with factory() as session:
                row = session.query(SidebarMenuSetting).filter_by(entity_id=1, menu_key=menu).one()
                config = json.loads(row.menu_config)
                change(config)
                row.menu_config = json.dumps(config)
                session.commit()

    return Home()


def _titles(cards):
    return [card["title"] for card in cards]


def _rows(card, group=0):
    return card["groups"][group]["rows"]


def test_lider_ve_os_mesmos_blocos_do_site_pela_mesma_ordem(home, factory):
    refused, waiting = home.scale(9, NO), home.scale(11)
    report = home.add(REPORT, {"sala": "Sala 2", "caso": "1", "fim": ""}, author=COLABORADOR)
    home.add(ABSENCES, {"custom_de": _day(3), "custom_ate": _day(5)}, author=COLABORADOR)
    cards = home.cards(LIDER)
    # Como no site: um cartão por processo em "Para resolver", depois os outros blocos. Sem ausência em dia de escala, não há cartão de ausências.
    # Aguardando confirmação vive dentro de "A minha equipa"; sem troca pedida não há cartão de trocas.
    assert _titles(cards)[:5] == ["Confirmação", "Reporte ocorrência", "Assiduidade equipa 14+", "Reuniões 14+", "A minha equipa"]
    confirm_card, report_card, ahead = cards[:3]
    team = cards[4]
    assert confirm_card["count"] == 1 and confirm_card["tone"] == "vermelho"
    assert _rows(confirm_card)[0]["open"] == {"menu": SCALE, "record": refused}
    assert report_card["count"] == 1 and report_card["tone"] == "amarelo"
    assert _rows(report_card)[0]["text"] == "Colaborador Teste" and _rows(report_card)[0]["open"] == {"menu": REPORT, "record": report}
    assert team["groups"][1]["title"] == "Escalas por confirmar" and team["groups"][1]["rows"][0]["detail"] == _short(11)
    assert _rows(ahead)[0]["detail"] == f"{_short(3)} a {_short(5)}" and "agenda" not in ahead["menus"]
    assert team["count"] == 2 and team["note"] == "Crianças" and len(team["groups"][0]["rows"]) == 2
    # Os mesmos dados que a página recebe, na mesma ordem.
    with factory() as session:
        page = get_page_data(session, LIDER, "u2@x.pt", 1)
        blocks = build_home_blocks_v1(
            session, entity_id=1, user_id=LIDER, sidebar_menu_settings=page["sidebar_menu_settings"],
            visible_menu_keys=set(page["visible_sidebar_menu_keys"]), history_map=page["menu_process_history_map"])
    leader = blocks["leader_home"]
    # Vermelho primeiro (como o site): processos com uma linha vermelha, depois as ausências, depois o resto.
    pending_rows = [row for block in leader["blocks"] if block["key"] == "pendencias" for row in block["rows"]]
    red = {row["label"] for row in pending_rows if row["tone"] == "vermelho"}
    site = [label for label in dict.fromkeys(row["label"] for row in pending_rows) if label in red]
    site += ["Ausências por confirmar"] if leader["absences"] else []
    for block in leader["blocks"]:
        if block["key"] == "pendencias":
            site += [label for label in dict.fromkeys(row["label"] for row in block["rows"]) if label not in red]
        else:
            site.append(block["title"])
    assert _titles(cards) == site + [block["label"] for block in blocks["home_pending_blocks"]]
    assert waiting not in json.dumps(cards)


def test_ordem_titulo_e_blocos_desligados_seguem_a_configuracao_do_home(home, factory):
    with factory() as session:
        session.add(SidebarMenuSetting(entity_id=1, menu_key="home", menu_label="Home", menu_config=json.dumps({
            "leader_blocks": [{"key": "equipa", "title": "Pessoas", "enabled": True},
                              {"key": "presencas", "title": "x", "enabled": False}]})))
        session.commit()
    assert _titles(home.cards(LIDER))[:3] == ["Pessoas", "Para resolver", "Assiduidade equipa 14+"]


def test_menu_fora_do_app_mostra_a_linha_mas_nao_abre(home):
    home.scale(9, NO)
    home.config(SCALE, lambda config: config.pop("mobile_app"))
    assert _rows(home.cards(LIDER)[0])[0]["open"] is None


def test_colaborador_so_ve_o_que_e_seu_e_responde(home):
    first, second, other = home.scale(4), home.scale(6), home.scale(4, name="Colega Teste")
    card, = home.cards(COLABORADOR)
    assert (card["title"], card["count"], card["tag"]["label"], card["menus"]) == ("Minhas escalas", 2, "Por confirmar", [MINE])
    confirm, refuse = _rows(card)[0]["buttons"]
    assert (confirm["label"], confirm["answer"], confirm["confirm"]) == ("Confirmar", YES, None)
    assert refuse["answer"] == NO and refuse["confirm"]["title"] == NO and refuse["soft"]
    assert home.act(COLABORADOR, "answer", MINE, first, answer=YES).json()["message"] == "Resposta guardada com sucesso."
    assert home.values(first)["resp"] == YES and not home.values(second).get("resp")
    # Confirmada sem troca em aberto sai do Home.
    assert [card["tag"]["label"] for card in home.cards(COLABORADOR)] == ["Por confirmar"]
    # De outra pessoa, fora da lista ou noutro menu: nada muda.
    assert home.act(COLABORADOR, "answer", MINE, other, answer=YES).status_code == 422
    assert home.act(COLABORADOR, "answer", MINE, second, answer="Talvez").status_code == 422
    assert home.act(COLABORADOR, "answer", SCALE, second, answer=YES).status_code == 403
    assert not home.values(other).get("resp") and not home.values(second).get("resp")


def test_escala_recusada_pelo_colaborador_aguarda_o_lider(home):
    record = home.scale(4)
    assert home.act(COLABORADOR, "answer", MINE, record, answer=NO).json()["message"] == "Resposta guardada com sucesso."
    card = next(card for card in home.cards(COLABORADOR) if card["tag"]["label"] == "Aguarda o líder")
    assert card["count"] == 1 and card["tag"]["tone"] == "amarelo"
    # Mesmo ícone do processo de origem que o cartão do líder usa para esta recusa.
    leader = next(c for c in home.cards(LIDER) if c["title"] == card["title"])
    assert card["icon"] == leader["icon"]
    # Título vem da configuração do menu (o mesmo que o cartão do líder usa para a recusa).
    assert card["title"] == "Confirmação"


def test_pedido_de_troca_aguarda_o_colega_ate_aceitar(home, factory):
    record_id = home.scale(21, YES)
    with factory() as session:
        scale_swaps.request_swap(
            session, entity_id=1, menu_config=CONFIGS[MINE][1], viewer_user_id=COLABORADOR, record_id=record_id)
        session.commit()
    card = next(card for card in home.cards(COLABORADOR) if card["tag"]["label"] == "Aguarda o colega")
    assert card["title"] == "Solicitação de troca" and card["count"] == 1 and card["tag"]["tone"] == "amarelo"
    assert _rows(card)[0]["buttons"] == []
    assert home.act(COLEGA, "accept", MINE, record_id).status_code == 200
    assert "Aguarda o colega" not in [c["tag"]["label"] for c in home.cards(COLABORADOR)]


def test_simular_so_na_escala_recusada_e_nao_mostra_quem_ja_esta(home, factory):
    refused = home.scale(9, NO)
    confirmed = home.scale(10, YES)
    with factory() as session:
        settings = get_sidebar_menu_settings(session, active_entity_id=1)
        names = scale_simulate.simulate_candidates(
            session, entity_id=1, user_id=LIDER, menu_settings=settings, menu_key=SCALE, record_id=refused)
        assert isinstance(names, list) and "Colaborador Teste" not in names
        with pytest.raises(ValueError, match="Só se simula uma escala recusada"):
            scale_simulate.simulate_candidates(
                session, entity_id=1, user_id=LIDER, menu_settings=settings, menu_key=SCALE, record_id=confirmed)


def test_sugestao_tambem_no_pedido_de_troca_em_aberto(home, factory):
    record_id = home.scale(11, YES)
    with factory() as session:
        scale_swaps.request_swap(
            session, entity_id=1, menu_config=CONFIGS[MINE][1], viewer_user_id=COLABORADOR, record_id=record_id)
        session.commit()
    with factory() as session:
        settings = get_sidebar_menu_settings(session, active_entity_id=1)
        names = scale_simulate.simulate_candidates(
            session, entity_id=1, user_id=LIDER, menu_settings=settings, menu_key=SCALE, record_id=record_id)
        assert isinstance(names, list) and "Colaborador Teste" not in names


def test_troca_aceita_um_colega_e_quem_pediu_tira_o_aviso(home, factory):
    record_id = home.scale(20, YES)
    with factory() as session:
        scale_swaps.request_swap(
            session, entity_id=1, menu_config=CONFIGS[MINE][1], viewer_user_id=COLABORADOR, record_id=record_id)
        session.commit()
    card = next(card for card in home.cards(COLEGA) if card["title"] == "Troca")
    button = _rows(card)[0]["buttons"][0]
    assert button["action"] == "accept" and "Colaborador Teste" in button["confirm"]["message"]
    trocas = next(card for card in home.cards(LIDER) if card["title"] == "Solicitações de troca")
    assert _rows(trocas)[0]["tag"]["tone"] == "amarelo"
    assert "é sua" in home.act(COLEGA, "accept", MINE, record_id).json()["message"]
    assert home.values(record_id)["quem"] == "Colega Teste"
    assert home.act(COLEGA, "accept", MINE, record_id).status_code == 422
    notice = next(card for card in home.cards(COLABORADOR) if card["title"] == "Troca aceite")
    assert _rows(notice)[0]["buttons"][0]["action"] == "seen_swap" and _rows(notice)[0]["text"].startswith("Colega Teste ficou")
    assert home.act(COLABORADOR, "seen_swap", MINE, record_id).json()["message"] == ""
    assert "Troca aceite" not in _titles(home.cards(COLABORADOR))


def test_ausencia_o_lider_abre_a_escala_e_a_pessoa_tira_o_aviso(home, factory):
    scale = home.scale(7, YES)
    absence = home.add(ABSENCES, {
        "custom_de": _day(6), "custom_ate": _day(8), "scale_absence__waiting": "1",
        "scale_absence__places": json.dumps({"name": "Colaborador Teste", "records": [scale]}),
    }, author=COLABORADOR)
    assert ("Ausência em aberto", "Aguarda o líder") in [(c["title"], c["tag"]["label"]) for c in home.cards(COLABORADOR)]
    solve = home.cards(LIDER)[0]
    row = _rows(solve)[0]
    assert solve["count"] == 1 and solve["title"] == "Ausências por confirmar" and row["text"].startswith("Colaborador Teste · ausente ")
    assert row["open"] == {"menu": SCALE, "record": scale} and row["places"] == row["buttons"] == []
    # A troca faz-se no menu Escala: o Home já não a aceita.
    assert home.act(LIDER, "replace", SCALE, absence).status_code == 422
    with factory() as session:
        record = session.query(ProcessRecord).filter_by(record_id=scale).one()
        record.values_json = json.dumps({**json.loads(record.values_json), "quem": "Colega Teste"})
        session.commit()
    # Sem lugar na escala a ausência não se confirma sozinha: fica para o líder confirmar.
    assert "Ausências por confirmar" in [card["title"] for card in home.cards(LIDER)]
    assert "Aguarda o líder" in [c["tag"]["label"] for c in home.cards(COLABORADOR)]
    from appgenesis.services import scale_absences

    with factory() as session:
        settings = get_sidebar_menu_settings(session, active_entity_id=1)
        scale_absences.mark_leader_saved(
            session, entity_id=1, menu_key=SCALE, record_id=scale, user_id=LIDER, menu_settings=settings)
        session.commit()
    assert "Ausências por confirmar" not in [card["title"] for card in home.cards(LIDER)]
    notice = next(card for card in home.cards(COLABORADOR) if card["title"] == "Ausência confirmada")
    assert _rows(notice)[0]["buttons"][0]["action"] == "seen_absence"
    assert home.act(COLABORADOR, "seen_absence", ABSENCES, absence).status_code == 200
    assert home.cards(COLABORADOR) == []


def test_vermelho_primeiro_antes_das_ausencias(home):
    home.scale(9, NO)
    home.scale(7, YES)
    home.add(ABSENCES, {"custom_de": _day(6), "custom_ate": _day(8), "scale_absence__waiting": "1"}, author=COLABORADOR)
    titles = _titles(home.cards(LIDER))
    assert titles[:2] == ["Confirmação", "Ausências por confirmar"]


def test_departamento_sem_lider_aparece_a_quem_ve_tudo(home, factory):
    home.scale(9, NO)
    home.scale(10)
    with factory() as session:
        session.query(EntityDepartmentMembership).filter_by(role_name="Líder").delete()
        session.commit()
    card = next(card for card in home.cards(LIDER) if card["tag"]["label"] == "Sem líder")
    assert card["count"] == 2 and card["open"] == {"menu": SCALE, "record": ""}
    assert _rows(card)[0]["detail"] == "1 recusada · 1 por confirmar"


@pytest.mark.parametrize("body, status", [
    ({"action": "request", "menu": MINE, "record_id": "x"}, 422), ({"action": "answer", "menu": "nao_existe", "record_id": "x"}, 403),
    ({"action": "answer", "menu": MINE}, 422),
])
def test_pedidos_invalidos_e_sem_sessao(home, client, body, status):
    assert client.post(f"{api.API}/home/actions", json=body).status_code in {401, 422}
    assert client.get(f"{api.API}/home").status_code == 401
    headers = api._auth(api._login(client, COLABORADOR).json())
    assert client.post(f"{api.API}/home/actions", headers=headers, json=body).status_code == status