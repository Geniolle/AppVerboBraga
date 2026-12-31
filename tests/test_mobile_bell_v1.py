"""Sino do app móvel: mesma lista de pendências que o push e o Início (sem BD)."""

from appgenesis.services.mobile_bell import SHOWN_LIMIT, build_bell, pendencia_rows


def _row(record: str, text: str = "Linha") -> dict:
    return {"text": text, "open": {"menu": "incidentes", "record": record}}


def _card(key: str, rows: list[dict], title: str = "Para resolver", tag: dict | None = None) -> dict:
    card = {"key": key, "title": title, "groups": [{"rows": rows}]}
    if tag:
        card["tag"] = tag
    return card


def test_so_pendencias_entram_no_sino():
    cards = [
        _card("pendencias-incidentes", [_row("r1"), _row("r2")]),
        _card("ausencias", [_row("a1")], title="Ausências"),
    ]
    assert [item["record"] for item in pendencia_rows(cards)] == ["r1", "r2"]


def test_aguardando_confirmacao_conta_mesmo_sem_chave_de_pendencia():
    cards = [_card("equipa", [_row("c1")], tag={"label": "Por confirmar", "tone": "warn"})]
    assert build_bell(cards, 0)["pending_total"] == 1


def test_linha_sem_registo_para_abrir_nao_conta():
    cards = [_card("pendencias-x", [{"text": "sem abrir", "open": None}, {"text": "sem registo", "open": {"menu": "x", "record": ""}}])]
    assert build_bell(cards, 0)["pending_total"] == 0


def test_sino_soma_suporte_e_mostra_no_maximo_cinco():
    cards = [_card("pendencias-incidentes", [_row(f"r{i}") for i in range(7)])]
    bell = build_bell(cards, 3)
    assert bell["pending_total"] == 7
    assert bell["support_unread_total"] == 3
    assert len(bell["items"]) == SHOWN_LIMIT
    assert bell["items"][0] == {"menu": "incidentes", "record": "r0", "title": "Para resolver", "text": "Linha"}


def test_sem_nada_devolve_zeros():
    assert build_bell([], None) == {"pending_total": 0, "support_unread_total": 0, "items": []}
