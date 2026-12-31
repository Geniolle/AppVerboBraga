'use strict';

const http = require('node:http');
const fs = require('node:fs');
const {Client, LocalAuth} = require('whatsapp-web.js');
const session = require('./session');

// /////////////////////////////////////////////////////////////////////////////
// (1) CLIENTE PRIVADO E PERFIL PERSISTENTE POR ENTIDADE
// /////////////////////////////////////////////////////////////////////////////

function checkSandbox(status) {
    const lines = new Set(status.split('\n').map(line => line.trim().replace(/\s+/g, ' ')));
    for (const required of ['Layer 1 Sandbox Namespace', 'PID namespaces Yes',
        'Network namespaces Yes', 'Seccomp-BPF sandbox Yes']) {
        if (!lines.has(required)) throw Error('Chromium sandbox unavailable');
    }
}

class SessionAuth extends LocalAuth {
    async afterBrowserInitialized() {
        await super.afterBrowserInitialized();
        // Verificar o navegador real antes da primeira navegação externa.
        const page = this.client.pupPage;
        await page.goto('chrome://sandbox', {timeout: 10000});
        checkSandbox(await page.evaluate(() => document.body.innerText));
        await page.goto('about:blank', {timeout: 10000});
        if (this.client.stopping) {
            await this.client.pupBrowser.close();
            throw Error('Stopped');
        }
    }
}

class SessionClient extends Client {
    async destroy() {
        this.stopping = true;
        try {
            await super.destroy();
        } finally {
            // Puppeteer 26 expõe connected em vez do método isConnected().
            if (this.pupBrowser?.connected) await this.pupBrowser.close();
        }
    }
}

function factory(dir, entity) {
    const args = ['--disable-background-networking', '--disable-extensions'];
    return new SessionClient({
        authStrategy: new SessionAuth({clientId: entity, dataPath: dir}),
        webVersionCache: {type: 'none'},
        puppeteer: {
            executablePath: '/usr/bin/chromium',
            headless: true,
            pipe: true,
            args
        }
    });
}

// /////////////////////////////////////////////////////////////////////////////
// (2) SOCKET LOCAL PRIVADO SEM PUBLICAÇÃO HTTP NA REDE
// /////////////////////////////////////////////////////////////////////////////

function serve(entity, worker, socket) {
    const server = http.createServer({requestTimeout: 10000}, async (req, res) => {
        function reply(code, body) {
            res.writeHead(code, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'});
            res.end(JSON.stringify(body));
        }
        try {
            const prefix = '/v1/' + entity + '/';
            if (req.method !== 'POST' || !req.url.startsWith(prefix)) return reply(404, {});
            if (req.headers['content-type'] !== 'application/json') return reply(415, {});
            let length = 0;
            const parts = [];
            for await (const part of req) {
                length += part.length;
                if (length > 32768) return reply(413, {});
                parts.push(part);
            }
            const data = JSON.parse(Buffer.concat(parts).toString('utf8'));
            if (!data || typeof data !== 'object' || Array.isArray(data)) return reply(400, {});
            const result = await worker.handle(req.url.slice(prefix.length), data);
            reply(result.error === 'unavailable' ? 409 : result.error ? 400 : 200, result);
        } catch (error) {
            reply(error instanceof SyntaxError ? 400 : 503, {});
        }
    });
    fs.rmSync(socket, {force: true});
    server.listen(socket, () => fs.chmodSync(socket, 0o600));
    return server;
}

if (require.main === module) {
    process.umask(0o077);
    const entity = process.env.ENTITY_NUMBER;
    const worker = session(entity, '/sessions', factory);
    const server = serve(entity, worker, '/run/wa/api.sock');
    const close = async () => {
        server.close();
        await worker.stop();
    };
    process.once('SIGTERM', close);
    process.once('SIGINT', close);
}

module.exports = {serve, factory, checkSandbox};
