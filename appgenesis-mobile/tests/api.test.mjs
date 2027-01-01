import assert from 'node:assert/strict';
import test, { beforeEach } from 'node:test';

import './alias.mjs';

const api = await import('../src/api.ts');
const vault = await import('../src/vault.web.ts');

const ended = { status: 401, body: { detail: { code: 'SESSAO_TERMINADA', message: 'Entre novamente.' } } };
const profile = { user: { id: 1, name: 'Ana', email: 'a@x.pt' }, entity: { id: 1, name: 'Um', logo_url: '' } };
const device = { name: 'T', platform: 'android', app_version: '1' };
const enter = () => api.login('a@x.pt', 'p', '', device);
let server;

// Servidor de imitação com a regra real: cada token de renovação serve uma vez.
beforeEach(() => {
  server = { access: 1, refresh: 1, refreshes: 0, expiresIn: 900, offline: false, closed: false };
  globalThis.fetch = async (url, init) => {
    if (server.offline) throw new TypeError('Network request failed');
    const path = url.replace('/api/mobile/v1', '');
    const data = init.body ? JSON.parse(init.body) : {};
    const tokens = () => ({
      access_token: `a${server.access}`, refresh_token: `r${server.refresh}`, expires_in: server.expiresIn,
    });
    const reply = ({ status = 200, body }) => ({ ok: status < 400, status, json: async () => body });
    await new Promise((resolve) => setTimeout(resolve, 5));
    if (path === '/auth/login') return reply({ body: { status: 'ok', ...tokens(), ...profile } });
    if (path === '/auth/logout') return reply({ body: { status: 'ok' } });
    if (path === '/auth/refresh') {
      server.refreshes += 1;
      if (server.closed || data.refresh_token !== `r${server.refresh}`) return reply(ended);
      server.access += 1;
      server.refresh += 1;
      return reply({ body: tokens() });
    }
    if (server.closed || init.headers.Authorization !== `Bearer a${server.access}`) return reply(ended);
    if (init.method === 'POST') {
      server.writes = [...(server.writes ?? []), { path, data }];
      if (server.lost) throw new TypeError('Network request failed');
    }
    return reply({ body: path === '/me' ? profile : { menus: [] } });
  };
});

test('acesso recusado: vários pedidos ao mesmo tempo fazem uma só renovação', async () => {
  await enter();
  server.access += 1; // o servidor deixou de aceitar o de acesso
  await Promise.all([api.getMenus(), api.getMenus(), api.getMenus()]);
  assert.equal(server.refreshes, 1);
  assert.equal(await vault.readRefreshToken(), 'r2');
});

test('quase a expirar renova antes de pedir, uma só vez', async () => {
  server.expiresIn = 10;
  await enter();
  server.expiresIn = 900;
  await Promise.all([api.getMenus(), api.getMenus()]);
  assert.equal(server.refreshes, 1);
});

test('sem internet a sessão fica guardada', async () => {
  let closed = 0;
  api.setSessionEndedHandler(() => (closed += 1));
  server.expiresIn = 10;
  await enter();
  server.offline = true;
  await assert.rejects(api.getMenus(), { code: 'SEM_LIGACAO' });
  assert.equal(await vault.readRefreshToken(), 'r1');
  server.offline = false;
  await api.getMenus();
  assert.equal(closed, 0);
});

test('aparelho desligado: termina e apaga o token', async () => {
  let closed = 0;
  api.setSessionEndedHandler(() => (closed += 1));
  await enter();
  server.closed = true;
  await assert.rejects(api.getMenus(), { code: api.SESSION_ENDED });
  assert.deepEqual([closed, await vault.readRefreshToken()], [1, null]);
});

test('sair funciona sem internet e apaga o token', async () => {
  await enter();
  server.offline = true;
  await api.logout();
  assert.equal(await vault.readRefreshToken(), null);
  await assert.rejects(api.getMenus(), { code: api.SESSION_ENDED });
});

test('gravar: resposta perdida não se repete sozinha e avisa para confirmar', async () => {
  await enter();
  server.lost = true;
  await assert.rejects(api.createRecord('escala x', 'aba', { a: '1' }), { code: 'SEM_LIGACAO', message: /veja na lista/ });
  assert.deepEqual(server.writes, [{ path: '/menus/escala%20x/records', data: { tab: 'aba', values: { a: '1' } } }]);
});

test('gravar com o acesso expirado renova e grava uma só vez', async () => {
  await enter();
  server.access += 1;
  await api.updateRecord('m', 'r1', { a: '2' });
  assert.deepEqual([server.refreshes, server.writes.length], [1, 1]);
});

test('um botão do Início manda só o que o servidor lhe deu e a escolha da pessoa', async () => {
  await enter();
  const button = { action: 'replace', menu: 'escala', record: 'r1', answer: '', label: 'Substituir', about: 'Ana', soft: false, confirm: null };
  await api.runHomeAction(button, { e1: '7' });
  assert.deepEqual(server.writes, [
    { path: '/home/actions', data: { action: 'replace', menu: 'escala', record_id: 'r1', answer: '', choices: { e1: '7' } } },
  ]);
});

test('check-in manda só o código lido', async () => {
  await enter();
  await api.checkIn('abc');
  assert.deepEqual(server.writes, [{ path: '/bookstore/checkin', data: { token: 'abc' } }]);
});

test('Início: um servidor sem campanhas não parte o ecrã, e as vistas ficam por pessoa', async () => {
  await enter();
  assert.deepEqual((await api.getHome()).campaigns, []);
  await vault.writeSeenCampaigns('1_1', [3, 4]);
  assert.deepEqual(await vault.readSeenCampaigns('1_1'), [3, 4]);
  assert.deepEqual(await vault.readSeenCampaigns('1_2'), []);
});

test('scanner: envia a capa e, se houver, a contracapa, com a sessão', async () => {
  await enter();
  const normal = globalThis.fetch;
  const sent = [];
  let heavy = false;
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith('file:')) return { blob: async () => new Blob([heavy ? new Uint8Array(3 * 1024 * 1024) : String(url)]) };
    sent.push({ url: String(url), init });
    return { ok: true, status: 200, json: async () => ({ existing: '12, Livro' }) };
  };
  try {
    assert.deepEqual(await api.scanBook('file:///capa.jpg', ''), { existing: '12, Livro' });
    await api.scanBook('file:///capa.jpg', 'file:///contracapa.jpg');
    heavy = true;
    await assert.rejects(api.scanBook('file:///capa.jpg', 'file:///contracapa.jpg'), /grandes demais/);
  } finally {
    globalThis.fetch = normal;
  }
  assert.deepEqual(sent.map(({ init }) => [...init.body.keys()]), [['capa'], ['capa', 'contracapa']]);
  assert.match(sent[0].url, /\/bookstore\/catalogo\/scanner$/);
  assert.match(sent[0].init.headers.Authorization, /^Bearer /);
  assert.equal(sent[0].init.headers['Content-Type'], undefined);
});

test('scanner: uma gravação sem resposta avisa antes de repetir', async () => {
  await enter();
  server.lost = true;
  await assert.rejects(api.saveScannedBook({ title: 'A Fé', price: '10' }), /Antes de repetir/);
  assert.equal(server.writes.length, 1);
});
