"""Motor da escala automática (docs/specs/escala-automatica-v1.md, secções 3 a 6). Pessoas e funções fictícias.

Os casos vêm dos testes dos scripts (motor, Ceia alternada, repetição mensal, hierarquia e Excluse).
"""

from __future__ import annotations

import random
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest

from appgenesis.services.auto_scale import engine
from appgenesis.services.auto_scale.engine import (
    EXCLUSIONS,
    LAST_WEEK,
    REASONS,
    Need,
    Person,
    Published,
    ScaleInput,
    generate,
    in_week,
    quantities_on,
    round_dates,
)

SUNDAY, WEDNESDAY = 6, 2
FIRST_SUNDAY = (SUNDAY, 1)
A, B = "Alfa", "Beta"
JAN = [date(2027, 1, day) for day in (3, 10, 17, 24, 31)]
FEB = [date(2027, 2, day) for day in (7, 14, 21, 28)]


def person(number, *positions, **options):
    return Person(id=number, name=f"P{number:02}", positions=frozenset(positions or (A,)),
                  **{"priority": number, **options})


def people(count, *positions, **options):
    return [person(number, *positions, **options) for number in range(1, count + 1)]


def run(team, needs=(Need(A, SUNDAY, 1),), start=date(2027, 1, 1), **options):
    return generate(ScaleInput(people=tuple(team), needs=tuple(needs), start=start, **options))


def who(result, position=A, weekday=None):
    return [d.person_id for d in result.decisions
            if d.slot.position == position and weekday in (None, d.slot.date.weekday())]


def on(result, day, position=A):
    return next(d for d in result.decisions if d.slot.date == day and d.slot.position == position)


# ###################################################################################
# (1) CALENDÁRIO, RONDA E LUGARES
# ###################################################################################
def test_semanas_do_mes_e_ultima_ocorrencia():
    assert [in_week(day, 1) for day in JAN] == [True, False, False, False, False]
    assert [in_week(day, LAST_WEEK) for day in JAN] == [False, False, False, False, True]
    assert in_week(FEB[3], 4) and in_week(FEB[3], LAST_WEEK) and in_week(FEB[3], 0)


def test_semana_especifica_substitui_todas_e_nao_soma():
    needs = [Need(A, SUNDAY, 2), Need(A, SUNDAY, 3, week=1), Need(A, SUNDAY, 1, week=LAST_WEEK)]
    assert [quantities_on(needs, A, day) for day in JAN] == [{"": 3}, {"": 2}, {"": 2}, {"": 2}, {"": 1}]


def test_ronda_tem_tantos_lugares_como_pessoas_e_fecha_o_mes():
    days = {day: 1 for day in JAN + FEB}
    assert round_dates(days, 3) == JAN
    assert round_dates(days, 5) == JAN
    assert round_dates(days, 6) == JAN + FEB
    assert round_dates({day: 2 for day in JAN + FEB}, 9) == JAN


def test_ronda_prolonga_se_quando_alguem_ainda_nao_serviu():
    team = [*people(4), person(5, absences=((JAN[0], JAN[-1]),))]
    result = run(team)
    assert result.rounds[(A, SUNDAY)] == (JAN[0], FEB[-1])
    assert 5 in who(result)


def test_ronda_nao_se_prolonga_por_quem_nao_pode_servir_no_mes_seguinte():
    team = [*people(4), person(5, absences=((JAN[0], date(2029, 1, 1)),))]
    result = run(team)
    assert result.rounds[(A, SUNDAY)] == (JAN[0], JAN[-1])
    assert ("pending", 5) in result.warnings


def test_datas_preenchidas_ou_sem_culto_nao_entram():
    result = run(people(3), published=(Published(JAN[1], A, None),), closed_dates=frozenset({JAN[2]}))
    assert [d.slot.date for d in result.decisions] == [JAN[0], JAN[3], JAN[4]]


def test_lugar_parcialmente_preenchido_so_pede_o_que_falta():
    result = run(people(4), [Need(A, SUNDAY, 2)], published=(Published(JAN[0], A, 1),))
    first = [d for d in result.decisions if d.slot.date == JAN[0]]
    assert len(first) == 1 and first[0].person_id != 1


def test_salas_partilham_a_fila_e_a_mesma_pessoa_nao_fica_em_duas():
    result = run(people(10), [Need(A, SUNDAY, 1, room="S1"), Need(A, SUNDAY, 1, room="S2")])
    assert who(result) == list(range(1, 11))
    assert [d.slot.room for d in result.decisions[:4]] == ["S1", "S2", "S1", "S2"]
    alone = run([person(1, extra=1)], [Need(A, SUNDAY, 2)])
    assert Counter(d.slot.date for d in alone.decisions if d.person_id) == Counter({d: 1 for d in (JAN[0], JAN[2], JAN[4])})


# ###################################################################################
# (2) FILA, CURSOR E O QUE GASTA A VEZ (tabela 3.1)
# ###################################################################################
def test_fila_segue_a_prioridade_e_quem_nao_a_tem_vai_para_o_fim():
    team = [person(1, priority=None), person(2, priority=30), person(3, priority=10), person(4, priority=20),
            person(5, priority=40)]
    assert who(run(team)) == [3, 4, 2, 5, 1]


@pytest.mark.parametrize("turns, expected", [
    ((), [1, 2, 3, 4, 5]),
    ((3,), [4, 5, 1, 2, 3]),
    ((5,), [1, 2, 3, 4, 5]),
    ((2, 99), [3, 4, 5, 1, 2]),  # quem gastou a vez saiu do grupo: vale o anterior
])
def test_a_geracao_seguinte_continua_a_partir_do_cursor(turns, expected):
    result = run(people(5), turns={(A, SUNDAY): turns})
    assert who(result) == expected
    assert result.cursors[(A, SUNDAY)] == expected[-1]


def test_escolha_normal_gasta_a_vez_e_conta_para_o_mes():
    decision = run(people(5)).decisions[0]
    assert (decision.intent, decision.consumes_turn, decision.counts_monthly) == ("turn", True, True)


def test_primeiro_domingo_sem_ninguem_da_ceia_segue_a_fila():
    result = run(people(5), communion_day=FIRST_SUNDAY, turns={(A, SUNDAY): (3,)})
    assert who(result) == [4, 5, 1, 2, 3]
    assert not any(d.slot.communion for d in result.decisions)

def test_quem_e_saltado_nao_perde_a_vez():
    result = run([person(1, birthday=(1, 3)), *people(5)[1:]])
    assert who(result) == [2, 3, 4, 5, 1]
    assert on(result, JAN[0]).excluded[1] == "birthday"
    assert result.decisions[-1].consumes_turn


@pytest.mark.parametrize("weekday", [SUNDAY, WEDNESDAY])
def test_cada_pessoa_serve_num_so_mes_da_ronda_em_qualquer_dia(weekday):
    result = run(people(8), [Need(A, weekday, 1)])
    served = Counter(p for p in who(result) if p)
    assert served == Counter({number: 1 for number in range(1, 9)})


def test_repeticao_mensal_nao_gasta_a_vez():
    result = run([person(1, monthly=2), *people(4)[1:]])
    repeats = [d for d in result.decisions if d.intent == "monthly_repeat"]
    assert [d.person_id for d in repeats] == [1] and not repeats[0].consumes_turn
    assert who(result) == [1, 2, 1, 3, 4]
    assert result.cursors[(A, SUNDAY)] == 4


def test_repeticao_sem_todos_os_meses_nao_cria_obrigacao_no_mes_seguinte():
    result = run([person(1, monthly=2), *people(8)[1:]])
    assert {d.slot.date.month for d in result.decisions if d.person_id == 1} == {1}


def test_todos_os_meses_serve_em_cada_mes_e_nao_gasta_a_vez():
    plain = run(people(8))
    result = run([person(1, every_month=True), *people(8)[1:]])
    mine = [d for d in result.decisions if d.person_id == 1]
    assert [d.slot.date.month for d in mine] == [1, 2]
    assert [(d.intent, d.consumes_turn) for d in mine] == [("turn", True), ("every_month", False)]
    assert who(plain).count(1) == 1


def test_ajuda_extra_na_fila_nao_gasta_a_vez_outra_vez():
    result = run([person(number, extra=1) for number in (1, 2, 3)])
    assert result.capacity[(A, SUNDAY)] == (5, 3)
    assert who(result) == [1, 2, 3, 1, 2]
    assert [d.consumes_turn for d in result.decisions] == [True, True, True, False, False]
    assert result.decisions[3].intent == "extra"


# ###################################################################################
# (3) QUEM NÃO PODE CONCORRER (secção 5.2)
# ###################################################################################
def test_disponibilidade_e_o_total_do_departamento():
    needs = [Need(A, SUNDAY, 1), Need(B, WEDNESDAY, 1)]
    team = [person(1, A, B), *[person(n, A) for n in range(2, 7)], *[person(n, B) for n in range(7, 12)]]
    result = run(team, needs)
    months = Counter(d.slot.date.month for d in result.decisions if d.person_id == 1)
    assert max(months.values()) == 1
    twice = run([person(1, A, B, monthly=2), *team[1:]], needs)
    assert max(Counter(d.slot.date.month for d in twice.decisions if d.person_id == 1).values()) == 2


def test_registos_publicados_contam_para_o_mes():
    published = (Published(date(2027, 1, 6), B, 1),)
    result = run([person(1, A, B), *people(6)[1:]], published=published)
    assert 1 not in [d.person_id for d in result.decisions if d.slot.date.month == 1]
    assert on(result, JAN[0]).excluded[1] == "monthly"


def test_duas_funcoes_na_mesma_data_contam_uma_vez_e_avisam():
    result = run([person(1, A, B), person(2, A), person(3, B)], [Need(A, SUNDAY, 1), Need(B, SUNDAY, 1)],
                 shares_own=frozenset({A, B}))
    assert on(result, JAN[0], A).person_id == on(result, JAN[0], B).person_id == 1
    assert ("two_places", (1, JAN[0])) in result.warnings


@pytest.mark.parametrize("shares", [(), (A,), (B,)])
def test_duas_funcoes_so_se_acumulam_se_as_duas_o_permitirem(shares):
    team = [person(1, A, B), person(2, A), person(3, B)]
    for needs in ([Need(A, SUNDAY, 1), Need(B, SUNDAY, 1)], [Need(B, SUNDAY, 1), Need(A, SUNDAY, 1)]):
        result = run(team, needs, shares_own=frozenset(shares))
        assert not [w for w in result.warnings if w[0] == "two_places"]
        assert on(result, JAN[0], needs[1].position).excluded[1] == "conflict"


@pytest.mark.parametrize("other, own, allowed", [
    (True, {A}, True), (False, {A}, False), (True, set(), False), (False, set(), False),
])
def test_outro_departamento_so_se_acumula_se_as_duas_funcoes_o_permitirem(other, own, allowed):
    published = (Published(JAN[0], "Outra", 1, own_department=False, shares=other),)
    # Acumular dentro do departamento não chega para acumular com os outros.
    result = run(people(5), published=published, shares_own=frozenset({A}), shares_any=frozenset(own))
    if allowed:
        assert who(result)[0] == 1
    else:
        assert on(result, JAN[0]).excluded[1] == "other_department"
        assert 1 in who(result)


def test_ausencia_e_aniversario_bloqueiam_sempre_mesmo_quem_ajuda_mais():
    absent = run([person(1, extra=5, absences=((JAN[0], JAN[1]),))])
    assert who(absent)[:3] == [None, None, 1]
    assert on(absent, JAN[0]).excluded == {1: "absent"}
    assert on(run([person(1, extra=5, birthday=(1, 17))]), JAN[2]).excluded == {1: "birthday"}


@pytest.mark.parametrize("day", [date(2026, 12, 30), date(2027, 1, 6)])
def test_descanso_entre_dias_diferentes_antes_e_depois_so_na_mesma_funcao(day):
    blocked = run([person(1, monthly=3, extra=1), *people(5)[1:]], published=(Published(day, A, 1),))
    assert on(blocked, JAN[0]).excluded[1] == "rest"
    other = run([person(1, A, B, monthly=3), *people(5)[1:]], published=(Published(day, B, 1),))
    assert on(other, JAN[0]).person_id == 1


def test_domingo_e_quarta_gerados_juntos_respeitam_o_descanso():
    result = run(people(6, extra=1), [Need(A, SUNDAY, 1), Need(A, WEDNESDAY, 1)])
    served = {}
    for decision in result.decisions:
        served.setdefault(decision.person_id, []).append(decision.slot.date)
    served.pop(None, None)
    assert all(b - a >= timedelta(days=7) for days in served.values() for a, b in zip(days, days[1:]))


def test_nao_serve_em_duas_datas_seguidas():
    result = run([person(1, monthly=4)])
    assert who(result) == [1, None, 1, None, 1]
    assert on(result, JAN[1]).excluded == {1: "consecutive"}
    published = run(people(5), published=(Published(date(2026, 12, 27), A, 1),))
    assert on(published, JAN[0]).excluded[1] == "consecutive"


def test_semana_preferencial_passa_a_frente_e_so_serve_nessa_semana():
    result = run([*people(4), person(5, preferred_week=2)])
    assert who(result) == [1, 5, 2, 3, 4]
    last = run([person(1, preferred_week=LAST_WEEK), *people(5)[1:]])
    assert who(last)[-1] == 1 and on(last, JAN[0]).excluded[1] == "preferred_week"


def test_dia_de_culto_limita_a_pessoa_a_esse_dia():
    result = run([person(1, weekday=WEDNESDAY), *people(5)[1:]], [Need(A, SUNDAY, 1), Need(A, WEDNESDAY, 1)])
    assert {d.slot.date.weekday() for d in result.decisions if d.person_id == 1} == {WEDNESDAY}


# ###################################################################################
# (4) CEIA
# ###################################################################################
def test_primeiro_domingo_so_para_a_ceia_e_sem_gastar_a_vez():
    team = [*people(4), person(5, communion=True, preferred_week=3)]
    result = run(team, communion_day=FIRST_SUNDAY)
    first = on(result, JAN[0])
    assert (first.person_id, first.intent, first.consumes_turn) == (5, "communion", False)
    assert first.excluded[1] == "not_communion"
    assert who(result)[1:] == [1, 2, 3, 4]
    assert on(result, JAN[2]).excluded[5] == "communion_quota"


def test_ceia_roda_por_todos_antes_de_repetir_e_recomeca():
    team = people(3, communion=True)
    result = run(team, [Need(A, SUNDAY, 1, week=1)], communion_day=FIRST_SUNDAY)
    assert who(result) == [1, 2, 3]
    assert who(run(team, [Need(A, SUNDAY, 1, week=1)], communion_day=FIRST_SUNDAY,
                   communion_history={A: (1, 2, 3, 1)}))[:3] == [2, 3, 1]


def test_quem_esta_impedido_na_ceia_continua_pendente_no_ciclo():
    team = [person(1, communion=True, birthday=(1, 3)), *people(3, communion=True)[1:]]
    assert who(run(team, [Need(A, SUNDAY, 1, week=1)], communion_day=FIRST_SUNDAY)) == [2, 1, 3]


def test_ceia_conta_para_a_disponibilidade_e_bloqueia_ate_a_ajuda():
    team = [person(1, communion=True, extra=3), person(2)]
    result = run(team, communion_day=FIRST_SUNDAY)
    january = [d.person_id for d in result.decisions if d.slot.date.month == 1]
    assert january.count(1) == 1
    more = run([person(1, communion=True, monthly=2), person(2)], communion_day=FIRST_SUNDAY)
    assert [d.person_id for d in more.decisions if d.slot.date.month == 1].count(1) == 2


def test_ceia_futura_nao_tira_a_pessoa_da_fila_do_mes_anterior():
    team = [person(1, communion=True), person(2, communion=True), *people(8)[2:]]
    result = run(team, communion_day=FIRST_SUNDAY)
    assert [on(result, day).person_id for day in (JAN[0], FEB[0])] == [1, 2]
    assert on(result, JAN[1]).person_id == 2


def test_funcao_so_da_ceia_nao_altera_o_primeiro_domingo_das_outras():
    needs = [Need(A, SUNDAY, 1), Need(B, SUNDAY, 2, week=1)]
    team = [*people(4), *[person(n, A, B, communion=True) for n in range(5, 9)]]
    result = run(team, needs, communion_day=FIRST_SUNDAY)
    assert on(result, JAN[0], A).person_id == 1
    assert who(result, B)[:4] == [5, 6, 7, 8]
    assert {d.intent for d in result.decisions if d.slot.position == B} == {"communion"}


# ###################################################################################
# (5) LACUNAS, REORGANIZAÇÃO E PESSOAS LIGADAS
# ###################################################################################
def test_lacuna_so_com_quem_pode_ajudar_mais():
    empty = run(people(8)).empty
    assert [d.slot.date for d in empty] == [FEB[-1]]
    assert (empty[0].excluded[1], empty[0].excluded[6]) == ("other_month", "monthly")
    result = run([*people(8)[:2], person(3, extra=1), *people(8)[3:]])
    assert (result.decisions[-1].person_id, result.decisions[-1].intent) == (3, "gap")
    assert not result.decisions[-1].consumes_turn
    never = run([*people(8)[:2], person(3, extra=1, every_month=True), *people(8)[3:]])
    assert "gap" not in {d.intent for d in never.decisions}


def test_sempre_que_necessario_so_e_chamada_para_lacunas():
    result = run([*people(8)[:2], person(3, on_call=True), *people(8)[3:]])
    assert (result.decisions[-1].person_id, result.decisions[-1].intent) == (3, "gap")


def test_lacunas_rodam_entre_quem_ajuda_e_lembram_a_geracao_anterior():
    def gaps(**options):
        result = run([person(1), person(2, on_call=True), person(3, on_call=True), *people(8)[3:]], **options)
        return [d.person_id for d in result.decisions if d.intent == "gap"]

    assert gaps() == [2]
    assert gaps(gap_history={(A, SUNDAY): (2,)}) == [3]


def test_descanso_e_datas_seguidas_continuam_a_valer_nas_lacunas():
    result = run([person(1, extra=9)], [Need(A, SUNDAY, 1), Need(A, WEDNESDAY, 1)])
    days = [d.slot.date for d in result.decisions if d.person_id == 1]
    assert days and all((b - a).days >= 7 for a, b in zip(days, days[1:]))


def test_reorganizacao_troca_duas_datas_para_nao_ficar_um_lugar_vazio():
    # As duas já cumpriram o mês. A 1 ajudaria no dia 10; no dia 17 a 2 está ausente e a 1 teria duas datas seguidas.
    team = [person(1, on_call=True), person(2, on_call=True, absences=((JAN[2], JAN[2]),))]
    result = run(team, published=tuple(Published(date(2027, 1, 5), B, number) for number in (1, 2)),
                 closed_dates=frozenset({JAN[0], JAN[3], JAN[4]}))
    assert [(d.slot.date, d.person_id, d.intent) for d in result.decisions] == [
        (JAN[1], 2, "reorganized"), (JAN[2], 1, "reorganized"),
    ]


def test_pessoas_ligadas_servem_na_mesma_data_mesmo_noutra_funcao():
    needs = [Need(A, SUNDAY, 1), Need(B, SUNDAY, 1)]
    team = [person(1, A, link=9), *people(5)[1:], *[person(n, B) for n in (6, 7, 8)], person(9, B), person(10, B)]
    result = run(team, needs)
    assert on(result, JAN[0], B).person_id == 9 and on(result, JAN[0], B).intent == "sync"
    assert not on(result, JAN[0], B).consumes_turn
    alone = run([person(1, link=2), *people(5)[1:]])
    assert ("linked_apart", (1, JAN[0])) in alone.warnings


def test_lugar_ja_dado_passa_para_a_pessoa_ligada_e_quem_cede_mantem_a_vez():
    needs = [Need(A, SUNDAY, 1), Need(B, SUNDAY, 1)]
    team = [*people(5), person(6, B, link=5), *[person(n, B) for n in (7, 8, 9, 10)]]
    result = run(team, needs)
    assert (on(result, JAN[0], A).person_id, on(result, JAN[0], A).intent) == (5, "sync")
    assert on(result, JAN[0], B).person_id == 6
    assert who(result) == [5, 1, 2, 3, 4]
    assert result.cursors[(A, SUNDAY)] == 4
    assert not [w for w in result.warnings if w[0] == "linked_apart"]


def test_ligacao_nao_passa_por_cima_das_regras():
    needs = [Need(A, SUNDAY, 1), Need(B, SUNDAY, 1)]
    team = [person(1, A, link=6), *people(5)[1:], person(6, B, absences=((JAN[0], JAN[0]),)),
            *[person(n, B) for n in (7, 8, 9, 10)]]
    assert on(run(team, needs), JAN[0], B).person_id == 7


# ###################################################################################
# (6) RESULTADO
# ###################################################################################
def test_so_com_a_funcao_ja_entra_na_escala():
    result = run([Person(id=1, name="Um", positions=frozenset({A}))])
    assert result.decisions[0].person_id == 1


def test_funcao_sem_pessoas_avisa_e_nao_cria_lugares():
    result = run(people(5), [Need(A, SUNDAY, 1), Need(B, SUNDAY, 1)])
    assert ("no_people", (B, SUNDAY)) in result.warnings
    assert not who(result, B)


def test_sem_pessoas_nem_lugares_nao_falha():
    assert run([]).decisions == run(people(2), []).decisions == ()


def test_cada_decisao_explica_todas_as_pessoas_do_grupo():
    result = run(people(6, extra=1), [Need(A, SUNDAY, 2)])
    for decision in result.decisions:
        assert decision.reason == REASONS[decision.intent]
        assert set(decision.excluded.values()) <= set(EXCLUSIONS)
        assert set(decision.candidates) | set(decision.excluded) == set(range(1, 7))
        assert not decision.candidates or decision.candidates[0] == decision.person_id


def _random_case(seed):
    pick = random.Random(seed)
    team = []
    for number in range(1, pick.randint(4, 14)):
        start = date(2027, 1, 1) + timedelta(days=pick.randint(0, 90))
        team.append(person(
            number, *pick.sample([A, B, "Gama"], pick.randint(1, 3)), priority=pick.choice([None, 1, 2, 3, 4, 5]),
            monthly=pick.randint(1, 3), extra=pick.randint(0, 1), on_call=pick.random() < 0.2,
            weekday=pick.choice([None, None, SUNDAY, WEDNESDAY]), preferred_week=pick.choice([0, 0, 0, 1, 2, 5]),
            every_month=pick.random() < 0.2, communion=pick.random() < 0.4, link=pick.choice([None, None, 1, 2]),
            birthday=(pick.randint(1, 4), pick.randint(1, 28)),
            absences=((start, start + timedelta(days=pick.randint(0, 20))),) if pick.random() < 0.3 else (),
        ))
    needs = (Need(A, SUNDAY, pick.randint(1, 3)), Need(A, WEDNESDAY, 1), Need(B, SUNDAY, 1), Need("Gama", SUNDAY, 2, week=1))
    return ScaleInput(
        people=tuple(team), needs=needs, start=date(2027, 1, 1), communion_day=FIRST_SUNDAY,
        shares_own=frozenset({A, "Gama"} if pick.random() < 0.7 else {A, B, "Gama"}),
    )


@pytest.mark.parametrize("seed", range(40))
def test_regras_que_nunca_se_quebram(seed):
    data = _random_case(seed)
    result = generate(data)
    assert len({d.slot for d in result.decisions}) == len(result.decisions)
    team = {p.id: p for p in data.people}
    placed = [d for d in result.decisions if d.person_id]
    for decision in placed:
        who_, slot = team[decision.person_id], decision.slot
        assert slot.position in who_.positions and who_.weekday in (None, slot.date.weekday())
        assert who_.birthday != (slot.date.month, slot.date.day)
        assert not any(start <= slot.date <= end for start, end in who_.absences)
        if slot.communion:
            assert who_.communion
        for other in placed:
            if other is decision or other.person_id != who_.id:
                continue
            gap = abs((other.slot.date - slot.date).days)
            if other.slot.position == slot.position:
                assert gap >= 7
                if other.slot.group == slot.group and not (slot.communion and other.slot.communion):
                    assert gap > 7
            elif gap == 0:
                assert {slot.position, other.slot.position} <= data.shares_own
    for person_id, member in team.items():
        by_month = Counter((day.year, day.month) for day in {d.slot.date for d in placed if d.person_id == person_id})
        if not member.fills_gaps:
            assert all(count <= member.monthly + member.extra for count in by_month.values())


def test_mesmos_dados_mesmo_resultado_por_qualquer_ordem():
    data = _random_case(7)
    shuffled = ScaleInput(**{**data.__dict__, "people": tuple(reversed(data.people))})
    assert generate(data) == generate(data)
    # A ligação entre pessoas pode ser declarada só de um lado: não depende da ordem quando é recíproca.
    plain = [ScaleInput(**{**d.__dict__, "people": tuple(
        Person(**{**p.__dict__, "link": None}) for p in d.people)}) for d in (data, shuffled)]
    assert generate(plain[0]) == generate(plain[1])


def test_motor_sem_nomes_da_configuracao():
    source = Path(engine.__file__).read_text(encoding="utf-8")
    assert not re.search(r"diaconato|crian[çc]as|louvor|pastoreio|portaria|professor|monitor|custom_|escala_de_", source, re.I)
    assert "sqlalchemy" not in source
