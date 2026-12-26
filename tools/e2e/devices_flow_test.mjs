// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The Devices pages' own scripts, no browser and no gateway: a request that
// fails is said once (D10), a scan asks its two questions and says when it can
// no longer be read (D4, D6, D11), copying works on plain HTTP or says so (D5).
//   node tools/e2e/devices_flow_test.mjs
import { readFileSync } from 'fs';
import { fileURLToPath } from 'url';
import path from 'path';
import vm from 'vm';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..', 'ui');
const read = p => readFileSync(path.join(ROOT, p), 'utf-8');
const DICT = JSON.parse(read('languages/en.json'));
const store = new Map();
const doc = { addEventListener: () => {}, body: {}, activeElement: null, documentElement: { setAttribute: () => {} } };
const ctx = {
  document: doc, navigator: {}, addEventListener: () => {}, matchMedia: () => ({ matches: false }), getSelection: () => null,
  localStorage: { getItem: k => store.get(k) || null, setItem: (k, v) => store.set(k, v), removeItem: k => store.delete(k) },
  setTimeout: (f, ms) => setTimeout(f, Math.min(ms || 0, 1)), setInterval: () => 0, clearTimeout, clearInterval: () => {}, console, AbortSignal, AbortController,
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['js/device-view-model.js', 'js/app-core.js', 'js/app-dialogs.js', 'js/app-auth.js', 'js/app-devices.js', 'js/app-preview.js', 'js/app-bridges.js']) vm.runInContext(read(f), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);

let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond && extra !== '' ? ' — ' + JSON.stringify(extra) : ''}`);
};
const answer = (status, body) => ({ ok: status < 400, status, headers: { get: () => null }, json: async () => body });
const app = (...answers) => {
  const a = Object.create(ctx.JM.prototype);
  Object.assign(a, { _t: DICT, _tEn: DICT, _lang: 'en', said: [], asked: [], sent: [], says: true });
  a.showToast = (...x) => a.said.push(x);
  a.confirmAction = async q => { a.asked.push(q); return a.says; };
  ctx.fetch = async (url, o = {}) => {
    a.sent.push({ url, method: o.method || 'GET', body: o.body ? JSON.parse(o.body) : null });
    if (o.method === 'DELETE') return answer(200, {});
    const next = answers.shift();
    if (next instanceof Error) throw next;
    return next;
  };
  return a;
};
const lost = () => new TypeError('Failed to fetch');

// ── _send ──
let a = app(lost());
let got = await a._send('Reconnect', () => ctx.fetch('/x', { method: 'POST' }));
check('a lost connection is said, with the name of the action', !got.ok && a.said.length === 1 && a.said[0][0] === 'error' && a.said[0][1] === 'Reconnect' && !!a.said[0][2], a.said);
a = app(answer(422, { detail: { errors: ['bad unit'] } }));
got = await a._send('Save', () => ctx.fetch('/x', { method: 'POST' }));
check('a refusal is said in the words of the server', !got.ok && a.said.length === 1 && /bad unit/.test(a.said[0][2]), a.said);
a = app(answer(500, {}));
got = await a._send('Save', () => ctx.fetch('/x', { method: 'POST' }), { quiet: true });
check('quiet: the reason goes to the caller only', !got.ok && !a.said.length && !!got.why, got.why);
a = app(answer(200, { id: 7 }));
got = await a._send('Save', () => ctx.fetch('/x', { method: 'POST' }));
check('an answer is handed over', got.ok && got.d.id === 7 && !a.said.length);

// ── a scan ──
const OPEN = answer(409, { detail: { client: 'unknown', errors: ['Another master may be there'] } });
const SLOW = answer(409, { detail: { rules: ['r1'], slow: { devices: ['m1'], per_read_s: 1.3, reads_per_cycle: 2, worst_per_cycle_s: 2.6 } } });
a = app(OPEN, SLOW, answer(200, { job: 'j1' }));
got = await a._scanStart('/api/bus-scan', { to: 5 });
check('a scan asks both questions, then starts with both answers', got.job === 'j1' && a.asked.length === 2
  && a.sent.length === 3 && !a.sent[0].body.confirm_open && a.sent[2].body.confirm_open && a.sent[2].body.confirm_slow && a.sent[2].body.to === 5, a.sent);
a = app(OPEN); a.says = false;
got = await a._scanStart('/api/bus-scan', {});
check('No: nothing more is sent, and it is not an error', got.declined && !got.error && a.sent.length === 1, got);
a = app(answer(409, { detail: { errors: ['m1 listens on this bus'] } }));
got = await a._scanStart('/api/bus-scan', {});
check('any other refusal is the reason, never a question', /listens on this bus/.test(got.error || '') && !a.asked.length, got);
a = app(OPEN, OPEN);
got = await a._scanStart('/api/bus-scan', {});
check('the same question is not asked twice', a.asked.length === 1 && !!got.error, got);
a = app(answer(200, { state: 'running', found: [] }), lost());
let painted = 0;
got = await a._scanFollow('j1', () => true, () => painted++);
check('a scan that can no longer be read says so, and is stopped', painted === 1 && !!got.error
  && a.sent.some(x => x.method === 'DELETE' && x.url === '/api/bus-scan/j1'), { got, sent: a.sent });
a = app(answer(200, { state: 'running' }), answer(200, { state: 'done', found: [1] }));
got = await a._scanFollow('j1', () => true, () => {});
check('a scan is followed to its end', got.st.state === 'done' && !a.sent.some(x => x.method === 'DELETE'), a.sent);
a = app();
got = await a._scanFollow('j1', () => false, () => {});
check('its panel closed: the scan is stopped', got === null && a.sent.length === 1 && a.sent[0].method === 'DELETE', a.sent);

a = app();
got = await a._scanFollow('j1', () => false, () => {}, true);
check('a bus dialog closed: its scan goes on', got === null && !a.sent.length, a.sent);
a = app(lost());
got = await a._scanFollow('j1', () => true, () => {}, true);
check('a bus dialog that lost the gateway does not stop the scan', !!got.error && !a.sent.some(x => x.method === 'DELETE'), a.sent);
const HELD = answer(409, { detail: { job: 'j0', errors: ['a scan of x is already running'] } });
a = app(HELD, answer(200, { where: '10.0.0.5:502', state: 'running', done: 3, total: 247 }), answer(200, { state: 'cancelled' }), answer(200, { job: 'j1' }));
got = await a._scanStart('/api/bus-scan', {});
check('another scan runs: asked, stopped, then this one starts', got.job === 'j1' && a.asked.length === 1
  && a.sent.some(x => x.method === 'DELETE' && x.url === '/api/bus-scan/j0'), a.sent);
a = app(HELD, answer(404, { detail: 'no such scan' }));
got = await a._scanStart('/api/bus-scan', {});
check('a preview holds the bus: the reason is said, nothing is stopped', !!got.error && !a.asked.length && !a.sent.some(x => x.method === 'DELETE'), got);

// ── copy ──
a = app();
ctx.navigator.clipboard = { writeText: async () => {} };
check('copy: over HTTPS', await a.copyText('x', null) && !a.said.length);
delete ctx.navigator.clipboard;
let used = 0;
a._copySelected = () => { used++; return true; };
check('copy: plain HTTP copies through a selection', await a.copyText('x', null) && used === 1 && !a.said.length);
a._copySelected = () => false;
check('copy: when neither works it says so', !await a.copyText('x', null) && a.said.length === 1 && a.said[0][0] === 'warning', a.said);

console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
