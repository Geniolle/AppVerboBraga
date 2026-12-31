"""Aviso do suporte no telemóvel: quem recebe e a configuração (sem BD)."""

from appgenesis.services.mobile_settings import MOBILE_SUPPORT_KEY, support_notice_options_v1
from appgenesis.services.mobile_support_notice import match_recipient_users


def test_so_quem_tem_uma_das_funcoes_escolhidas_recebe():
    users = {1: {"financeiro"}, 2: {"lider"}, 3: {"financeiro", "lider"}, 4: set()}
    assert match_recipient_users(users, ["financeiro"]) == [1, 3]


def test_sem_funcoes_escolhidas_ninguem_recebe():
    assert match_recipient_users({1: {"financeiro"}}, []) == []


def test_configuracao_do_aviso_le_ligado_e_funcoes():
    config = {MOBILE_SUPPORT_KEY: {"enabled": True, "recipients": ["financeiro", "lider"]}}
    assert support_notice_options_v1(config) == {"enabled": True, "recipients": ["financeiro", "lider"]}


def test_configuracao_em_falta_fica_desligada():
    assert support_notice_options_v1({}) == {"enabled": False, "recipients": []}
    assert support_notice_options_v1({MOBILE_SUPPORT_KEY: {"enabled": "sim", "recipients": "x"}}) == {
        "enabled": False, "recipients": []}
