"""Compreensão antes da ação (A4): conversa, negações, perguntas sobre efeitos e desistências.

Só lê a frase. Não consulta dados, não escolhe permissões e não executa nada.
A5: erros de escrita e duas perguntas na mesma frase.
"""
from difflib import SequenceMatcher
from functools import lru_cache
import re

from . import similarity
from .catalog import CAPABILITIES, STOP_TOKENS, VERB_FORMS, WRITE_VERBS, _canonical, interpret, normalize

# ###################################################################################
# (1) CONVERSA
# ###################################################################################

_GREETING_START = frozenset({"ola", "oi", "viva", "hey", "bom", "boa"})
_GREETING_WORDS = _GREETING_START | {"dia", "tarde", "noite", "adam", "tudo", "bem", "a", "todos", "e", "como", "estas"}
_THANKS = frozenset({"obrigado", "obrigada", "obg", "agradecido", "agradecida", "agradeco"})
_BYE = re.compile(r"(adeus|ate (logo|ja|amanha|breve|a proxima)|tchau|xau)( adam)?")
_ABOUT = re.compile(
    r"(quem|o que) es( tu)?|(tu )?es (uma? )?(pessoa|robo|maquina|humano|humana)( ou .+)?|"
    r"(em|no) que (e que )?(voce )?(me )?podes? ser util|"
    r"(o )?que (e que )?(tu |voce )?(sabes?|podes?|consegues?) fazer|(o )?que (voce )?faz(es)?|para que serves|"
    r"(voce )?(podes?|consegues?) (me )?ajudar( me)?|(em|no) que (e que )?(voce )?(me )?podes? (me )?ajudar( me)?|"
    r"como (e que )?(voce )?(me )?podes? (me )?ajudar")
_ADDRESS = re.compile(
    r"\s*(?:(?:ol[aá]|oi|viva|hey|bom dia|boa tarde|boa noite)\b[\s,.!]*(?:adam\b[\s,.!:]*)?|adam\s*[,.!:]\s*)", re.IGNORECASE)
_LOST = re.compile(r"(desculpa |eu |ainda )*nao (percebi|entendi|compreendi|percebo|entendo)( nada| isso| bem| a resposta)?")


def without_greeting(message):
    """"Olá Adam, quem lidera o Louvor?" fica "quem lidera o Louvor?". Só a saudação fica como está."""
    rest = _ADDRESS.sub("", message, count=1) if _ADDRESS.match(message) else message
    return rest if normalize(rest) else message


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
    text = normalize(without_greeting(message))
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


def asks_how_many(message):
    return bool(re.fullmatch(r"(?:e )?(?:quantos|quantas) sao(?: eles| elas| ao todo)?", normalize(message)))


def asks_who_they_are(message):
    return bool(_WHO_ARE_THEY.fullmatch(normalize(message)))


def continues(message):
    """"E a Agenda?" continua o assunto anterior."""
    words = normalize(message).split()
    return len(words) > 1 and words[0] == "e" and len(words) <= MAX_FOLLOW_UP_WORDS + 1


_JOINT = re.compile(r"[?;]\s*|\s+e\s+", re.IGNORECASE)


def two_parts(message):
    """Cortes possíveis de "Quem é o líder e quantos são?": [(antes, depois)]. Quem chama confirma se são duas perguntas."""
    cuts = [(message[:cut.start()].strip(), re.sub(r"^e\s+", "", message[cut.end():].strip(), flags=re.IGNORECASE))
            for cut in _JOINT.finditer(message)]
    return [(first, second) for first, second in cuts if normalize(first) and normalize(second)]


# ###################################################################################
# (5) ERROS DE ESCRITA
# ###################################################################################

MIN_WORD, WORD_RATIO = 3, 0.83
_WORD = re.compile(r"\w+")


def _sound(word):
    """Forma aproximada do som: "kem" e "quem", "lansar" e "lançar" ficam iguais."""
    text = normalize(word.casefold().replace("ç", "s"))
    for pattern, sound in ((r"[qck]u(?=[ei])", "k"), (r"qu", "ku"), (r"c(?=[ei])", "s"), (r"ch", "x"), (r"ss|z", "s"),
                           (r"c", "k"), (r"y", "i"), (r"^h", "")):
        text = re.sub(pattern, sound, text)
    return text


@lru_cache(maxsize=1)
def _vocabulary():
    """(palavras das consultas, som → palavra, palavras conhecidas, que nunca se corrigem)."""
    spoken = {word for item in CAPABILITIES if not item.writes for phrase in item.phrases for word in normalize(phrase).split()}
    targets = sorted(word for word in spoken | set(VERB_FORMS) | set(VERB_FORMS.values()) if len(word) >= MIN_WORD)
    sounds = {}
    for word in targets:
        # O catálogo não tem cedilhas: "lancar" também pode soar a "lansar".
        for form in (word, re.sub(r"c(?=[aou])", "ç", word)):
            sounds.setdefault(_sound(form), word)
    known = spoken | set(targets) | STOP_TOKENS | WRITE_VERBS | {
        word for phrase, _ in (*similarity.examples(), *similarity.outside_examples()) for word in phrase.split()}
    return targets, sounds, known


def spelled(message, names=frozenset()):
    """Frase com as palavras mal escritas trocadas pelas das consultas. Não mexe nos nomes visíveis.

    Uma palavra só parecida tem de começar pela mesma letra: "anda" não é "manda".
    """
    targets, sounds, known = _vocabulary()

    def fix(match):
        word = normalize(match.group())
        if len(word) < MIN_WORD or word in known or word in names or word.isdigit():
            return match.group()
        if _sound(match.group()) in sounds:
            return sounds[_sound(match.group())]
        ratio, best = max(((SequenceMatcher(None, word, target).ratio(), target) for target in targets
                           if word[0] == target[0] and abs(len(word) - len(target)) <= 1), default=(0, ""))
        return best if ratio >= WORD_RATIO else match.group()

    return _WORD.sub(fix, message)
