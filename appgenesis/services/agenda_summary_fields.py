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
