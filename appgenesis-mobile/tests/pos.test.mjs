import assert from 'node:assert/strict';
import test from 'node:test';

const pos = await import('../src/pos.ts');

const book = (over = {}) => ({
  number: 1, title: 'Atos', price: 1250, stock: 2, sold: 0, cover: '', author: 'Lucas', publisher: 'Editora X',
  category: '', campaign: 0, campaign_guest: 0, codes: ['9789720000001'], ...over,
});

test('desconto da campanha arredonda como o servidor (meio para cima)', () => {
  assert.equal(pos.lineDiscount(1000, 1, 1000), 100);
  assert.equal(pos.lineDiscount(1, 1, 5000), 1);
  assert.equal(pos.lineDiscount(999, 1, 1000), 100);
});

test('total do carrinho: preço vezes quantidade menos a campanha', () => {
  const lines = [{ book: 1, title: 'A', price: 1000, campaign: 1000, quantity: 2 }, { book: 2, title: 'B', price: 500, campaign: 0, quantity: 1 }];
  assert.equal(pos.cartTotal(lines), 1800 + 500 - 0);
});

test('não se acrescenta além do stock quando a venda sem stock não está permitida', () => {
  let lines = pos.addBook([], book(), false);
  lines = pos.addBook(lines, book(), false);
  lines = pos.addBook(lines, book(), false);
  assert.equal(lines[0].quantity, 2);
  assert.equal(pos.addBook(lines, book({ stock: 0 }), false).length, 1);
  assert.equal(pos.addBook([], book({ stock: 0 }), true)[0].quantity, 1);
});

test('quantidade zero tira o livro do carrinho', () => {
  const lines = pos.addBook([], book(), true);
  assert.deepEqual(pos.setQuantity(lines, 1, 0, [book()], true), []);
});

test('código lido acha o livro, ignorando traços e espaços', () => {
  assert.equal(pos.bookByCode([book()], '978-972 0000001')?.title, 'Atos');
  assert.equal(pos.bookByCode([book()], '000'), undefined);
});

test('pesquisa por palavras, sem maiúsculas nem acentos', () => {
  assert.equal(pos.searchBooks([book()], 'LUCAS').length, 1);
  assert.equal(pos.searchBooks([book({ title: 'Ação' })], 'acao').length, 1);
  assert.equal(pos.searchBooks([book()], 'atos lucas').length, 1);
  assert.equal(pos.searchBooks([book()], 'marcos').length, 0);
});

test('troco só existe com valor igual ou acima do total', () => {
  assert.equal(pos.change(1000, 800), null);
  assert.equal(pos.change(1000, 1000), 0);
  assert.equal(pos.change(1000, 2000), 1000);
  assert.equal(pos.change(1000, null), null);
});

test('cada tentativa tem um código único, no formato UUID', () => {
  const first = pos.newRequestId();
  assert.match(first, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.notEqual(first, pos.newRequestId());
});
