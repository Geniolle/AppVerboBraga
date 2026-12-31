"""Nomes dentro da frase: pessoa, departamento, menu, função, perfil e cargo (A1).

Só procura nos nomes que o utilizador já pode ver, na entidade ativa. Uma escrita aceita apenas
o nome completo ou o ID; um nome parcial fica como opção para o utilizador escolher. Uma consulta
aceita um nome parcial, exceto se ao lado houver uma palavra desconhecida: "Reporte Financeiro" não é
"Reporte Infantil".
"""
from difflib import SequenceMatcher
import re

from appgenesis.admin_subprocesses.repositories.functions_repository import active_role_values
from appgenesis.services.contactos_view import is_contactos_view
from . import understanding
from .catalog import CAPABILITIES, STOP_TOKENS, VERB_FORMS, WRITE_VERBS, _canonical, normalize

# O utilizador vem no fim: os nomes de departamentos e menus já saíram da frase.
FIELD_ORDER = ("department", "menu", "function", "profile", "role", "topic", "user")
# Palavras do assunto, nunca nomes.
GENERIC = frozenset({
    "menu", "menus", "departamento", "departamentos", "processo", "colaborador", "colaboradores", "colaboradora", "colaboradoras", "utilizador",
    "utilizadores", "utilizadora", "utilizadoras", "pessoa", "pessoas", "funcao", "funcoes", "perfil", "perfis", "cargo", "cargos", "campo", "campos",
    "registo", "registos", "para", "com", "por", "que", "nao", "quem", "como", "porque", "quando", "onde",
})
MAX_CHOICES = 12
# Palavras que podem ladear um nome completo. Outra palavra sugere um nome maior e desconhecido.
_AROUND_NAME = STOP_TOKENS | GENERIC | WRITE_VERBS | {"", "ao", "aos", "e", "favor"}
# Numa consulta, palavras correntes que podem ladear um nome parcial.
_AROUND_PARTIAL = _AROUND_NAME | set(VERB_FORMS) | set(VERB_FORMS.values()) | {
    token for item in CAPABILITIES for phrase in item.phrases for token in normalize(phrase).split()} | {
    "agora", "ainda", "amanha", "aqui", "diz", "esta", "estao", "hoje", "ja", "la", "mais", "ou", "pode", "podem",
    "se", "sem", "ser", "so", "sobre", "sua", "seu", "tem", "ter"}
# Campos com nomes próprios. Um assunto da ajuda ou um cargo são palavras correntes.
_NAMED_FIELDS = frozenset({"user", "department", "menu", "function", "profile"})
# Palavras de uma pergunta que retoma o assunto anterior, sem dizer nenhum nome novo.
_REFERRING = _AROUND_PARTIAL | {"depois", "entao", "tambem", "ele", "ela", "eles", "elas", "isso", "isto", "lhe", "posso",
                                "podemos", "tenho", "la", "ai", "dele", "dela", "deles", "delas"}
# O menu dos contactos pode ter outro nome na entidade: as consultas continuam a perceber estas palavras.
_CONTACTS_WORDS = ("contactos", "contacto", "contatos", "contato")
# "Só vê 23 colaboradores": as pessoas que se veem são os registos desse menu.
_PEOPLE_WORDS = ("colaboradores", "colaboradoras", "pessoas", "membros")
MIN_TYPO_LENGTH, TYPO_RATIO = 5, 0.8
_ID = re.compile(r"#\s*(\d+)|\b(?:id|utilizadora?|colaboradora?|pessoa)\s+(\d+)\b", re.IGNORECASE)
_BARE_ID = re.compile(r"\b(\d+)\b")


def _options(session, ctx, field, writes):
    """[(valor a usar, nome visível)] dentro do alcance do utilizador."""
    from . import diagnostics as d

    if field == "user":
        return [(f"#{local_id}", f"{name.strip()} (#{local_id})", name) for local_id, name, _ in d.collaborators(session, ctx)]
    if field == "menu":
        return [(row["label"] if writes else row["key"], row["label"], row["label"]) for row in d.menu_rows(session, ctx)]
    if field == "topic":
        from .knowledge import TOPICS
        return [(name, name, name) for name in TOPICS]
    if field == "department":
        labels = [row["label"] for row in d.visible_departments(session, ctx)]
    elif field == "function":
        labels = [row["label"] for row in d.functions(session, ctx)]
    elif field == "profile":
        from .profiles import profile_rows
        labels = [row["label"] for row in profile_rows(session, ctx)]
    elif field == "role":
        labels = [label for _, label in active_role_values(session, ctx.entity_id).values()]
    else:
        labels = []
    return [(str(label), str(label), str(label)) for label in labels if str(label or "").strip()]


def _singular(word):
    return word[:-1] if len(word) > 4 and word.endswith("s") else word


def _find(words, tokens):
    size = len(tokens)
    return next((i for i in range(len(words) - size + 1) if words[i:i + size] == tokens), None)


def _exact(words, options, field, writes):
    """(nomes, certo). Nome completo, em palavras inteiras; o mais longo ganha e sai da frase.

    Numa escrita, dois nomes ou uma palavra desconhecida ao lado deixam de ser certeza.
    """
    found, certain = [], True
    named = [(normalize(name).split(), value, label) for value, label, name in options]
    for size in sorted({len(tokens) for tokens, _, _ in named if tokens}, reverse=True):
        if field == "user" and writes and size < 2:
            continue
        for tokens, _, _ in named:
            if len(tokens) != size or set(tokens) <= GENERIC:
                continue
            start = _find(words, tokens)
            if start is None:
                continue
            around = [*words[max(start - 1, 0):start], *words[start + size:start + size + 1]]
            words[start:start + size] = [""] * size
            certain = certain and not found and all(_canonical(word) in _AROUND_NAME for word in around)
            found += [(value, label) for other, value, label in named if other == tokens]
            if not writes:
                return found, True
    return found, certain


def _contacts_menu(words, options, spoken=_CONTACTS_WORDS):
    """"Os contactos" é o menu de Contactos, seja qual for o nome dele na entidade."""
    if not any(word in spoken for word in words):
        return []
    found = [(value, label) for value, label, _ in options if is_contactos_view(value)]
    if found:
        words[:] = ["" if word in spoken else word for word in words]
    return found


def _partial(words, options, ignored):
    """Parte do nome. Devolve só quem tem mais palavras em comum."""
    present = {_singular(word) for word in words if len(word) >= 3 and word not in ignored}
    scored = []
    for value, label, name in options:
        tokens = {_singular(token) for token in normalize(name).split() if token not in STOP_TOKENS | GENERIC}
        if tokens & present:
            scored.append((len(tokens & present), value, label))
    top = max((score for score, _, _ in scored), default=0)
    return [(value, label) for score, value, label in scored if score == top]


def _another_name(words, label):
    """A parte encontrada está colada a uma palavra desconhecida: "Reporte Financeiro" para "Reporte Infantil"."""
    tokens = {_singular(token) for token in normalize(label).split() if token not in STOP_TOKENS | GENERIC}
    for index, word in enumerate(words):
        if word and _singular(word) in tokens:
            around = [*words[max(index - 1, 0):index], *words[index + 1:index + 2]]
            if any(_singular(other) not in tokens and _canonical(other) not in _AROUND_PARTIAL
                   and other not in _AROUND_PARTIAL for other in around):
                return True
    return False


def _misspelt(words, options):
    """Nomes com uma palavra quase igual: "Ajenda" para "Agenda". Só servem para perguntar."""
    unknown = [word for word in words if len(word) >= MIN_TYPO_LENGTH and word not in _AROUND_PARTIAL]
    return [label for _, label, name in options if any(
        len(token) >= MIN_TYPO_LENGTH and token not in GENERIC and SequenceMatcher(None, word, token).ratio() >= TYPO_RATIO
        for token in normalize(name).split() for word in unknown)]


def visible_words(session, ctx, fields):
    """Palavras dos nomes que o utilizador pode ver: um nome nunca é um erro de escrita."""
    return {word for field in KINDS if field in fields for _, _, name in _options(session, ctx, field, False)
            for word in normalize(name).split()}


def has_joined_name(session, ctx, message, fields):
    """Um nome visível com "e" ("Louvor e Adoração") está na frase: não separa duas perguntas."""
    text = f" {normalize(message)} "
    return any(" e " in normalize(name) and f" {normalize(name)} " in text
               for field in KINDS if field in fields for _, _, name in _options(session, ctx, field, False))


def only_refers_back(message):
    """A frase não tem palavras desconhecidas: "Que permissões tem?" sim, "O Xavier vê a Agenda?" não."""
    return all(word in _REFERRING or _canonical(word) in _REFERRING for word in normalize(message).split())


def _resolve(session, ctx, capability, field, words, raw, *, answering=False):
    """(valor, None) se houver um só; (None, nomes) se for preciso escolher; (None, []) se nada."""
    if field == "status":
        chosen = {"Ativo": {"ativar", "ativo"}, "Inativo": {"inativar", "inativo"}}
        found = [value for value, forms in chosen.items() if forms & set(_canonical(" ".join(words)).split())]
        return (found[0], None) if len(found) == 1 else (None, [])
    if field == "user":
        match = _ID.search(raw) or (_BARE_ID.search(raw) if answering else None)
        if match:
            return "#" + next(group for group in match.groups() if group), None
    options = _options(session, ctx, field, capability.writes)
    matches, exact = _exact(words, options, field, capability.writes)
    if field == "menu" and not matches and not capability.writes:
        matches = _contacts_menu(words, options)
        exact = bool(matches)
    found_whole = bool(matches)
    if not matches:
        spoken = {token for phrase in capability.phrases for token in normalize(phrase).split()}
        ignored = STOP_TOKENS | GENERIC | (frozenset() if answering else spoken)
        matches = _partial(words, options, ignored)
        if len(matches) == 1 and field in _NAMED_FIELDS and _another_name(words, matches[0][1]):
            return None, [matches[0][1]]
        if not matches and field == "menu" and capability.key == "authorization.scope":
            matches = _contacts_menu(words, options, _PEOPLE_WORDS)
        if not matches and field in _NAMED_FIELDS and not capability.writes:
            return None, _misspelt(words, options)[:MAX_CHOICES]
    if len(matches) == 1 and (exact and found_whole or not capability.writes):
        return matches[0][0], None
    return None, [label for _, label in matches][:MAX_CHOICES]


def labels(session, ctx, capability, field):
    """Nomes à escolha para um campo, dentro do alcance. Vazio se forem demasiados para mostrar."""
    found = list(dict.fromkeys(label for _, label, _ in _options(session, ctx, field, capability.writes)))
    return found if len(found) <= MAX_CHOICES else []


def fill(session, ctx, capability, message, params):
    """Completa os parâmetros com os nomes da frase. Devolve (parâmetros, {campo: opções a escolher})."""
    words = normalize(message).split()
    params, choices = dict(params), {}
    wanted = (*capability.inputs, *capability.optional)
    for field in (*FIELD_ORDER, "status"):
        if field not in wanted or params.get(field, "").strip():
            continue
        value, options = _resolve(session, ctx, capability, field, words, message)
        if value:
            params[field] = value
        elif options:
            choices[field] = options
    return params, choices


def answer(session, ctx, capability, field, message):
    """Resposta a uma pergunta do Adam. (None, []) = não é resposta: o utilizador mudou de assunto."""
    asks, long = understanding.is_question(message), len(message.split()) > 4
    if field not in (*FIELD_ORDER, "status"):
        return (None, []) if asks else (message, [])
    if asks and long:
        return None, []
    value, options = _resolve(session, ctx, capability, field, normalize(message).split(), message, answering=True)
    if value:
        return value, []
    if options:
        return None, options
    return (None, []) if asks or long else (message, [])


# Nome trocado pelo seu tipo, com as palavras usadas nos exemplos da IA de semelhança.
KINDS = {"department": "departamento", "menu": "menu", "function": "funcao", "profile": "perfil", "user": "colaborador"}


def mask(session, ctx, message, fields):
    """Frase sem nomes: "Tira o Pedro do Louvor" passa a "tira o colaborador do departamento".

    Só reconhece nomes do alcance do utilizador, nos campos das suas capacidades. Um nome de fora
    fica como está, tal como um nome que não existe.
    """
    words = normalize(_ID.sub(" colaborador ", message)).split()
    vocabulary = STOP_TOKENS | GENERIC | {
        token for item in CAPABILITIES for phrase in item.phrases for token in normalize(phrase).split()}
    names = []
    for field, kind in KINDS.items():
        if field not in fields:
            continue
        for _, _, name in _options(session, ctx, field, False):
            tokens = normalize(name).split()
            if tokens and not set(tokens) <= vocabulary:
                names.append((tokens, kind))
                if len(tokens) > 1 and len(tokens[0]) >= 3 and tokens[0] not in vocabulary:
                    names.append((tokens[:1], kind))
    for tokens, kind in sorted(names, key=lambda item: -len(item[0])):
        while (start := _find(words, tokens)) is not None or (
                len(tokens) == 1 and (start := _find([_singular(word) for word in words], [_singular(tokens[0])])) is not None):
            words[start:start + len(tokens)] = [kind]
    return " ".join(word for i, word in enumerate(words) if not i or word != words[i - 1] or word not in KINDS.values())
