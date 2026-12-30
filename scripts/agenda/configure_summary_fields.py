"""Acrescenta campos a Mensagens numa entidade com definições próprias. Simula por omissão."""
import argparse
import json

from sqlalchemy import select

from appgenesis.db.session import SessionLocal
from appgenesis.models.entity import Entity
from appgenesis.models.sidebar_menu_setting import SidebarMenuSetting
from appgenesis.services.agenda_summary_fields import add_fields

################################################################################
# (2) APLICAÇÃO EXPLÍCITA POR NÚMERO DE ENTIDADE
################################################################################

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entity-number", type=int, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--web-session", action="store_true", help="Criar apenas o método e os controlos da sessão.")
    mode.add_argument("--agenda-sources", action="store_true", help="Criar apenas os seletores da Agenda.")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        row = db.execute(select(SidebarMenuSetting).join(Entity).where(
            Entity.entity_number == args.entity_number, Entity.is_active.is_(True),
            SidebarMenuSetting.menu_key == "sessoes", SidebarMenuSetting.is_deleted.is_(False),
            SidebarMenuSetting.is_active.is_(True),
        ).with_for_update(of=SidebarMenuSetting)).scalar_one()
        config = json.loads(row.menu_config)
        added = add_fields(config, agenda_sources=args.agenda_sources, web_session=args.web_session)
        if args.apply and added:
            row.menu_config = json.dumps(config, ensure_ascii=False)
            db.commit()
        print("Aplicação" if args.apply else "Simulação", args.entity_number, added)


if __name__ == "__main__":
    main()
