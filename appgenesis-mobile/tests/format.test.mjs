import assert from 'node:assert/strict';
import test from 'node:test';

import './alias.mjs';

const { checkinToken, dateParts, displayValue, initials, linkFor, shortLabel, splitByDate, toCard } = await import('../src/format.ts');

const field = (key, type, extra = {}) => ({ key, label: key, type, tab: 't', in_list: true, supported: true, ...extra });
const FIELDS = [
  field('inicio', 'date'), field('fim', 'date'), field('sala', 'text'), field('nota', 'text', { in_list: false }),
];
const record = (id, values, state = 'ativo') => ({ id, tab: 't', state, values });

test('datas e botões mostram-se como no site', () => {
  assert.equal(displayValue(FIELDS[0], '2027-01-10'), '10/01/2027');
  assert.equal(displayValue(FIELDS[0], '2027-02-31'), '2027-02-31');
  assert.equal(displayValue(field('f', 'flag'), '1'), 'Sim');
  assert.equal(displayValue(field('f', 'flag'), '0'), 'Não');
  assert.equal(dateParts('2027-01-10').weekday, 'domingo');
  assert.equal(dateParts('2027-03-01').monthTitle, 'Março 2027');
});

test('o cartão usa as colunas da lista', () => {
  const card = toCard(record('1', { inicio: '2027-01-10', sala: 'Sala A', nota: 'interna' }), FIELDS);
  assert.equal(card.title, 'Sala A');
  assert.equal(card.date.day, '10');
  assert.ok(!JSON.stringify(card).includes('interna'));
});

test('o título escrito por alguém passa à frente do tipo', () => {
  const fields = [field('tipo', 'list'), field('organizador', 'text'), field('t', 'text', { label: 'Título da agenda' }), field('tom', 'text')];
  const card = toCard(record('1', { tipo: 'Reunião', organizador: 'Pastoreio', t: 'Planear o ano' }), fields);
  assert.equal(card.title, 'Planear o ano');
  assert.equal(card.titleKey, 't');
  assert.deepEqual(card.lines, ['Reunião', 'Pastoreio']);
  assert.deepEqual(toCard(record('2', { tipo: 'Cântico', tom: 'C' }), fields).lines, ['tom: C']);
});

test('data por extenso e nomes curtos', () => {
  assert.equal(dateParts('2026-12-28').long, 'Segunda, 28 de dezembro');
  assert.deepEqual([shortLabel('Minhas Escalas'), shortLabel('Agenda')], ['Escalas', 'Agenda']);
});

test('sem colunas escolhidas, o cartão usa os outros campos visíveis', () => {
  const fields = [field('inicio', 'date'), ...['fim', 'motivo', 'extra'].map((key) => (
    field(key, key === 'fim' ? 'date' : 'text', { in_list: false })
  )), field('grupo', 'rows', { in_list: false, supported: false })];
  const card = toCard(record('1', { inicio: '2026-12-20', fim: '2026-12-30', motivo: 'Viagem', grupo: 'x' }), fields);
  assert.equal(card.title, 'Viagem');
  assert.deepEqual(card.lines, ['fim: 30/12/2026']);
  assert.equal(card.lastDateIso, '2026-12-30');
});

test('calendário: o que ainda decorre fica em "a seguir"; inativos e passados em "anteriores"', () => {
  const page = {
    fields: FIELDS,
    records: [
      record('passado', { inicio: '2026-12-01', fim: '2026-12-02' }),
      record('depois', { inicio: '2027-02-01' }),
      record('decorre', { inicio: '2026-12-20', fim: '2026-12-30' }),
      record('sem-data', { sala: 'X' }),
      record('hoje', { inicio: '2026-12-24' }),
      record('cancelado', { inicio: '2027-01-01' }, 'inativo'),
    ],
  };
  const { next, past } = splitByDate(page, '2026-12-24');
  assert.deepEqual(next.map((card) => card.id), ['decorre', 'hoje', 'depois', 'sem-data']);
  assert.deepEqual(past.map((card) => card.id), ['cancelado', 'passado']);
});

test('só abre endereços de tipos conhecidos', () => {
  assert.equal(linkFor(field('l', 'text'), 'https://exemplo.pt/a'), 'https://exemplo.pt/a');
  for (const value of ['javascript:alert(1)', 'intent://x', 'file:///etc', 'ver https://a.pt']) {
    assert.equal(linkFor(field('l', 'text'), value), null);
  }
  assert.equal(linkFor(field('t', 'phone'), '+351 912 345 678'), 'tel:+351912345678');
  assert.equal(linkFor(field('e', 'email'), 'a@b.pt?bcc=c@d.pt'), null);
});

test('iniciais', () => {
  assert.deepEqual([initials('Ana Rita Sousa'), initials('Ana'), initials(' ')], ['AS', 'A', '?']);
});

test('check-in: só lê o endereço do ponto de venda', () => {
  const code = 'S9s9GVjU8pgm-ia-werU0_abc';
  assert.equal(checkinToken(`https://igreja.pt/livraria/checkin/${code}`), code);
  for (const other of ['', code, 'https://igreja.pt/', 'https://igreja.pt/livraria/checkin/', `https://igreja.pt/livraria/checkin/${code}?x=1`]) {
    assert.equal(checkinToken(other), '');
  }
});
