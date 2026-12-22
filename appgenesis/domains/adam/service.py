"""Conversação, planos persistidos, confirmação única e histórico limitado."""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select, text
from appgenesis.models import Entity
from appgenesis.services.entity_menu_data import get_entity_menu_data, set_entity_menu_data
from appgenesis.services.request_cache import bypass_request_cache
from . import dialogue, names, similarity
from .catalog import GUIDE_KEY, REGISTRY, interpret, normalize
from .context import can_administer, can_use, permitted
from .diagnostics import diagnose, result
from .execution import prepare, execute
from .membership import only_role


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def describe(session, ctx):
    return [{"key": c.key, "label": c.label, "fields": list(c.inputs), "writes": c.writes,
             "version": c.version, "permission": {"menu": c.menu, "action": c.action},
             "confirmation": c.writes, "audit": "actor_entity", "output": ["state", "message", "evidence"]}
            for c in REGISTRY.values() if permitted(session, ctx, c)]


def _lock(session, ctx):
    # Serialize Adam operations per entity without locking the Entity row.
    # Other transactions can hold a KEY SHARE lock on that row while inserting
    # entity-scoped audit records, which must not stall Adam requests.
    if session.get_bind().dialect.name == "postgresql":
        session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :entity_id)"),
            {"namespace": 1094990157, "entity_id": int(ctx.entity_id)},
        )
        return
    session.execute(select(Entity.id).where(Entity.id == ctx.entity_id).with_for_update()).scalar_one()


def _history(session, ctx):
    data = get_entity_menu_data(session, ctx.entity_id, "adam", f"actor_{ctx.user_id}", {})
    return data if isinstance(data, dict) else {}


def _save(session, ctx, data):
    set_entity_menu_data(session, ctx.entity_id, "adam", f"actor_{ctx.user_id}", data)


def _log(data, capability, response, operation=None, plan_digest=None):
    records = list(data.get("history") or [])
    records.append({"time": datetime.now(timezone.utc).isoformat(), "capability": capability,
                    "operation": _digest(operation)[:20] if operation else None, "plan_digest": plan_digest, "state": response["state"]})
    data["history"] = records[-100:]


def configure(session, ctx, settings):
    if not can_administer(session, ctx):
        raise HTTPException(403, "Sem autorização para configurar Adam.")
    _lock(session, ctx)
    set_entity_menu_data(session, ctx.entity_id, "adam", "settings", settings)
    response = result("Configuração do Adam atualizada.")
    data = _history(session, ctx)
    _log(data, "adam.settings", response)
    _save(session, ctx, data)
    return response


def status(session, ctx):
    enabled = can_use(session, ctx)
    admin = can_administer(session, ctx)
    return {"available": enabled, "can_administer": admin, "settings": ctx.settings if admin else {},
            "capabilities": describe(session, ctx) if enabled else [],
            "history": (_history(session, ctx).get("history") or []) if enabled else []}


# Palavras que abandonam a pergunta em curso, em vez de preencher o campo em falta.
CANCEL_WORDS = frozenset({"cancelar", "cancela", "cancele", "sair", "esquece", "parar"})
MAX_PARAM_LENGTH = 300


def _ask_choice(ctx, capability, params, field, options):
    """Pergunta qual e guarda o que já se sabe, para a escolha seguinte continuar o pedido."""
    missing = [field, *(item for item in capability.inputs if item != field and not params.get(item, "").strip())]
    dialogue.put(ctx.entity_id, ctx.user_id, dialogue.DialogueState(capability.key, params, missing))
    text_value = ("Qual destas opções?" if len(options) > 1 else
                  "Não encontrei exatamente esse nome. Escolha a opção ou escreva outro nome.")
    return result(text_value, state="INCONCLUSIVO", capability=capability.key, options=options, option_field=field)


def _with_names(session, ctx, chosen, message, params):
    """Completa o pedido com os nomes da frase: (parâmetros, resposta). Com resposta, falta escolher."""
    params, choices = names.fill(session, ctx, chosen, message, params)
    if choices:
        return params, _ask_choice(ctx, chosen, params, *next(iter(choices.items())))
    if ("department" in chosen.optional and not params.get("department")
            and "departamento" in normalize(message).split()):
        # O departamento pedido não foi reconhecido: responder pelo total seria outra pergunta.
        dialogue.put(ctx.entity_id, ctx.user_id, dialogue.DialogueState(chosen.key, params, ["department"]))
        return params, result("Não reconheci esse departamento. Qual é?", state="INCONCLUSIVO",
                              capability=chosen.key, fields=["department"])
    return params, None


def _explained_process(session, ctx, chosen, message):
    """"Como funciona o Reporte Infantil?" pede o processo, não um assunto geral da ajuda."""
    guide = REGISTRY[GUIDE_KEY]
    if chosen.key != "knowledge.explain" or not permitted(session, ctx, guide):
        return chosen
    if any(names.fill(session, ctx, chosen, message, {})):
        return chosen
    return guide if any(names.fill(session, ctx, guide, message, {})) else chosen


def _suggest(session, ctx, message, available):
    """Sugestões da IA de semelhança, só entre as capacidades que o utilizador já pode usar."""
    if not similarity.ready() or not message.strip():
        return []
    by_key = {item["key"]: item for item in available}
    fields = {field for key in by_key for field in (*REGISTRY[key].inputs, *REGISTRY[key].optional)}
    return [by_key[key] for key in similarity.suggest(names.mask(session, ctx, message, fields), set(by_key))]


def _understand(session, ctx, message, params, current):
    """Frase livre: devolve (capacidade, parâmetros, resposta). Com resposta, a conversa para aí."""
    text_value = message.strip()
    if current and normalize(text_value) in CANCEL_WORDS:
        dialogue.clear(ctx.entity_id, ctx.user_id)
        return None, params, result("Pedido abandonado.", state="CANCELADO")
    chosen, options = interpret(message)
    if chosen:
        if permitted(session, ctx, chosen):
            chosen = _explained_process(session, ctx, chosen, message)
            params, response = _with_names(session, ctx, chosen, message, params)
            return (None, params, response) if response else (chosen.key, params, None)
        return None, params, result("Sem autorização para esta ação.", state="SEM_PERMISSAO")
    if not options and current and text_value and len(text_value) <= MAX_PARAM_LENGTH:
        field, capability = current.missing[0], REGISTRY[current.capability]
        if not permitted(session, ctx, capability):
            return None, params, result("Sem autorização para esta ação.", state="SEM_PERMISSAO")
        value, choices = names.answer(session, ctx, capability, field, text_value)
        if choices:
            return None, params, _ask_choice(ctx, capability, {**current.params, **params}, field, choices)
        if value is not None:
            return capability.key, {field: value, **params}, None
        dialogue.clear(ctx.entity_id, ctx.user_id)
    keys = {item.key for item in options}
    available = describe(session, ctx)
    suggested = [item for item in available if item["key"] in keys]
    if not options:
        similar = _suggest(session, ctx, message, available)
        if similar:
            return None, params, result("Não tenho a certeza. Quis dizer…?", state="INCONCLUSIVO",
                                        capabilities=similar, suggested=True)
    return None, params, result("Escolha uma capacidade disponível.", state="INCONCLUSIVO", capabilities=suggested or available)


def converse(session, ctx, message, capability_key, params, suggested=False):
    if not can_use(session, ctx):
        raise HTTPException(403, "Adam indisponível.")
    current = dialogue.get(ctx.entity_id, ctx.user_id)
    if capability_key is None:
        capability_key, params, answer = _understand(session, ctx, message, params, current)
        if answer is not None:
            return answer
    capability = REGISTRY.get(capability_key)
    if capability is None or not permitted(session, ctx, capability):
        raise HTTPException(403, "Capacidade indisponível ou sem autorização.")
    if set(params) - {*capability.inputs, *capability.optional}:
        raise HTTPException(422, "Parâmetros desconhecidos.")
    if suggested:
        # Sugestão escolhida: a frase original traz os nomes. Uma escrita continua a pedir confirmação.
        params, answer = _with_names(session, ctx, capability, message, params)
        if answer is not None:
            return answer
    if current and current.capability == capability.key:
        params = {**current.params, **params}
    missing = [field for field in capability.inputs if not params.get(field, "").strip()]
    if capability.key == "user.remove_department" and missing == ["role"]:
        # Só há um vínculo a retirar: não é preciso perguntar o cargo. A confirmação mostra-o.
        role = only_role(session, ctx, params)
        if role:
            params, missing = {**params, "role": role}, []
    if missing:
        known = {field: value for field, value in params.items() if value.strip()}
        dialogue.put(ctx.entity_id, ctx.user_id, dialogue.DialogueState(capability.key, known, missing))
        return result("Indique os dados necessários.", state="INCONCLUSIVO", capability=capability.key, fields=missing)
    dialogue.clear(ctx.entity_id, ctx.user_id)
    _lock(session, ctx)
    data = _history(session, ctx)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
    if sum(datetime.fromisoformat(record["time"]) > cutoff for record in data.get("history", [])) >= 60:
        return result("Limite temporário de pedidos atingido. Aguarde um minuto.", state="BLOQUEADO")
    if data.get("plan") and datetime.fromisoformat(data["plan"]["expires"]) <= datetime.now(timezone.utc):
        data.pop("plan")
    if capability.writes:
        response = prepare(session, ctx, capability.key, params)
        if response["state"] == "AGUARDANDO_CONFIRMACAO":
            nonce = secrets.token_urlsafe(24)
            normalized_params = response.pop("normalized_params", params)
            data["plan"] = {"id": nonce, "key": capability.key, "params": normalized_params,
                            "digest": _digest(response), "expires": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()}
            response["confirmation"] = nonce
            response.pop("fingerprint")
            response.pop("payload")
    else:
        response = diagnose(session, ctx, capability.key, params)
    field = response.get("option_field")
    if field in capability.inputs or field in capability.optional:
        # Referência por esclarecer: a resposta seguinte completa este pedido, sem repetir o resto.
        known = {name: value for name, value in params.items() if name != field}
        dialogue.put(ctx.entity_id, ctx.user_id, dialogue.DialogueState(capability.key, known, [field]))
        response["capability"] = capability.key
        if not response.get("options"):
            response["fields"] = [field]
    _log(data, capability.key, response)
    _save(session, ctx, data)
    return response


def preventive(session, ctx):
    capability = REGISTRY["configuration.check"]
    if not ctx.settings.get("preventive") or not permitted(session, ctx, capability):
        return result("Monitorização desativada.", state="INDISPONIVEL")
    _lock(session, ctx)
    data = _history(session, ctx)
    now = datetime.now(timezone.utc)
    last = data.get("preventive", {})
    if last.get("time") and now - datetime.fromisoformat(last["time"]) < timedelta(minutes=30):
        return result("Verificação recente.", state="SEM_ALTERACAO")
    response = diagnose(session, ctx, capability.key, {})
    digest = _digest(response)
    data["preventive"] = {"time": now.isoformat(), "digest": digest}
    if last.get("digest") == digest:
        response = result("Sem alterações desde a última verificação.", state="SEM_ALTERACAO")
    else:
        _log(data, capability.key, response)
    _save(session, ctx, data)
    return response


def confirm(session, ctx, nonce, cancel=False):
    if not can_use(session, ctx):
        raise HTTPException(403, "Adam indisponível.")
    _lock(session, ctx)
    data = _history(session, ctx)
    plan = data.pop("plan", None)
    if not plan or not secrets.compare_digest(plan["id"], nonce):
        return result("Confirmação inválida ou já utilizada.", state="BLOQUEADO")
    capability = REGISTRY.get(plan["key"])
    if cancel:
        response = result("Operação cancelada.", state="CANCELADO")
    elif not capability or not permitted(session, ctx, capability):
        response = result("Permissões alteradas. Operação bloqueada.", state="SEM_PERMISSAO")
    elif datetime.fromisoformat(plan["expires"]) <= datetime.now(timezone.utc):
        response = result("A confirmação expirou.", state="BLOQUEADO")
    else:
        fresh = prepare(session, ctx, capability.key, plan["params"])
        fresh.pop("normalized_params", None)
        if _digest(fresh) != plan["digest"]:
            response = result("A configuração mudou. Prepare uma nova simulação.", state="BLOQUEADO")
        else:
            with bypass_request_cache():
                response = execute(session, ctx, capability.key, fresh["payload"])
    _log(data, plan["key"], response, nonce, plan["digest"])
    _save(session, ctx, data)
    return response
