"""Acrescenta campos a Mensagens numa entidade com definições próprias. Simula por omissão."""
import argparse
import json

from sqlalchemy import select

from appgenesis.db.session import SessionLocal
from appgenesis.models.entity import Entity
from appgenesis.models.sidebar_menu_setting import SidebarMenuSetting

################################################################################
# (1) CAMPOS ADICIONAIS DO CABEÇALHO EXISTENTE
################################################################################

LABELS = {
    "preview_one": "Teste singular ({quantidade}, {departamento})",
    "preview_many": "Teste plural ({quantidade}, {departamento})",
    "weekly_one": "Semana singular ({quantidade}, {departamento})",
    "weekly_many": "Semana plural ({quantidade}, {departamento})",
    "item_text": "Detalhes ({numero}, {titulo}, {assuntos}, {data}, {hora}, {local})",
    "missing_time": "Texto para horário em falta",
    "missing_location": "Texto para local em falta",
}


def add_fields(config):
    fields = config["additional_fields"]
    rows = config["process_visible_field_rows"]
    header = "custom_mensagens"
    keys = {f["key"] for f in fields}
    if not config.get("local_process_fields") or header not in keys or not any(
        row.get("header_key") == header and row.get("field_key") == "custom_wa_intro_text" for row in rows
    ):
        raise ValueError("Confirme os campos locais e o cabeçalho Mensagens.")
    added = 0
    for name, label in LABELS.items():
        key = "custom_wa_" + name
        if key in keys:
            continue
        fields.append({"key": key, "field_type": "longtext", "label": label})
        rows.append({"field_key": key, "header_key": header})
        for prop in ("visible_fields", "process_visible_fields"):
            if prop in config and key not in config[prop]:
                config[prop].append(key)
        for prop in ("visible_field_headers", "process_visible_field_header_map"):
            if prop in config:
                config[prop][key] = header
        added += 1
    return added


################################################################################
# (2) APLICAÇÃO EXPLÍCITA POR NÚMERO DE ENTIDADE
################################################################################

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entity-number", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        row = db.execute(select(SidebarMenuSetting).join(Entity).where(
            Entity.entity_number == args.entity_number, Entity.is_active.is_(True),
            SidebarMenuSetting.menu_key == "sessoes", SidebarMenuSetting.is_deleted.is_(False),
            SidebarMenuSetting.is_active.is_(True),
        ).with_for_update(of=SidebarMenuSetting)).scalar_one()
        config = json.loads(row.menu_config)
        added = add_fields(config)
        if args.apply and added:
            row.menu_config = json.dumps(config, ensure_ascii=False)
            db.commit()
        print("Aplicação" if args.apply else "Simulação", args.entity_number, added)


if __name__ == "__main__":
    main()
