"""Criação e seleção das requests próprias, usando o serviço oficial."""
from appgenesis.services.transport_requests import (
    TRANSPORT_STATUS_OPEN, can_use_transports_v1, transport_enabled,
    list_requests, create_request, set_current_request, get_current_request,
)
from .catalog import normalize
from .diagnostics import result


def allowed(session, ctx):
    return bool(transport_enabled() and ctx.actor and
                can_use_transports_v1(session, ctx.actor, ctx.entity_id))


def _own_rows(session, ctx):
    return [r for r in list_requests(session, entity_id=ctx.entity_id) if r.created_by_user_id == ctx.user_id]


def inspect_requests(session, ctx):
    current = get_current_request(session, user_id=ctx.user_id, entity_id=ctx.entity_id)
    return result("Requests próprias nesta entidade e ambiente.",
                  [{"request":r.code,"description":r.description,"status":r.status,
                    "current":bool(current and current.id == r.id)} for r in _own_rows(session,ctx)])


def prepare_transport(session, ctx, key, params):
    rows = _own_rows(session,ctx)
    current = get_current_request(session,user_id=ctx.user_id,entity_id=ctx.entity_id)
    fingerprint = {"requests":[(r.id,r.code,r.description,r.status) for r in rows],
                   "current":current.id if current else None}
    if key == "transport.create":
        description = " ".join(params["description"].split())
        if not description or len(description) > 200:
            return result("Indique uma descrição até 200 caracteres.",state="REFERENCIA_INVALIDA")
        if any(normalize(r.description)==normalize(description) and r.status==TRANSPORT_STATUS_OPEN for r in rows):
            return result("Já existe uma request aberta com esta descrição.",state="SEM_ALTERACAO")
        return result("Será criada uma request de configuração e ficará selecionada.",
                      [{"description":description}], "AGUARDANDO_CONFIRMACAO",
                      payload={"description":description},fingerprint=fingerprint)
    matches = [r for r in rows if r.code.casefold()==params["request"].strip().casefold()
               and r.status==TRANSPORT_STATUS_OPEN]
    if len(matches) != 1:
        return result("Selecione uma request própria aberta.",state="INCONCLUSIVO",option_field="request",
                      options=[r.code for r in rows if r.status==TRANSPORT_STATUS_OPEN])
    row = matches[0]
    if current and current.id == row.id:
        return result("A request já está selecionada.",state="SEM_ALTERACAO")
    return result("A request será selecionada para as próximas gravações de configuração.",
                  [{"request":row.code,"description":row.description}], "AGUARDANDO_CONFIRMACAO",
                  payload={"request_id":row.id},fingerprint=fingerprint)


def execute_transport(session,ctx,key,payload):
    with session.begin_nested() as transaction:
        if key == "transport.create":
            row=create_request(session,entity_id=ctx.entity_id,user=ctx.actor,description=payload["description"])
        else:
            row=set_current_request(session,user_id=ctx.user_id,request_id=payload["request_id"],entity_id=ctx.entity_id)
        current=get_current_request(session,user_id=ctx.user_id,entity_id=ctx.entity_id)
        if current is None or current.id != row.id:
            transaction.rollback()
            return result("Não foi possível verificar a request selecionada.",state="ERRO")
    return result("Request selecionada e verificada.", [{"request":row.code,"status":row.status}], "CONCLUIDO")
