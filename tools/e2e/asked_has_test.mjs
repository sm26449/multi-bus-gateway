// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// Asked, sent, the device has: a rule that a person forced, paused or let go, and a quick action once it is
// over, never say two values at once and never say done before the device was read. No browser.
//
//   node tools/e2e/asked_has_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
let clock0 = 0;                                                     // the page's own time, moved by the test
const ctx = { console, Intl, URLSearchParams, performance: { now: () => clock0 * 1000 }, setTimeout, clearTimeout, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], styleSheets: [], body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '' }) };
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['device-state', 'template-labels', 'connform-model', 'device-view-model', 'status-model', 'app-core', 'app-dashboard', 'app-devices', 'app-fleet', 'app-dialogs', 'app-status', 'app-endpoints', 'app-rules', 'app-rule-page', 'app-settings', 'app-quick'])
  vm.runInContext(read(`js/${f}.js`), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);
const app = (lang = 'en') => Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang] }, _tEn: DICT.en, _lang: lang, _isAdminView: () => true, _cmdNoCredential: () => '', _devices: [{ id: 'pump', name: 'Pump' }], _rulesAt: clock0, _qaAt: Date.now(), currentPage: 'actions' });

let failed = 0;
const check = (name, ok, extra = '') => { if (!ok) failed++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + (typeof extra === 'string' ? extra : JSON.stringify(extra))}`); };
const plain = h => h.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
const soon = Date.now() / 1000 + 900;
// how long each still lasts, as the gateway says it with its answer
const left = (u = {}) => Object.fromEntries([['forced', u.forced?.until], ['paused', u.paused_until], ['clamp', u.clamp?.expires_at]].map(([k, at]) => [k + '_left_s', at ? Math.max(0, at - (soon - 900)) : null]));

// ── a rule ──
const rule = (unit, more = {}) => ({ id: 'heat', label: 'Heating', kind: 'condition', enabled: true, mode: 'armed', target: { device: 'pump', command: 'water' }, when: 'a.b < 29', release: 'a.b > 34',
  then: { params: { value: 44 } }, else: { params: { value: 25 } }, timing: { every_s: 10 }, rivals: [], turn: null, next_in_s: 3,
  asks: { command: 'Water temperature', param: 'value', label: 'Setpoint', unit: '°C', min: 20, max: 55 },
  live: { state: 'true', signal: true, units: { pump: { state: 'true', want: { value: 44 }, actual: 25, actual_age_s: 4, ...unit, ...left(unit) } } }, ...more });
const acts = (r, a = app()) => a._rpActions(r), now = (r, a = app()) => { a._rules = [r]; return plain(a._rpNow(r, { now: { values: [], formulas: [] } })); };
const firstBtn = h => plain(h.match(/<button[^>]*>[\s\S]*?<\/button>/)[0]);
const forced = { forced: { params: { value: 30 }, until: soon } };

check('on its own: Pause first', firstBtn(acts(rule())) === 'Pause…');
let h = acts(rule({ ...forced, state: 'forced' }));
check('forced: the way back is the first button, once', firstBtn(h) === 'End the force' && h.split('endRuleForce').length === 2 && /openRuleOverride/.test(h), plain(h));
h = acts(rule({ paused_until: soon }));
check('paused: the same', firstBtn(h) === 'End the pause' && /openRuleOverride/.test(h), plain(h));
h = acts(rule({ ...forced, state: 'forced', paused_until: soon }));
check('both: the force first, the pause beside it, each once', /^End the force End the pause Edit/.test(plain(h)) && h.split('endRulePause').length === 2, plain(h));
h = acts(rule({ ...forced, state: 'forced' }, { mode: 'shadow' }));
check('forced in shadow: Arm is still there', firstBtn(h) === 'End the force' && /setRuleMode[^>]*armed/.test(h), plain(h));
check('over: no longer', firstBtn(acts(rule({ forced: { params: { value: 30 }, until: 5 } }))) === 'Pause…');
h = app()._rulesListHtml([rule({ paused_until: soon })]);
check('in the list: beside the link, not in it, and named', /<\/a><div class="rl-end"/.test(h) && /aria-label="End the pause: Heating"/.test(h), h);
check('and nothing for a rule that nobody holds', !/rl-end/.test(app()._rulesListHtml([rule()])));

let s = now(rule(forced, { turn: 'force' }));
check('just forced: one value, and when', /Forced to 30 °C\. The gateway acts on it at its next evaluation, in 3 s\./.test(s) && /Asks for 30 °C/.test(s) && !/44/.test(s), s);
check('in the list too', !/44/.test(plain(app()._ruleRowHtml(rule(forced, { turn: 'force' })))) && /30 °C/.test(plain(app()._ruleRowHtml(rule(forced, { turn: 'force' })))));
s = now(rule({ ...forced, clamp: { max: 28 } }, { turn: 'force' }));
check('under a ceiling: what will be sent', /Forced to 28 °C/.test(s), s);
s = now(rule(forced, { turn: 'force', mode: 'shadow' }));
check('in shadow: it writes nothing', /Someone forced it to 30 °C, but it writes nothing now/.test(s), s);
s = now(rule({ ...forced, state: 'forced', want: { value: 30 } }));
check('once judged: as before', /Someone forced it: it asks for 30 °C/.test(s), s);
s = now(rule({ state: 'normal', want: { value: 30 } }, { turn: 'end_force', next_in_s: 2 }));
check('just ended: what still stands, and until when', /The force has ended\. It asks for 30 °C until the next evaluation, in 2 s/.test(s) && !/44/.test(s), s);
check('in Romanian', /Forțată la 30 °C/.test(now(rule(forced, { turn: 'force' }), app('ro'))), now(rule(forced, { turn: 'force' }), app('ro')));

// ── a force and a pause at once (R04) ──
const both = { ...forced, state: 'forced', want: { value: 30 }, paused_until: soon + 300 };
s = now(rule(both));
check('both are said, and that nothing is sent', /Forced to 30 °C, and paused: nothing is sent while the pause lasts/.test(s) && /forced to 30 °C until \S+ \(15 min left\)/.test(s) && /paused until \S+ \(20 min left\): nothing is sent/.test(s), s);
check('just forced under a pause: the same', /and paused: nothing is sent/.test(now(rule({ ...both, state: 'true' }, { turn: 'force' }))));
check('on its row both ends are at hand', /endRuleForce/.test(app()._ruleRowEnd(rule(both))) && /endRulePause/.test(app()._ruleRowEnd(rule(both))));
s = app()._ruleForcedSays(rule(both));
check('Arm does not promise a write under a pause', /paused until .*: nothing is sent/.test(s) && !/it sends/.test(s), s);
s = now(rule({ state: 'forced', want: { value: 30 }, paused_until: soon }, { turn: 'end_force' }));
check('the force ended under a pause: the rule does not decide again yet', /still paused: it sends nothing/.test(s) && !/decides again/.test(s), s);
check('in Romanian', /în pauză: cât ține pauza nu se trimite nimic/.test(now(rule(both), app('ro'))), now(rule(both), app('ro')));
const two = rule(forced); two.live.units.p2 = { state: 'true', want: { value: 44 }, actual: 25, actual_age_s: 4, paused_until: soon, paused_left_s: 900 };
s = app()._ruleHolds(two).join('; ');
check('two units: each its own', /^Pump: forced to 30 °C[^;]*; p2: paused until [^;:]*:\d\d \(15 min left\)$/.test(s), s);

// ── the time left is the gateway's, counted on by what passed here (R05) ──
{
  const a = app(), r = rule(both), real = Date.now;
  a._rules = [r];
  vm.runInContext('Date.was = Date.now; Date.now = () => ' + (real() + 7200e3), ctx);      // a phone two hours fast
  check('a fast phone keeps both ends', a._ruleHeldBy(r).join() === 'force,pause' && /15 min left/.test(a._ruleHolds(r).join()), a._ruleHolds(r).join());
  vm.runInContext('Date.now = () => ' + (real() - 7200e3), ctx);
  clock0 += 600;
  check('it counts down by itself', /5 min left/.test(a._ruleHolds(r).join()) && /10 min left/.test(a._ruleHolds(r).join()), a._ruleHolds(r).join());
  clock0 += 301;
  check('at its end it is gone, on a slow phone too', a._ruleHeldBy(r).join() === 'pause', a._ruleHeldBy(r).join());
  clock0 = 0;
  vm.runInContext('Date.now = Date.was', ctx);
}

// ── it ends what it shows, and no other (R01) ──
async function end(kind, before, after, refuse, lang = 'en') {
  const a = app(lang), asked = [], toasts = [];
  a._rules = [before];
  a._ruleOp = async (url, body, method) => { asked.push([method || 'POST', url, body]); if (refuse) throw Object.assign(new Error('another one stands'), { status: 409, detail: { errors: ['another one stands'], now: 'n2' } }); return {}; };
  a._loadRules = async () => { a._rules = [after]; };
  a._ruleAfterTurn = () => {};
  a.showToast = (type, _t, text) => toasts.push(type + ' ' + text);
  await a[kind === 'force' ? 'endRuleForce' : 'endRulePause']('heat');
  return { asked, said: toasts.join(' | ') };
}
const ids = (r, o) => { Object.assign(r.live, { force_id: null, pause_id: null }, o); return r; };
let e = await end('force', ids(rule({ ...forced, state: 'forced' }), { force_id: 'f1' }), rule({ forced: { params: { value: 50 }, until: soon + 600 }, state: 'forced' }), true);
check('the force on screen is named in the request', e.asked[0][0] === 'DELETE' && /\/force\?seen=f1$/.test(e.asked[0][1]), e.asked);
check('another one: not ended, and what stands now', /^warning Not ended: it changed meanwhile\. Now it is forced to 50 °C until .*25 min left/.test(e.said), e.said);
e = await end('pause', ids(rule({ paused_until: soon }), { pause_id: 'p1' }), rule({ paused_until: soon + 1200 }), true, 'ro');
check('a pause the same way, in Romanian', e.asked[0][2].seen === 'p1' && e.asked[0][2].seconds === 0 && /Neîncheiată.*în pauză până la/.test(e.said), e.said);
e = await end('force', ids(rule(both), { force_id: 'f1', pause_id: 'p1' }), rule({ paused_until: soon }));
check('the force ended: the pause left is named', /^success The force has ended\. Now it is paused until/.test(e.said), e.said);
e = await end('pause', ids(rule(both), { force_id: 'f1', pause_id: 'p1' }), rule({ ...forced, state: 'forced' }));
check('the pause ended: the force left is named', /^success The pause has ended\. Now it is forced to 30 °C/.test(e.said), e.said);
e = await end('pause', ids(rule({ paused_until: soon }), { pause_id: 'p1' }), rule());
check('nothing left: it decides again', /decides again/.test(e.said), e.said);

{ // 0 in the pause window
  const a = app(), sent = []; let o;
  a._rules = [ids(rule({ paused_until: soon }), { pause_id: 'p1' })];
  a._ruleOp = async (_u, b) => { sent.push(b); if (sent.length === 1) throw Object.assign(new Error('x'), { status: 409, detail: { now: 'p2' } }); return {}; };
  a._loadRules = async () => { a._rules = [ids(rule({ paused_until: soon + 900 }), { pause_id: 'p2' })]; };
  a.askValue = async x => { o = x; };
  await a.openRuleOverride('heat');
  const said = await o.submit(0), again = await o.submit(0);
  check('0 lifts the pause it was opened on, another one by a second press', sent[0].seen === 'p1' && /Not ended.*30 min left/.test(said) && sent[1].seen === 'p2' && again === null, [sent, said]);
  await o.submit(15);
  check('a new pause names none', !('seen' in sent[2]) && sent[2].seconds === 900, sent[2]);
}

// ── a force under the ceiling its form showed (R02) ──
async function force(unit, answers) {
  const a = app(), sent = []; let o;
  a._rules = [rule(unit)];
  a._loadRules = async () => {};
  a._ruleAfterTurn = () => {};
  a._ruleOp = async (_u, b) => { sent.push(b); const no = answers.shift(); if (no) throw Object.assign(new Error('x'), { status: 409, detail: no }); return {}; };
  a.askValues = async x => { o = x; };
  await a.openRuleForce('heat');
  const lines = () => o.details.map(d => (typeof d === 'function' ? d() : d)).join(' ');
  return { sent, lines, press: () => o.submit({ value: '50', minutes: 60 }) };
}
let f = await force({ clamp: { max: 40, expires_at: soon } }, [{ ceiling: null, effective: 50 }]);
check('the ceiling is shown', /40 °C at most\. A higher value is cut to it/.test(f.lines()), f.lines());
let no1 = await f.press();
check('removed meanwhile: what would go out, and nothing is sent', f.sent[0].ceiling === 40 && /removed meanwhile\. Now 50 °C would go out\. Press again/.test(no1), no1);
check('the form no longer promises it', /No ceiling is set/.test(f.lines()) && !/is cut/.test(f.lines()), f.lines());
check('the second press goes under what was said', await f.press() === null && f.sent[1].ceiling === null, f.sent);
f = await force({}, [{ ceiling: 35, effective: 35 }]);
no1 = await f.press();
check('one set meanwhile: the same', f.sent[0].ceiling === null && /ceiling is 35 °C now, so 35 °C would go out/.test(no1) && /in force now: 35 °C at most/.test(f.lines()), [no1, f.lines()]);

// ── a quick action ──
const P = { name: 'value', label: 'Frequency', unit: 'Hz', value: 0 };
const unit = o => ({ device: 'pump', ok: true, why: null, field: 'freq', value: 0, age_s: 2, plain: true, params: [P], ...o });
const act = (rb, more = {}) => ({ id: 'a', label: 'Stop pump', kind: 'device', type: 'button', color: 'teal', icon: 'power', state: 'idle', writes: [{ ...P, value: 20 }], command: 'freq', command_label: 'Frequency', devices: ['Pump'], lease_s: 60,
  last: { status: 'done', at: 1 }, active: null, readback: rb, ...more });
const at = Date.now() / 1000 - 60, line = (x, a = app()) => a._qaLine(x), clock = app()._ruleClock(at);
check('stopped: when, and what the device has', line(act({ what: 'stopped', at, units: [unit()] })) === `Stopped at ${clock}, the device has 0 Hz (read 2 s ago)`, line(act({ what: 'stopped', at, units: [unit()] })));
check('not read yet: it says so, no value', line(act({ what: 'stopped', at, units: [unit({ ok: null, why: 'wait', value: null })] })) === `Stopped at ${clock}, waiting for the device to be read`);
check('never confirmed: it says so', /the device did not confirm it/.test(line(act({ what: 'ended', at, units: [unit({ ok: null, why: 'silent', value: null })] }))));
check('another value than the safe one', /Ended at .*not the safe value: Pump 12 Hz \(read 2 s ago\)/.test(line(act({ what: 'ended', at, units: [unit({ ok: false, value: 12 })] }))), line(act({ what: 'ended', at, units: [unit({ ok: false, value: 12 })] })));
check('a command that is not read back', /Sent at .*not read back/.test(line(act({ what: 'sent', at, units: [unit({ ok: null, why: 'none' })] }))));
check('two devices', /the 2 devices have 0 Hz/.test(line(act({ what: 'ended', at, units: [unit(), unit({ device: 'p2' })] }))));
check('after a while: what it does', /^Frequency/.test(line(act(null))), line(act(null)));
const on = act({ what: 'active', at, units: [unit({ params: [{ ...P, value: 20 }], value: 20 })] }, { state: 'active', active: { remaining_s: 50, units: ['pump'] }, safe: { value: 0 } });
check('running: what the device has, beside what Stop writes', /The device has 20 Hz \(read 2 s ago\)\. Stop writes 0 Hz/.test(plain(app()._qaTile(on))), plain(app()._qaTile(on)));
// Q01: what was confirmed at the press is said with its time, never as what the device has
const ran = o => app()._qaHas({ what: 'active', at, units: [unit({ params: [{ ...P, value: 35 }], confirmed_at: at, ...o })] });
check('confirmed at the press, not read since: no value', ran({ ok: null, why: 'silent', value: null, age_s: null }) === `confirmed at ${clock}, no recent reading`, ran({ ok: null, why: 'silent', value: null, age_s: null }));
check('just pressed: confirmed, and when', ran({ ok: null, why: 'wait', value: null, age_s: null }) === `confirmed at ${clock}`);
check('within the tolerance: the number that was measured', ran({ value: 34.96 }) === 'the device has 34.96 Hz (read 2 s ago)', ran({ value: 34.96 }));
check('a control word is not the frequency', !/35/.test(ran({ value: 6, field: 'command_word', plain: false })), ran({ value: 6, field: 'command_word', plain: false }));
check('the value was read, another reading of the check was not: the number, and no verdict', ran({ ok: null, why: 'wait', value: 34.96 }) === 'the device has 34.96 Hz (read 2 s ago), the rest of the check is not known', ran({ ok: null, why: 'wait', value: 34.96 }));
const bothUnits = app()._qaHas({ what: 'active', at, units: [unit({ ok: null, why: 'wait', value: null, confirmed_at: at }), unit({ device: 'p2', ok: null, why: 'silent', value: null, confirmed_at: null })] });
check('two devices: the one that never confirmed is named', bothUnits === 'the device did not confirm it (p2)', bothUnits);
check('on the dashboard too', /the device has 20 Hz/.test(plain(app()._qaNow(on))));
check('in Romanian', /Oprită la .*, dispozitivul are 0 Hz/.test(line(act({ what: 'stopped', at, units: [unit()] }), app('ro'))));

// ── what will surely be refused ──
const plan = (u, more = {}) => ({ kind: 'command', pause_rules: false, pause_s: 0, units: [].concat(u).map(x => ({ device: 'pump', owner: null, safety_holder: null, rules: [], params: [], ...x })), ...more });
const no = p => app()._qaRefused(p);
check('nobody holds it: free', no(plan({})) === '');
check('a rule holds it and the press does not pause it', /The rule r1 controls this now: this press will be refused/.test(no(plan({ owner: 'r1' }))));
check('it pauses it: free', no(plan({ owner: 'r1' }, { pause_rules: true })) === '');
check('a safety rule is never paused', /safety rule s1 holds this now/.test(no(plan({ owner: 'r1', safety_holder: 's1' }, { pause_s: 60 }))));
check('one of two devices is free: not sure', no(plan([{ owner: 'r1' }, {}])) === '');

// ── one press is one request ──
const b = app();
b._actBusy.add('ackAlarm["x"]');
check('drawn again while it waits: it still says so', /aria-busy="true"/.test(b._act('ackAlarm', ['x'])) && !/aria-busy/.test(b._act('ackAlarm', ['y'])));
b._actBusy.clear();
check('what sends is held once', ['ackAlarm', 'ackAllAlarms', 'drmReset', 'drmMakeRule', 'endRuleForce', 'endRulePause', 'setRuleMode', 'setRuleEnabled', 'deleteRule', 'cancelSequence', 'saveDrm'].every(m => b._ONCE.test(m)));
check('what only looks is not', !['loadDrm', '_loadAlarms', 'openRuleForce', 'quickPress', 'quickStop', 'filterRules'].some(m => b._ONCE.test(m)));

process.exit(failed ? 1 : 0);
