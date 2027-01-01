import assert from 'node:assert/strict';
import test from 'node:test';

const caixa = await import('../src/caixa.ts');

test('valor digitado vira centimos, com virgula ou ponto', () => {
  assert.equal(caixa.parseCents('12,50'), 1250);
  assert.equal(caixa.parseCents('12.5'), 1250);
  assert.equal(caixa.parseCents('0'), 0);
  assert.equal(caixa.parseCents(''), null);
  assert.equal(caixa.parseCents('-1'), null);
});

test('total contado soma cada nota ou moeda vezes a quantidade', () => {
  assert.equal(caixa.countedCents({ 2000: 2, 500: 1, 10: 3 }), 4530);
  assert.equal(caixa.countedCents({}), 0);
});

test('diferenca entre contado e esperado exige nota', () => {
  assert.equal(caixa.needsNote(4530, 4530), false);
  assert.equal(caixa.needsNote(4500, 4530), true);
});

test('entrega a Tesouraria nao passa do contado', () => {
  assert.equal(caixa.deliveredOk(0, 0), true);
  assert.equal(caixa.deliveredOk(4530, 4530), true);
  assert.equal(caixa.deliveredOk(4531, 4530), false);
  assert.equal(caixa.deliveredOk(-1, 4530), false);
});
