import assert from 'node:assert/strict';
import test from 'node:test';

const { addRead, emptyLine, problem, step, toBody } = await import('../src/supplies.ts');

const products = [{ number: 1, name: 'Açúcar', stock: 3 }, { number: 2, name: 'Arroz', stock: 0 }];
const read = (over = {}) => ({ product: 1, name: 'Açúcar', quantity: 2, sure: true, similar: null, ...over });

test('o que é lido outra vez soma na mesma linha, exceto com validade já escrita', () => {
  const first = addRead([], [read(), read({ product: null, name: 'Sal' })], true);
  assert.deepEqual(first.map((line) => [line.product, line.isNew, line.quantity]), [[1, false, '2'], [null, true, '2']]);
  const second = addRead(first, [read({ sure: false }), read({ product: null, name: 'SAL', quantity: 1 })], true);
  assert.deepEqual(second.map((line) => [line.quantity, line.sure]), [['4', false], ['3', true]]);
  const dated = [{ ...first[0], expires: '2027-06-01' }];
  assert.equal(addRead(dated, [read()], true).length, 2);
  assert.equal(addRead([], [read({ product: null })], false)[0].isNew, false);
});

test('a quantidade fica entre 1 e o máximo', () => {
  const line = emptyLine();
  assert.equal(step(line, -1).quantity, '1');
  assert.equal(step({ ...line, quantity: '' }, 1).quantity, '1');
  assert.equal(step({ ...line, quantity: '99999' }, 1).quantity, '99999');
});

test('diz o que falta antes de confirmar', () => {
  const line = { ...emptyLine(), product: 1, quantity: '4' };
  assert.equal(problem(line, [line], 'entry', products), '');
  assert.match(problem(line, [line], 'exit', products), /só há 3/);
  assert.match(problem({ ...line, quantity: '0' }, [line], 'entry', products), /quantidade/);
  assert.match(problem(emptyLine(), [], 'entry', products), /Escolha o produto/);
  const twin = { ...emptyLine(), product: 1, quantity: '1' };
  assert.match(problem(twin, [line, twin], 'exit', products), /noutra linha/);
  assert.equal(problem(twin, [line, twin], 'entry', products), '');
  const fresh = { ...emptyLine(), isNew: true, name: 'Sal' };
  assert.match(problem(fresh, [fresh], 'entry', products), /categoria/);
  assert.equal(problem({ ...fresh, category: 5 }, [fresh], 'entry', products), '');
});

test('o pedido só leva nome e categoria num produto novo', () => {
  const known = { ...emptyLine(), product: 1, name: 'lido', quantity: '2', expires: '2027-06-01' };
  const fresh = { ...emptyLine(), isNew: true, name: ' Sal ', category: 5 };
  assert.deepEqual(toBody([known, fresh]), [
    { product: 1, name: '', category: null, quantity: 2, expires_on: '2027-06-01' },
    { product: null, name: 'Sal', category: 5, quantity: 1, expires_on: '' },
  ]);
});
