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
from appgenesis.models.entity_scoped import EntityDepartmentMembership  # noqa: E402
from appgenesis.domains.auth.entity_login import set_entity_user_password  # noqa: E402
from appgenesis.services.process_records_service import create_process_record  # noqa: E402

patch = pytest.MonkeyPatch()
make = next(t.factory.__wrapped__(patch) if hasattr(t.factory, "__wrapped__") else t.factory._get_wrapped_function()(patch))


YES, NO = "Confirmada", "Não posso"
EXTRA = {
    "custom_resposta": {"list_source_type": "manual", "manual_list_items": [YES, NO]},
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
        ("custom_data", "Data", "date", T), ("custom_funcao", "Função", "text", T), ("custom_pessoa", "Pessoa", "text", T),
        ("custom_departamento", "Departamento", "text", T), ("custom_hora", "Hora", "time", T),
        ("custom_resposta", "Presença", "list", T),
        ("custom_nota", "Nota do líder", "longtext", T)], "work", "igreja", order=3, view="calendario")),
    "minhas_x": ("Minhas Escalas", config([(T, "Registo")], [
        ("custom_data", "Data", "date", T), ("custom_funcao", "Função", "text", T),
        ("custom_departamento", "Departamento", "text", T), ("custom_hora", "Hora", "time", T),
        ("custom_resposta", "Presença", "list", T)], "event", "igreja", shortcut=True, order=1, view="calendario")),
    "reporte_x": ("Reporte Infantil", config([(T, "Registo")], [
        ("custom_dia", "Data", "date", T), ("custom_sala", "Sala", "text", T), ("custom_caso", "Informar ocorrência", "flag", T),
        ("custom_fecho", "Estado", "text", T)], "file-text", "geral", order=6)),
    "agenda": ("Agenda", config([(T, "Registo")], [
        ("custom_data_do_agendamento", "Data", "date", T), ("custom_titulo_da_agenda", "Título", "text", T),
        ("custom_hora_de_inicio", "Hora", "time", T), ("custom_localizacao", "Local", "text", T)], "calendar-days", "igreja", shortcut=True, order=2, view="calendario")),
    "musicas_x": ("Músicas", config([(T, "Repertório"), ("custom_novas", "Por aprender")], [
        ("custom_nome", "Nome", "text", T), ("custom_autor", "Autor", "text", T), ("custom_tom", "Tom", "text", T),
        ("custom_link", "Link", "text", T), ("custom_ensaiada", "Ensaiada", "flag", T),
        ("custom_sugestao", "Sugestão", "text", "custom_novas")], "music", "igreja", order=3)),
    "ausencias": ("Ausências", config([(T, "Registo")], [
        ("custom_inicio", "Data início", "date", T), ("custom_fim", "Data fim", "date", T),
        ("custom_motivo", "Motivo", "list", T), ("custom_explicacao", "Explique o motivo", "longtext", T),
        ("custom_dias", "Cultos em que falta", "list", T), ("custom_hora", "Hora", "time", T),
        ("custom_avisei", "Já avisei o líder", "flag", T)], "work", "geral", order=4, view="calendario")),
    "contactos_y": ("Voluntários de apoio", config([(T, "Registo")], [
        ("custom_nome", "Nome", "text", T), ("custom_telefone", "Telefone", "phone", T),
        ("custom_email", "Email", "email", T)], "users", "geral", order=5)),
}


MENUS["escala_x"][1]["auto_scale"] = {
    "scale": {"department": "custom_departamento", "person": "custom_pessoa", "role": "custom_funcao", "date": "custom_data"},
    "slots": {"menu": "lugares", "department": "d", "role": "f", "weekday": "w", "week": "s", "quantity": "q"},
    "sharing": {"field": "acumula", "options": {"Não": "none"}},
    "absences": {"menu": "ausencias", "start": "custom_inicio", "end": "custom_fim"},
    "availability": {"1 vez": 1}, "weekdays": {}, "weeks": {},
}
MENUS["minhas_x"][1]["own_records_view"] = {
    "menu": "escala_x", "person": "custom_pessoa", "date": "custom_data", "department": "custom_departamento",
    "answer": "custom_resposta", "confirmed": YES, "title": "Escala recusada", "swap": {"title": "Solicitação de troca", "leader_days": 7}}
MENUS["reporte_x"][1]["pending_rule"] = {
    "field_key": "custom_caso", "value": "Sim", "done_field_key": "custom_fecho", "done_value": "Concluído", "title": "Reporte ocorrência"}
MENUS["ausencias"][1]["subsequent_fields"] = [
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
    # Dois liderados a mais, para haver com quem substituir e listas com mais de tres linhas.
    for key, name in ((6, "Bruno Sales"), (7, "Clara Neves"), (8, "Duarte Pires"), (9, "Elsa Rocha")):
        t._person(s, key, name)
    for key, role in ((1, "Colaborador"), (2, "Líder"), (6, "Colaborador"), (7, "Colaborador"), (8, "Colaborador"), (9, "Colaborador")):
        s.add(EntityDepartmentMembership(
            entity_id=1, id=key, entity_member_id=key, department_id=1, role_name=role, is_active=True,
            positions=["Professor", "Receção"], availability="1 vez" if key in (6, 7) else None))
    for n, name, answer in ((3, "Marta Reis", ""), (10, "Marta Reis", YES), (13, "Marta Reis", ""), (24, "Marta Reis", ""),
                            (-4, "Marta Reis", YES), (4, "Bruno Sales", NO), (6, "Bruno Sales", ""), (13, "Clara Neves", ""),
                            (11, "Duarte Pires", ""), (18, "Duarte Pires", ""), (20, "Elsa Rocha", ""), (12, "Tiago Lemos", ""),
                            (26, "Tiago Lemos", YES)):
        rec("escala_x", {"custom_data": iso(n), "custom_funcao": "Receção" if n % 2 else "Professor", "custom_pessoa": name,
                         "custom_departamento": "Crianças", "custom_hora": "09:30", "custom_resposta": answer,
                         "custom_nota": "Chegar vinte minutos antes para preparar as cadeiras."}, author=3)
    for n, room in ((-1, "Sala 2 (4 a 7 anos)"), (-8, "Sala 1 (1 a 3 anos)")):
        rec("reporte_x", {"custom_dia": iso(n), "custom_sala": room, "custom_caso": "1"})
    for n, title, hour, place in ((0, "Encontro de Natal", "20:00", "Templo"), (6, "Culto de quarta", "20:00", "Templo"),
                                  (9, "Reunião de líderes de todos os departamentos", "19:30", "Sala 2"),
                                  (17, "Culto de domingo", "10:00", "Templo"), (-7, "Culto de quarta", "20:00", "Templo")):
        rec("agenda", {"custom_data_do_agendamento": iso(n), "custom_titulo_da_agenda": title, "custom_hora_de_inicio": hour,
                       "custom_localizacao": place}, author=3)
    for i in range(1, 64):
        rec("musicas_x", {"custom_nome": f"Cântico {i:02d}", "custom_autor": f"Autor {i % 7 + 1}", "custom_tom": "CDEFGAB"[i % 7],
                          "custom_link": "https://example.com/cantico", "custom_ensaiada": "1" if i % 3 else "0"}, author=3)
    rec("musicas_x", {"custom_sugestao": "Cântico novo para a Páscoa"}, author=3, tab="custom_novas")
    rec("musicas_x", {"custom_nome": "Cântico antigo", "custom_tom": "C"}, author=3, state="inativo")
    rec("ausencias", {"custom_inicio": iso(-2), "custom_fim": iso(4), "custom_motivo": "Viagem"})
    rec("ausencias", {"custom_inicio": iso(-60), "custom_fim": iso(-55), "custom_motivo": "Trabalho"})
    rec("contactos_y", {"custom_nome": "Pessoa de Exemplo", "custom_telefone": "+351 900 000 000",
                        "custom_email": "pessoa@exemplo.test"}, author=3)
    s.commit()

V = "v2:exibir,criar,editar,eliminar"
patch.setattr("appgenesis.services.auto_scale.loader.list_department_role_values",
              lambda *a, **k: {("Crianças", "Professor"): "Não", ("Crianças", "Receção"): "Não"})
t.PROFILES[:] = [
    {"key": "p_col", "status": "ativo", "menu_origin": menu, "authorization_level": V,
     "condicao": "registo_utilizador" if menu in ("escala_x", "minhas_x", "ausencias") else "todos_registos",
     "objeto": ",".join(f"{menu}.{f['key']}" for f in cfg["additional_fields"]
                        if f["field_type"] != "header" and f["key"] != "custom_nota")}
    for menu, (_l, cfg) in MENUS.items() if menu not in ("contactos_y", "escala_x")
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
