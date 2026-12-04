"""Suporte: entidade abre e responde; Owner ve todas, responde e altera estado; escopo por entidade."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity
from appgenesis.models.support import SupportTicket
from appgenesis.services.support_tickets import (
    add_support_message,
    count_entity_unread,
    count_owner_unread,
    create_support_ticket,
    get_support_ticket,
    list_support_tickets,
    mark_support_ticket_read,
    set_support_ticket_status,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Verbo Braga", is_active=True), Entity(id=2, name="Outra", is_active=True)])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _open(db, entity_id, subject="Não consigo entrar"):
    ticket_id = create_support_ticket(
        db,
        entity_id=entity_id,
        user_id=10,
        user_name="Ana",
        user_email="ana@x.pt",
        subject=subject,
        category="Acesso/login",
        body="Erro ao entrar.",
        related_menu_key="",
    )
    db.commit()
    return ticket_id


def test_entity_sees_only_own_tickets_owner_sees_all(db):
    mine = _open(db, 1)
    _open(db, 2, subject="Outra entidade")
    assert [t["id"] for t in list_support_tickets(db, entity_id=1)] == [mine]
    assert len(list_support_tickets(db, entity_id=None)) == 2


def test_entity_cannot_read_other_entity_ticket(db):
    other = _open(db, 2)
    assert get_support_ticket(db, ticket_id=other, entity_id=1) is None
    assert get_support_ticket(db, ticket_id=other, entity_id=None) is not None


def test_new_ticket_is_unread_for_owner_and_has_first_message(db):
    ticket_id = _open(db, 1)
    assert count_owner_unread(db) == 1
    assert count_entity_unread(db, 1) == 0
    row = get_support_ticket(db, ticket_id=ticket_id, entity_id=1)
    assert row.status == "aberto"


def test_reply_flags_the_other_side_and_moves_resolved_to_info_genesis(db):
    ticket_id = _open(db, 1)
    owner_row = get_support_ticket(db, ticket_id=ticket_id, entity_id=None)
    mark_support_ticket_read(owner_row, is_owner=True)
    set_support_ticket_status(owner_row, "resolvido")
    add_support_message(db, ticket=owner_row, user_id=1, user_name="Owner", is_owner=True, body="Já está resolvido?")
    db.commit()
    assert count_entity_unread(db, 1) == 1
    assert count_owner_unread(db) == 0

    entity_row = get_support_ticket(db, ticket_id=ticket_id, entity_id=1)
    mark_support_ticket_read(entity_row, is_owner=False)
    add_support_message(db, ticket=entity_row, user_id=10, user_name="Ana", is_owner=False, body="Ainda não.")
    db.commit()
    assert count_owner_unread(db) == 1
    assert entity_row.status == "informacao_genesis"


@pytest.mark.parametrize(
    ("subject", "category", "body", "message"),
    [
        ("", "Outro", "x", "Assunto obrigatório"),
        ("ok", "Inventada", "x", "Categoria inválida"),
        ("ok", "Outro", "   ", "Descrição obrigatória"),
    ],
)
def test_invalid_input_is_refused(db, subject, category, body, message):
    with pytest.raises(ValueError, match=message):
        create_support_ticket(
            db, entity_id=1, user_id=10, user_name="Ana", user_email="a@x.pt",
            subject=subject, category=category, body=body,
        )


def test_invalid_status_is_refused(db):
    ticket_id = _open(db, 1)
    row = get_support_ticket(db, ticket_id=ticket_id, entity_id=1)
    with pytest.raises(ValueError, match="Estado inválido"):
        set_support_ticket_status(row, "apagado")


def test_message_cannot_point_to_ticket_of_other_entity(db):
    from appgenesis.models.support import SupportMessage

    ticket_id = _open(db, 2)
    db.add(SupportMessage(entity_id=1, ticket_id=ticket_id, author_name="x", body="cruzada"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_status_label_is_descriptive_not_key(db):
    from appgenesis.services.support_tickets import build_support_context

    ticket_id = _open(db, 1)
    row = get_support_ticket(db, ticket_id=ticket_id, entity_id=None)
    set_support_ticket_status(row, "em_atendimento")
    db.commit()
    tickets = list_support_tickets(db, entity_id=None)
    assert tickets[0]["status_label"] == "Em atendimento"
    context = build_support_context(db, entity_id=None, is_owner=True, selected_ticket_id=ticket_id)
    assert ("em_atendimento", "Em atendimento") in context["support_status_options"]


def test_servicos_e_suporte_menu_has_casos_and_discussao_tabs():
    from appgenesis.services.process_tabs import resolve_process_tabs_v1

    tabs = resolve_process_tabs_v1("servicos_e_suporte", [])
    assert [(t.key, t.label, t.target) for t in tabs] == [
        ("casos", "Casos", "#suporte-card"),
        ("discussao", "Discussão", "#suporte-discussao-card"),
        ("ligacoes", "Ligações", "#suporte-ligacoes-card"),
    ]


def test_log_records_opening_and_status_changes(db):
    from appgenesis.services.support_tickets import build_support_context, change_support_ticket_status, list_events

    ticket_id = _open(db, 1)
    row = get_support_ticket(db, ticket_id=ticket_id, entity_id=None)
    change_support_ticket_status(db, ticket=row, status="em_atendimento", actor_user_id=1, actor_name="Owner")
    change_support_ticket_status(db, ticket=row, status="em_atendimento", actor_user_id=1, actor_name="Owner")
    db.commit()
    events = list_events(db, ticket=row)
    assert [e["action"] for e in events] == ["aberto", "estado"]
    assert events[0]["detail"] == "Pedido aberto"
    assert events[1]["detail"] == "Estado alterado de Aberto para Em atendimento"
    assert events[1]["actor_name"] == "Owner"
    context = build_support_context(db, entity_id=None, is_owner=True, selected_ticket_id=ticket_id)
    assert [e["action"] for e in context["support_selected_events"]] == ["aberto", "estado"]


def test_resolved_ticket_goes_to_casos_inativos(db):
    from appgenesis.services.support_tickets import build_support_context, change_support_ticket_status

    ticket_id = _open(db, 1)
    row = get_support_ticket(db, ticket_id=ticket_id, entity_id=None)
    change_support_ticket_status(db, ticket=row, status="resolvido", actor_user_id=1, actor_name="Owner")
    db.commit()
    context = build_support_context(db, entity_id=None, is_owner=True, selected_ticket_id=None)
    assert [t["id"] for t in context["support_inactive_tickets"]] == [ticket_id]
    assert context["support_active_tickets"] == []


def test_unread_total_for_legacy_clears_when_opened(db):
    from appgenesis.services.support_tickets import add_support_message, build_support_context

    ticket_id = _open(db, 1)
    owner_row = get_support_ticket(db, ticket_id=ticket_id, entity_id=None)
    add_support_message(db, ticket=owner_row, user_id=1, user_name="Owner", is_owner=True, body="Resposta.")
    db.commit()
    before = build_support_context(db, entity_id=1, is_owner=False)
    assert before["support_unread_total"] == 1
    assert before["support_entity_unread_count"] == 1
    after = build_support_context(db, entity_id=1, is_owner=False, selected_ticket_id=ticket_id)
    assert after["support_unread_total"] == 0


def _resolve(db, ticket_id):
    from appgenesis.services.support_tickets import change_support_ticket_status

    row = get_support_ticket(db, ticket_id=ticket_id, entity_id=None)
    change_support_ticket_status(db, ticket=row, status="resolvido", actor_user_id=1, actor_name="Owner")
    db.commit()
    return row


def test_entity_confirms_resolved_ticket_and_it_cannot_reopen(db):
    from appgenesis.services.support_tickets import add_support_message, confirm_support_ticket

    ticket_id = _open(db, 1)
    row = _resolve(db, ticket_id)
    assert row.resolved_at is not None
    confirm_support_ticket(db, ticket=row, actor_user_id=10, actor_name="Ana")
    db.commit()
    assert row.status == "fechado"
    with pytest.raises(ValueError, match="não pode ser respondido"):
        add_support_message(db, ticket=row, user_id=10, user_name="Ana", is_owner=False, body="Mais uma")


def test_confirm_refused_when_not_resolved(db):
    from appgenesis.services.support_tickets import confirm_support_ticket

    ticket_id = _open(db, 1)
    row = get_support_ticket(db, ticket_id=ticket_id, entity_id=1)
    with pytest.raises(ValueError, match="não está resolvido"):
        confirm_support_ticket(db, ticket=row, actor_user_id=10, actor_name="Ana")


def test_confirm_refused_after_deadline(db):
    from datetime import datetime, timedelta, timezone

    from appgenesis.services.support_tickets import confirm_support_ticket

    ticket_id = _open(db, 1)
    row = _resolve(db, ticket_id)
    row.resolved_at = datetime.now(timezone.utc) - timedelta(days=16)
    db.commit()
    with pytest.raises(ValueError, match="Prazo para confirmar terminou"):
        confirm_support_ticket(db, ticket=row, actor_user_id=10, actor_name="Ana")


def test_resolved_ticket_closes_automatically_after_15_days(db):
    from datetime import datetime, timedelta, timezone

    from appgenesis.services.support_tickets import build_support_context

    ticket_id = _open(db, 1)
    row = _resolve(db, ticket_id)
    row.resolved_at = datetime.now(timezone.utc) - timedelta(days=16)
    db.commit()
    context = build_support_context(db, entity_id=1, is_owner=False, selected_ticket_id=ticket_id)
    assert context["support_selected_ticket"]["status"] == "fechado"
    assert [e["actor_name"] for e in context["support_selected_events"]][-1] == "Sistema"


def test_deadline_label_for_resolved_ticket(db):
    from appgenesis.services.support_tickets import list_support_tickets

    ticket_id = _open(db, 1)
    _resolve(db, ticket_id)
    ticket = list_support_tickets(db, entity_id=1)[0]
    assert ticket["status"] == "resolvido"
    assert len(ticket["deadline_label"]) == 10


def test_ticket_code_is_global_sequence_with_two_digit_year(db):
    from appgenesis.services.support_tickets import _next_support_ticket_code

    first = _open(db, 1)
    second = _open(db, 2, subject="Outra entidade")
    db.commit()
    rows = {r.id: r.code for r in db.query(SupportTicket).all()}
    assert rows[first] == "G002600001"
    assert rows[second] == "G002600002"
    assert len(rows[first]) == 10
    assert _next_support_ticket_code(db, year=2027) == "G002700003"
    db.commit()


def test_ticket_code_appears_in_list_dict(db):
    ticket_id = _open(db, 1)
    db.commit()
    tickets = list_support_tickets(db, entity_id=1)
    assert tickets[0]["id"] == ticket_id
    assert tickets[0]["code"].startswith("G00") and len(tickets[0]["code"]) == 10


def test_owner_home_counts_open_and_closed_tickets(db):
    from appgenesis.services.support_tickets import build_support_context, change_support_ticket_status

    _open(db, 1)
    closed_id = _open(db, 2, subject="Fechado")
    row = get_support_ticket(db, ticket_id=closed_id, entity_id=None)
    change_support_ticket_status(db, ticket=row, status="fechado", actor_user_id=1, actor_name="Owner")
    db.commit()
    context = build_support_context(db, entity_id=None, is_owner=True)
    assert context["support_open_total"] == 1
    assert context["support_closed_total"] == 1
