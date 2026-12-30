"""Push das pendências: só 'Para resolver' e 'Aguardando confirmação', e só linhas com registo."""

from appgenesis.services import mobile_home, mobile_push_pendencias as mpp


def test_so_pendencias_e_por_confirmar_com_registo(monkeypatch):
    cards = [
        {"key": "pendencias-Escala", "tag": None, "groups": [{"rows": [
            {"text": "Ana", "open": {"menu": "escala", "record": "1"}},
            {"text": "sem registo", "open": None},
        ]}]},
        {"key": "trocas-1", "tag": None, "groups": [{"rows": [
            {"text": "troca", "open": {"menu": "escala", "record": "2"}},
        ]}]},
        {"key": "escala-0", "tag": {"label": "Por confirmar"}, "groups": [{"rows": [
            {"text": "Bruno", "open": {"menu": "escala", "record": "3"}},
        ]}]},
    ]
    monkeypatch.setattr(mobile_home, "list_home_cards", lambda session, actor: cards)
    notices = mpp._pendencias_do_inicio(None, None)
    assert [(item["menu"], item["record"]) for item in notices] == [("escala", "1"), ("escala", "3")]
