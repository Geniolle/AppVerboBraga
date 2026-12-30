'use strict';

const fs = require('node:fs');
const {createHash} = require('node:crypto');

// /////////////////////////////////////////////////////////////////////////////
// (1) SESSÃO EXCLUSIVA DA ENTIDADE
// /////////////////////////////////////////////////////////////////////////////

const requestId = /^[a-f0-9]{32}$/;
const digest = value => createHash('sha256').update(value).digest('hex');

function session(entity, root, factory) {
    if (!/^[1-9]\d{0,14}$/.test(entity)) throw Error('Invalid entity');
    const dir = root + '/' + entity;
    fs.mkdirSync(dir, {recursive: true, mode: 0o700});
    let client, qr, expires, timer;
    let state = 'idle';

    async function stop(current = client) {
        if (!current || current !== client || state === 'closing') return;
        state = 'closing';
        clearTimeout(timer);
        qr = undefined;
        try {
            await current.destroy();
        } catch {
            state = 'failed';
            return;
        }
        client = undefined;
        state = 'idle';
    }

    function start() {
        if (client) return;
        const c = factory(dir, entity);
        client = c;
        state = 'starting';
        timer = setTimeout(() => stop(c), 180000);
        timer.unref();
        c.on('qr', value => {
            if (client !== c || state !== 'starting') return;
            qr = value;
            expires = Date.now() + 20000;
        });
        c.on('authenticated', () => { if (client === c) qr = undefined; });
        c.on('ready', () => {
            if (client !== c || state !== 'starting') return;
            clearTimeout(timer);
            qr = undefined;
            state = 'ready';
        });
        for (const event of ['auth_failure', 'disconnected']) c.on(event, () => stop(c));
        c.on('message_ack', (msg, ack) => {
            if (client !== c || !msg.fromMe || !msg.id?._serialized) return;
            const key = dir + '/mid-' + digest(msg.id._serialized);
            if (!fs.existsSync(key)) return;
            record(fs.readFileSync(key, 'utf8'), ack);
        });
        Promise.resolve().then(() => c.initialize()).catch(() => stop(c));
    }

    // /////////////////////////////////////////////////////////////////////////////
    // (2) RESERVA DURÁVEL ANTES DO ENVIO E CONFIRMAÇÕES
    // /////////////////////////////////////////////////////////////////////////////

    function record(id, ack) {
        if (!requestId.test(id)) return;
        const file = dir + '/req-' + id;
        const previous = fs.readFileSync(file, 'utf8');
        const states = ['submitted', 'sent', 'delivered', 'read', 'played'];
        const next = ack === -1 ? 'failed' : states[ack];
        if (!next || previous === 'failed' || (ack === -1 ? states.indexOf(previous) >= 2 :
            states.indexOf(previous) >= ack)) return;
        fs.writeFileSync(file + '.tmp', next, {mode: 0o600, flush: true});
        fs.renameSync(file + '.tmp', file);
    }

    async function handle(path, data = {}) {
        if (path === 'start') start();
        if (path === 'stop') await stop();
        if (path === 'qr') return {state, qr: Date.now() < expires ? qr : undefined};
        if (['start', 'stop', 'status'].includes(path)) return {state};
        const {id, recipient, message} = data;
        if (!['send', 'receipt'].includes(path) || typeof id !== 'string' || !requestId.test(id))
            return {error: 'invalid'};
        const file = dir + '/req-' + id;
        if (fs.existsSync(file)) return {status: fs.readFileSync(file, 'utf8')};
        if (path === 'receipt') return {status: 'missing'};
        if (typeof recipient !== 'string' || !/^[1-9]\d{7,14}$/.test(recipient) ||
            typeof message !== 'string' || !message.trim() || message.length > 4096)
            return {error: 'invalid'};
        if (state !== 'ready') return {error: 'unavailable'};
        fs.writeFileSync(file, 'unknown', {flag: 'wx', mode: 0o600, flush: true});
        try {
            const msg = await client.sendMessage(recipient + '@c.us', message,
                {sendSeen: false, linkPreview: false, waitUntilMsgSent: true});
            if (msg?.id?._serialized) {
                fs.writeFileSync(dir + '/mid-' + digest(msg.id._serialized), id, {mode: 0o600});
                record(id, msg.ack ?? 0);
            }
        } catch {
            // Resultado ambíguo. A reserva impede repetir o pedido após reinício.
        }
        return {status: fs.readFileSync(file, 'utf8')};
    }
    return {handle, stop};
}

module.exports = session;
