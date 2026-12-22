"""Compreensão antes da ação (A4): conversa, negações, perguntas sobre efeitos e desistências.

Só lê a frase. Não consulta dados, não escolhe permissões e não executa nada.
"""
import re

from .catalog import WRITE_VERBS, _canonical, interpret, normalize

# ###################################################################################
# (1) CONVERSA
# ###################################################################################

_GREETING_START = frozenset({"ola", "oi", "viva", "hey", "bom", "boa"})
_GREETING_WORDS = _GREETING_START | {"dia", "tarde", "noite", "adam", "tudo", "bem", "a", "todos", "e", "como", "estas"}
_THANKS = frozenset({"obrigado", "obrigada", "obg", "agradecido", "agradecida", "agradeco"})
_BYE = re.compile(r"(adeus|ate (logo|ja|amanha|breve|a proxima)|tchau|xau)( adam)?")
_ABOUT = re.compile(
    r"(quem|o que) es( tu)?|"
    r"(o )?que (e que )?(tu )?(sabes|podes|consegues) fazer|(o )?que fazes|para que serves|"
    r"(podes|consegues|pode) (me )?ajudar( me)?|(em|no) que (e que )?(me )?podes (me )?ajudar( me)?|"
    r"como (e que )?me podes ajudar")
_LOST = re.compile(r"(desculpa |eu |ainda )*nao (percebi|entendi|compreendi|percebo|entendo)( nada| isso| bem| a resposta)?")


def _only_thanks(message):
    """"Obrigada pela ajuda" não pede ajuda."""
    chosen, options = interpret(message)
    return not options or bool(chosen and chosen.key == "knowledge.explain")


def small_talk(message):
    """Tipo de conversa ("cumprimento", "obrigado", "adeus", "quem", "perdido") ou None se for um pedido."""
    text = normalize(message)
    words = text.split()
    if not words:
        return "perdido" if message.strip() else None
    if words[0] in _GREETING_START and set(words) <= _GREETING_WORDS or text == "tudo bem":
        return "cumprimento"
    if _BYE.fullmatch(text):
        return "adeus"
    if _ABOUT.fullmatch(text):
        return "quem"
    if _LOST.fullmatch(text):
        return "perdido"
    if _THANKS & set(words) and "?" not in message and (len(words) <= 3 or _only_thanks(message)):
        return "obrigado"
    return None


# ###################################################################################
# (2) NEGAÇÕES E PERGUNTAS SOBRE EFEITOS
# ###################################################################################

_NOT_WANTED = re.compile(r"\bnao (?:quero|queria|pretendo|preciso|vou|e para|era para|e preciso)(?: de| mais)? (\w+)")
# "Não apagues", "não inatives": o conjuntivo não está nas formas do catálogo.
_FORBIDDEN = re.compile(
    r"\bnao (?:o |a |os |as |me )?(?:elimin|apagu?|cri|inativ|desativ|ativ|remov|retir|tir|alter|edit|associ|vincul|"
    r"adicion|acrescent|atribu)(?:es|as|e|a|em|am)\b")
_EFFECT = re.compile(
    r"\b(?:que|qual)(?: e que)? (?:acontece|muda|efeito)\b|\bacontece se\b|"
    r"\bse (?:eu |nos )?(?!quiser|puder|poder)\w+(?:ar|er|ir|armos|ermos)\b")
_AUTHOR = re.compile(
    r"\bquem (?:e que )?(?:criou|eliminou|apagou|alterou|inativou|desativou|ativou|removeu|retirou|associou|mudou)\b")


def _refuses(clause):
    text = normalize(clause)
    wanted = _NOT_WANTED.search(text)
    return bool(wanted and _canonical(wanted.group(1)) in WRITE_VERBS or _FORBIDDEN.search(text))


def without_refusals(message):
    """Frase sem as partes que recusam uma escrita: "não quero eliminar, quero inativar" fica "quero inativar".

    None: a frase não recusa nada. "": só havia a recusa.
    """
    clauses = [part for part in re.split(r"[,.;!]|\bmas\b", message, flags=re.IGNORECASE) if part.strip()]
    kept = [part.strip() for part in clauses if not _refuses(part)]
    return None if len(kept) == len(clauses) else ", ".join(kept)


def asks_about_effect(message):
    """A frase pergunta por um efeito ou pelo autor de uma alteração, sem a pedir."""
    text = normalize(message)
    if _AUTHOR.search(text):
        return True
    if not WRITE_VERBS & set(_canonical(text).split()):
        return False
    if _EFFECT.search(text):
        return True
    first = text.split()[:1]
    # "Eliminar o departamento apaga as pessoas?" pergunta; "Podes eliminar o departamento?" pede.
    return "?" in message and bool(first) and first[0].endswith("r") and first[0] in WRITE_VERBS and len(text.split()) > 4


# ###################################################################################
# (3) RESPOSTAS QUE NÃO SÃO DADOS
# ###################################################################################

_GIVE_UP = re.compile(
    r"(?:nao )?(?:cancelar?|cancele|sair|parar?|esquece(?: isso| la)?|deixa(?: estar| la| isso)?|mudei de ideias|"
    r"fica para depois|desisto)|(?:afinal )?(?:ja )?nao (?:quero|preciso|e preciso|e nada|importa|interessa)(?: mais| nada| isso)?|nada")
_UNSURE = re.compile(
    r"(?:eu )?nao (?:sei(?: qual| bem| dizer)?|faco ideia|tenho a certeza|me lembro)|sei la|tanto faz|"
    r"qualquer(?: um| uma)?|o que (?:tu )?quiseres|(?:tu )?escolhe tu")
_QUESTION = re.compile(r"(?:mas |e )?(?:para que|o que|que e|porque|por que|como|quem|qual|quais|quando|onde|quantos?|quantas?)\b")
_ABOUT_THIS = re.compile(r".*\b(?:isso|isto)\b.*")


def gives_up(message):
    return bool(_GIVE_UP.fullmatch(normalize(message)))


def unsure(message):
    return bool(_UNSURE.fullmatch(normalize(message)))


def is_question(message):
    return "?" in message or bool(_QUESTION.match(normalize(message)))


def asks_about_this(message):
    """"Para que serve isso?" a meio de um pedido é uma dúvida sobre o próprio pedido."""
    return is_question(message) and len(message.split()) <= 6 and bool(_ABOUT_THIS.fullmatch(normalize(message)))


# ###################################################################################
# (4) CONTINUAÇÃO DA CONVERSA
# ###################################################################################

_WHO_ARE_THEY = re.compile(r"(?:e )?(?:quem|quais) sao(?: eles| elas| essas pessoas| esses| os nomes)?")
MAX_FOLLOW_UP_WORDS = 5


def asks_who_they_are(message):
    return bool(_WHO_ARE_THEY.fullmatch(normalize(message)))


def continues(message):
    """"E a Agenda?" continua o assunto anterior."""
    words = normalize(message).split()
    return len(words) > 1 and words[0] == "e" and len(words) <= MAX_FOLLOW_UP_WORDS + 1
