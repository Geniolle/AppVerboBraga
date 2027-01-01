import assert from 'node:assert/strict';
import test from 'node:test';

const { shouldAutoSearch } = await import('../src/siteSearch.ts');

test('pesquisa sozinha com título de pelo menos 3 letras', () => {
  assert.equal(shouldAutoSearch('Lições', ''), true);
  assert.equal(shouldAutoSearch('  Lições  ', ''), true);
});

test('não pesquisa com título curto ou vazio', () => {
  assert.equal(shouldAutoSearch('', ''), false);
  assert.equal(shouldAutoSearch('Le', ''), false);
});

test('não pesquisa de novo o título que acabou de ser escolhido', () => {
  assert.equal(shouldAutoSearch('Lições da vida de José', 'Lições da vida de José'), false);
});
