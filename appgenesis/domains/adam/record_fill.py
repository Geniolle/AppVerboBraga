"""Preencher um registo por conversa: o Adam pergunta campo a campo e entrega os valores ao formulário do site.

O Adam não grava nada. Campos, opções, obrigatórios, condições e validação são os do serviço oficial dos
formulários (`mobile_forms`), com a configuração já filtrada pelas permissões de quem pergunta. As respostas
ficam só na memória do servidor, durante 30 minutos, e nunca entram no histórico nem no endereço da página.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from appgenesis.services import mobile_forms
from appgenesis.services.mobile_sessions import MobileActor
from appgenesis.services.page import resolve_actor_processes_v1
from . import understanding
from .catalog import GUIDE_KEY, STOP_TOKENS, _canonical, interpret, normalize
from .names import GENERIC, _singular

KEY = "record.fill"
SETTING = "fill_records"
STATE = "A_PREENCHER"
TTL_SECONDS = 1800
MAX_ANSWER = 4000


# ###################################################################################
# (1) RASCUNHO EM MEMÓRIA
# ###################################################################################


@dataclass
class Draft:
    """Um preenchimento em curso. `asking` é "menu", "tab" ou a chave do campo perguntado."""

    candidates: list[str] = field(default_factory=list)
    menu: str = ""
    tab: str = ""
    # Ordem das respostas: "voltar" retira a última. "" = saltado.
    answers: dict[str, str] = field(default_factory=dict)
    picked: list[str] = field(default_factory=list)
    asking: str = ""
    id: str = field(default_factory=lambda: secrets.token_urlsafe(12))
    expires_at: float = 0.0


_LOCK = threading.Lock()
_DRAFTS: dict[tuple[int, int], Draft] = {}


def _get(ctx, draft_id):
    with _LOCK:
        draft = _DRAFTS.get((int(ctx.entity_id), int(ctx.user_id)))
    return draft if draft and draft.id == draft_id and time.monotonic() < draft.expires_at else None


def _put(ctx, draft):
    now = time.monotonic()
    draft.expires_at = now + TTL_SECONDS
    with _LOCK:
        for key in [key for key, item in _DRAFTS.items() if now >= item.expires_at]:
            del _DRAFTS[key]
        _DRAFTS[int(ctx.entity_id), int(ctx.user_id)] = draft


def clear(ctx):
    with _LOCK:
        _DRAFTS.pop((int(ctx.entity_id), int(ctx.user_id)), None)


# ###################################################################################
# (2) PROCESSOS ONDE A PESSOA CRIA REGISTOS
# ###################################################################################


def _actor(ctx):
    return MobileActor(session_id="", user_id=ctx.user_id, login_email=ctx.email, full_name="", entity_id=ctx.entity_id,
                       entity_name="", entity_logo_url="", entity_user_id=None)


def menus(session, ctx):
    """[{key, label}] dos processos de lista com criação de registos permitida."""
    from .diagnostics import menu_rows

    return [{"key": row["key"], "label": row["label"]} for row in menu_rows(session, ctx)
            if row["config"].get("is_list_process") and mobile_forms.can_create_records(session, _actor(ctx), row["config"])]


def offered(session, ctx):
    """Opção da entidade ligada, no site, e pelo menos um processo onde criar."""
    return bool(ctx.settings.get(SETTING) and not ctx.app and menus(session, ctx))


def _setting(session, ctx, menu_key):
    """Configuração igual à da página: campos do Objeto, abas ocultas, regras das funções e opções das listas."""
    processes = resolve_actor_processes_v1(session, ctx.user_id, ctx.email, ctx.entity_id)
    if menu_key not in ctx.visible or menu_key not in processes["visible_sidebar_menu_keys"]:
        return None
    return next((row for row in processes["menu_context"]["sidebar_menu_settings"] if row.get("key") == menu_key), None)


# ###################################################################################
# (3) RECONHECER O PEDIDO
# ###################################################################################

_FORMS = {"faco": "fazer", "faz": "fazer", "insiro": "inserir", "insere": "inserir", "adiciona": "adicionar",
          "marca": "marcar", "marco": "marcar", "novo": "criar", "nova": "criar", "lances": "lancar",
          "preenchas": "preencher", "preencheres": "preencher", "lancares": "lancar"}
# Verbos próprios de um registo. Os outros só contam se a frase não falar de mais nada.
_RECORD_VERBS = frozenset({"lancar", "preencher", "registar"})
_VERBS = _RECORD_VERBS | {"criar", "fazer", "inserir", "adicionar", "marcar"}
_ASKS_HOW = frozenset({"como", "onde", "porque", "quem", "quando", "quantos", "quantas", "qual", "quais", "nao"})
_POLITE = frozenset({
    "quero", "queria", "preciso", "gostaria", "gostava", "podes", "pode", "consegues", "podemos", "vamos", "vou", "ajuda",
    "ajudas", "ajudes", "ajudar", "tenho", "que", "de", "favor", "por", "para", "mim", "hoje", "agora", "aqui", "contigo", "ja",
    "e", "entao", "isto", "se",
})
_ASKS_ADAM = frozenset({"podes", "pode", "consegues", "ajudas", "vamos", "podemos"})
MAX_REQUEST_WORDS = 14


def _tokens(words):
    return {_singular(word) for word in words if word not in STOP_TOKENS | GENERIC}


def requested(session, ctx, message):
    """(processos pedidos, certeza), com a lista vazia se não disser qual, ou None se não for um pedido destes."""
    message = understanding.without_greeting(message)
    words = [_FORMS.get(word, word) for word in _canonical(normalize(message)).split()]
    if not words or len(words) > MAX_REQUEST_WORDS or _ASKS_HOW & set(words) or words[0] == "que":
        return None
    if understanding.is_question(message) and words[0] not in _ASKS_ADAM:
        return None
    if any(item.key not in {GUIDE_KEY, "knowledge.explain"} for item in interpret(message)[1]):
        # "Criar departamento", "criar campo de texto": pedidos próprios, com confirmação.
        return None
    verbs = _VERBS & set(words)
    said = _tokens(word for word in words if word not in _VERBS | _POLITE)
    if not verbs and not said:
        return None
    named = [(row["key"], _tokens(normalize(row["label"]).split())) for row in menus(session, ctx)]
    if not verbs:
        # "Reporte departamento infantil": só o nome completo, sem mais nada.
        found = [key for key, tokens in named if tokens and tokens == said]
        return (found, len(found) == 1) if found else None
    if not said:
        # "Preencher" sozinho ou "criar um registo"; "quero fazer" não diz nada.
        return ([], False) if verbs & _RECORD_VERBS or "registo" in words else None
    best = max((len(tokens & said) for _, tokens in named), default=0)
    if not best:
        return None
    found = [(key, tokens) for key, tokens in named if len(tokens & said) == best]
    whole = [item for item in found if item[1] <= said]
    found = whole or found
    if said - set().union(*(tokens for _, tokens in found)):
        # Há palavras desconhecidas: "lançar um reporte financeiro" não é o Reporte Infantil sem confirmar.
        return ([key for key, _ in found], False) if verbs & _RECORD_VERBS else None
    return [key for key, _ in found], len(found) == 1


# ###################################################################################
# (4) LER UMA RESPOSTA
# ###################################################################################

_MONTHS = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
           "novembro", "dezembro")
_DAYS = {"hoje": 0, "ontem": -1, "anteontem": -2, "amanha": 1}
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})\s*[/.-]\s*(\d{1,2})(?:\s*[/.-]\s*(\d{4}|\d{2}))?\b")
_DAY_NAME = re.compile(r"\b(\d{1,2})\s+(?:de\s+)?(" + "|".join(_MONTHS) + r")(?:\s+(?:de\s+)?(\d{4}))?\b")
_TIME = re.compile(r"\b(\d{1,2})\s*(?:[:hH]\s*(\d{2})?|horas?\b(?:\s+e\s+(\d{2}))?)")
_NUMBER = re.compile(r"(?<![\w.,])-?\d+(?:[.,]\d+)?(?![\w.,]*\d)")
_YES = frozenset({"sim", "s", "houve", "claro", "verdade"})
_NO = frozenset({"nao", "n", "nenhum", "nenhuma", "nada"})


def today():
    return datetime.now(ZoneInfo("Europe/Lisbon")).date()


def _calendar(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _read_date(text):
    plain, now = normalize(text), today()
    match = _ISO.search(text)
    if match:
        return _calendar(*map(int, match.groups()))
    match = _DAY_MONTH.search(text)
    named = None if match else _DAY_NAME.search(plain)
    if named:
        day, month, year = int(named[1]), _MONTHS.index(named[2]) + 1, named[3]
    elif match:
        day, month, year = int(match[1]), int(match[2]), match[3]
    else:
        words = [word for word in plain.split() if word in _DAYS]
        return now + timedelta(days=_DAYS[words[0]]) if len(words) == 1 else None
    if year:
        return _calendar(int(year) + (2000 if len(year) == 2 else 0), month, day)
    # Sem ano: o dia mais próximo de hoje. Em janeiro, 28/12 é do ano que acabou.
    near = [found for found in (_calendar(now.year + step, month, day) for step in (-1, 0, 1))
            if found and abs(found - now).days <= 366]
    return min(near, key=lambda found: abs(found - now), default=None)


def match_option(options, text):
    """Opção escrita sem acentos nem maiúsculas; parte do nome só serve se houver uma única."""
    if text in options:
        return text
    wanted = normalize(text)
    if not wanted:
        return None
    same = [option for option in options if normalize(option) == wanted]
    near = same or [option for option in options if f" {wanted} " in f" {normalize(option)} "]
    return near[0] if len(near) == 1 else None


def read_answer(item, text):
    """(valor no formato do formulário, None) ou (None, problema a dizer à pessoa)."""
    kind, text = item["type"], text.strip()
    if kind == "date":
        found = _read_date(text)
        return (found.isoformat(), None) if found else (None, "Não percebi a data. Escreva dia/mês/ano.")
    if kind == "time":
        match = _TIME.search(text)
        hour, minute = (int(match[1]), int(match[2] or match[3] or 0)) if match else (24, 0)
        return (f"{hour:02d}:{minute:02d}", None) if hour < 24 and minute < 60 else (
            None, "Não percebi a hora. Escreva horas:minutos.")
    if kind == "number":
        found = _NUMBER.findall(text)
        return (found[0].replace(",", "."), None) if len(found) == 1 else (None, "Preciso de um número.")
    if kind == "flag":
        words = set(normalize(text).split())
        if bool(words & _YES) != bool(words & _NO):
            return ("1" if words & _YES else "0"), None
        return None, "Responda sim ou não."
    if kind == "list":
        parts = [text] if not item["multiple"] or match_option(item["options"], text) else text.split(",")
        chosen = [match_option(item["options"], part) for part in parts if part.strip()]
        return (", ".join(dict.fromkeys(chosen)), None) if chosen and all(chosen) else (
            None, "Essa opção não existe na lista.")
    return (text, None) if text else (None, "Preciso de uma resposta.")


# ###################################################################################
# (5) PERGUNTAS
# ###################################################################################

_CANCEL, _BACK, _SKIP = frozenset({"cancelar", "cancela", "cancele"}), "voltar", "saltar"
_PROMPTS = {"date": ": que dia?", "time": ": que horas?", "number": ": que número?", "list": ": qual?", "flag": "?"}


def _result(text, state=STATE, **extra):
    from .diagnostics import result

    return result(text, state=state, **extra)


def _stop(ctx, text, state, **extra):
    clear(ctx)
    return _result(text, state, **extra)


def _ask(ctx, draft, asking, text, kind, options=(), max_length=MAX_ANSWER):
    draft.asking = asking
    _put(ctx, draft)
    back = [_BACK.capitalize()] if draft.answers or draft.picked else []
    return _result(text, question={"id": draft.id, "type": kind, "options": list(options),
                                   "commands": [*back, "Cancelar"], "max_length": min(max_length, MAX_ANSWER)})


def _form(session, ctx, draft, setting):
    return mobile_forms.get_create_form(session, _actor(ctx), setting, tab=draft.tab,
                                        values={key: value for key, value in draft.answers.items() if value})


def _askable(item):
    return item["editable"] and (item["type"] != "list" or item["options"])


def _next(session, ctx, draft, notice=""):
    """Próxima pergunta, ou o formulário pronto a abrir quando já não falta nenhuma."""
    available = {row["key"]: row["label"] for row in menus(session, ctx)}
    if not draft.menu:
        options = [available[key] for key in draft.candidates if key in available] or list(available.values())
        return _ask(ctx, draft, "menu", f"{notice}Em que processo quer criar o registo?", "list", options)
    setting = _setting(session, ctx, draft.menu) if draft.menu in available else None
    if setting is None:
        return _stop(ctx, "Não pode criar registos neste processo.", "SEM_PERMISSAO")
    try:
        form = _form(session, ctx, draft, setting)
    except mobile_forms.MobileFormError as exc:
        return _stop(ctx, f"Não foi possível preencher {available[draft.menu]}. {exc.message}",
                     "SEM_PERMISSAO" if exc.status_code == 403 else "INCONCLUSIVO")
    if len(form["tabs"]) > 1 and not draft.tab:
        return _ask(ctx, draft, "tab", f"{notice}Em que aba?", "list", [tab["label"] for tab in form["tabs"]])
    # O que deixou de aparecer (outro tipo, outra condição) já não segue para o formulário.
    shown = {item["key"] for item in form["fields"]}
    draft.answers = {key: value for key, value in draft.answers.items() if key in shown}
    for item in form["fields"]:
        if item["key"] in draft.answers or item["value"] or not _askable(item):
            continue
        if item["required"] or item["type"] == "flag":
            options = {"date": [f"Hoje ({today():%d/%m/%Y})"], "flag": ["Sim", "Não"]}.get(item["type"], item.get("options", []))
            return _ask(ctx, draft, item["key"], f"{notice}{item['label'].rstrip(' ?:')}{_PROMPTS.get(item['type'], ':')}",
                        item["type"], options, item.get("max_length", MAX_ANSWER))
    left = [item["label"] for item in form["fields"] if item["required"] and not item["value"]
            and (not item["supported"] or item["editable"])]
    missing = f" Falta preencher lá: {', '.join(left)}." if left else ""
    return _stop(ctx, f"O formulário {available[draft.menu]} está preenchido.{missing} Reveja e carregue em Guardar: "
                      "ainda nada foi gravado.", "CONCLUIDO",
                 open_form={"menu": draft.menu, "tab": form["tab"],
                            "values": {key: value for key, value in draft.answers.items() if value}})


def start(session, ctx, menu_keys=(), sure=False):
    draft = Draft(candidates=list(menu_keys), menu=menu_keys[0] if sure and menu_keys else "")
    return _next(session, ctx, draft, "Vamos a isso. ")


def _undo(draft):
    if draft.answers:
        draft.answers.popitem()
    elif draft.picked:
        setattr(draft, draft.picked.pop(), "")


def _settle(session, ctx, draft, setting, key, value):
    """Junta a resposta. Uma resposta anterior que deixe de servir com esta volta a ser perguntada."""
    before = dict(draft.answers)
    draft.answers = {**before, key: value}
    while True:
        try:
            _form(session, ctx, draft, setting)
            return None
        except mobile_forms.MobileFormError as exc:
            older = [name for name in draft.answers if name != key]
            if exc.status_code != 422 or not older or not _valid_alone(session, ctx, draft, setting, key, value):
                draft.answers = before
                return exc.message
            del draft.answers[older[-1]]


def _valid_alone(session, ctx, draft, setting, key, value):
    alone = Draft(tab=draft.tab, answers={key: value})
    try:
        _form(session, ctx, alone, setting)
        return True
    except mobile_forms.MobileFormError:
        return False


def _pick(session, ctx, draft, message):
    """Escolha do processo ou da aba. Devolve o aviso a repetir, ou "" se ficou escolhido."""
    if draft.asking == "menu":
        rows = menus(session, ctx)
    else:
        setting = _setting(session, ctx, draft.menu)
        rows = mobile_forms.get_create_form(session, _actor(ctx), setting)["tabs"] if setting else []
    chosen = match_option([row["label"] for row in rows], message)
    if chosen is None:
        return "Essa opção não existe na lista. "
    setattr(draft, draft.asking, next(row["key"] for row in rows if row["label"] == chosen))
    draft.picked.append(draft.asking)
    return ""


def answer(session, ctx, draft_id, message):
    """Uma resposta a uma pergunta deste preenchimento. O texto nunca é lido como outro pedido."""
    draft = _get(ctx, draft_id)
    if draft is None:
        return _result("Este preenchimento terminou ou expirou. Peça de novo.", "BLOQUEADO")
    command = normalize(message)
    if command in _CANCEL:
        return _stop(ctx, "Preenchimento cancelado. Nada foi gravado.", "CANCELADO")
    if command == _BACK:
        _undo(draft)
        return _next(session, ctx, draft)
    if draft.asking in {"menu", "tab"}:
        return _next(session, ctx, draft, _pick(session, ctx, draft, message))
    setting = _setting(session, ctx, draft.menu) if draft.menu in {row["key"] for row in menus(session, ctx)} else None
    if setting is None:
        return _next(session, ctx, draft)
    try:
        form = _form(session, ctx, draft, setting)
    except mobile_forms.MobileFormError:
        return _next(session, ctx, draft)
    item = next((row for row in form["fields"] if row["key"] == draft.asking and _askable(row)), None)
    if item is None:
        return _next(session, ctx, draft)
    if command == _SKIP:
        if item["required"]:
            return _next(session, ctx, draft, "Este campo é obrigatório. ")
        draft.answers[item["key"]] = ""
        return _next(session, ctx, draft)
    value, problem = read_answer(item, message)
    if problem is None:
        problem = _settle(session, ctx, draft, setting, item["key"], value)
    return _next(session, ctx, draft, f"{problem} " if problem else "")
