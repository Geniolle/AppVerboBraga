"""Escala de trabalho, fase 1: datas de culto de um mês (docs/specs/escala-v1.md).

Só calcula e apresenta as datas. Não grava nada. Os dias de culto vêm do calendário da entidade
(Dados da empresa > Dados organizativos) e os rótulos dos dias também são configuráveis.
Departamento, ano e mês chegam já escolhidos pelo utilizador; aqui só se validam.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.services.access_filter import can_act_on_menu_v1, sees_all_menus_v1
from appgenesis.services.dados_organizativos import (
    DIAS_DE_CULTO_ESTRUTURA,
    entity_work_days_v1,
    load_dados_empresa_config_v1,
    normalize_dias_de_culto_v1,
)

ESCALA_MENU_KEY = "escala"
ESCALA_ACTION = "exibir"
ANO_MINIMO = 2000
ANO_MAXIMO = 2100


# ###################################################################################
# (1) DATAS DE CULTO DE UM MÊS (função pura)
# ###################################################################################
def datas_de_culto_do_mes(work_days: Any, year: int, month: int, config: Optional[dict[str, Any]] = None) -> list[date]:
    """Datas do mês cujo dia da semana está nos dias de culto. Ordem cronológica, sem duplicados.

    work_days são chaves de dia (ex.: "quarta", "domingo"), normalizadas pela configuração visível.
    Sem dias configurados devolve lista vazia.
    """
    _validar_ano_mes(year, month)
    chaves = normalize_dias_de_culto_v1(work_days, config)
    if not chaves:
        return []
    weekday_por_chave = {chave: weekday for chave, weekday, _rotulo in DIAS_DE_CULTO_ESTRUTURA}
    dias_da_semana = {weekday_por_chave[chave] for chave in chaves}
    primeiro = date(year, month, 1)
    proximo = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    total = (proximo - primeiro).days
    return [
        primeiro + timedelta(days=indice)
        for indice in range(total)
        if (primeiro + timedelta(days=indice)).weekday() in dias_da_semana
    ]


def rotulo_do_dia(config: dict[str, Any], chave: str) -> str:
    """Rótulo configurado do dia (Dados organizativos); sem rótulo, o da estrutura fixa."""
    for dia in config.get("dias") or []:
        if dia.get("chave") == chave and str(dia.get("rotulo") or "").strip():
            return str(dia["rotulo"]).strip()
    return next((rotulo for chave_fixa, _wd, rotulo in DIAS_DE_CULTO_ESTRUTURA if chave_fixa == chave), chave)


def _validar_ano_mes(year: int, month: int) -> None:
    if not isinstance(year, int) or not ANO_MINIMO <= year <= ANO_MAXIMO:
        raise ValueError("Ano inválido.")
    if not isinstance(month, int) or not 1 <= month <= 12:
        raise ValueError("Mês inválido.")


# ###################################################################################
# (2) DEPARTAMENTOS PERMITIDOS AO UTILIZADOR
# ###################################################################################
def departamentos_permitidos(session: Session, *, entity_id: int, user_id: int) -> dict[int, str]:
    """Departamentos ativos que o utilizador pode escolher (id -> nome).

    Quem tem uma função com todos os menus vê todos os departamentos ativos da entidade.
    Os outros só veem os departamentos onde têm vínculo ativo (mesma regra de "Departamentos do utilizador").
    """
    if sees_all_menus_v1(session, entity_id=entity_id, user_id=user_id):
        rows = session.execute(
            select(Department.id, Department.name).where(
                Department.entity_id == int(entity_id), Department.is_active.is_(True)
            )
        ).all()
        return {int(dept_id): str(name) for dept_id, name in rows}

    member_id = session.scalar(
        select(EntityMember.id)
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .where(User.id == int(user_id), EntityMember.entity_id == int(entity_id))
        .limit(1)
    )
    if member_id is None:
        return {}
    rows = session.execute(
        select(Department.id, Department.name)
        .join(EntityDepartmentMembership, EntityDepartmentMembership.department_id == Department.id)
        .where(
            Department.entity_id == int(entity_id),
            Department.is_active.is_(True),
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.entity_member_id == int(member_id),
            EntityDepartmentMembership.is_active.is_(True),
        )
        .order_by(Department.name)
    ).all()
    return {int(dept_id): str(name) for dept_id, name in rows}


# ###################################################################################
# (3) CONSULTA: DEPARTAMENTO + ANO + MÊS -> DATAS (com validação de acesso)
# ###################################################################################
class EscalaAcessoNegado(PermissionError):
    """Utilizador sem Exibir no menu Escala, ou departamento que não lhe pertence."""


def consultar_datas_da_escala(
    session: Session,
    *,
    entity_id: int,
    user_id: int,
    department_id: int,
    year: int,
    month: int,
) -> dict[str, Any]:
    """Datas de culto do mês para o departamento escolhido. Lança EscalaAcessoNegado ou ValueError."""
    if not can_act_on_menu_v1(
        session, user_id=user_id, entity_id=entity_id, menu_key=ESCALA_MENU_KEY, action=ESCALA_ACTION
    ):
        raise EscalaAcessoNegado("Sem acesso ao menu Escala.")
    permitidos = departamentos_permitidos(session, entity_id=entity_id, user_id=user_id)
    if int(department_id) not in permitidos:
        raise EscalaAcessoNegado("Departamento fora das suas autorizações.")

    config = load_dados_empresa_config_v1(session, entity_id)
    work_days = entity_work_days_v1(session, entity_id)
    datas = datas_de_culto_do_mes(work_days, year, month, config)

    chave_por_weekday = {weekday: chave for chave, weekday, _r in DIAS_DE_CULTO_ESTRUTURA}
    itens = [
        {
            "data": data.isoformat(),
            "data_formatada": data.strftime("%d/%m/%Y"),
            "dia_semana": rotulo_do_dia(config, chave_por_weekday[data.weekday()]),
        }
        for data in datas
    ]
    if not work_days:
        mensagem = "A entidade ainda não tem dias de culto configurados (Dados organizativos)."
    elif not itens:
        mensagem = "Não há cultos neste mês."
    else:
        mensagem = ""
    return {
        "departamento": {"id": int(department_id), "nome": permitidos[int(department_id)]},
        "ano": year,
        "mes": month,
        "datas": itens,
        "mensagem": mensagem,
    }
