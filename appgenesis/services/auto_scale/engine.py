"""Motor da escala automática (docs/specs/escala-automatica-v1.md, secções 3 a 6).

Puro: recebe os dados de um departamento e devolve decisões. Não lê nem grava nada e não conhece nomes de
departamentos, funções, menus ou pessoas. Os mesmos dados dão sempre o mesmo resultado.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Optional

EVERY_WEEK, LAST_WEEK = 0, 5
REST_DAYS = 7
MAX_EXTRA_MONTHS = 12
HORIZON_DAYS = 366 * 4
GAP_INTENTS = frozenset({"gap", "reorganized"})


# ###################################################################################
# (1) DADOS DE ENTRADA E DE SAÍDA
# ###################################################################################
@dataclass(frozen=True)
class Person:
    id: int
    name: str
    positions: frozenset[str]
    priority: Optional[int] = None  # vazio = fim da fila
    monthly: int = 1  # disponibilidade: total de dias por mês no departamento
    extra: int = 0  # vezes a mais quando faltam pessoas
    on_call: bool = False  # pode ser chamada para lacunas mesmo sem vezes a mais
    weekday: Optional[int] = None  # vazio = todos os dias de culto
    preferred_week: int = 0
    every_month: bool = False
    communion: bool = False
    link: Optional[int] = None
    birthday: Optional[tuple[int, int]] = None  # (mês, dia)
    absences: tuple[tuple[date, date], ...] = ()

    @property
    def fills_gaps(self) -> bool:
        return (self.extra > 0 or self.on_call) and not self.every_month


@dataclass(frozen=True)
class Need:
    """Lugares da escala: quantas pessoas, por função, sala, dia da semana (0 = segunda) e semana do mês."""

    position: str
    weekday: int
    quantity: int
    week: int = EVERY_WEEK
    room: str = ""


@dataclass(frozen=True)
class Published:
    """Registo ativo da Escala. person_id vazio: ocupa o lugar, mas não é de ninguém do departamento."""

    date: date
    position: str
    person_id: Optional[int] = None
    room: str = ""
    own_department: bool = True
    shares: bool = False  # função de outro departamento que acumula com as de fora


@dataclass(frozen=True)
class ScaleInput:
    people: tuple[Person, ...]
    needs: tuple[Need, ...]
    start: date
    published: tuple[Published, ...] = ()
    # Funções que se acumulam na mesma data. As duas têm de o permitir; fora destas listas, uma só por dia.
    shares_own: frozenset[str] = frozenset()  # com outras deste departamento
    shares_any: frozenset[str] = frozenset()  # com as de outros departamentos
    closed_dates: frozenset[date] = frozenset()  # sem culto
    communion_day: Optional[tuple[int, int]] = None  # (dia da semana, semana do mês)
    turns: dict[tuple[str, int], tuple[int, ...]] = field(default_factory=dict)  # quem gastou a vez, por ordem
    communion_history: dict[str, tuple[int, ...]] = field(default_factory=dict)
    gap_history: dict[tuple[str, int], tuple[int, ...]] = field(default_factory=dict)
    # Trocas à mão já publicadas: quem saiu continua à espera da sua vez, e quem entrou já a gastou.
    owed: dict[tuple[str, int], tuple[int, ...]] = field(default_factory=dict)
    paid: dict[tuple[str, int], tuple[int, ...]] = field(default_factory=dict)
    # Lugares do rascunho que se mantêm. Estão também em published; aqui contam para o tamanho da Ronda.
    kept: tuple[Published, ...] = ()


@dataclass(frozen=True)
class Slot:
    date: date
    position: str
    room: str = ""
    index: int = 1
    communion: bool = False

    @property
    def group(self) -> tuple[str, int]:
        return self.position, self.date.weekday()


@dataclass(frozen=True)
class Decision:
    slot: Slot
    person_id: Optional[int]
    intent: str
    consumes_turn: bool = False
    candidates: tuple[int, ...] = ()  # quem podia, por ordem; o primeiro foi o escolhido
    excluded: dict[int, str] = field(default_factory=dict)  # pessoa -> motivo

    @property
    def counts_monthly(self) -> bool:
        return self.person_id is not None

    @property
    def reason(self) -> str:
        return REASONS[self.intent]


@dataclass(frozen=True)
class ScaleResult:
    decisions: tuple[Decision, ...]
    rounds: dict[tuple[str, int], tuple[date, date]]
    cursors: dict[tuple[str, int], int]
    capacity: dict[tuple[str, int], tuple[int, int]]  # (lugares por preencher, vezes que as pessoas cobrem)
    warnings: tuple[tuple[str, object], ...]

    @property
    def empty(self) -> list[Decision]:
        return [decision for decision in self.decisions if decision.person_id is None]


REASONS = {
    "turn": "É a sua vez na fila.",
    "monthly_repeat": "Mais uma vez no mês, conforme a disponibilidade que indicou. Não gasta a vez.",
    "every_month": "Serve todos os meses. Não gasta a vez.",
    "extra": "Pode ajudar mais e faltavam pessoas. Não gasta a vez.",
    "communion": "É a sua vez no ciclo da Ceia. Não gasta a vez na fila.",
    "sync": "Serve na mesma data da pessoa a quem está ligada. Não gasta a vez.",
    "gap": "Pode ajudar mais e ninguém estava disponível pela fila. Não gasta a vez.",
    "reorganized": "Trocou de data para não ficar um lugar vazio. Não gasta a vez.",
    "empty": "Ninguém pode servir nesta data.",
}
EXCLUSIONS = {
    "not_communion": "Não está no ciclo da Ceia.",
    "communion_cycle": "Já serviu neste ciclo da Ceia.",
    "absent": "Ausente nesta data.",
    "birthday": "Faz anos nesta data.",
    "same_date": "Já tem um lugar nesta função e data.",
    "conflict": "Tem outra função nesta data e as duas não se acumulam.",
    "other_department": "Já serve noutro departamento nesta data e as duas funções não se acumulam.",
    "rest": "Serviu ou vai servir nesta função a menos de 7 dias.",
    "consecutive": "Já serve na data anterior ou na seguinte.",
    "communion_quota": "A Ceia já cumpriu a sua disponibilidade deste mês.",
    "monthly": "Já atingiu a sua disponibilidade deste mês.",
    "other_month": "Já serviu noutro mês desta Ronda.",
    "preferred_week": "Só serve noutra semana do mês.",
    "no_extra": "Não está marcada como podendo ajudar mais.",
    "gap_rotation": "Já ajudou há pouco; é a vez das outras pessoas.",
}


# ###################################################################################
# (2) CALENDÁRIO
# ###################################################################################
def month_of(day: date) -> tuple[int, int]:
    return day.year, day.month


def in_week(day: date, week: int) -> bool:
    if week == EVERY_WEEK:
        return True
    if week == LAST_WEEK:
        return month_of(day + timedelta(days=7)) != month_of(day)
    return (day.day - 1) // 7 + 1 == week


def quantities_on(needs: Iterable[Need], position: str, day: date) -> dict[str, int]:
    """{sala: pessoas} da função nesta data. Uma semana específica substitui "Todas", não soma."""
    result: dict[str, int] = {}
    chosen = [n for n in needs if n.position == position and n.weekday == day.weekday() and in_week(day, n.week)]
    for room in sorted({need.room for need in chosen}):
        here = [need for need in chosen if need.room == room]
        specific = [need for need in here if need.week != EVERY_WEEK]
        result[room] = max(need.quantity for need in specific or here)
    return result


def round_dates(open_places: dict[date, int], people: int) -> list[date]:
    """Datas de uma Ronda: tantos lugares como pessoas, prolongados até fechar o mês."""
    chosen: list[date] = []
    places = 0
    for day in sorted(open_places):
        if places >= people and month_of(day) != month_of(chosen[-1]):
            break
        chosen.append(day)
        places += open_places[day]
    return chosen


def communion_cycle_done(members: set[int], history: Iterable[int]) -> set[int]:
    """Quem já serviu no ciclo em curso. Quando todos serviram, começa um ciclo novo."""
    done: set[int] = set()
    for person_id in history:
        if person_id in members:
            done.add(person_id)
            if members <= done:
                done = set()
    return done


# ###################################################################################
# (3) UMA TENTATIVA, COM AS DATAS DE CADA RONDA JÁ DECIDIDAS
# ###################################################################################
NORMAL, GAP, LAST_RESORT = "normal", "gap", "last_resort"


@dataclass(frozen=True)
class Service:
    date: date
    position: str
    own: bool = True
    communion: bool = False
    shares: bool = False


def date_block(data: ScaleInput, person: Person, position: str, day: date, services: Iterable[Service]) -> str:
    """Regra que impede a pessoa nesta função e data, sem olhar à fila nem à Ronda. Vazio: pode servir."""
    services = list(services)
    if any(start <= day <= end for start, end in person.absences):
        return "absent"
    if person.birthday == (day.month, day.day):
        return "birthday"
    for service in services:
        if service.date != day:
            continue
        if not service.own:
            if not service.shares or position not in data.shares_any:
                return "other_department"
        elif service.position == position:
            return "same_date"
        elif not {service.position, position} <= data.shares_own:
            return "conflict"
    if any(s.own and s.position == position and abs((s.date - day).days) < REST_DAYS for s in services):
        return "rest"
    return ""


class _Attempt:
    def __init__(self, data: ScaleInput, plan: "_Plan", rounds: dict[tuple[str, int], list[date]]):
        self.data, self.plan, self.rounds = data, plan, rounds
        self.people = {person.id: person for person in data.people}
        self.services: dict[int, list[Service]] = defaultdict(list)
        self.decisions: dict[Slot, Decision] = {}
        self.consumed: dict[tuple[str, int], set[int]] = defaultdict(set)
        self.cursors: dict[tuple[str, int], int] = {}
        self.previous_cursor: dict[Slot, Optional[int]] = {}
        self.communion_history = {key: list(ids) for key, ids in data.communion_history.items()}
        self.gap_history = {key: list(ids) for key, ids in data.gap_history.items()}
        self.links: dict[int, int] = {}
        for person in data.people:
            if person.link in self.people and person.link != person.id:
                self.links.setdefault(person.id, person.link)
                self.links.setdefault(person.link, person.id)
        for item in data.published:
            if item.person_id in self.people:
                self.services[item.person_id].append(Service(
                    item.date, item.position, item.own_department,
                    item.own_department and plan.is_communion(item.position, item.date), item.shares,
                ))
        self.sequence: dict[tuple[str, int], dict[date, set[date]]] = {}
        for group, days in rounds.items():
            known = sorted(set(days) | plan.filled_dates(group))
            self.sequence[group] = {
                day: {known[i] for i in (at - 1, at + 1) if 0 <= i < len(known)} for at, day in enumerate(known)
            }
            for person_id in reversed(data.turns.get(group, ())):
                if person_id in {person.id for person in plan.queue[group]}:
                    self.cursors[group] = person_id
                    break
        order = {position: at for at, position in enumerate(plan.positions)}
        self.slots = sorted(
            (slot for group, days in rounds.items() for day in days for slot in plan.open_slots(group, day)),
            key=lambda slot: (slot.date, order[slot.position], slot.room, slot.index),
        )
        self.capacity = {group: self._capacity(group) for group in rounds}
        months = {month_of(day) for days in rounds.values() for day in days}
        short = sum(places for places, _ in self.capacity.values()) > sum(person.monthly for person in data.people if person.positions) * len(months)
        self.uses_extra = {group: short or places > covered for group, (places, covered) in self.capacity.items()}

    def _capacity(self, group: tuple[str, int]) -> tuple[int, int]:
        """(lugares da Ronda, vezes que as pessoas do grupo cobrem sem ajudas extra)."""
        months = len({month_of(day) for day in self.rounds[group]})
        places = sum(1 for slot in self.slots if slot.group == group)
        places += sum(self.plan.kept[(group, day)] for day in self.rounds[group])
        return places, sum(p.monthly * (months if p.every_month else 1) for p in self.plan.queue[group])

    # -- regras ----------------------------------------------------------------------
    def _served_days(self, person: Person, month: tuple[int, int]) -> set[date]:
        return {s.date for s in self.services[person.id] if s.own and month_of(s.date) == month}

    def _limit(self, person: Person, slot: Slot) -> int:
        return person.monthly + (person.extra if self.uses_extra[slot.group] else 0)

    def _exclusion(self, person: Person, slot: Slot, level: str, *, swap: bool = False) -> str:
        """Primeira regra que impede a pessoa neste lugar, ou vazio. swap: não verifica as datas seguidas."""
        day, services = slot.date, self.services[person.id]
        if slot.communion:
            if not person.communion:
                return "not_communion"
            members = {p.id for p in self.plan.queue[slot.group] if p.communion}
            history = self.communion_history.get(slot.position, ())
            if len(members) > 1 and person.id in communion_cycle_done(members, history):
                return "communion_cycle"
        blocked = date_block(self.data, person, slot.position, day, services)
        if blocked:
            return blocked
        same_position = [s for s in services if s.own and s.position == slot.position]
        near = self.sequence[slot.group][day]
        if not swap and any(s.date in near and not (s.communion and slot.communion) for s in same_position):
            return "consecutive"
        served = self._served_days(person, month_of(day))
        if day not in served:  # duas funções na mesma data contam uma vez
            by_communion = any(s.communion and s.date in served for s in services)
            if not slot.communion and by_communion and len(served) >= person.monthly:
                return "communion_quota"
            if level == NORMAL and len(served) >= self._limit(person, slot):
                return "monthly"
        if level == LAST_RESORT or slot.communion:
            return ""
        if not person.every_month:
            months = {month_of(item) for item in self.rounds[slot.group]}
            used = {month_of(s.date) for s in same_position if s.date.weekday() == day.weekday() and s.date <= day}
            if (used & months) - {month_of(day)}:
                return "other_month"
        if person.preferred_week and not in_week(day, person.preferred_week):
            return "preferred_week"
        return ""

    def _duty(self, person: Person, slot: Slot) -> str:
        """Obrigação do mês por cumprir: passa à frente da fila e não gasta a vez."""
        if slot.communion:
            return ""
        month = month_of(slot.date)
        served = self._served_days(person, month)
        if slot.date in served or len(served) >= self._limit(person, slot):
            return ""
        if person.every_month:
            before = any(s.own and month_of(s.date) <= month for s in self.services[person.id])
            return "every_month" if before else ""
        return "monthly_repeat" if person.monthly > 1 and served else ""

    def _order(self, group: tuple[str, int], *, from_cursor: bool) -> dict[int, int]:
        ids = [person.id for person in self.plan.queue[group]]
        if from_cursor and self.cursors.get(group) in ids:
            at = ids.index(self.cursors[group]) + 1
            ids = ids[at:] + ids[:at]
        if from_cursor:
            owed, paid = self._swapped(group)
            first = [person_id for person_id in owed if person_id in ids]
            last = [person_id for person_id in ids if person_id in paid]
            ids = [*first, *(person_id for person_id in ids if person_id not in {*first, *last}), *last]
        return {person_id: rank for rank, person_id in enumerate(ids)}

    def _swapped(self, group: tuple[str, int]) -> tuple[list[int], list[int]]:
        """(quem ficou à espera, quem já gastou a vez) por trocas à mão, até voltarem a servir pela fila."""
        done = self.consumed[group]
        return tuple([p for p in found.get(group, ()) if p not in done] for found in (self.data.owed, self.data.paid))

    @staticmethod
    def _asked(person: Person, slot: Slot) -> int:
        """0: pediu esta semana; 1: não pediu nenhuma (ou é Ceia); 2: pediu outra."""
        if slot.communion or not person.preferred_week:
            return 1
        return 0 if in_week(slot.date, person.preferred_week) else 2

    # -- escolhas --------------------------------------------------------------------
    def _place(self, slot: Slot, person_id: int, intent: str, consumes: bool = False,
               candidates: Iterable[int] = (), excluded: Optional[dict[int, str]] = None) -> None:
        self.services[person_id].append(Service(slot.date, slot.position, True, slot.communion))
        if consumes:
            self.previous_cursor[slot] = self.cursors.get(slot.group)
            # Fora da sua posição na fila: não a faz avançar.
            if not any(person_id in found for found in self._swapped(slot.group)):
                self.cursors[slot.group] = person_id
            self.consumed[slot.group].add(person_id)
        if slot.communion:
            self.communion_history.setdefault(slot.position, []).append(person_id)
        self.decisions[slot] = Decision(slot, person_id, intent, consumes, tuple(candidates), excluded or {})

    def _review(self, slot: Slot, level: str, pool: Iterable[Person]) -> tuple[list[Person], dict[int, str]]:
        allowed, excluded = [], {}
        for person in pool:
            code = self._exclusion(person, slot, level)
            if code:
                excluded[person.id] = code
            else:
                allowed.append(person)
        return allowed, excluded

    def _by_queue(self, slot: Slot) -> bool:
        allowed, excluded = self._review(slot, NORMAL, self.plan.queue[slot.group])
        if not allowed:
            return False
        duties = {person.id: self._duty(person, slot) for person in allowed}
        owed = any(duties.values())
        rank = self._order(slot.group, from_cursor=not owed and not slot.communion)
        allowed.sort(key=lambda p: (owed and not duties[p.id], self._asked(p, slot), rank[p.id]))
        chosen = allowed[0].id
        consumes = not slot.communion and not duties[chosen] and chosen not in self.consumed[slot.group]
        intent = "communion" if slot.communion else duties[chosen] or ("turn" if consumes else "extra")
        self._place(slot, chosen, intent, consumes, [p.id for p in allowed], excluded)
        self._bring_linked(slot, chosen)
        return True

    def _bring_linked(self, slot: Slot, person_id: int) -> None:
        """A pessoa ligada serve na mesma data, mesmo noutra função, se houver lugar e as regras deixarem."""
        partner = self.people.get(self.links.get(person_id, 0))
        if partner is None or any(s.own and s.date == slot.date for s in self.services[partner.id]):
            return
        free = [s for s in self.slots if s.date == slot.date and s not in self.decisions]
        for other in sorted(free, key=lambda s: s.group != slot.group):
            if partner in self.plan.queue[other.group] and not self._exclusion(partner, other, NORMAL):
                self._place(other, partner.id, "sync", candidates=[partner.id])
                return
        if self.decisions[slot].intent != "gap":
            self._give_place_to_linked(slot, partner)

    def _give_place_to_linked(self, slot: Slot, partner: Person) -> None:
        """Os lugares dessa data já estavam dados: a última escolha pela fila cede o seu e mantém a vez."""
        for other, given in list(self.decisions.items()):
            leaving = given.person_id
            if (
                other.date != slot.date or other == slot or given.intent != "turn" or leaving in self.links
                or self.cursors.get(other.group) != leaving or partner not in self.plan.queue[other.group]
                or self._exclusion(partner, other, NORMAL)
            ):
                continue
            del self.decisions[other]
            self.services[leaving].remove(Service(other.date, other.position, True, other.communion))
            self.consumed[other.group].discard(leaving)
            before = self.previous_cursor.pop(other)
            if before is None:
                del self.cursors[other.group]
            else:
                self.cursors[other.group] = before
            self._place(other, partner.id, "sync", candidates=[partner.id])
            return

    def _by_help(self, slot: Slot) -> bool:
        """Lacunas: só quem pode ajudar mais. Ninguém repete antes de as outras pessoas passarem."""
        queue = self.plan.queue[slot.group]
        helpers = [person for person in queue if person.fills_gaps]
        history = self.gap_history.setdefault(slot.group, [])
        recent = set(history[-(len(helpers) - 1):]) if len(helpers) > 1 and not slot.communion else set()
        rank = self._order(slot.group, from_cursor=False)
        others = {person.id: "no_extra" for person in queue if not person.fills_gaps}

        def week_apart(person: Person) -> bool:
            return all(abs((s.date - slot.date).days) >= REST_DAYS for s in self.services[person.id] if s.own)

        for pool in ([p for p in helpers if p.id not in recent], helpers):
            waiting = {p.id: "gap_rotation" for p in helpers if p not in pool}
            for level in (GAP, LAST_RESORT):
                allowed, excluded = self._review(slot, level, pool)
                if allowed:
                    allowed.sort(key=lambda p: (self._asked(p, slot), not week_apart(p), rank[p.id]))
                    self._place(slot, allowed[0].id, "gap", candidates=[p.id for p in allowed],
                                excluded={**others, **waiting, **excluded})
                    if not slot.communion:
                        history.append(allowed[0].id)
                    self._bring_linked(slot, allowed[0].id)
                    return True
        return False

    def _by_swap(self, slot: Slot) -> bool:
        """Reorganização: troca duas datas entre quem ajuda nas lacunas, para não ficar um lugar vazio."""
        helpers = [person for person in self.plan.queue[slot.group] if person.fills_gaps]
        for person in helpers:
            if self._exclusion(person, slot, LAST_RESORT) != "consecutive":
                continue
            if self._exclusion(person, slot, LAST_RESORT, swap=True):
                continue
            movable = [
                s for s, d in self.decisions.items()
                if s.group == slot.group and not s.communion and s.date in self.sequence[slot.group][slot.date]
                and d.person_id == person.id and d.intent in GAP_INTENTS
            ]
            for other in movable:
                before = self.decisions.pop(other)
                self.services[person.id].remove(Service(other.date, other.position, True, other.communion))
                if not self._exclusion(person, slot, LAST_RESORT):
                    for substitute in helpers:
                        if substitute.id == person.id or self._exclusion(substitute, other, LAST_RESORT):
                            continue
                        self._place(slot, person.id, "reorganized", candidates=[person.id])
                        self._place(other, substitute.id, "reorganized", candidates=[substitute.id])
                        history = self.gap_history[slot.group]
                        history[len(history) - 1 - history[::-1].index(person.id)] = substitute.id
                        history.append(person.id)
                        return True
                self._place(other, person.id, before.intent, candidates=before.candidates, excluded=before.excluded)
        return False

    def run(self) -> "_Attempt":
        for slot in [s for s in self.slots if s.communion]:
            if slot not in self.decisions and not self._by_queue(slot):
                self._by_help(slot)
        for slot in self.slots:
            if slot not in self.decisions and not slot.communion:
                self._by_queue(slot)
        for slot in self.slots:
            if slot in self.decisions:
                continue
            if slot.communion or not (self._by_help(slot) or self._by_swap(slot)):
                excluded = {
                    p.id: ("" if p.fills_gaps else self._exclusion(p, slot, NORMAL) or "no_extra")
                    or self._exclusion(p, slot, LAST_RESORT)
                    for p in self.plan.queue[slot.group]
                }
                self.decisions[slot] = Decision(slot, None, "empty", excluded=excluded)
        return self


# ###################################################################################
# (4) RONDAS
# ###################################################################################
class _Plan:
    """O que não muda entre tentativas: grupos, filas, calendário e lugares por preencher."""

    def __init__(self, data: ScaleInput, horizon: int = HORIZON_DAYS):
        self.data = data
        self.positions = list(dict.fromkeys(need.position for need in data.needs))
        groups = list(dict.fromkeys((need.position, need.weekday) for need in data.needs))
        self.queue = {
            group: sorted(
                (p for p in data.people if group[0] in p.positions and p.weekday in (None, group[1])),
                key=lambda p: (p.priority is None, p.priority or 0, p.name.casefold(), p.id),
            )
            for group in groups
        }
        self.without_people = [group for group in groups if not self.queue[group]]
        self.groups = [group for group in groups if self.queue[group]]
        # Função só do dia da Ceia: o ciclo da Ceia é dela. Sem nenhuma, é de qualquer função desse dia.
        self.dedicated = {
            group for group in groups
            if data.communion_day and group[1] == data.communion_day[0]
            and all(n.week == data.communion_day[1] for n in data.needs if (n.position, n.weekday) == group)
        }
        self._taken: dict[tuple[date, str, str], int] = defaultdict(int)
        for item in data.published:
            if item.own_department:
                self._taken[(item.date, item.position, item.room)] += 1
        self.kept: dict[tuple[tuple[str, int], date], int] = defaultdict(int)
        for item in data.kept:
            self.kept[((item.position, item.date.weekday()), item.date)] += 1
        self._slots: dict[tuple[tuple[str, int], date], list[Slot]] = {}
        days = (data.start + timedelta(days=offset) for offset in range(horizon))
        self.calendar: dict[tuple[str, int], list[date]] = {group: [] for group in self.groups}
        for day in days:
            for group in self.groups:
                if group[1] != day.weekday() or day in data.closed_dates:
                    continue
                if self.open_slots(group, day) or self.kept.get((group, day)):
                    self.calendar[group].append(day)

    def is_communion(self, position: str, day: date) -> bool:
        expected = self.data.communion_day
        if not expected or day.weekday() != expected[0] or not in_week(day, expected[1]):
            return False
        group = (position, day.weekday())
        if self.dedicated and group not in self.dedicated:
            return False
        return any(person.communion for person in self.queue.get(group, ()))

    def filled_dates(self, group: tuple[str, int]) -> set[date]:
        return {day for day, position, _ in self._taken if (position, day.weekday()) == group}

    def open_slots(self, group: tuple[str, int], day: date) -> list[Slot]:
        key = (group, day)
        if key not in self._slots:
            self._slots[key] = [
                Slot(day, group[0], room, index, self.is_communion(group[0], day))
                for room, quantity in quantities_on(self.data.needs, group[0], day).items()
                for index in range(self._taken.get((day, group[0], room), 0) + 1, quantity + 1)
            ]
        return self._slots[key]

    def first_round(self, group: tuple[str, int]) -> list[date]:
        places = {
            day: len(self.open_slots(group, day)) + self.kept.get((group, day), 0) for day in self.calendar[group]
        }
        return round_dates(places, len(self.queue[group]))

    def next_month(self, group: tuple[str, int], days: list[date]) -> list[date]:
        later = [day for day in self.calendar[group] if day > days[-1]]
        return [day for day in later if month_of(day) == month_of(later[0])]

    def could_serve(self, person: Person, group: tuple[str, int], day: date) -> bool:
        """Sem olhar às outras escolhas: ausência, aniversário, semana pedida e Ceia."""
        if any(start <= day <= end for start, end in person.absences) or person.birthday == (day.month, day.day):
            return False
        if self.is_communion(group[0], day):
            return person.communion
        return not person.preferred_week or in_week(day, person.preferred_week)


def generate(data: ScaleInput) -> ScaleResult:
    """Calcula uma Ronda de cada grupo (função e dia da semana) do departamento."""
    plan = _Plan(data)
    regular = [group for group in plan.groups if group not in plan.dedicated] or plan.groups
    rounds = {group: plan.first_round(group) for group in regular}
    added: dict[tuple[str, int], int] = defaultdict(int)
    while True:
        until = max((month_of(days[-1]) for days in rounds.values() if days), default=None)
        every = {
            group: rounds[group] if group in rounds
            else [day for day in plan.calendar[group] if until and month_of(day) <= until]
            for group in plan.groups
        }
        attempt = _Attempt(data, plan, {group: days for group, days in every.items() if days}).run()
        pending = {group: _pending(attempt, group) for group in regular if rounds[group]}
        grew = False
        for group, people in pending.items():
            more = plan.next_month(group, rounds[group]) if people else []
            if added[group] < MAX_EXTRA_MONTHS and any(plan.could_serve(p, group, d) for p in people for d in more):
                rounds[group] = rounds[group] + more
                added[group] += 1
                grew = True
        if not grew:
            return _result(plan, attempt, pending)


def candidates_for(data: ScaleInput, position: str, day: date, room: str = "") -> list[int]:
    """Quem a geração poria neste lugar vago, por ordem. Vazio: lugar não definido ou ninguém pelas regras todas."""
    plan, group = _Plan(data, horizon=0), (position, day.weekday())
    slots = plan.open_slots(group, day) if group in plan.queue else []
    slot = next((slot for slot in slots if slot.room == room), None)
    if slot is None:
        return []
    attempt = _Attempt(data, plan, {group: [day]})
    attempt.slots = [slot]
    return list(attempt.run().decisions[slot].candidates)


def _pending(attempt: _Attempt, group: tuple[str, int]) -> list[Person]:
    """Pessoas do grupo que ainda não serviram no departamento nos meses da Ronda."""
    months = {month_of(day) for day in attempt.rounds[group]}
    return [
        person for person in attempt.plan.queue[group]
        if not any(s.own and month_of(s.date) in months for s in attempt.services[person.id])
    ]


def _result(plan: _Plan, attempt: _Attempt, pending: dict[tuple[str, int], list[Person]]) -> ScaleResult:
    warnings: list[tuple[str, object]] = [("no_people", group) for group in plan.without_people]
    warnings += [("short", group) for group, (places, covered) in attempt.capacity.items() if places > covered]
    warnings += [("pending", person_id) for person_id in sorted({p.id for people in pending.values() for p in people})]
    decisions = tuple(attempt.decisions[slot] for slot in attempt.slots)
    by_day: dict[tuple[int, date], int] = defaultdict(int)
    for decision in decisions:
        if decision.person_id is not None:
            by_day[(decision.person_id, decision.slot.date)] += 1
    warnings += [("two_places", key) for key, count in sorted(by_day.items()) if count > 1]
    for person_id, day in sorted(by_day):
        partner = attempt.links.get(person_id)
        if partner and not any(s.own and s.date == day for s in attempt.services[partner]):
            warnings.append(("linked_apart", (person_id, day)))
    return ScaleResult(
        decisions=decisions,
        rounds={group: (days[0], days[-1]) for group, days in attempt.rounds.items()},
        cursors=dict(attempt.cursors),
        capacity=dict(attempt.capacity),
        warnings=tuple(warnings),
    )
