"""Servidor local de teste: o AppGenesis real (master) com SQLite em memoria e dados inventados,
mais o app compilado para web, na mesma origem. So 127.0.0.1."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT, DIST, PORT = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import pytest  # noqa: E402
import test_api_app_v1 as t  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402

from appgenesis.app import create_app  # noqa: E402
from appgenesis.models import Entity, EntityMember, EntityUser, Member, MemberEntity, SidebarMenuSetting, User  # noqa: E402
from appgenesis.domains.auth.entity_login import set_entity_user_password  # noqa: E402
from appgenesis.services.process_records_service import create_process_record  # noqa: E402

patch = pytest.MonkeyPatch()
make = next(t.factory.__wrapped__(patch) if hasattr(t.factory, "__wrapped__") else t.factory._get_wrapped_function()(patch))


EXTRA = {
    "custom_titulo": {"is_required": True},
    "custom_motivo": {"list_source_type": "manual", "is_required": True,
                      "manual_list_items": ["Viagem", "Trabalho", "Saúde", "Outro"]},
    "custom_dias": {"list_source_type": "manual", "button_style": "checkbox",
                    "manual_list_items": ["Domingo de manhã", "Domingo à tarde", "Quarta à noite"]},
}


def config(tabs, fields, icon, section, columns=None, **app):
    headers = [{"key": key, "label": label, "field_type": "header"} for key, label in tabs]
    rows = [{"field_key": key, "header_key": tab} for key, _l, _t, tab in fields]
    return {
        "requires_admin": False, "shared_records": True, "process_list_config": {"layout": "list"},
        "sidebar_section": section, "sidebar_icon": icon,
        "additional_fields": headers + [
            {"key": k, "label": lb, "field_type": ty, **EXTRA.get(k, {})} for k, lb, ty, _ in fields],
        "visible_fields": [f[0] for f in fields], "process_visible_fields": [f[0] for f in fields],
        "visible_field_headers": {f[0]: f[3] for f in fields}, "process_visible_field_rows": rows,
        "mobile_app": {"enabled": True, "shortcut": False, "order": 50, "view": "lista", **app},
    }


T = "custom_registo"
MENUS = {
    "escala_x": ("Escala", config([(T, "Registo")], [
        ("custom_data", "Data", "date", T), ("custom_funcao", "Função", "text", T),
        ("custom_departamento", "Departamento", "text", T), ("custom_hora", "Hora", "time", T),
        ("custom_nota", "Nota do líder", "longtext", T)], "event", "igreja", shortcut=True, order=1, view="calendario")),
    "agenda_x": ("Agenda", config([(T, "Registo")], [
        ("custom_dia", "Data", "date", T), ("custom_titulo", "Evento", "text", T), ("custom_hora", "Hora", "time", T),
        ("custom_local", "Local", "text", T)], "calendar-days", "igreja", shortcut=True, order=2, view="calendario")),
    "musicas_x": ("Músicas", config([(T, "Repertório"), ("custom_novas", "Por aprender")], [
        ("custom_nome", "Nome", "text", T), ("custom_autor", "Autor", "text", T), ("custom_tom", "Tom", "text", T),
        ("custom_link", "Link", "text", T), ("custom_ensaiada", "Ensaiada", "flag", T),
        ("custom_sugestao", "Sugestão", "text", "custom_novas")], "music", "igreja", order=3)),
    "ausencias_x": ("Ausências", config([(T, "Registo")], [
        ("custom_inicio", "Data início", "date", T), ("custom_fim", "Data fim", "date", T),
        ("custom_motivo", "Motivo", "list", T), ("custom_explicacao", "Explique o motivo", "longtext", T),
        ("custom_dias", "Cultos em que falta", "list", T), ("custom_hora", "Hora", "time", T),
        ("custom_avisei", "Já avisei o líder", "flag", T)], "work", "geral", order=4, view="calendario")),
    "contactos_y": ("Voluntários de apoio", config([(T, "Registo")], [
        ("custom_nome", "Nome", "text", T), ("custom_telefone", "Telefone", "phone", T),
        ("custom_email", "Email", "email", T)], "users", "geral", order=5)),
}


MENUS["ausencias_x"][1]["subsequent_fields"] = [
    {"key": "r1", "trigger_field": "custom_motivo", "field_key": "custom_explicacao", "operator": "equals",
     "trigger_value": "Outro"}]


def person(session, key, name, email):
    session.get(Member, key).full_name = name
    session.get(EntityMember, (1, key)).full_name = name
    session.get(Member, key).email = email
    session.get(User, key).login_email = email
    session.get(EntityUser, (1, key)).login_email = email


today = date.today()
with make() as s:
    s.get(Entity, 1).name = "Comunidade Exemplo"
    s.get(Entity, 2).name = "Comunidade Exemplo Norte"
    s.query(SidebarMenuSetting).delete()
    from appgenesis.models.process_record import ProcessRecord
    s.query(ProcessRecord).delete()
    person(s, t.COLABORADOR, "Marta Reis", "marta@exemplo.test")
    person(s, t.LIDER, "Tiago Lemos", "tiago@exemplo.test")
    person(s, t.ADMIN, "Sara Vidal", "sara@exemplo.test")
    # Marta tambem entra na segunda entidade: testa a escolha.
    s.add(MemberEntity(member_id=1, entity_id=2, status="active"))
    s.add(EntityMember(entity_id=2, id=50, legacy_member_id=1, full_name="Marta Reis"))
    s.flush()
    s.add(EntityUser(entity_id=2, id=50, member_id=50, login_email="marta@exemplo.test", account_status="active"))
    s.flush()
    set_entity_user_password(s, 2, 50, t.PASSWORD)
    for key, (label, cfg) in MENUS.items():
        s.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=label, menu_config=json.dumps(cfg)))
    s.flush()

    def rec(menu, values, author=1, tab=T, state="ativo"):
        create_process_record(s, entity_id=1, menu_key=menu, section_key=tab, created_by_user_id=author,
                              values=values, state=state)
    iso = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    for n, who in ((3, 1), (10, 1), (13, 3), (24, 1), (38, 1), (-4, 1), (-18, 1), (-40, 3)):
        rec("escala_x", {"custom_data": iso(n), "custom_funcao": "Receção" if n % 2 else "Apoio à Ceia",
                         "custom_departamento": "Diaconato", "custom_hora": "09:30",
                         "custom_nota": "Chegar vinte minutos antes para preparar as cadeiras."}, author=who)
    for n, title, hour, place in ((0, "Encontro de Natal", "20:00", "Templo"), (6, "Culto de quarta", "20:00", "Templo"),
                                  (9, "Reunião de líderes de todos os departamentos", "19:30", "Sala 2"),
                                  (17, "Culto de domingo", "10:00", "Templo"), (-7, "Culto de quarta", "20:00", "Templo")):
        rec("agenda_x", {"custom_dia": iso(n), "custom_titulo": title, "custom_hora": hour, "custom_local": place}, author=3)
    for i in range(1, 64):
        rec("musicas_x", {"custom_nome": f"Cântico {i:02d}", "custom_autor": f"Autor {i % 7 + 1}", "custom_tom": "CDEFGAB"[i % 7],
                          "custom_link": "https://example.com/cantico", "custom_ensaiada": "1" if i % 3 else "0"}, author=3)
    rec("musicas_x", {"custom_sugestao": "Cântico novo para a Páscoa"}, author=3, tab="custom_novas")
    rec("musicas_x", {"custom_nome": "Cântico antigo", "custom_tom": "C"}, author=3, state="inativo")
    rec("ausencias_x", {"custom_inicio": iso(-2), "custom_fim": iso(4), "custom_motivo": "Viagem"})
    rec("ausencias_x", {"custom_inicio": iso(-60), "custom_fim": iso(-55), "custom_motivo": "Trabalho"})
    rec("contactos_y", {"custom_nome": "Pessoa de Exemplo", "custom_telefone": "+351 900 000 000",
                        "custom_email": "pessoa@exemplo.test"}, author=3)
    s.commit()

V = "v2:exibir,criar,editar,eliminar"
t.PROFILES[:] = [
    {"key": "p_col", "status": "ativo", "menu_origin": menu, "authorization_level": V,
     "condicao": "registo_utilizador" if menu in ("escala_x", "ausencias_x") else "todos_registos",
     "objeto": ",".join(f"{menu}.{f['key']}" for f in cfg["additional_fields"]
                        if f["field_type"] != "header" and f["key"] != "custom_nota")}
    for menu, (_l, cfg) in MENUS.items() if menu != "contactos_y"
] + [{"key": "p_lid", "status": "ativo", "menu_origin": menu, "authorization_level": V, "condicao": "todos_registos"} for menu in MENUS]

# Uma ligacao por pedido, como em producao. Em memoria so ha uma, e pedidos ao mesmo tempo baralham-na.
import sqlite3  # noqa: E402
import tempfile  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from appgenesis.routes import mobile_routes  # noqa: E402

DB = Path(tempfile.mkdtemp(prefix="genesis-demo-")) / "demo.db"
with sqlite3.connect(DB) as target, make() as s:
    s.connection().connection.driver_connection.backup(target)
make.configure(bind=create_engine(f"sqlite:///{DB}", connect_args={"timeout": 20}))
assert mobile_routes.SessionLocal is make

site = create_app()


async def app(scope, receive, send):
    """/api vai para o AppGenesis; o resto e o app compilado."""
    if scope["type"] != "http" or scope["path"].startswith("/api/"):
        return await site(scope, receive, send)
    target = (DIST / scope["path"].lstrip("/")).resolve()
    ok = target.is_file() and target.is_relative_to(DIST.resolve())
    await FileResponse(target if ok else DIST / "index.html", headers={"Cache-Control": "no-store"})(scope, receive, send)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning", access_log=False)
