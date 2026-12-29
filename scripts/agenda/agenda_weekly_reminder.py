from __future__ import annotations

import argparse
from datetime import datetime
from typing import Sequence
from zoneinfo import ZoneInfo

from sqlalchemy import select

from appgenesis.db.session import SessionLocal
from appgenesis.models.entity import Entity
from appgenesis.models import Department
from appgenesis.services.process_records_service import list_process_records
from appgenesis.domains.webhooks.agenda_delivery import send_agenda_message
from appgenesis.services.whatsapp_settings import (
    claim_weekly_message_slot,
    finish_weekly_message_slot,
    whatsapp_credentials_for_entity,
    public_whatsapp_settings,
)
from appgenesis.services.agenda_message_mapping import configured_summary
from appgenesis.services.agenda_weekly_summary import (
    build_department_weekly_message,
    next_calendar_week,
    scheduled_now,
    select_department_meetings,
    select_next_department_meetings,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pré-visualiza ou envia o resumo semanal individual da Agenda.")
    parser.add_argument("--entity-number", type=int, help="Nº da entidade no Gênesis.")
    parser.add_argument("--next", type=int, metavar="N", help="Pré-visualiza as próximas N reuniões, sem limite semanal.")
    parser.add_argument("--send-test", action="store_true", help="Envia o resumo ao número individual configurado na aba Mensagens.")
    parser.add_argument("--scheduled", action="store_true", help="Executa o resumo semanal de domingo para todas as entidades ativas.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.scheduled and (args.next is not None or args.send_test or args.entity_number is not None):
        return 2
    if not args.scheduled and args.entity_number is None:
        print("Indique --entity-number ou use --scheduled.")
        return 2
    with SessionLocal() as session:
        if args.scheduled:
            entity_ids = list(session.execute(
                select(Entity.id).where(Entity.is_active.is_(True)).order_by(Entity.id)
            ).scalars().all())
        else:
            entity_id = session.execute(
                select(Entity.id).where(Entity.entity_number == args.entity_number, Entity.is_active.is_(True))
            ).scalar_one_or_none()
            entity_ids = [int(entity_id)] if entity_id is not None else []
        if not entity_ids:
            print("Entidade ativa não encontrada para o Nº indicado.")
            return 0 if args.scheduled else 2
    overall_status = 0
    for selected_entity_id in entity_ids:
        with SessionLocal() as session:
            configuration = public_whatsapp_settings(session, selected_entity_id)
            now = datetime.now(ZoneInfo(configuration["timezone"]))
            today = now.date()
            if args.scheduled and not scheduled_now(configuration, now):
                continue
            week_start, week_end = next_calendar_week(today)
            week_key = week_start.isoformat()
            if not session.scalar(select(Department.id).where(
                Department.entity_id == selected_entity_id, Department.is_active.is_(True),
                Department.name == configuration["department_name"],
            )):
                if args.scheduled:
                    continue
                return 2
            records = list_process_records(session, entity_id=selected_entity_id, menu_key="agenda", state="ativo")
            if args.send_test or args.scheduled:
                configuration = whatsapp_credentials_for_entity(session, selected_entity_id)
            configuration = configured_summary(session, selected_entity_id, configuration)
            if not configuration:
                if args.scheduled:
                    continue
                print("Verifique as origens da Agenda em Mensagens.")
                return 2
        department = str(configuration.get("department_name") or "").strip()
        if not department:
            if not args.scheduled:
                print("Configure um departamento ativo na aba Mensagens desta entidade.")
                return 2
            continue
        if args.next:
            meetings = select_next_department_meetings(
                records, department_name=department, config=configuration, today=today, limit=args.next, current_time=now.time()
            )
        else:
            meetings = select_department_meetings(
                records, department_name=department, config=configuration, start_date=week_start, end_date=week_end
            )
        message = build_department_weekly_message(
            meetings,
            department_name=department, config=configuration,
            intro_text=configuration.get("intro_text", ""),
            weekly_window=not bool(args.next),
        )
        if not message:
            if not args.scheduled:
                print("Sem reuniões elegíveis; nenhuma mensagem preparada.")
            continue
        if args.scheduled:
            if not configuration.get("scheduled_enabled") or not all(
                configuration.get(key) for key in (
                    "scheduled_recipient", "access_token", "phone_number_id", "template_name", "template_language"
                )
            ):
                continue
            with SessionLocal() as session:
                if not claim_weekly_message_slot(session, selected_entity_id, week_key):
                    continue
            success, _, _ = send_agenda_message(
                selected_entity_id, "weekly",
                configuration["scheduled_recipient"], message,
                access_token=configuration["access_token"],
                phone_number_id=configuration["phone_number_id"],
                graph_api_version=configuration["graph_api_version"],
                template_name=configuration["template_name"],
                template_language=configuration["template_language"],
            )
            with SessionLocal() as session:
                finish_weekly_message_slot(session, selected_entity_id, week_key, accepted=success)
            if not success:
                overall_status = 1
            continue
        print(message)
        if not args.send_test:
            print("Modo de pré-visualização: nenhuma mensagem enviada.")
            continue
        if not configuration.get("enabled") or not all(
            configuration.get(key) for key in (
                "test_recipient_phone", "access_token", "phone_number_id", "template_name", "template_language"
            )
        ):
            print("Envio bloqueado: complete e ative a configuração individual na aba Mensagens.")
            return 2
        success, message_id, error = send_agenda_message(
            selected_entity_id, "test",
            configuration["test_recipient_phone"], message,
            access_token=configuration["access_token"],
            phone_number_id=configuration["phone_number_id"],
            graph_api_version=configuration["graph_api_version"],
            template_name=configuration["template_name"],
            template_language=configuration["template_language"],
        )
        if not success:
            print(f"Envio não confirmado: {error}")
            overall_status = 1
        else:
            print("Mensagem aceite pelo WhatsApp. Entrega pendente de confirmação.")
    return overall_status


if __name__ == "__main__":
    raise SystemExit(main())
