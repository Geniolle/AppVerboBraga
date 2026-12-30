import assert from 'node:assert/strict';
import test from 'node:test';

import './alias.mjs';

const form = await import('../src/form.ts');
const field = (key, value = '', extra = {}) => ({
  key, label: key, type: 'text', supported: true, editable: true, required: false, refresh: false, value, ...extra,
});

test('editar envia só o que mudou; criar envia tudo o que se preenche', () => {
  const fields = [field('a', '1'), field('b', '2'), field('c', '3', { editable: false })];
  const base = form.valuesOf(fields);
  assert.deepEqual(form.valuesToSend(fields, { ...base, b: '' }, base), { b: '' });
  assert.deepEqual(form.valuesToSend(fields, { ...base, a: ' 1 ' }, base), {});
  assert.deepEqual(form.valuesToSend(fields, base, null), { a: '1', b: '2' });
});

test('a resposta do servidor não apaga o que se escreveu entretanto', () => {
  const asked = { sala: 'A', nota: 'x', pessoa: 'Ana' };
  const now = { sala: 'A', nota: 'x y', pessoa: 'Ana' };
  const server = [field('sala', 'A'), field('nota', 'x'), field('pessoa', ''), field('motivo', 'chuva')];
  assert.deepEqual(form.mergeValues(server, asked, now), { sala: 'A', nota: 'x y', pessoa: '', motivo: 'chuva' });
});

test('obrigatórios em falta: só os que a pessoa pode preencher', () => {
  const fields = [
    field('a', '', { required: true }), field('b', '', { required: true, editable: false }), field('c', '', { required: true }),
  ];
  assert.deepEqual(form.missingFields(fields, { a: '  ', c: 'x' }).map((item) => item.key), ['a']);
});

test('horas e calendário', () => {
  assert.deepEqual(['09', '093', '0930', '09:3099', 'ab'].map(form.maskTime), ['09', '09:3', '09:30', '09:30', '']);
  const weeks = form.monthWeeks(2027, 1);
  // 1 de fevereiro de 2027 é segunda e o mês tem 28 dias: quatro semanas certas.
  assert.deepEqual([weeks.length, weeks[0][0], weeks[3][6]], [4, '2027-02-01', '2027-02-28']);
  const leap = form.monthWeeks(2028, 1);
  assert.deepEqual([leap[0].indexOf('2028-02-01'), leap.flat().filter(Boolean).length], [1, 29]);
});

test('escolher quem fica: a primeira é a sugestão e nomes iguais ficam distintos', () => {
  const options = ['Ana', 'Rui', 'Rui'].map((label, index) => ({ id: String(index), label }));
  assert.deepEqual(form.choiceLabels(options), ['Ana · sugestão', 'Rui', 'Rui (2)']);
  assert.deepEqual(form.choiceLabels([]), []);
});

const group = (extra = {}) => ({
  key: 'filhos', label: 'Filhos', item_label: 'Filho', count: null, quantity_label: '', max: 10, can_add: true,
  rows: [{ id: '1', fields: [field('nome', 'Ana', { required: true })] }],
  blank: [field('nome', '', { required: true })],
  ...extra,
});

test('grupo: sem mudanças não se envia; mudar, acrescentar ou remover envia o grupo inteiro', () => {
  const family = group();
  const rows = form.rowsOf(family);
  assert.equal(form.rowsToSend(family, rows), null);
  assert.deepEqual(form.rowsToSend(family, [{ ...rows[0], values: { nome: 'Rita' } }]), [{ id: '1', values: { nome: 'Rita' } }]);
  const added = { ...form.newRow(family, 'x'), values: { nome: 'Rui' } };
  assert.deepEqual(form.rowsToSend(family, [...rows, added]), [{ id: '1', values: {} }, { id: '', values: { nome: 'Rui' } }]);
  assert.deepEqual(form.rowsToSend(family, []), []);
});

test('grupo com número pedido: completa linhas e nunca tira uma com dados', () => {
  const family = group({ count: 3 });
  const rows = form.fitRows(family, form.rowsOf(family));
  assert.equal(rows.length, 3);
  assert.equal(form.rowsToSend(family, rows), null);
  const typed = [rows[0], { ...rows[1], values: { nome: 'Rui' } }, rows[2]];
  assert.deepEqual(form.fitRows({ ...family, count: 1 }, typed).map((row) => row.values.nome), ['Ana', 'Rui']);
});

test('grupo: linha vazia só falta preencher quando foi a pessoa a acrescentá-la', () => {
  const family = group();
  const blank = form.newRow(family, 'x');
  assert.deepEqual(form.missingInRow(family, blank).map((item) => item.key), ['nome']);
  assert.deepEqual(form.missingInRow({ ...family, count: 2 }, blank), []);
});
