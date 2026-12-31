'use strict';

const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const {EventEmitter} = require('node:events');
const session = require('./session');
const {serve} = require('./server');

// /////////////////////////////////////////////////////////////////////////////
// (1) CLIENTE SIMULADO SEM LIGAÇÃO À REDE
// /////////////////////////////////////////////////////////////////////////////

const data = {id: 'a'.repeat(32), recipient: '351900000000', message: 'Teste'};
function setup(t) {
    const dir = fs.mkdtempSync('/tmp/wa-test-');
    t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
    const client = new EventEmitter();
    client.initialize = async () => {};
    client.destroy = async () => {};
    const worker = session('10', dir, () => client);
    t.after(() => worker.stop());
    return {dir, client, worker, handle: worker.handle};
}

test('QR transitório, arranque explícito e paragem', async t => {
    const {client, handle} = setup(t);
    assert.deepEqual(await handle('status'), {state: 'idle'});
    assert.equal((await handle('send', data)).error, 'unavailable');
    await handle('start');
    client.emit('qr', 'fixture');
    assert.equal((await handle('qr')).qr, 'fixture');
    assert.deepEqual(await handle('status'), {state: 'starting'});
    client.emit('authenticated');
    assert.equal((await handle('qr')).qr, undefined);
    client.emit('ready');
    assert.equal((await handle('stop')).state, 'idle');
    client.emit('ready');
    assert.equal((await handle('status')).state, 'idle');
});

test('um pedido concorrente, confirmação monotónica e perfis separados', async t => {
    const {dir, client, handle} = setup(t);
    await handle('start');
    client.emit('ready');
    let count = 0;
    client.sendMessage = async (target, message, opts) => {
        count++;
        assert.equal(target, data.recipient + '@c.us');
        assert.equal(opts.sendSeen, false);
        return {id: {_serialized: 'mid'}, ack: 1};
    };
    await Promise.all([handle('send', data), handle('send', data)]);
    assert.equal(count, 1);
    assert.equal((await handle('receipt', data)).status, 'sent');
    for (const ack of [3, 2, -1]) client.emit('message_ack', {fromMe: true, id: {_serialized: 'mid'}}, ack);
    assert.equal((await handle('receipt', data)).status, 'read');
    assert.equal((await session('11', dir).handle('receipt', data)).status, 'missing');
    for (const file of fs.readdirSync(dir + '/10')) {
        const value = fs.readFileSync(dir + '/10/' + file, 'utf8');
        assert.ok(!value.includes(data.recipient) && !value.includes(data.message));
    }
});

test('timeout sem repetição após reinício e rejeição de grupos', async t => {
    const {dir, client, handle} = setup(t);
    await handle('start');
    client.emit('ready');
    let count = 0;
    client.sendMessage = async () => { count++; throw Error('timeout'); };
    for (const recipient of ['123@g.us', 'invalid', '']) {
        assert.equal((await handle('send', {...data, recipient})).error, 'invalid');
    }
    assert.equal((await handle('send', data)).status, 'unknown');
    assert.equal((await session('10', dir).handle('send', data)).status, 'unknown');
    assert.equal(count, 1);
});

test('socket privado recusa outra entidade', async t => {
    const {dir, worker} = setup(t);
    const socketPath = dir + '/test.sock';
    const server = serve('10', worker, socketPath);
    await new Promise(resolve => server.once('listening', resolve));
    t.after(() => server.close());
    assert.equal(fs.statSync(socketPath).mode & 0o777, 0o600);
    const post = path => new Promise((resolve, reject) => {
        http.request({socketPath, method: 'POST', path, headers: {'Content-Type':'application/json'}},
            res => { res.resume(); resolve(res.statusCode); }).on('error', reject).end('{}');
    });
    assert.equal(await post('/v1/11/start'), 404);
    assert.equal(await post('/v1/10/status'), 200);
    assert.equal(await post('/v1/10/noop'), 400);
});

////////////////////////////////////////////////////////////////////////////////
// (2) ISOLAMENTO DO CHROMIUM
////////////////////////////////////////////////////////////////////////////////

test('recusa a sessão se faltar uma das proteções do navegador', () => {
    const {checkSandbox, factory} = require('./server');
    const status = ['Layer 1 Sandbox\tNamespace', 'PID namespaces\tYes',
        'Network namespaces\tYes', 'Seccomp-BPF sandbox\tYes'];
    checkSandbox(status.join('\n'));
    for (const missing of status) {
        assert.throws(() => checkSandbox(status.filter(v => v !== missing).join('\n')));
    }
    assert.throws(() => checkSandbox(status.join('\n').replace('PID namespaces\tYes', 'PID namespaces\tNo')));
    const args = factory('/tmp/profile', '10').options.puppeteer.args;
    assert.ok(!args.some(arg => arg.includes('sandbox')));
});
