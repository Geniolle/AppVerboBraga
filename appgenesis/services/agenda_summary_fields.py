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


def add_fields(config, *, agenda_sources=False, web_session=False):
    from appgenesis.services.agenda_message_mapping import SOURCES

    fields = config["additional_fields"]
    rows = config["process_visible_field_rows"]
    header = "custom_mensagens"
    keys = {f["key"] for f in fields}
    if not config.get("local_process_fields") or header not in keys or not any(
        row.get("header_key") == header and row.get("field_key") == "custom_wa_intro_text" for row in rows
    ):
        raise ValueError("Confirme os campos locais e o cabeçalho Mensagens.")
    added = 0
    additions = (
        [(key, label, "list") for key, (_, _, label) in SOURCES.items()]
        if agenda_sources else [("custom_wa_" + name, label, "longtext") for name, label in LABELS.items()]
    )
    lists = {}
    if web_session:
        from appgenesis.services.message_transport import TRANSPORT_FIELD
        from appgenesis.services.message_transport import SESSION_FIELD

        additions = [(TRANSPORT_FIELD, "Método de envio", "list"), (SESSION_FIELD, "Sessão WhatsApp Web", "list")]
        lists = {
            TRANSPORT_FIELD: ["cloud_api | Cloud API", "whatsapp_web | WhatsApp Web"],
            SESSION_FIELD: [
                "start | Iniciar ligação", "status | Consultar estado", "qr | Mostrar QR Code",
                "stop | Parar sessão", "idle | Inativa", "starting | A aguardar ligação",
                "ready | Ligada", "closing | A encerrar", "failed | Sessão indisponível",
                "disabled | Emparelhamento desativado ou método por guardar",
            ],
        }
    for key, label, field_type in additions:
        if key in keys:
            continue
        item = {"key": key, "field_type": field_type, "label": label}
        if key in lists:
            item.update(header_key=header, list_source_type="manual", manual_list_items=lists[key],
                        manual_list_items_csv=", ".join(lists[key]), is_required=key == TRANSPORT_FIELD)
        if agenda_sources:
            item.update(is_required=True, header_key=header)
        fields.append(item)
        rows.append({"field_key": key, "header_key": header})
        for prop in ("visible_fields", "process_visible_fields"):
            if prop in config and key not in config[prop]:
                config[prop].append(key)
        for prop in ("visible_field_headers", "process_visible_field_header_map"):
            if prop in config:
                config[prop][key] = header
        added += 1
    return added
