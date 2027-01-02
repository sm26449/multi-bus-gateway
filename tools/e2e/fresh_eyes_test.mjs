// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What a first look at the product found, with no browser: the page's own
// scripts run in a sandbox against both dictionaries.
//   FE-02  Energy: net import and net export on both sides of zero, a day
//          without a figure is a gap and never 0, one unit per plot
//   FE-04  Point list and its report: a doubtful value is never good nor OK;
//          FE-03: one whose device reconnects says so, with its age
//   FE-06  Arm: what holds when the signal is lost and when the gateway stops
//
//   node tools/e2e/fresh_eyes_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const ctx = {
  console, Intl,
  localStorage: { getItem: () => null, setItem: () => {} },
  document: { getElementById: () => null, body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '#888' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['js/device-state.js', 'js/app-core.js', 'js/app-history.js', 'js/app-points.js', 'js/app-rules.js']) vm.runInContext(read(f), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);
const app = lang => Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang] }, _tEn: DICT.en, _lang: lang });

let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond && extra !== '' ? ' — ' + JSON.stringify(extra) : ''}`);
};
const guard = async (name, fn) => { try { await fn(); } catch (e) { check(name, false, String(e)); } };
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ── FE-02 ───────────────────────────────────────────────────────────────────
await guard('FE-02', () => {
  const a = app('en');
  const day = (d, delta) => ({ date: '2026-12-' + String(d).padStart(2, '0'), delta });
  const month = { totals: [], daily: [
    { name: 'r', label: 'Reactive', unit: 'kvarh', days: [day(1, 3), day(2, 4), day(5, 2)] },
    { name: 'net', label: 'Net', unit: 'kWh', days: [day(1, 6), day(2, -9.5), day(3, null), day(5, 0)] }] };
  const plots = a._energyPlots(month);
  check('FE-02: one plot for each unit, active energy first', eq(plots.map(p => p.unit), ['kWh', 'kvarh']), plots.map(p => p.unit));
  check('FE-02: every day of the span has its place, also one nobody has', eq([...plots[0].dates].map(x => x.slice(8)), ['01', '02', '03', '04', '05']), plots[0].dates);
  check('FE-02: zero is a tick, and the scale reaches both ends', plots[0].ticks.includes(0) && plots[0].ticks[0] <= -9.5 && plots[0].ticks.at(-1) >= 6, plots[0].ticks);
  check('FE-02: nothing below zero when nothing is', plots[1].ticks[0] === 0, plots[1].ticks);
  check('FE-02: a month without a day draws nothing', a._energyPlots({ daily: [] }).length === 0 && a._energyPlots({ daily: [{ name: 'x', unit: 'kWh', days: [] }] }).length === 0);
  for (const W of [1100, 340]) {
    const bars = [], lines = [], gaps = [], texts = [];
    const c2d = { setTransform() {}, clearRect() {}, beginPath() {}, moveTo(x, y) { this.at = [x, y]; }, lineTo(x, y) { lines.push([...this.at, x, y]); }, stroke() {}, save() {}, restore() {}, clip() {},
      rect(...r) { gaps.push(r); }, fillRect(...r) { bars.push(r); }, fillText(t, x) { texts.push([String(t), x]); }, measureText: s => ({ width: String(s).length * 6.2 }) };
    const p = plots[0];
    a.drawEnergyBars({ clientWidth: W, clientHeight: 260, getContext: () => c2d }, p);
    const zero = lines[p.ticks.indexOf(0)][1];
    const [up, down, none] = bars;
    check(`FE-02 ${W} px: import stands on the zero line, export hangs from it`, bars.length === 3 && Math.abs(up[1] + up[3] - zero) < 0.01 && up[1] < zero && Math.abs(down[1] - zero) < 0.01 && down[3] > up[3], { bars, zero });
    check(`FE-02 ${W} px: a real 0 is a mark on the line`, Math.abs(none[1] - zero) <= 1 && none[3] === 1, none);
    check(`FE-02 ${W} px: a day without a figure is a gap over the whole height`, gaps.length === 2 && gaps.every(g => g[3] > 200), gaps);
    check(`FE-02 ${W} px: nothing is drawn outside`, bars.every(b => b[0] >= 0 && b[0] + b[2] <= W) && texts.every(([, x]) => x <= W), { bars, texts });
  }
});

// ── FE-04, FE-03 ────────────────────────────────────────────────────────────
await guard('FE-04', () => {
  const pt = (name, quality, more) => ({ tag: 'd/' + name, device: 'd', device_name: 'Panel 1', name, label: name, unit: 'V', type: 'int32', source: 'input', address: 6, scale: 1,
    access: 'R', value: 230, quality, read_at: 979, verify: false, device_state: '', ...more });
  const list = [pt('ok', 'good'), pt('v_3', 'verify', { value: 10653532160, verify: true }), pt('late', 'held', { device_state: 'reconnecting' }),
    pt('both', 'held', { device_state: 'down', verify: true })];
  for (const [lang, doubt, held] of [['en', 'Read · check type and scale', 'Reconnecting · last read 21 s ago'], ['ro', 'Citit · verificați tipul și scara', 'Reconectare · ultima citire acum 21 s']]) {
    const a = app(lang);
    a._points = { ts: 1000, points: list, version: 'x' };
    const q = list.map(p => a._pointQuality(p));
    check(`FE-04 ${lang}: a doubtful value is said, never good`, q[1].includes(doubt) && !q[1].includes('st-ok') && !q[0].includes(doubt), q[1]);
    check(`FE-03 ${lang}: a reconnecting device's value says so, with its age`, q[2].includes(held) && !q[2].includes('st-ok'), q[2]);
    check(`FE-04 ${lang}: read and verify are two things`, q[3].includes(doubt) && q[3].includes(DICT[lang]['state.down']), q[3]);
    const html = a._reportHtml(list, { site: 's' }), row = i => html.split('<tr>')[i + 2];
    check(`FE-04 ${lang}: in print only the good one is OK`, (html.match(/>OK</g) || []).length === 1 && row(0).includes('>OK<'), html);
    check(`FE-04 ${lang}: in print the doubt and the reconnect stand beside the box`, row(1).includes(doubt) && row(1).includes(DICT[lang]['points.toCheck']) && row(2).includes(held) && row(2).includes('NOK'), row(1));
    check(`FE-04 ${lang}: the count says them apart`, html.includes(a.t('points.sum', '', { all: 4, ok: 1, check: 1, nok: 2, off: 0 })));
  }
});

// ── FE-06 ───────────────────────────────────────────────────────────────────
await guard('FE-06', async () => {
  const cmd = { name: 'power_limit', params: { value: { min: 0, max: 100 }, revert_s: { default: 600 } } };
  const rule = o => ({ id: 'cap', label: 'Cap', kind: 'trim', signal: 'm.p', above: 3000, below: 0, step: 10, min: 0, max: 100, enabled: true, mode: 'shadow', stale_after_s: 30, on_stale: 'hold',
    params: { revert_s: 300 }, safe_params: { value: 100, revert_s: 0 }, target: { endpoint: 'pv', group: 'inverters', command: 'power_limit' }, live: { units: { 'pv-u1': { actual: null }, 'pv-u2': { actual: 100 } } }, ...o });
  const a = app('en'), say = (o, c = cmd) => a._ruleIfLost(rule(o), c);
  check('FE-06: hold, the device timer, and who was not read back', /30 s: it keeps asking for its last value/.test(say({})) && /300 s after the last write/.test(say({})) && /\(pv-u1\)/.test(say({})), say({}));
  check('FE-06: the safe values and a fixed value are named', /safe values \(value 100, device timer off\)/.test(say({ on_stale: 'safe' })) && /asks for 80\./.test(say({ on_stale: 80 })), say({ on_stale: 'safe' }));
  check('FE-06: a timer the rule does not set is the command\'s own', /600 s after/.test(say({ params: {} })), say({ params: {} }));
  check('FE-06: a timer switched off is said', /timer is off/.test(say({ params: { revert_s: 0 } })));
  check('FE-06: a command without one says it has none', /sets no timer/.test(say({}, { name: 'x', params: { value: {} } })));
  check('FE-06: a value the device forgets', /every 1800 s/.test(say({}, { name: 'x', params: { value: {} }, refresh_s: 1800 })));
  check('FE-06: values with different timers', /300 \/ 0 s/.test(say({ kind: 'condition', when: 'm.p > 1', params: {}, then: { params: { value: 0, revert_s: 300 } }, else: { params: { value: 100, revert_s: 0 } } })));
  check('FE-06: a command that was not read is not guessed', /not known what the device does/.test(say({}, null)));
  check('FE-06: every unit read back: nothing more to say', !/read-back/.test(say({ live: { units: { u: { actual: 0 } } } })));
  check('FE-06: a schedule without a condition has no signal to lose', !/Signal lost/.test(say({ kind: 'schedule', schedule: [{ at: '10:00', value: 1 }] })));
  let asked = null;
  Object.assign(a, { _rules: [rule({})], confirmAction: async o => { asked = o.message; return false; }, _getJson: async u => { check('FE-06: the group\'s own command is asked', u === '/api/endpoints/pv', u); return { groups: [{ id: 'inverters', commands: [cmd] }] }; } });
  await a.setRuleMode('cap', 'armed');
  check('FE-06: the Arm question carries it', /It will write to pv \/ inverters · power_limit/.test(asked) && /keeps asking/.test(asked) && /300 s after/.test(asked), asked);
  check('FE-06: in Romanian', /Semnal pierdut de 30 s/.test(app('ro')._ruleIfLost(rule({}), cmd)) && /300 s după ultima scriere/.test(app('ro')._ruleIfLost(rule({}), cmd)));
});

console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
