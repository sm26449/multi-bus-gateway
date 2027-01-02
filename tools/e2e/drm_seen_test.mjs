// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// A stop asked by the grid operator, as every page shows it: the notice above the pages, the line of an
// order in percent, the Status page's judgement, the alarm's words, and what no armed rule carries out.
// No browser: the page's own scripts in a sandbox.
//
//   node tools/e2e/drm_seen_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const els = {};
const at = { '#drmNow .drm-halt': [100, 200], mainContent: [60, 800] };          // where each is on the screen
const rect = k => ({ getBoundingClientRect: () => ({ top: at[k][0], bottom: at[k][1] }) });
const el = id => els[id] ||= { ...rect('mainContent'), innerHTML: '', textContent: '', hidden: false, disabled: false, classList: { toggle() {}, add() {}, remove() {} }, querySelectorAll: () => [] };
let halted = false;
const ctx = {
  console, Intl, performance, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: el, querySelector: s => (s.includes('drm-halt') && halted ? rect('#drmNow .drm-halt') : null), querySelectorAll: () => [], body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['device-state', 'template-labels', 'connform-model', 'device-view-model', 'status-model', 'app-core', 'app-dashboard', 'app-dialogs', 'app-fleet', 'app-status', 'app-alarms', 'app-rules', 'app-drm'])
  vm.runInContext(read(`js/${f}.js`), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor; this.SM = window.StatusModel', ctx);
const app = (lang, drm, more = {}) => Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang] }, _tEn: DICT.en, _lang: lang, currentPage: 'history', status: { drm }, _statusAt: Date.now(),
  _isAdminView: () => true, _morph(e, h) { e.innerHTML = h; }, showToast() {}, _fleetVisible: () => false, ...more });

let failed = 0;
const check = (name, ok, extra = '') => { if (!ok) failed++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + extra}`); };
const plain = h => h.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
const note = () => plain(el('drmNotice').innerHTML);

const STOP = (more = {}) => ({ id: 'A', kind: 'stop', since: 1000, by: ['Operator, Fire panel'], blocked: null, ...more });
const drm = (more = {}) => ({ order_active: 0, order_pct: 100, order_known: 1, export_limit_w: 100000, modes: ['limit', 'stop'], carried: { limit: 'armed', stop: 'armed' }, stop: null, ...more });
const paint = (...a) => { const x = app(...a); x._drmNotice(); return x; };

paint('en', null);
check('not set up: nothing', el('drmNotice').hidden && el('drmLine').hidden);
paint('en', drm());
check('set up, nothing asked: nothing', el('drmNotice').hidden && el('drmLine').hidden);

const a = paint('en', drm({ stop: STOP() }));
check('a stop: who asked, with a link', !el('drmNotice').hidden && /The plant is to stop/.test(note()) && /Operator, Fire panel/.test(note()) && /href="#\/drm"/.test(el('drmNotice').innerHTML), note());
check('its end is for who may act', /data-live data-action="drmReset"/.test(el('drmNotice').innerHTML) && !/disabled/.test(el('drmNotice').innerHTML), el('drmNotice').innerHTML);
check('an armed rule does it: nothing more', !/drm-strong/.test(el('drmNotice').innerHTML));
check('said aloud once', /The plant is to stop/.test(el('drmAlert').textContent));
el('drmAlert').textContent = 'x';
a._drmNotice();
check('and not at each answer', el('drmAlert').textContent === 'x');
a._signLost = true;
a._drmNotice();
check('the gateway silent: it stays, and says from when it is', !el('drmNotice').hidden && /does not answer: this is what it said at/.test(note()), note());
paint('ro', drm({ stop: STOP({ kind: 'disconnect', by: ['drm_state.json (damaged)'] }), modes: ['disconnect'], carried: { disconnect: 'none' } }));
check('in Romanian, without a raw file name', /oprită și deconectată de la rețea/.test(note()) && /starea salvată/.test(note()) && !/damaged|json/.test(note()), note());
check('nobody carries it out: in strong words', /drm-strong/.test(el('drmNotice').innerHTML) && /Deconecteaz-o acum manual/.test(note()), note());
paint('en', drm({ stop: STOP({ blocked: { why: 'asked', inputs: ['Operator'] } }) }));
check('still asked for: the button is off and says why', /disabled aria-describedby="drmNoticeWhyNot"/.test(el('drmNotice').innerHTML) && /no longer asks for it: Operator/.test(note()), note());
paint('en', drm({ stop: STOP({ blocked: { why: 'standby', inputs: [] } }) }));
check('a standby shows it and where to end it', /end the stop on the active one/.test(note()) && !/drmReset/.test(el('drmNotice').innerHTML), note());
halted = true;
const own = (more = {}) => ({ currentPage: 'drm', _drm: { stop: 1, stop_id: 'A' }, _drmAt: performance.now() / 1000, _drmLost: false, ...more });
paint('en', drm({ stop: STOP() }), own());
check('on its own page it is not said twice', el('drmNotice').hidden);
paint('en', drm({ stop: STOP() }), own({ _signLost: true }));
check('unless the gateway is silent', !el('drmNotice').hidden);
paint('en', drm({ stop: STOP({ id: 'B', kind: 'disconnect' }) }), own());
check('or it is another stop than the one on the page', !el('drmNotice').hidden && /leave the grid/.test(note()), note());
paint('en', drm({ stop: STOP() }), own({ _drmLost: true }));
check('or what the page shows could not be read again', !el('drmNotice').hidden);
paint('en', drm({ stop: STOP() }), own({ _drmAt: performance.now() / 1000 - 30 }));
check('or is old', !el('drmNotice').hidden);
at['#drmNow .drm-halt'] = [-2700, -2600];
paint('en', drm({ stop: STOP() }), own());
check('or is scrolled away', !el('drmNotice').hidden);
halted = false;

const order = drm({ order_active: 1, order_pct: 30, export_limit_w: 30000 });
paint('en', order);
check('an order in percent: not on every page', el('drmNotice').hidden && el('drmLine').hidden);
paint('en', order, { currentPage: 'dashboard' });
check('a quiet line on the dashboard', !el('drmLine').hidden && /at most 30 %.*30 kW/.test(plain(el('drmLine').innerHTML)) && !/<b>/.test(el('drmLine').innerHTML), el('drmLine').innerHTML);
paint('en', { ...order, carried: { limit: 'none' } }, { currentPage: 'status' });
check('and that no armed rule keeps it', /no armed rule keeps it/.test(plain(el('drmLine').innerHTML)), el('drmLine').innerHTML);

// the Status page and the sign of the menu
const judge = (d, more = {}) => ctx.SM.assess({ now: 2000, status: { drm: d, devices: [] }, ...more }, {});
let m = judge(drm({ stop: STOP() }));
check('it needs attention, once, as an error', m.errors === 1 && m.issues[0].key === 'drm' && m.issues[0].since === 1000, JSON.stringify(m.issues));
check('no tab is blamed', Object.values(m.pills).every(p => p.sev === 'ok'));
const alarm = { key: 'drm:stop', severity: 'error', source: 'drm', about: { type: 'drm', id: '' }, raised: 1000, cleared: null, message: 'the plant is to stop (Operator); it stays so until it is ended on the DRM page' };
m = judge(drm({ stop: STOP() }), { alarmList: { alarms: [alarm] } });
check('its alarm is the same one', m.errors === 1 && m.issues.length === 1, JSON.stringify(m.issues));
m = judge(drm({ stop: STOP() }), { health: { role: { role: 'standby' } } });
check('on a standby too', m.errors === 1);
check('an order in percent is no problem', judge(order).issues.length === 0 && judge(null).issues.length === 0);
const say = app('ro')._stWhat(judge(drm({ stop: STOP(), carried: { stop: 'none' } })).issues[0]);
check('its words, with what nobody does', /cerut de: Operator, Fire panel/.test(say) && /Nimic nu oprește instalația/.test(say), say);

// its alarm
const r = app('ro');
check('the alarm in the page\'s language', r._alarmText(alarm) === 'instalația trebuie oprită, cerut de: Operator. Rămâne așa până se încheie oprirea pe pagina DRM.', r._alarmText(alarm));
check('of a disconnect too', /deconectată de la rețea, cerut de: A, B/.test(r._alarmText({ ...alarm, message: 'the plant is to stop and leave the grid (A, B); it stays so until it is ended on the DRM page' })));
check('with a link', /openAlarmTarget/.test(r._alarmSource(alarm)) && /DRM/.test(r._alarmSource(alarm)), r._alarmSource(alarm));
check('acknowledged, still standing', /încă activă/.test(r._alarmState({ ...alarm, ack: { by: 'ana', ts: 1500 } })));

process.exit(failed ? 1 : 0);
