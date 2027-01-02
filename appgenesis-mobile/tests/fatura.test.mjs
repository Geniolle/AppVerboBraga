import assert from 'node:assert/strict';
import test from 'node:test';

const fatura = await import('../src/fatura.ts');
const line = (values) => ({ ...fatura.blankLine(), packages: '1', ...values });
const products = [{ number: 7, name: 'Café', barcode: '5601234567892' }, { number: 8, name: 'Bolo', barcode: '' }];

test('as contas separam o que entra do que fica de fora, com descontos', () => {
  const lines = [line({ choice: '7', paid: '9,90' }), line({ choice: 'ignorar', paid: '2.10' }), line({ choice: 'ignorar', paid: '-0,50' })];
  assert.deepEqual(fatura.sums(lines, '11,50'), { total: 1150, kept: 990, ignored: 160, difference: 0 });
  assert.equal(fatura.sums(lines, '12').difference, 50);
  assert.equal(fatura.sums(lines, '').difference, null);
});

test('custo por unidade', () => {
  assert.equal(fatura.unitCost(line({ choice: '7', packages: '2', units: '6', paid: '12' })), '1,00 €');
  assert.equal(fatura.unitCost(line({ choice: '7', packages: '', units: '6', paid: '12' })), '-');
  assert.equal(fatura.unitCost(line({ choice: 'ignorar', paid: '12' })), '-');
});

test('o destino escolhe-se pelo nome e volta ao número', () => {
  for (const choice of ['7', '8', 'novo', 'ignorar']) {
    assert.equal(fatura.choiceOf(fatura.choiceLabel(choice, products), products), choice);
  }
  assert.equal(fatura.choiceLabel('99', products), '');
  assert.equal(fatura.choiceOf('', products), '');
});

test('um código que já existe escolhe o artigo; um novo fica no campo', () => {
  assert.equal(fatura.withCode(line({ choice: 'novo' }), '5601234567892', products).choice, '7');
  const fresh = fatura.withCode(line({ choice: 'novo' }), '5449000000996', products);
  assert.equal(fresh.choice, 'novo');
  assert.equal(fresh.barcode, '5449000000996');
});

test('uma linha juntada e não usada não conta', () => {
  assert.equal(fatura.isUsed(fatura.blankLine()), false);
  assert.equal(fatura.isUsed(line({ paid: '1' })), true);
});
