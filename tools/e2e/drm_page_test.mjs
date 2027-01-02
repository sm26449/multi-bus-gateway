// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What the DRM page says of an order, with no browser (the page's own scripts in a sandbox): an order
// that is not known is never drawn as none, a limit nobody keeps is said, and a save that acts at once
// or comes from an older form is asked about, with what was typed kept.
//
//   node tools/e2e/drm_page_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const els = {};
const el = id => els[id] ||= { innerHTML: '', textContent: '', disabled: false, classList: { toggle() {}, add() {}, remove() {} }, querySelectorAll: () => [] };
const ctx = {
  console, Intl, performance, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: el, querySelector: () => null, querySelectorAll: () => [], body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['device-state', 'template-labels', 'connform-model', 'device-view-model', 'status-model', 'app-core', 'app-dashboard', 'app-dialogs', 'app-alarms', 'app-rules', 'app-drm'])
  vm.runInContext(read(`js/${f}.js`), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);
const app = lang => Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang] }, _tEn: DICT.en, _lang: lang, _isAdminView: () => true, showToast() {}, _morph(e, h) { e.innerHTML = h; }, _drmNotice() {} });

let failed = 0;
const check = (name, ok, extra = '') => { if (!ok) failed++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + extra}`); };
const text = id => el(id).innerHTML.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();

const inp = (n, level, more = {}) => ({ device: 'b', field: 'input_' + n, label: 'Contact ' + n, active: 1, mode: 'maximum', percent: 25, level, ordered: level === 1, problem: null, ...more });
const rule = (more = {}) => ({ id: 'export-limit', label: 'Export limit', armed: true, reads: ['room_pct'], meter: null, own_sign: null, sign_wrong: false, ...more });
const live = (more = {}) => ({ export_limit_w: 100000, connection_limit_w: 100000, order_pct: 100, order_active: 0, order_known: 1, stop: 0, disconnect: 0, latched: {}, export_w: 5000, over: false,
  meter: 'm', positive_is: 'import', missing: null, error: null, gone: false, inputs: [inp(1, 0)], rules: [rule()], log: [], ...more });
const show = (lang, more) => { const a = app(lang); Object.assign(a, { _drm: live(more), _drmRows: [] }); a._drmPaintNow(); return a; };

const UNKNOWN = { order_known: 0, order_pct: null, export_limit_w: null, inputs: [inp(1, null), inp(2, 0)] };
show('en', UNKNOWN);
check('an order not known: neither none nor 100 kW allowed', /not known.*Order not known/.test(text('drmNow')) && !/none|allowed now 100/.test(text('drmNow')), text('drmNow'));
check('it names the input at once', /Never read: Contact 1\./.test(text('drmNow')), text('drmNow'));
show('ro', UNKNOWN);
check('the same in Romanian', /Ordin necunoscut/.test(text('drmNow')) && /Necitite niciodată: Contact 1\./.test(text('drmNow')), text('drmNow'));
show('en', { ...UNKNOWN, order_active: 1, order_pct: 25, export_limit_w: 25000, inputs: [inp(1, null), inp(2, 1)] });
check('one that stands beside it is the most it can be', /25 kW or less/.test(text('drmNow')) && /at most 25 %/.test(text('drmNow')), text('drmNow'));
show('en');
check('known, nothing asked, kept: no warning', /Order none/.test(text('drmNow')) && !/drm-problem/.test(el('drmNow').innerHTML), text('drmNow'));
show('en', { inputs: [inp(1, 1, { percent: 100 })] });
check('a contact that asks for 100 % is not "none"', /at most 100 %/.test(text('drmNow')), text('drmNow'));
show('en', { export_w: 100001, over: true });
check('over is what the gateway says', /over the limit/.test(text('drmNow')));
show('en', { export_w: 102000, over: false });
check('and nothing the page reckons', !/over the limit/.test(text('drmNow')));

show('en', { rules: [rule({ armed: false })] });
check('a rule in shadow keeps nothing, said at the top', /not armed/.test(text('drmNow')), text('drmNow'));
show('en', { rules: [rule({ reads: ['order_active'] })] });
check('a rule that reads something else is not it', /No rule keeps this limit/.test(text('drmNow')) && /Create the export rule/.test(text('drmRules')), text('drmNow'));
show('en', { rules: [], inputs: [] });
check('without inputs there is nothing to warn of', !/drm-problem/.test(el('drmNow').innerHTML), text('drmNow'));
show('en', { rules: [rule({ own_sign: 'import', sign_wrong: true, reads: ['export_limit_w'] })] });
check('a rule with the wrong sign', /count the other way/.test(text('drmRules')), text('drmRules'));
show('en', { rules: [rule({ own_sign: 'import', reads: ['export_limit_w'] })] });
check('a rule with a sign of its own', /drm\.room_pct/.test(text('drmRules')) && !/count the other way/.test(text('drmRules')), text('drmRules'));

const HALT = { stop: 1, latched: { stop: { at: 1, by: 'Operator' } }, blocked: null, carried: { stop: 'armed', limit: 'armed' } };
show('en', HALT);
check('a stop: the export allowed is none, the limit beside it', /allowed now none: the plant is to stop without the stop: 100 kW/.test(text('drmNow')), text('drmNow'));
check('and the order is not "none"', /Order Stop the plant/.test(text('drmNow')), text('drmNow'));
show('en', { ...HALT, blocked: { why: 'not_seen', inputs: ['Operator'] } });
check('what will be refused is not offered', /drmReset[^>]*disabled/.test(el('drmNow').innerHTML) && /not seen that the contact is released \(Operator\)/.test(text('drmNow')), text('drmNow'));
show('en', { carried: { stop: 'none', disconnect: 'armed', limit: 'armed' } });
check('before it comes: no armed rule stops the plant', /No armed rule stops the plant/.test(text('drmNow')) && !/grid: the request/.test(text('drmNow')) && !/drm-strong/.test(el('drmNow').innerHTML), text('drmNow'));
show('en', { ...HALT, carried: { stop: 'none', limit: 'armed' } });
check('while it stands: in stronger words', /Stop it by hand now/.test(text('drmNow')) && /drm-strong/.test(el('drmNow').innerHTML), text('drmNow'));
show('en', { ...HALT, disconnect: 1, latched: { disconnect: { at: 1, by: 'Operator' } }, carried: { stop: 'none', disconnect: 'armed', limit: 'armed' } });
check('asked to leave the grid: that is a stop too', /Stop it by hand now/.test(text('drmNow')), text('drmNow'));
show('en', { ...HALT, carried: { stop: 'held', limit: 'armed' } });
check('a paused rule is told apart', /paused or forced and does not act now/.test(text('drmNow')), text('drmNow'));
show('en', { order_active: 1, order_pct: 25, rules: [rule({ armed: false })] });
check('an order that nothing keeps, in stronger words', /lower the inverters by hand/.test(text('drmNow')) && /drm-strong/.test(el('drmNow').innerHTML), text('drmNow'));
show('en', { rules: [rule({ held: true })] });
check('the export rule paused', /export rule is paused or forced/.test(text('drmNow')), text('drmNow'));

// one percent that is known and one input that is not: the order is not known (D06)
const MIXED = { ...UNKNOWN, inputs: [inp(1, 1, { percent: 100 }), inp(2, null, { percent: 0 })] };
show('en', MIXED);
check('a contact that asks for 100 % beside one never read', /Order not known/.test(text('drmNow')) && !/100 %/.test(text('drmNow')), text('drmNow'));
show('ro', MIXED);
check('the same in Romanian', /Ordin necunoscut/.test(text('drmNow')) && !/100 %/.test(text('drmNow')), text('drmNow'));

// an order while the export rule is paused: the same words here and on the dashboard (D07)
for (const lang of ['en', 'ro']) {
  const a = show(lang, { order_active: 1, order_pct: 60, export_limit_w: 60000, inputs: [inp(1, 1, { percent: 60 })], rules: [rule({ held: true })] }), here = text('drmNow');
  Object.assign(a, { currentPage: 'dashboard', status: { drm: { order_active: 1, order_pct: 60, order_known: 1, export_limit_w: 60000, modes: ['limit'], carried: { limit: 'held' }, stop: null } } });
  ctx.JM.prototype._drmNotice.call(a);
  const says = a._drmLimitSays('held', true);
  check(`${lang}: held during an order, the same words on both pages`, here.includes(says) && text('drmLine').includes(says) && /drm-strong/.test(el('drmNow').innerHTML)
    && (lang === 'en' ? /paused or forced.*by hand/ : /în pauză sau forțată.*manual/).test(says), [here, text('drmLine')].join(' | '));
  check(`${lang}: the percent too`, here.includes(a._drmOrder(a._drm)) && text('drmLine').includes(a._drmOrder(a._drm)));
}

// what a rule reads is known, what it achieves is not (D05)
show('en', { rules: [rule({ id: 'pump', label: 'Pool pump at the stop', reads: ['stop'], target: { device: 'pool-pump', command: 'run_at' }, drives: { name: 'Pool pump', command: 'Run at' } })] });
check('the rules that read the order, with what each writes to', /The rules that read the order/.test(text('drmRules')) && /Writes to Pool pump: Run at/.test(text('drmRules')) && /Only a test shows that every inverter obeys/.test(text('drmRules')) && !/carry/.test(text('drmRules')), text('drmRules'));
show('ro', { rules: [rule({ target: { device: 'pv', command: 'power_limit' }, drives: { name: 'Invertoare', command: 'x' } })] });
check('in Romanian', /Regulile care citesc ordinul/.test(text('drmRules')) && /Scrie la Invertoare: x/.test(text('drmRules')) && /Doar o probă arată/.test(text('drmRules')), text('drmRules'));

// each gap of a disconnect by itself (D02)
show('en', { carried: { stop: 'none', disconnect: 'armed' } });
check('a contactor rule alone: nothing lowers the inverters first', /No armed rule stops the plant/.test(text('drmNow')) && !/takes the plant off the grid/.test(text('drmNow')), text('drmNow'));
show('en', { carried: { stop: 'none', disconnect: 'none' } });
check('neither: both are said', /No armed rule stops the plant/.test(text('drmNow')) && /No armed rule takes the plant off the grid/.test(text('drmNow')), text('drmNow'));

// the answers count in the order they were asked (D03)
{
  const a = app('en'), wait = [];
  Object.assign(a, { currentPage: 'drm', _drmRows: [], _drmPaint: async () => {}, _getJson: () => new Promise((ok, no) => wait.push({ ok, no })) });
  const settle = () => new Promise(f => setTimeout(f));
  const low = live({ export_limit_w: 15000, order_active: 1, order_pct: 60 }), high = live({ export_limit_w: 25000 });
  a._drmLive(); a._drmLive();
  wait[1].ok(low); await settle();
  wait[0].ok(high); await settle();
  check('an older answer does not raise the limit again', a._drm.export_limit_w === 15000 && /15 kW/.test(text('drmNow')) && !/25 kW/.test(text('drmNow').split('Connection')[0]), text('drmNow'));
  a._drmLive(); a._drmLive();
  wait[3].ok(low); await settle();
  wait[2].no(new Error('timeout')); await settle();
  check('nor does an older failure say that the gateway is silent', a._drmLost === false);
  // the first load is slower than the readings after it: its form is made, its order is not taken
  const loads = a.loadDrm(); a._drmLive();
  wait[5].ok(low); await settle();
  wait[4].ok({ ...high, boards: [{ device: 'b' }], revision: 'r1', inputs: [inp(1, 0)] }); await loads;
  check('a slow load makes the form and not the order', a._drm.export_limit_w === 15000 && a._drmRev === 'r1' && a._drmRows.length === 1);
  // after a save: a reading asked before it
  a._drmLive(); const after = a.loadDrm();
  wait[7].ok({ ...low, boards: [], revision: 'r2' }); await after;
  wait[6].ok(high); await settle();
  check('a reading asked before a save does not undo it', a._drm.export_limit_w === 15000 && a._drmRev === 'r2');
  const one = a.loadDrm(), twoL = a.loadDrm();
  wait[9].ok({ ...low, revision: 'r4' }); await twoL;
  wait[8].ok({ ...low, revision: 'r3' }); await one;
  check('two loads: the form of the last one', a._drmRev === 'r4');
}
{ // the first load waits, a reading after it failed: the load is what there is
  const a = app('en'), wait = [];
  Object.assign(a, { currentPage: 'drm', _drmRows: [], _drmPaint: async () => {}, _getJson: () => new Promise((ok, no) => wait.push({ ok, no })) });
  const load = a.loadDrm(); const l = a._drmLive();
  wait[1].no(new Error('503')); await l;
  wait[0].ok({ ...live(), revision: 'r1' }); await load;
  check('the first answer is taken when nothing newer was read', a._drm?.export_limit_w === 100000);
}

// it ends the stop that the question names (D01)
{
  const a = app('en'), asked = [], sent = [];
  Object.assign(a, { _drm: live({ stop: 1, stop_id: 'A', latched: { stop: { at: 1000, by: 'Stop button' } } }), _drmLive: async () => {}, loadStatus: async () => {},
    _ruleOp: async (_u, body) => { sent.push(body.seen); if (body.seen === 'A') throw Object.assign(new Error('changed'), { status: 409, detail: { stop: { id: 'B', kind: 'disconnect', since: 2000, by: ['Operator'] } } }); },
    confirmAction: async o => { asked.push(o.details.filter(Boolean).join(' ')); o.said = await o.submit(); return !o.said; } });
  await a.drmReset('page');
  check('the question says who asked and since when', /The plant is to stop\. Asked by: Stop button, since \S/.test(asked[0]), asked[0]);
  check('another stop: not ended, asked about anew', sent.join() === 'A,B' && /was not ended.*leave the grid\. Asked by: Operator/.test(asked[1]), JSON.stringify([sent, asked]));
  sent.length = asked.length = 0;
  a.status = { drm: { stop: { id: 'S', kind: 'stop', since: 1, by: ['X'] } } };
  await a.drmReset();
  check('from the notice: the stop of the notice', sent.join() === 'S' && /X/.test(asked[0]), sent.join());
  let said;
  a._ruleOp = async () => { throw Object.assign(new Error('still asked for'), { status: 409, detail: { stop: { id: 'S' } } }); };
  a.confirmAction = async o => { said = await o.submit(); return false; };
  await a.drmReset();
  check('another refusal stays in the question', said === 'still asked for', said);
}

// the save: what the gateway refuses is asked, then sent once more with the answer
async function save(answers, yes) {
  const a = app('en'), sent = [], asked = [];
  Object.assign(a, { _drm: live(), _drmRows: [{ device: 'b', field: 'input_1', label: 'One', active: 1, mode: 'disconnect', percent: '' }], _drmMeter: '', _drmRev: 'r1', _drmBase: [inp(2, 0)], _drmDirty: true,
    confirmAction: async o => (asked.push(o), yes), loadDrm: async () => { sent.push('loaded'); },
    _ruleOp: async (_u, body, _m, headers) => {
      sent.push([headers['If-Match'], body.accept]);
      const no = answers.shift();
      if (no) throw Object.assign(new Error('refused'), no);
    } });
  el('drmSay').textContent = '';
  await a.saveDrm();
  return { a, sent, asked, said: el('drmSay').textContent };
}
const effects = { disconnect: ['One'], limit_w: [60000, 100000] };
let r = await save([{ status: 409, detail: { effects } }], true);
check('what acts at once is named', r.asked.length === 1 && /leave the grid at once, asked by: One/.test(r.asked[0].message) && /60 kW to 100 kW/.test(r.asked[0].message), JSON.stringify(r.asked));
check('and sent again with it', JSON.stringify(r.sent) === JSON.stringify([['"r1"', undefined], ['"r1"', effects], 'loaded']), JSON.stringify(r.sent));
r = await save([{ status: 409, detail: { effects } }], false);
check('declined: nothing more is sent, the form stays', r.sent.length === 1 && r.a._drmDirty && r.a._drmRows.length === 1 && r.said === 'Not saved.', r.said);
r = await save([{ status: 412, detail: { revision: 'r2', current: { meter: '', inputs: [{ ...inp(2, 0), percent: 20 }] } } }], true);
check('a form of an older state says what is different', /Contact 2 \(Export at most 20 %\)/.test(r.asked[0]?.message), JSON.stringify(r.asked));
check('and saves over it only when told to', r.sent[1]?.[0] === '"r2"', JSON.stringify(r.sent));
r = await save([{ status: 409, detail: { config_blocked: true } }], true);
check('another refusal is shown as it is', !r.asked.length && r.said === 'refused', r.said);

process.exit(failed ? 1 : 0);
