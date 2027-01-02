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
from . import dialogue, names, record_fill, similarity, understanding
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
            "voice": bool(ctx.settings.get("voice")),
            "capabilities": describe(session, ctx) if enabled else [],
            "history": (_history(session, ctx).get("history") or []) if enabled else []}


# Palavras que abandonam a pergunta em curso, em vez de preencher o campo em falta.
CANCEL_WORDS = frozenset({"cancelar", "cancela", "cancele", "sair", "esquece", "parar"})
MAX_PARAM_LENGTH = 300
# O que o Adam diz que sabe fazer, só se a pessoa o puder pedir.
ABILITIES = (("record.fill", "ajudar a preencher um registo"), ("process.guide", "explicar como se usa um menu"), ("team.list", "mostrar a sua equipa"),
             ("department.leader", "dizer quem lidera um departamento"),
             ("menu.check_visibility", "ver porque não consegue fazer algo"))


def suggestions(session, ctx):
    """Primeiras perguntas a oferecer a quem abre a conversa: só o que esta pessoa pode pedir."""
    return [key for key, _ in ABILITIES if permitted(session, ctx, REGISTRY[key])]


# Semelhança e vantagem mínimas para responder logo a uma consulta, sem perguntar "Quis dizer…?".
SURE_SCORE, SURE_MARGIN = 0.93, 0.02
# Palavras de uma contagem da entidade toda, que não indicam outro assunto.
WHOLE_ENTITY = frozenset({"temos", "ha", "existem", "todo", "total", "igreja", "entidade"})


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


def _compare(session, ctx, message, available):
    """[(capacidade, semelhança)] da IA, só entre as capacidades que o utilizador já pode usar."""
    if not similarity.ready() or not message.strip():
        return []
    keys = {item["key"] for item in available}
    return similarity.rank(names.mask(session, ctx, message, _fields(available)), keys)


def _fields(available):
    return {field for item in available for field in (*REGISTRY[item["key"]].inputs, *REGISTRY[item["key"]].optional)}


def _sure(session, ctx, message, ranked, recent):
    """(capacidade, parâmetros) de uma consulta sem dúvidas e com todos os dados na frase, ou None."""
    if not ranked or ranked[0][1] < SURE_SCORE:
        return None
    if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < SURE_MARGIN:
        return None
    capability = REGISTRY[ranked[0][0]]
    if capability.writes:
        return None
    params, choices = names.fill(session, ctx, capability, message, _inherited(session, ctx, capability, message, {}, recent))
    if choices or any(not params.get(field) for field in capability.inputs):
        return None
    return capability.key, params


def _abilities(session, ctx):
    known = [text_value for key, text_value in ABILITIES if permitted(session, ctx, REGISTRY[key])]
    return f"Posso, por exemplo, {', '.join(known)}. A lista completa está em «Ações»." if known else (
        "Veja o que posso fazer em «Ações».")


def _outside(session, ctx):
    return result(f"Isso ainda não sei fazer. {_abilities(session, ctx)}", state="INCONCLUSIVO")


def _talk(session, ctx, kind, current):
    """Resposta a uma frase de conversa. Uma alteração a meio é abandonada e a pessoa fica a saber."""
    left = (f" O pedido «{REGISTRY[current.capability].label}» ficou por terminar e nada foi gravado."
            if current and REGISTRY[current.capability].writes else "")
    text_value = {
        "cumprimento": f"Olá! Em que posso ajudar? {_abilities(session, ctx)}",
        "obrigado": "De nada!",
        "adeus": "Até à próxima!",
        "quem": f"Sou o Adam, o assistente do AppGenesis. {_abilities(session, ctx)}",
        "perdido": f"Vamos por partes: diga-me o que quer fazer e em que menu. {_abilities(session, ctx)}",
    }[kind]
    if current:
        dialogue.clear(ctx.entity_id, ctx.user_id)
    return result(text_value + left, state="CONVERSA")


def _ask_again(session, ctx, current, text_value):
    """Repete a pergunta em curso, com os nomes à escolha quando são poucos tipos de resposta."""
    capability, field = REGISTRY[current.capability], current.missing[0]
    dialogue.put(ctx.entity_id, ctx.user_id, current)
    if field in {"menu", "department", "topic"}:
        options = names.labels(session, ctx, capability, field)
        if options:
            return result(text_value, state="INCONCLUSIVO", capability=capability.key, options=options, option_field=field)
    return result(text_value, state="INCONCLUSIVO", capability=capability.key, fields=current.missing)


def _during_request(session, ctx, text_value, current):
    """A meio de um pedido, o que não é um dado: desistência, dúvida sobre o pedido ou "não sei"."""
    label = REGISTRY[current.capability].label
    if normalize(text_value) in CANCEL_WORDS or understanding.gives_up(text_value):
        dialogue.clear(ctx.entity_id, ctx.user_id)
        return result("Pedido abandonado.", state="CANCELADO")
    if understanding.unsure(text_value):
        return _ask_again(session, ctx, current, f"Sem esse dado não consigo continuar «{label}». Pode escrever «cancelar».")
    if understanding.asks_about_this(text_value):
        return _ask_again(session, ctx, current, f"É o pedido «{label}». Faltam os dados seguintes. Pode escrever «cancelar».")
    return None


def _inherited(session, ctx, capability, message, params, recent):
    """Nomes da pergunta anterior, se esta não disser nenhum: "E quantas pessoas tem?". Nunca numa escrita."""
    if recent is None or capability.writes or not names.only_refers_back(message):
        return params
    found, choices = names.fill(session, ctx, capability, message, params)
    fields = (*capability.inputs, *(capability.optional if understanding.continues(message) else ()))
    return {**{field: recent.params[field] for field in fields
               if field in {"user", "department", "menu"} and recent.params.get(field)
               and field not in found and field not in choices}, **params}


def _follow_up(session, ctx, message, recent):
    """"E a Agenda?" repete a consulta anterior com outro nome: (capacidade, parâmetros, resposta) ou None."""
    if recent is None:
        return None
    if understanding.asks_who_they_are(message):
        key = "department.memberships" if recent.params.get("department") else (
            "team.list" if recent.capability == "collaborator.count" else None)
        if key and permitted(session, ctx, REGISTRY[key]):
            return key, {field: recent.params[field] for field in REGISTRY[key].inputs}, None
        return None
    if understanding.asks_how_many(message) and permitted(session, ctx, REGISTRY["collaborator.count"]):
        if recent.params.get("department") or recent.capability == "team.list":
            return "collaborator.count", {k: v for k, v in recent.params.items() if k == "department"}, None
    capability = REGISTRY[recent.capability]
    if capability.writes or not permitted(session, ctx, capability) or not (
            understanding.continues(message) or len(message.split()) <= 3):
        return None
    found, choices = names.fill(session, ctx, capability, message, {})
    if choices:
        field, options = next(iter(choices.items()))
        known = {name: value for name, value in {**recent.params, **found}.items() if name != field}
        return None, known, _ask_choice(ctx, capability, known, field, options)
    return (capability.key, {**recent.params, **found}, None) if found else None


def _corrected(session, ctx, message):
    """Frase sem erros de escrita, se passar a ser uma consulta clara. Nunca adivinha uma alteração."""
    fixed = understanding.spelled(message, names.visible_words(session, ctx, _fields(describe(session, ctx))))
    chosen = interpret(fixed)[0] if fixed != message else None
    return fixed if chosen and not chosen.writes and permitted(session, ctx, chosen) else None


def _query(session, ctx, message, recent=None):
    """(capacidade, parâmetros) de uma consulta completa, ou None. Não pergunta nada nem guarda estado."""
    if recent and (understanding.asks_how_many(message) or understanding.asks_who_they_are(message)):
        follow = _follow_up(session, ctx, message, recent)
        return follow[:2] if follow and follow[0] and follow[2] is None else None
    chosen, options = interpret(message)
    if not options:
        message = _corrected(session, ctx, message) or message
        chosen, options = interpret(message)
    if chosen is None:
        ranked = [] if options else _compare(session, ctx, message, describe(session, ctx))
        return _sure(session, ctx, message, ranked, recent) if ranked and ranked[0][0] != similarity.OUTSIDE else None
    if chosen.writes or not permitted(session, ctx, chosen):
        return None
    chosen = _explained_process(session, ctx, chosen, message)
    params, choices = names.fill(session, ctx, chosen, message, _inherited(session, ctx, chosen, message, {}, recent))
    if choices or any(not params.get(field) for field in chosen.inputs):
        return None
    if not params and chosen.optional and _other_subject(message):
        return None
    return chosen.key, params


def _same_about(session, ctx, key, params, message):
    """"… e o Reporte Infantil?": a mesma consulta com outro nome, ou None."""
    if len(message.split()) > understanding.MAX_FOLLOW_UP_WORDS or interpret(message)[1]:
        return None
    found, choices = names.fill(session, ctx, REGISTRY[key], message, {})
    return (key, {**params, **found}) if found and not choices else None


def _other_subject(message):
    """Há palavras que o Adam não conhece. "Quantos temos ao todo?" não conta: fala da própria entidade."""
    return not names.only_refers_back(" ".join(word for word in normalize(message).split() if word not in WHOLE_ENTITY))


def _two_queries(session, ctx, message):
    """As duas consultas de "Quem é o líder das Crianças e quantos são?", ou None. Só com as duas claras e completas."""
    parts = understanding.two_parts(message)
    if not parts or understanding.small_talk(message) or understanding.without_refusals(message) is not None or (
            understanding.asks_about_effect(message)
            or names.has_joined_name(session, ctx, message, _fields(describe(session, ctx)))):
        return None
    for before, after in parts:
        first = _query(session, ctx, before)
        if first is None:
            continue
        second = _same_about(session, ctx, *first, after) or _query(
            session, ctx, f"e {after}", dialogue.DialogueState(*first))
        if second and second != first:
            return first, second
    return None


def _understand(session, ctx, message, params, current, recent=None):
    """Frase livre: devolve (capacidade, parâmetros, resposta, aviso). Com resposta, a conversa para aí."""
    if not current:
        message = understanding.without_greeting(message)
    text_value = message.strip()

    def stop(response):
        return None, params, response, ""

    if current:
        response = _during_request(session, ctx, text_value, current)
        if response:
            return stop(response)
    elif normalize(text_value) in CANCEL_WORDS or understanding.gives_up(text_value):
        # «Nova conversa» também passa por aqui: o assunto anterior é esquecido.
        dialogue.clear(ctx.entity_id, ctx.user_id)
        return stop(result("Está bem. Não há nenhum pedido em curso.", state="CANCELADO"))
    kind = understanding.small_talk(text_value)
    if kind:
        return stop(_talk(session, ctx, kind, current))
    chosen, options = interpret(message)
    rest, notice = understanding.without_refusals(message), ""
    if not options and rest is None and (current is None or understanding.is_question(message)):
        fixed = _corrected(session, ctx, message)
        if fixed:
            message = text_value = fixed
            chosen, options = interpret(message)
            notice = f"Percebi «{chosen.label}». "
    if rest is not None:
        if rest and interpret(rest)[0]:
            message = text_value = rest
            chosen, options = interpret(message)
        elif not rest or any(item.writes for item in options):
            dialogue.clear(ctx.entity_id, ctx.user_id)
            return stop(result("Está bem, não faço essa alteração.", state="CANCELADO"))
    if understanding.asks_about_effect(message) and (not options or any(item.writes for item in options)):
        dialogue.clear(ctx.entity_id, ctx.user_id)
        keys = {item.key for item in options if item.writes}
        return stop(result("Ainda não sei dizer quem fez uma alteração nem prever todos os seus efeitos. Não alterei nada."
                           + (" Se quiser avançar, escolha a ação: mostro o plano antes de confirmar." if keys else ""),
                           state="INCONCLUSIVO", capabilities=[item for item in describe(session, ctx) if item["key"] in keys]))
    if chosen:
        if permitted(session, ctx, chosen):
            chosen = _explained_process(session, ctx, chosen, message)
            params = _inherited(session, ctx, chosen, message, params, recent)
            params, response = _with_names(session, ctx, chosen, message, params)
            if not response and not params and chosen.key in {GUIDE_KEY, "collaborator.count"} and _other_subject(message):
                # "Como posso fazer um bolo?", "Quantas pessoas foram ao culto?": nenhum nome conhecido e um assunto que não é do Adam.
                if similarity.is_outside(_compare(session, ctx, message, describe(session, ctx))):
                    response = _outside(session, ctx)
            return (None, params, response, "") if response else (chosen.key, params, None, notice)
        return stop(result("Sem autorização para esta ação.", state="SEM_PERMISSAO"))
    if not options and current and text_value and len(text_value) <= MAX_PARAM_LENGTH:
        field, capability = current.missing[0], REGISTRY[current.capability]
        if not permitted(session, ctx, capability):
            return stop(result("Sem autorização para esta ação.", state="SEM_PERMISSAO"))
        guide = REGISTRY[GUIDE_KEY]
        if field == "topic" and permitted(session, ctx, guide) and any(names.fill(session, ctx, guide, message, {})):
            # "Como funciona?" → "O reporte": a pergunta era sobre um processo.
            params, response = _with_names(session, ctx, guide, message, params)
            return (None, params, response, "") if response else (guide.key, params, None, "")
        value, choices = names.answer(session, ctx, capability, field, text_value)
        if choices:
            return stop(_ask_choice(ctx, capability, {**current.params, **params}, field, choices))
        if value is not None:
            return capability.key, {field: value, **params}, None, ""
        dialogue.clear(ctx.entity_id, ctx.user_id)
    if not options:
        follow = _follow_up(session, ctx, message, recent)
        if follow:
            return (*follow, "")
    keys = {item.key for item in options}
    available = describe(session, ctx)
    suggested = [item for item in available if item["key"] in keys]
    if not options:
        ranked = _compare(session, ctx, message, available)
        if similarity.is_outside(ranked):
            return stop(_outside(session, ctx))
        sure = _sure(session, ctx, message, ranked, recent)
        if sure:
            return (*sure, None, f"Percebi «{REGISTRY[sure[0]].label}». ")
        if ranked:
            by_key = {item["key"]: item for item in available}
            similar = [by_key[key] for key, _ in ranked if key in by_key][:similarity.MAX_SUGGESTIONS]
            return stop(result("Não tenho a certeza. Quis dizer…?", state="INCONCLUSIVO", capabilities=similar, suggested=True))
    return stop(result("Escolha uma capacidade disponível.", state="INCONCLUSIVO", capabilities=suggested or available))


def _filling(session, ctx, response):
    """O histórico guarda só o início e o fim de um preenchimento, nunca as respostas."""
    data = _history(session, ctx)
    _log(data, record_fill.KEY, response)
    _save(session, ctx, data)
    return response


def _start_filling(session, ctx, menus=(), sure=False):
    dialogue.clear(ctx.entity_id, ctx.user_id)
    return _filling(session, ctx, record_fill.start(session, ctx, menus, sure))


def converse(session, ctx, message, capability_key, params, suggested=False, draft=None):
    if not can_use(session, ctx):
        raise HTTPException(403, "Adam indisponível.")
    filling = permitted(session, ctx, REGISTRY[record_fill.KEY])
    if draft:
        if not filling:
            record_fill.clear(ctx)
            raise HTTPException(403, "Capacidade indisponível ou sem autorização.")
        response = record_fill.answer(session, ctx, draft, message)
        return response if response.get("question") else _filling(session, ctx, response)
    current, notice = dialogue.get(ctx.entity_id, ctx.user_id), ""
    if filling and capability_key in {None, record_fill.KEY} and not (current and capability_key is None):
        recent = dialogue.recall(ctx.entity_id, ctx.user_id)
        wanted = record_fill.requested(session, ctx, message)
        if capability_key or wanted and not (recent and understanding.continues(message)):
            return _start_filling(session, ctx, *(wanted or ((), False)))
    if capability_key is None:
        both = None if current else _two_queries(session, ctx, message)
        if both:
            response = converse(session, ctx, "", *both[0])
            if not response.get("option_field"):
                # Cada resposta é uma consulta normal, com as mesmas verificações e o mesmo registo.
                response["more"] = [converse(session, ctx, "", *both[1])]
            return response
        recent = dialogue.recall(ctx.entity_id, ctx.user_id)
        capability_key, params, answer, notice = _understand(session, ctx, message, params, current, recent)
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
        dialogue.remember(ctx.entity_id, ctx.user_id, capability.key, params)
        response["message"] = notice + response["message"]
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
