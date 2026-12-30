'use strict';

const assert = require('node:assert/strict');
const os = require('node:os');
const {factory} = require('./server');

// /////////////////////////////////////////////////////////////////////////////
// (1) ARRANQUE E ENCERRAMENTO DO CHROMIUM APENAS EM CONTENTOR SEM REDE
// /////////////////////////////////////////////////////////////////////////////

async function smoke() {
    assert.ok(Object.values(os.networkInterfaces()).flat().every(address => address.internal));
    const client = factory('/tmp/profile', '10');
    try {
        await assert.rejects(client.initialize(), /net::ERR_INTERNET_DISCONNECTED/);
        assert.ok(client.pupBrowser.connected);
    } finally {
        await client.destroy();
    }
    assert.equal(client.pupBrowser.connected, false);
    console.log('Chromium offline OK');
}

smoke().catch(() => { console.error('Chromium offline failed'); process.exitCode = 1; });
