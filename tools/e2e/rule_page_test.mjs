// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The page of one rule (ADR-0088), with no browser: what it says is what the rule does. It may
// wait, be paused, be off or read nothing fresh; names go into formulas whole; a unit only where it
// belongs; the line of what was asked stops where nothing was; the tabs are not new pages.
//
//   node tools/e2e/rule_page_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const strip = { innerHTML: '', style: {}, classList: { toggle() {}, add() {}, remove() {} } };
const ctx = {
  console, Intl, performance, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: () => null, body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['device-state', 'template-labels', 'connform-model', 'device-view-model', 'status-model', 'app-core', 'app-dashboard', 'app-devices', 'app-fleet', 'app-dialogs', 'app-history', 'app-status', 'app-bridges', 'app-endpoints', 'app-registers', 'app-rules', 'app-rule-page', 'app-settings', 'app-monitor', 'app-alarms', 'app-points', 'adddev-model', 'app-add-device'])
  vm.runInContext(read(`js/${f}.js`), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);
const app = lang => Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang] }, _tEn: DICT.en, _lang: lang });

let failed = 0, n = 0;
const check = (name, got, want = true) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  n++; if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`);
};
const guard = (name, fn) => { try { fn(); } catch (e) { check(`${name}: ${e}`, false); } };


const guardA = async (name, fn) => { try { await fn(); } catch (e) { check(`${name}: ${e}`, false); } };
const WATER = { command: 'Water temperature', param: 'value', label: 'Setpoint', unit: '°C', min: 20, max: 55 };
const rule = o => ({ id: 'heat', label: 'Heating', kind: 'condition', enabled: true, mode: 'armed', target: { device: 'pump', command: 'water' },
  when: 'tank.ret < 29', release: 'tank.ret > 34', then: { params: { value: 44 } }, else: { params: { value: 25 } }, timing: { every_s: 10 },
  asks: WATER, rivals: [], live: { state: 'true', signal: true, units: { pump: { state: 'true', want: { value: 44 }, actual: 25 } } }, ...o });


const V = (ref, value, label, unit) => ({ ref, value, age_s: 3, stale: false, ...(label ? { label } : {}), ...(unit ? { unit } : {}) });
const cmp = (text, op, l, r, refs) => ({ text, op, left: l, right: r, left_text: text.split(' ' + op + ' ')[0], right_text: text.split(' ' + op + ' ')[1], limit: 'right', refs, value: op === '<' ? l < r : l > r });
const NOW = { values: [V('tank.ret', 32, 'Return', '°C')], formulas: [
  { in: 'when', text: 'tank.ret < 29', join: null, value: false, parts: [cmp('tank.ret < 29', '<', 32, 29, ['tank.ret'])] },
  { in: 'release', text: 'tank.ret > 34', join: null, value: false, parts: [cmp('tank.ret > 34', '>', 32, 34, ['tank.ret'])] }] };
const left = (u = {}) => Object.fromEntries([['forced', u.forced?.until], ['paused', u.paused_until], ['clamp', u.clamp?.expires_at]].map(([k, at]) => [k + '_left_s', at ? at - Date.now() / 1000 : null]));
const live = (unit, o = {}) => ({ state: 'true', signal: [true, false], units: { pump: { state: 'true', want: { value: 44 }, actual: 25, ...unit, ...left(unit) } }, ...o });
const said = (r, now = NOW) => { const a = app('en'); a._rules = [r]; const h = a._rpNow(r, { now }); return [h.match(/rp-said">([^<]*)/)[1], (h.match(/rp-next">([^<]*)/) || [])[1] || '']; };

guard('what it says now', () => {
  const soon = Date.now() / 1000 + 600;
  check('in effect: what it asks for, and what ends it', said(rule({ live: live() })), ['It asks for 44 °C.', 'It ends when Return over 34 °C.']);
  check('its condition holds but it still waits: not yet in effect', said(rule({ live: live({ state: 'normal', want: null }, { state: 'normal', signal: true }) })), ['It asks for nothing now.', 'It starts when Return under 29 °C.']);
  check('paused: it does not decide', said(rule({ live: live({ paused_until: soon }) }))[0], 'It does not decide now. On its own, it would ask for 44 °C.');
  check('another rule decides', said(rule({ live: live({ yielding_to: 'x' }) }))[0], 'It does not decide now. On its own, it would ask for 44 °C.');
  check('old readings are said, not its conditions', /is old/.test(said(rule({ live: live({}, { state: 'stale' }) }))[1]));
  const off = rule({ enabled: false, live: live() }), a = app('en');
  a._rules = [off];
  check('switched off: the last want is not shown as asked', [said(off)[0], /44/.test(a._ruleRowHtml(off))], ['Switched off. It decides nothing.', false]);
  check('it cannot run: no arming', /disabled[^>]*setRuleMode|setRuleMode[^>]*disabled/.test(a._rpActions(rule({ mode: 'shadow', live: { ...live(), error: 'x' } }))));
  check('a clamp says until when', / until /.test(a._ruleHolds(rule({ live: live({ clamp: { max: 30, expires_at: soon } }) }))[0]));
  check('min and max channels say who wins', /lowest value/.test(a._rpNow(rule({ live: live(), combine: 'min', rivals: [{ rule: 'b', label: 'B', priority: 5, units: [] }] }), { now: NOW })));
  check('the priority is the one that counts, from the layer too', /This one has 250/.test(a._rpNow(rule({ live: live(), combine: 'priority', prio: 250, rivals: [{ rule: 'b', label: 'B', priority: 5, units: [] }] }), { now: NOW })));
});

guard('names and units in formulas', () => {
  const a = app('en'), now = { values: [V('pump.t', 40, 'Supply and return', '°C'), V('pump.p', 9, '', 'W')] };
  check('a name inside a longer one is left alone', a._rpText('pump.t_out > 6 and big-pump.t > 1', now), 'pump.t_out > 6 and big-pump.t > 1');
  check('the words of a label are not the formula\'s', app('ro')._rpText('pump.t > 6 and pump.p < 2', now), 'Supply and return > 6 și pump.p < 2');
  check('a mean keeps the unit', a._rpUnit(['pump.t'], now, 'ema(pump.t, 300)'), '°C');
  check('an age, a count, a product do not', ['age(pump.t)', 'count_fresh(pump.t)', 'pump.t * 2'].map(x => a._rpUnit(['pump.t'], now, x)), ['', '', '']);
});

guard('groups', () => {
  const a = app('en'), q = rule({ mode: 'shadow', live: live(), rivals: [{ rule: 'b', label: 'Group rule', priority: 5, units: [] }] });
  check('armed through another target: said', [/also driven by Group rule/.test(a._rulesListHtml([q])), /no armed rule/.test(a._rulesListHtml([q]))], [true, false]);
  check('nobody armed: said', /no armed rule drives this/.test(a._rulesListHtml([{ ...q, rivals: [] }])));
});

guard('names of its own', () => {
  // a field with the name of a method hides it: _ruleView is the editor's (form or YAML)
  const a = app('en'), used = new Set([...(read('js/app-rules.js') + read('js/app-rule-page.js')).matchAll(/this\.(_\w+) = /g)].map(m => m[1]));
  check('no state is kept under the name of a method', [...used].filter(k => typeof a[k] === 'function'), []);
});

await guardA('history', async () => {
  const a = app('en'), hour = 3600, t1 = Date.now() / 1000;
  const box = { clientWidth: 700, children: [], innerHTML: '', getBoundingClientRect: () => ({ left: 0 }), querySelector: () => ({}), querySelectorAll: () => [] };
  a._energyScale = () => ({ ticks: [] }); a._rpSized = true;
  const was = ctx.document.getElementById; ctx.document.getElementById = id => (id === 'rpChart' ? box : null); ctx.document.documentElement.dataset = {};
  const r = rule({ live: live() }), of = { command: r.target.command, unit: r.asks.unit }, draw = (events, more = false, before = of) => {
    box._sig = ''; a._rp = { id: 'heat' };
    a._rpChart(r, { now: NOW, hist: { hours: 24, at: t1 * 1000, series: [], units: [{ device: 'pump', events: events.map(e => ({ ...of, ...e })), more, before: { ts: 1, want_value: 25, ...before } }] } });
    return box.innerHTML.match(/path d="([^"]*)"/)?.[1] || '';
  };
  check('it stops where it asked for nothing', (draw([{ ts: t1 - hour, want_value: 44 }, { ts: t1 - 2 * hour }, { ts: t1 - 3 * hour, want_value: 44 }]).match(/M/g) || []).length, 2);
  check('from the start, what stood then', draw([{ ts: t1 - hour, want_value: 44 }]).startsWith('M52.0'));
  check('recorded before the unit was: the line stops there (R03)', (draw([{ ts: t1 - hour, want_value: 44 }, { ts: t1 - 2 * hour, want_value: 25, command: undefined, unit: undefined }, { ts: t1 - 3 * hour, want_value: 44 }]).match(/M/g) || []).length, 2);
  check('…also one without its unit alone, and the one before the time shown', [(draw([{ ts: t1 - 2 * hour, want_value: 25, unit: undefined }], false, { command: undefined }).match(/M/g) || []).length, draw([{ ts: t1 - hour, want_value: 44 }], false, { command: undefined, unit: undefined }).startsWith('M52.0')], [0, false]);
  check('cut short: nothing invented before the oldest', draw([{ ts: t1 - hour, want_value: 44 }], true).startsWith('M52.0'), false);
  // a limit's line goes under every word: two limits close together do not strike one out
  a._ruleMarks = () => ({ refs: [], text: '', marks: [{ at: 205, word: 'high' }, { at: 198, word: 'back' }] }); a._rpKeeps = () => true;
  box._sig = ''; a._rpChart(r, { now: NOW, hist: { hours: 24, at: t1 * 1000, series: [{ unit: 'V', points: [[t1 - 9, 200], [t1, 201]] }], units: [{ device: 'pump', events: [], before: null }] } });
  const svg = box.innerHTML; check('limit lines come before the words on them', [svg.includes('rp-limit'), svg.lastIndexOf('class="rp-limit"') < svg.indexOf('>205 high<')], [true, true]);
  a._ruleMarks = () => ({ refs: [], text: '', marks: [{ at: 253, word: 'high' }, { at: 198, word: 'back' }, { at: 200, word: 'mid' }] });
  box._sig = ''; a._rpChart(r, { now: NOW, hist: { hours: 24, at: t1 * 1000, series: [{ unit: 'V', points: [[t1 - 9, 200], [t1, 201]] }], units: [{ device: 'pump', events: [], before: null }] } });
  const lineY = [...box.innerHTML.matchAll(/y1="([\d.]+)"[^>]*class="rp-limit"/g)].map(m => +m[1]), textY = [...box.innerHTML.matchAll(/y="([\d.]+)" text-anchor="end">[\d.]+ (?:high|mid|back|low)</g)].map(m => +m[1]);
  check('no line passes through a word', [textY.length > 1, textY.some(b => lineY.some(l => l > b - 10 && l < b + 1))], [true, false]);
  ctx.document.getElementById = was;
  // one question at a time, and no answer for a range already left
  let asked = 0, free; const gate = new Promise(res => { free = res; });
  const p = app('en'); p._rules = [r]; p._rp = { id: 'heat', now: NOW }; p._ruleOpen = { id: 'heat', tab: 'history' }; p._ruleHours = 168; p._drawRulePage = () => {};
  p._getJson = async u => { if (u.includes('/history?hours')) { asked++; await gate; } return { units: [], series: [] }; };
  const one = p._loadRulePage(true), two = p._loadRulePage(true);
  check('a slow answer is not asked for again', asked, 1);
  p._ruleHours = 24; free(); await Promise.all([one, two]);
  check('an answer for another range is dropped', !p._rp.hist);
});

await guardA('going back', async () => {
  const a = app('en'), cur = { id: 'heat', kind: 'steps', mode: 'armed', enabled: true, normal: { value: 100 }, signal: 'a.b' };
  const old = { ...cur, mode: 'shadow', enabled: false, normal: null }, r = rule({ raw: cur, etag: 'e1', live: live() }), sent = [], toasts = [];
  let msg = '';
  a._rules = [r]; a._rp = { id: 'heat', vers: { versions: [{ ts: 2, rule: cur }, { ts: 1, rule: old }] } };
  a.confirmAction = async o => { msg = o.message; return true; };
  a._ruleOp = async (u, b, m, h) => { sent.push([u, b, h || {}]); return u.includes('dry_run') ? { asks: WATER, rivals: [] } : { warnings: ['watch out'], rule: {} }; };
  a._loadRules = () => {}; a._toastReleasing = () => {}; a.showToast = (k, t) => toasts.push(k);
  await a.revertRule(1);
  check('it says nothing of armed or on: the gateway keeps what the rule has', [sent.map(s => 'mode' in s[1] || 'enabled' in s[1]), sent[1][2]['If-Match']], [[false, false], 'e1']);
  check('a value that nothing will ask for any more is said', /no opinion/.test(msg));
  check('what the gateway warns about is shown', toasts, ['success', 'warning']);
});

await guardA('the editor that is saved', async () => {
  // A's check is still under way when A is closed and B opened: nothing of A is saved on B
  const a = app('en'), A = rule({ id: 'a', raw: { id: 'a', kind: 'condition' }, etag: 'ea' }), sent = [];
  let free, open = true; const gate = new Promise(res => { free = res; });
  const was = ctx.document.getElementById; ctx.document.getElementById = id => (id === 'ruleModal' ? { classList: { contains: () => open } } : { textContent: '', innerHTML: '' });
  a._rules = [A]; a._ruleEdit = { id: 'a', etag: 'ea', loaded: null }; a._ruleBodyFromView = async () => ({ id: 'a', kind: 'condition', when: 'x.y > 1' }); a._ruleTuneErrors = () => {};
  a.confirmAction = async () => { sent.push('asked'); return true; };
  a._ruleOp = async (u, b, m) => { sent.push(m + ' ' + u); if (u.includes('dry_run')) await gate; return { asks: WATER, rivals: [], rule: {} }; };
  const save = a.saveRule(); while (!sent.length) await null; a._ruleEdit = { id: 'b', etag: 'eb', loaded: null }; free(); await save;
  check('another editor open by then: nothing is asked or sent', sent, ['PUT /api/rules/a?dry_run=true']);
  sent.length = 0; a._ruleEdit = { id: 'a', etag: 'ea', loaded: null }; open = false; await a.saveRule();
  check('closed by then: the same', sent, []);
  ctx.document.getElementById = was;
});

await guardA('the next save of an editor left open', async () => {
  // saved with a warning, the editor stays open; someone else saves meanwhile: the next save names its own version
  const a = app('en'), A = rule({ id: 'a', mode: 'shadow', raw: { id: 'a', kind: 'condition' }, etag: 'e0' }), sent = [];
  const was = ctx.document.getElementById, had = ctx.fetch; ctx.document.getElementById = id => (id === 'ruleModal' ? { classList: { contains: () => true } } : { textContent: '', innerHTML: '' });
  ctx.fetch = async () => ({ ok: true, headers: { get: () => 'theirs' }, json: async () => ({}) });
  let when = 'gone.x > 1';
  a._rules = [A]; a._ruleEdit = { id: 'a', etag: 'e0', loaded: null, base: {} }; a._ruleBodyFromView = async () => ({ id: 'a', kind: 'condition', when }); a._ruleTuneErrors = () => {};
  a._loadRules = () => {}; a.showToast = () => {}; a._toastReleasing = () => {}; a.closeModal = () => sent.push('closed');
  a._ruleOp = async (u, b, m, h) => { sent.push(h['If-Match']); return { etag: 'mine', rule: { id: 'a', raw: b, inputs: [{ in: 'when', ref: 'gone.x', problem: 'no_device' }] } }; };
  await a.saveRule(); when = 'gone.x > 2'; await a.saveRule();
  check('it names the version this editor saved', sent, ['e0', 'mine']);
  ctx.document.getElementById = was; ctx.fetch = had;
});

guard('a value the command does not take', () => {
  const r = rule({ asks: { allowed: [0, 1, 4] }, live: live({ want: { value: 3 }, refused: { value: 3, allowed: [0, 1, 4], why: 'x' } }) });
  check('it is said, with those it takes', app('en')._ruleHolds(r)[0], 'the command does not take 3, only 0, 1, 4: nothing is sent');
});

guard('what is set, in words', () => {
  const a = app('en'), soon = Date.now() / 1000 + 600, F = { state: 'forced', forced: { params: { value: 30 }, until: soon }, want: { value: 30 } };
  check('days as the file may say them', ['all', 'Mon-Fri', 'Sat-Sun', [6, 7], '1,3'].map(d => a._daysText(d)), ['every day', 'Mon-Fri', 'Sat-Sun', 'Sat-Sun', 'Mon,Wed']);
  check('forced is said as forced, not as its own choice', said(rule({ live: live(F) }))[0], 'Someone forced it: it asks for 30 °C, whatever it reads.');
  check('arming says a force that is on', /it sends 30 °C/.test(a._ruleForcedSays(rule({ live: live(F) }))) && a._ruleForcedSays(rule({ live: live() })) === '');
  check('a schedule says what it asks for otherwise', /only when a\.b > 1 · otherwise off/.test(a._scheduleLine({ schedule: [], when: 'a.b > 1', off: 0, asks: { allowed: [0, 1] } })));
  check('without readings: what is set, not "keeps"', [{ on_stale: 'hold' }, { on_stale: 'safe' }, { on_stale: 0, asks: { allowed: [0, 1] } }].map(r => a._ruleBlind(r)), ['it keeps its last value', 'it asks for the safe values', 'it asks for off']);
  check('a number the command cannot send has no unit of the command', [306, 60].map(v => a._ruleHas({ asks: { unit: '%', min: 50, max: 150 } }, v)), ['306 (outside what the command sends)', '60 %']);
  check('a threshold of a calculated value is not drawn over the raw one', [a._rpKeeps(['m.p'], 'm.p / 1000'), a._rpKeeps(['m.p'], 'ema(m.p, 300)')], [false, true]);
});

await guardA('another definition', async () => {
  const a = app('en'), r = rule({ etag: 'e2', live: live() });
  a._rules = [r]; a._ruleOpen = { id: 'heat', tab: 'versions' }; a._rp = { id: 'heat', tag: 'e1', vers: { versions: [1] }, now: NOW }; a._drawRulePage = () => {};
  a._getJson = async () => { throw new Error('down'); };
  await a._loadRulePage(true);
  check('what was read of the old one is dropped', [a._rp.vers, a._rp.now], [null, null]);
});

console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
