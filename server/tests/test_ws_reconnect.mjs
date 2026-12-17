import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const created = [];
class FakeWebSocket {
  constructor(url) {
    this.url = url;
    this.closed = false;
    created.push(this);
  }
  close() {
    this.closed = true;
  }
}

let scheduled = [];
const sandbox = {
  window: {},
  WebSocket: FakeWebSocket,
  setTimeout: (fn, ms) => {
    const id = scheduled.length + 1;
    scheduled.push({ id, fn, ms, cleared: false });
    return id;
  },
  clearTimeout: (id) => {
    const item = scheduled.find((x) => x.id === id);
    if (item) item.cleared = true;
  },
};
vm.runInNewContext(fs.readFileSync(new URL('../loro_api/web/static/ws.js', import.meta.url), 'utf8'), sandbox);

let closes = 0;
let messages = 0;
const mgr = sandbox.window.LoroWs.createReconnectingSocket({
  getUrl: () => 'ws://127.0.0.1:8775/ws/chat',
  onClose: () => { closes += 1; },
  onMessage: () => { messages += 1; },
});

const s1 = mgr.connect();
const s2 = mgr.connect();
assert.equal(created.length, 2);
assert.equal(s1.closed, true);

// Late events from superseded s1 must be ignored (no onClose, no duplicate reconnect timer)
s1.onmessage({ data: '{}' });
s1.onclose({});
assert.equal(messages, 0);
assert.equal(closes, 0);
assert.equal(scheduled.length, 0);

// Active s2 events do work and schedule one reconnect
s2.onmessage({ data: '{}' });
assert.equal(messages, 1);
s2.onclose({});
assert.equal(closes, 1);
assert.equal(scheduled.length, 1);

console.log('OK: ws.js ignores stale socket callbacks');
