import assert from 'node:assert/strict';
import test from 'node:test';

const adam = await import('../src/adam.ts');

const reply = (message, extra = {}) => ({ state: 'VALIDADO', message, ...extra });

test('duas respostas na mesma frase ficam em duas mensagens com a pergunta que as originou', () => {
  const turns = adam.withReply(adam.withQuestion([], 'duas'), reply('um', { more: [reply('dois')] }), 'duas');
  assert.deepEqual(turns.map((turn) => turn.id), [1, 2, 3]);
  assert.deepEqual(turns.slice(1).map((turn) => [turn.reply.message, turn.question]), [['um', 'duas'], ['dois', 'duas']]);
});

test('só a última mensagem pode estar à espera de confirmação', () => {
  const waiting = adam.withReply([], reply('Confirma?', { confirmation: 'abc' }), 'x');
  assert.equal(adam.pendingConfirmation(waiting), 'abc');
  assert.equal(adam.pendingConfirmation(adam.withReply(waiting, reply('Feito'), '')), '');
  assert.equal(adam.pendingConfirmation([]), '');
});

test('ações: pesquisa sem acentos e sugestões só do que a pessoa pode', () => {
  const capabilities = [{ key: 'a', label: 'Mostrar a equipa' }, { key: 'b', label: 'Criar função' }];
  assert.deepEqual(adam.searchActions(capabilities, ' FUNCAO ').map((item) => item.key), ['b']);
  assert.deepEqual(adam.suggestedActions({ capabilities, suggestions: ['z', 'a'] }).map((item) => item.key), ['a']);
});

test('voz: fica no telemóvel sempre que há português instalado', () => {
  assert.deepEqual(adam.speechChoice(['en-US', 'pt-BR', 'pt-PT'], 'pt-PT'), { lang: 'pt-PT', onDevice: true });
  assert.deepEqual(adam.speechChoice(['pt-BR'], 'pt-PT'), { lang: 'pt-BR', onDevice: true });
  assert.deepEqual(adam.speechChoice(['en-US'], 'pt_BR'), { lang: 'pt-BR', onDevice: false });
  assert.deepEqual(adam.speechChoice([], 'en-GB'), { lang: 'pt-PT', onDevice: false });
  assert.deepEqual(adam.speechChoice([], 'pt'), { lang: 'pt-PT', onDevice: false });
});

test('voz: junta-se ao que já estava escrito e respeita o limite', () => {
  assert.equal(adam.withSpeech('Quem é ', ' o líder?', 500), 'Quem é o líder?');
  assert.equal(adam.withSpeech('', 'abc', 2), 'ab');
  assert.equal(adam.withSpeech('já escrito', '', 500), 'já escrito');
});
