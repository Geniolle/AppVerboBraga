import assert from 'node:assert/strict';
import test from 'node:test';

const { codeFields } = await import('../src/isbn.ts');

test('um ISBN-13 vai para o campo ISBN', () => {
  assert.deepEqual(codeFields('978-85-63335-01-2'), { isbn: '9788563335012', barcode: '' });
});

test('outro código fica como código de barras', () => {
  assert.deepEqual(codeFields(' 7891234567895 '), { isbn: '', barcode: '7891234567895' });
});
