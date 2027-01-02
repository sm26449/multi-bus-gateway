// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The interface findings of the outside audit of 2027-01, with no browser: the page's own
// scripts in a sandbox. A number of before, or of something else, is marked or gone.
//
//   node tools/e2e/outside_audit_model_test.mjs
import { readFileSync, existsSync } from 'fs';
import vm from 'vm';
import { isRow, templates } from './label_terms.mjs';

const UI = new URL('../../ui/', import.meta.url);
const els = {};
const pen = new Proxy({}, { get: (o, k) => (k === 'measureText' ? s => ({ width: String(s).length * 6 }) : k in o ? o[k] : () => {}), set: (o, k, v) => { o[k] = v; return true; } });
const mk = id => {
  const cls = new Set();
  return { id, innerHTML: '', textContent: '', value: '', hidden: false, disabled: false, style: {}, dataset: {}, width: 800, height: 300, clientWidth: 800, clientHeight: 300,
           classList: { add: (...c) => c.forEach(x => cls.add(x)), remove: (...c) => c.forEach(x => cls.delete(x)), contains: c => cls.has(c),
                        toggle: (c, on) => { if (on === undefined ? !cls.has(c) : on) cls.add(c); else cls.delete(c); } },
           getContext: () => pen, getBoundingClientRect: () => ({ width: 800, height: 300, left: 0, top: 0 }), addEventListener() {}, setAttribute(k, v) { this[k] = v; },
           removeAttribute(k) { delete this[k]; }, toggleAttribute() {}, querySelector: () => null, querySelectorAll: () => [], appendChild() {}, remove() {}, focus() {}, closest: () => null, contains: () => false };
};
const el = id => (els[id] = els[id] || mk(id));
const ctx = {
  console: { ...console, error() {} }, Intl, performance, setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {}, AbortController, AbortSignal, URLSearchParams, location: { protocol: 'https:', hash: '' },
  localStorage: { getItem: () => null, setItem: () => {} }, requestAnimationFrame: f => f(), addEventListener() {}, CSS: { escape: s => s }, devicePixelRatio: 1,
  document: { getElementById: id => els[id] || null, querySelector: () => null, querySelectorAll: () => [], body: mk('body'), hidden: false,
              documentElement: { setAttribute() {}, lang: 'en', style: {} }, createElement: () => mk(''), addEventListener() {} },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
const shell = readFileSync(new URL('templates/index.html', UI), 'utf8');
for (const [, f] of shell.matchAll(/js\/([\w-]+\.js)/g)) {
  const at = new URL('js/' + f, UI);
  if (!existsSync(at)) continue;
  try { vm.runInContext(readFileSync(at, 'utf8'), ctx, { filename: f }); } catch (e) { if (/^app-/.test(f)) console.log('not loaded:', f, e.message); }
}
vm.runInContext('this.JM = JanitzaMonitor', ctx);
const words = Object.fromEntries(['en', 'ro'].map(l => [l, JSON.parse(readFileSync(new URL('languages/' + l + '.json', UI), 'utf8'))]));

let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra !== '' ? ' — ' + JSON.stringify(extra) : ''));
};
const page = (lang = 'en') => {
  for (const k of Object.keys(els)) delete els[k];
  const a = Object.create(ctx.JM.prototype);
  Object.assign(a, { _t: words[lang], _tEn: words.en, _lang: lang, said: [] });
  a.showToast = (...x) => a.said.push(x);
  a._morph = (e, h) => { if (e) e.innerHTML = h; };
  return a;
};
// what each address answers, when the test says so
const net = () => {
  const open = [];
  ctx.fetch = (url, o) => new Promise((res, rej) => open.push({ url, o, ok: (d, status = 200) => res({ ok: status < 400, status, headers: { get: h => (h === 'ETag' ? 'e1' : null) }, json: async () => d, text: async () => JSON.stringify(d) }), fail: () => rej(new Error('down')) }));
  return { open, of: (s, i = -1) => open.filter(x => x.url.includes(s)).at(i) };
};
const settle = async () => { for (let i = 0; i < 30; i++) await new Promise(r => setImmediate(r)); };
const block = async (name, f) => { try { await f(); } catch (e) { check(name + ' runs', false, e.stack.split('\n').slice(0, 3)); } };

// ── UI-01: what was asked before leaves the History page ──
await block('UI-01', async () => {
  const a = page(), w = net();
  for (const i of ['histRegList', 'histInfo', 'histLegend', 'historyCanvas', 'histCount', 'histStart', 'histEvery']) el(i);
  let dev = 'a';
  a._viewDeviceId = () => dev; a._viewDeviceQS = (s = '?') => s + 'device=' + dev;
  a._renderHistory = function (s) { if (s) this._histSeries = s; };
  a.histRegisters = [{ name: 'p', label: 'P', unit: 'W' }]; a.histSelected = ['p']; a._histRegMeta = { p: { label: 'P', unit: 'W' } }; a._histOf = 'a';
  a._histSeries = [{ name: 'p' }]; els.histLegend.innerHTML = 'P of a';
  dev = 'b'; a._reloadHistoryForDevice();
  check('UI-01 another device: the curve and the legend of the first are gone at once', a._histSeries === null && els.histLegend.innerHTML === '', [a._histSeries, els.histLegend.innerHTML]);
  check('UI-01 the list says it loads', /Loading/.test(els.histRegList.innerHTML), els.histRegList.innerHTML);
  w.of('/api/history/registers').fail(); await settle();
  check('UI-01 a list that does not load is said, with nothing of the first device', a._histSeries === null && /Could not load/.test(els.histInfo.textContent), els.histInfo.textContent);
  // Clear while the question runs
  a.histSelected = ['p']; a._histRegMeta = { p: { label: 'P', unit: 'W' } };
  a.loadHistory(); const q = w.of('/api/history?');
  a.histSelected = []; a.loadHistory();
  q.ok({ series_mean: [['2027-01-01T00:00:00Z', 5]] }); await settle();
  check('UI-01 an answer that comes after Clear draws nothing', a._histSeries === null, a._histSeries);
});

// ── UI-10: the figures of a month under that month's name ──
await block('UI-10', async () => {
  const a = page(), w = net();
  for (const i of ['energyMonth', 'energyInfo', 'energyTotals']) el(i);
  a._viewDeviceId = () => 'a'; a._viewDeviceQS = (s = '?') => s + 'device=a';
  let drawn = 'x', table = 'x';
  a._energyDraw = d => { drawn = d; }; a._renderEnergyTable = d => { table = d; };
  const month = v => ({ totals: [{ name: 'imp', label: 'Import', unit: 'kWh', delta: v }], daily: [] });
  els.energyMonth.value = '2026-12'; const p = a.loadEnergy();
  w.of('month=12').ok(month(321)); await settle();
  check('UI-10 the month does not wait for the comparison', /321/.test(els.energyTotals.innerHTML), els.energyTotals.innerHTML.slice(0, 80));
  w.of('month=11').ok(month(300)); await p;
  check('UI-10 the comparison joins it', /%/.test(els.energyTotals.innerHTML), els.energyTotals.innerHTML.slice(0, 300));
  els.energyMonth.value = '2026-10'; a.loadEnergy();
  check('UI-10 another month: the figures of the first are gone while it loads', !/321/.test(els.energyTotals.innerHTML) && drawn === null && table === null, els.energyTotals.innerHTML.slice(0, 80));
});

// ── F12: what is measured no more is still offered ──
await block('F12', async () => {
  const a = page('ro'), w = net();
  for (const i of ['histRegList', 'histInfo', 'histLegend', 'historyCanvas']) el(i);
  a._viewDeviceId = () => 'a'; a._viewDeviceQS = (s = '?') => s + 'device=a'; a.loadHistory = () => {};
  a._loadHistoryRegisters();
  w.of('registers').ok({ influx_enabled: true, registers: [{ name: 'p', label: 'P', unit: 'W' }] }); await settle();
  w.of('past=true').ok({ influx_enabled: true, registers: [], past: [{ name: 'old_power', label: 'old_power', unit: 'W' }] }); await settle();
  const h = els.histRegList.innerHTML;
  check('F12 the former measurement is in the list, under its own heading, last', h.indexOf('old_power') > h.indexOf('data-name="p"') && h.includes('Nu se mai măsoară'), h.slice(0, 300));
});

// ── the rules ──
const DAY = Date.now() / 1000;
const rule = (o = {}, u = {}) => ({ id: 'cap', label: 'Cap', mode: 'shadow', enabled: true, kind: 'steps', signal: 'm.p', signal_unit: 'W', release_below: 14000, steps: [{ at: 15000, value: 65, label: 'cut' }],
  target: { device: 'inv', command: 'power_limit' }, asks: { command: 'Power limit', param: 'value', unit: '%', min: 0, max: 100 }, safe_params: { value: 100, revert_s: 0 }, rivals: [], etag: 'x',
  live: { state: 'normal', signal: 12000, units: { inv: { state: 'normal', want: { value: 40, revert_s: 0 }, actual: 100, actual_age_s: 1320, clamp: null, forced: null, ...u, forced_left_s: u.forced ? u.forced.until - DAY : null, clamp_left_s: u.clamp ? u.clamp.expires_at - DAY : null } } }, ...o });
const rules = (lang, r) => {
  const a = page(lang);
  a._devName = d => ({ inv: 'Barn inverter', pump: 'Pool pump' }[d] || d);
  a._rules = [r]; a._loadRules = async () => {}; a._rulesAt = a._mono();
  a.asked = null;
  a.askValues = async o => { a.asked = o; return null; };
  a.confirmAction = async o => { a.asked = o; return false; };
  a.said1 = () => (a.asked.details || []).filter(Boolean).map(d => (typeof d === 'function' ? d() : d)).join('\n');
  return a;
};
const clamp = { max: 40, expires_at: DAY + 7200 }, forced = { params: { value: 85 }, until: DAY + 300 };

await block('UI-02', async () => {
  const a = rules('en', rule()); let read = 0;
  a._loadRules = async () => { read++; };
  await a.openRuleForce('cap');
  check('UI-02 Force says it is the last reading, and its age', /last read 100 %, 22 min ago/.test(a.said1()) && !/holds now/.test(a.said1()), a.said1());
  check('UI-02 the rules are read again as it opens', read >= 1);
  a._loadRules = async () => { a._rulesAt = a._mono() - 600; }; await a.openRuleForce('cap');
  check('UI-02 the age counts from when it was read', /32 min/.test(a.said1()), a.said1());
  const b = rules('ro', rule({}, { actual: null, actual_age_s: null })); await b.openRuleForce('cap');
  check('UI-02 what was never read is said as not known', /nu se știe/.test(b.said1()), b.said1());
});

await block('F05', async () => {
  const a = rules('en', rule({}, { clamp, forced }));
  a._ruleCommandOf = async () => null;
  await a.setRuleMode('cap', 'armed');
  const m = a.asked.message;
  check('F05 Arm says what goes out under the ceiling, with both', /forced to 85 %/.test(m) && /sends 40 %/.test(m) && /Ceiling in force until [^:]+:\d\d[^:]*: 40 % at most/.test(m), m);
  check('F05 Now says it too', /forced to 85 % until .* cuts it to 40 %/.test(a._ruleHolds(a._rules[0]).join('; ')), a._ruleHolds(a._rules[0]));
  await a.openRuleForce('cap');
  check('F05 Force names the ceiling before the value is typed', /40 % at most\. A higher value is cut/.test(a.said1()), a.said1());
  let sent; a.confirmAction = async () => true; a._ruleArmOp = async (u, b) => { sent = b; return {}; };
  await a.setRuleMode('cap', 'armed');
  check('F05 the ceiling that was confirmed goes with the request', sent.ceiling === 40 && Math.abs(sent.forced_until - forced.until) < 1, sent);
});

await block('UI-09', async () => {
  const a = rules('en', rule()); await a.openRuleClamp('cap');
  const f = a.asked.fields[0];
  check('UI-09 Clamp: the unit, the bounds, the target and that it writes nothing', f.unit === '%' && f.min === 0 && f.max === 100 && /100 %/.test(f.hint) && /Empty clears/.test(f.hint) && /inv · power_limit/.test(a.said1()) && /shadow/.test(a.said1()), [f, a.said1()]);
});

await block('UI-16', async () => {
  const a = rules('en', rule());
  const now = { values: [], formulas: [{ in: 'signal', text: 'm.p', value: 12650, parts: [] }] };
  check('UI-16 the gauge shows the sample of "What it reads"', a._ruleMarks(a._rules[0], now).value === 12650 && a._ruleMarks(a._rules[0], null).value === 12000);
});

await block('UI-23', async () => {
  const a = rules('ro', rule()), h = a._rpNow(a._rules[0], {});
  check('UI-23 the timer is in words, not its parameter', !/revert_s/.test(h) && h.includes('ar cere 40 %.') && h.includes('valoarea rămâne până la următoarea scriere'), h.slice(0, 400));
  check('UI-23 nor is it in the question to arm', !/revert_s/.test(a._ruleIfLost(a._rules[0], { params: { revert_s: { default: 0 } } }) + a._ruleAsks(a._rules[0], { value: 100, revert_s: 0 })));
});

await block('F09', async () => {
  const r = rule({ target: { device: 'pump', command: 'run_at' }, asks: { command: 'Run at', param: 'hz', unit: 'Hz', min: 0, max: 50 }, live: { state: 'normal', signal: 1, units: { pump: { want: { hz: 25 } } } } });
  const a = rules('en', r);
  const h = a._rpLast(r, { decs: { decisions: [
    { ts: DAY, device: 'pump', command: 'run_at', param: 'hz', unit: 'Hz', want: { hz: 25 }, reason: '' },
    { ts: DAY - 60, device: 'inv', command: 'power_limit', param: 'value', unit: '%', want: { value: 25 }, reason: '' }] } });
  check('F09 a decision of before keeps its own unit and names its device', /25 Hz/.test(h) && /Barn inverter, [^<]*<b>25 %/.test(h) && (h.match(/25 Hz/g) || []).length === 1, h.slice(0, 900));
  const t = a._ruleThen(r, { want_value: 25 });
  check('F09 one that did not note it has no unit', a._ruleVal(t, 25) === '25', a._ruleVal(t, 25));
});

await block('F15', async () => {
  const r = rule({ mode: 'armed', rivals: [{ rule: 'b', label: 'Other', priority: 50, units: ['inv'] }] }), a = rules('en', r), m = a._ruleLeaveText(r);
  check('F15 the safe value in words, and who keeps the setting', /safe values now: 100 %/.test(m) && !/value=/.test(m) && /Not where another armed rule.*Other/.test(m), m);
  a._toastReleasing(r, [], '', true);
  check('F15 nothing queued is said as such', /No safe value was sent/.test(JSON.stringify(a.said)), a.said);
});

await block('F14', async () => {
  const a = rules('en', rule()), w = net();
  el('rlPreview'); el('rlYamlCheck');
  let draft = { id: 'cap', v: 80 };
  a._ruleFormErrors = []; a._ruleFromForm = () => draft; a._ruleEdit = { id: 'cap', view: 'form' };
  a._getJson = async () => ({}); a._ruleErrText = x => x; a._ruleInputsHtml = () => '';
  const answers = async () => { w.of('dry_run').ok({ would: 'update', asks: a._rules[0].asks }); await settle(); w.of('validate')?.ok({ want: { value: 80 }, signal: 1, state: 'normal', units: {} }); await settle(); };
  const p = a.previewRule(); await settle(); await answers(); await p;
  check('F14 a verdict is shown', /Valid/.test(els.rlPreview.innerHTML), els.rlPreview.innerHTML);
  draft = { id: 'cap', v: 65 }; els.rlPreview.textContent = 'x'; a._ruleVerdictCheck();
  check('F14 and goes with the first change', els.rlPreview.textContent === '');
  els.rlPreview.innerHTML = ''; const q = a.previewRule(); await settle();
  draft = { id: 'cap', v: 150 }; a._ruleVerdictCheck(); await answers(); await q;
  check('F14 an answer about the draft of before is not painted', !/Valid/.test(els.rlPreview.innerHTML), els.rlPreview.innerHTML);
});

// ── calculated values ──
await block('UI-03', async () => {
  const a = page('ro'), w = net(), now = 1e9;
  for (const i of ['calcVal0', 'calcAge0', 'calcVal1', 'calcAge1']) el(i).offsetParent = {};
  a._calc = { deviceId: 'pump', items: [{ name: 'p', unit: 'W' }, { name: 'dir', unit: '' }] };
  const answer = (v, age) => ({ now, values: { 1: { name: 'p', value: v, ts: now - age, interval: 5 }, 2: { name: 'dir', value: 'Off', ts: now - age, interval: 5 } } });
  a._calcRefreshValues(); await settle(); w.of('/api/values').ok(answer(812.5, 1)); await settle();
  check('UI-03 the value is shown', /812,5/.test(els.calcVal0.textContent) && !els.calcAge0?.textContent, els.calcVal0.textContent);
  check('UI-14 a text state is said, in words', els.calcVal1.textContent === a._valueWord('Off') && els.calcVal1.textContent !== '—', els.calcVal1.textContent);
  check('UI-03 it is asked again while it is on screen', a._calcTimer !== undefined);
  a._calcRefreshValues(); await settle(); w.of('/api/values').ok(answer(700, 400)); await settle();
  check('UI-03 an old one says how old it is', /held-value/.test(els.calcVal0.className) && /7 min/.test(els.calcAge0.textContent), [els.calcVal0.className, els.calcAge0.textContent]);
  a._calcRefreshValues(); await settle(); const late = w.of('/api/values'); a._calc = { deviceId: 'b', items: [{ name: 'p' }] }; els.calcVal0.textContent = '—'; late.ok(answer(1, 1)); await settle();
  check('UI-03 the answer about the device of before is dropped', els.calcVal0.textContent === '—', els.calcVal0.textContent);
  clearTimeout(a._calcTimer);
});

// ── the dashboard ──
await block('UI-04', async () => {
  const a = page(), w = net();
  el('energyOverview'); let drawn = 0;
  a._ovVisible = () => true; a.renderOverview = () => { drawn++; }; a._ovTodayAt = Date.now();
  const ans = (solar, load, state) => ({ configured: true, roles: { solar: { w: solar, state: 'ok' }, load: { w: load, state } }, balance: state === 'ok' ? { of: solar } : null });
  const ask = async d => { const p = a.refreshOverview(); w.of('/api/overview').ok(d); await p; };
  await ask(ans(5000, 4000, 'ok')); const at = a._ovAt = a._ovAt - 5000;
  await ask(ans(9000, null, 'disagree'));
  check('UI-04 a reading that disagrees does not mix with the one before', a._ov.roles.solar.w === 5000 && a._ov.roles.load.w === 4000, a._ov.roles);
  check('UI-04 what is kept keeps its time and is marked', a._ovAt === at && a._ovKept === true);
  await ask(ans(9000, null, 'disagree')); await ask(ans(9100, null, 'disagree'));
  check('UI-04 one that lasts is said', a._ov.roles.solar.w === 9100 && a._ov.roles.load.state === 'disagree' && !a._ovKept);
});

await block('UI-05', async () => {
  const a = page(), w = net();
  el('siteStrip'); a._siteWired = true;
  a._fleetVisible = () => true; a.renderFleet = () => {};
  let pin = { id: 'm', address: 19000, name: 'voltage_l1_n', label: 'Voltage L1-N', unit: 'V' };
  a._overviewPins = () => [pin];
  a.fleetData = { devices: [{ id: 'm', name: 'Meter', enabled: true, health: 'ok', online: true, hero: [] }], endpoints: [] };
  a._heldOf = () => null;
  const show = async e => { const p = a._refreshPinValues(); w.of('/api/values').ok({ now: 1000, values: { 19000: e } }); await p; a.renderSiteStrip(); return els.siteStrip.innerHTML; };
  const E = { name: 'voltage_l1_n', value: 230.5, unit: 'V', ts: 999, interval: 5 };
  check('UI-05 a fresh one has no mark', !/held-value|last value/.test(await show(E)));
  check('UI-05 a field that stopped is marked, on a healthy device too', /held-value/.test(await show({ ...E, ts: 700 })) && /last value 5 min ago/.test(els.siteStrip.innerHTML), els.siteStrip.innerHTML);
  check('UI-05 the unit is the one of today', /kV/.test(await show({ ...E, value: 20, unit: 'kV' })), els.siteStrip.innerHTML);
  check('UI-05 another measurement at that address asks to be chosen again', /Choose it again/.test(await show({ ...E, name: 'current_l1', value: 12.3, unit: 'A' })) && !/12\.3/.test(els.siteStrip.innerHTML), els.siteStrip.innerHTML);
});

await block('UI-15', async () => {
  const a = page();
  el('siteStrip'); a._fleetVisible = () => true; a._overviewPins = () => [];
  a.fleetData = { devices: [], endpoints: [{ id: 'roof', name: 'Roof', power_active_total: 12300 }, { id: 'bank', name: 'Bank', card: { value: 3, unit: 'kW', label: 'Battery power', field: 'x' } }] };
  a.renderSiteStrip();
  const h = els.siteStrip.innerHTML;
  check('UI-15 the card says what its number is', /AC power together/.test(h) && />Battery power</.test(h), h);
});

await block('UI-06', async () => {
  const a = page('ro');
  const m = { template: 'em24', device: 'm', state: 'ok', preview: { frequency: 49.98, power: -19599.68, run: 'Off' }, preview_units: { frequency: 'Hz' },
              preview_state: { frequency: { age_s: 2, quality: 'good' }, power: { age_s: 3600, quality: 'stale' }, run: { age_s: 1, quality: 'good' } } };
  const h = a._vmCardParts(m).live;
  check('UI-06 they are readings of the source, not what was served', /Citiri de la sursă/.test(h) && !/servite/.test(h), h.slice(0, 200));
  check('UI-06 each with its age, and an old one says so', /acum 2 s|2 s/.test(h) && /veche: [^<]*60 min|veche: [^<]*1 h/.test(h), h);
  check('UI-22 in the numbers of the page', /49,98 Hz/.test(h), h);
});

// ── F08: the register probe ──
await block('F08', async () => {
  const a = page(), w = net();
  const set = o => Object.entries(o).forEach(([k, v]) => { el(k).value = v; });
  for (const i of ['probeBtn', 'probeResult']) el(i);
  set({ probeDevice: 'a', probeUnit: '', probeAddr: '0', probeType: 'input', probeCount: '2' });
  const on = {}; for (const i of ['probeDevice', 'probeAddr']) els[i].addEventListener = (ev, f) => { on[i + ev] = f; };
  a._wireProbe();
  const devs = { devices: [{ id: 'a', name: 'UPS meter', template: 'ta' }, { id: 'b', name: 'Janitza', template: 'tb' }] };
  const read = { ok: true, address: 0, hex: ['4367', '1fa3'], ascii: '', interpretations: [{ type: 'float32', orders: { abcd: 231.123581 } }] };
  const run = async () => { const p = a._runProbe(); await settle(); w.of('/api/devices').ok(devs); await settle(); w.of('/device-templates/')?.ok({ device_template: { protocol: {} } }); w.of('/diagnostics/probe').ok(read); return p; };
  await run();
  check('F08 the answer says of what and when', /UPS meter/.test(els.probeResult.innerHTML) && /FC4 · 0 × 2/.test(els.probeResult.innerHTML) && /231/.test(els.probeResult.innerHTML), els.probeResult.innerHTML.slice(0, 200));
  els.probeDevice.value = 'b'; on.probeDevicechange?.();
  check('F08 another device: the answer and its buttons are gone', els.probeResult.innerHTML === '', els.probeResult.innerHTML.slice(0, 200));
  els.probeDevice.value = 'a'; const p = run(); els.probeAddr.value = '52'; on.probeAddrinput?.(); await p;
  check('F08 an answer about the address of before is not shown', !/231/.test(els.probeResult.innerHTML), els.probeResult.innerHTML.slice(0, 200));
  els.probeAddr.value = '0'; await run(); let asked = 0; a.confirmAction = async () => { asked++; return false; };
  check('UI-PROBE-UNIT-1 the device\'s own unit: an order can be kept', /applyProbeOrder/.test(els.probeResult.innerHTML));
  devs.devices[0].unit_id = 3; els.probeUnit.value = '3'; await run();
  check('UI-PROBE-UNIT-1 its own unit, typed: the same', /applyProbeOrder/.test(els.probeResult.innerHTML));
  els.probeUnit.value = '7'; await run();
  check('UI-PROBE-UNIT-1 another unit: the values stay, no order goes to this device\'s template', /231/.test(els.probeResult.innerHTML) && !/applyProbeOrder/.test(els.probeResult.innerHTML)
    && /Unit 7 was read, which is not UPS meter/.test(els.probeResult.innerHTML), els.probeResult.innerHTML.slice(-400));
  const nets = w.open.length; await a.applyProbeOrder('little');
  check('UI-PROBE-UNIT-1 and none is sent from it', w.open.length === nets);
  els.probeUnit.value = ''; await run();
  a._probed.tag = 'older'; const q = a.applyProbeOrder('little'); await settle(); w.of('/api/devices').ok(devs); await settle(); w.of('/device-templates/').ok({ device_template: { protocol: {} } }); await q;
  check('F08 a template changed since the read is not written to', asked === 0 && /changed since/.test(String(a.said.at(-1)?.[2])), a.said);
});

// ── F10: what the datalogger is asked per minute ──
await block('F10', async () => {
  const a = page();
  a._plantWiz = { step: 3, templates: [{ id: 'sdm630', transport: 'modbus' }], data: { id: 'p', name: 'P', host: '192.0.2.10', port: 502, ways: 'modbus', probe: {}, root: '', groups: [{ id: 'meter', role: 'meter', on: true, units: '4-9', template: 'sdm630' }] } };
  const l = a._pwLoad();
  check('F10 six meters are counted as six', l.modbus === 21, l);
  check('F10 and the warning is given, in the review too', /more than it is known/.test(a._pwLoadHtml()) && /≈ 21 Modbus/.test(a._plantWizStep4()), a._pwLoadHtml());
});

// ── names, numbers and words in the page's language ──
await block('UI-20', async () => {
  const a = page('ro');
  check('UI-21 what History shows of the Janitza is in Romanian', a._labelWord('Apparent current, L1', '_ILN[0]') === 'Curent aparent L1' && /consumată/.test(a._labelWord('Real energy L1, consumed', '_WH_V[0]')), [a._labelWord('Apparent current, L1', '_ILN[0]'), a._labelWord('Real energy L1, consumed', '_WH_V[0]')]);
  const src = readFileSync(new URL('js/app-registers.js', UI), 'utf8');
  check('UI-20 each control of a row names its row', (src.match(/aria-label="[^"]*(Edit how it is published|common\.delete|Query now|editSay)[^"]*"/g) || []).every(x => /label\)?\}"$/.test(x)), src.match(/aria-label="[^"]*(Edit how it is published|common\.delete|Query now|editSay)[^"]*"/g));
});

await block('UI-17', async () => {
  const a = page('ro');
  el('regTabSelCount'); a.flattenRegisters = () => [];
  a.selectedRegisters = [{}, {}, { calculated: true }]; a._updateRegTabCounts();
  check('UI-17 the editor says what its total is made of', els.regTabSelCount.textContent === '(3: 2 citite + 1 calculate)', els.regTabSelCount.textContent);
});

await block('UI-22', async () => {
  const a = page('ro');
  const h = a.getChartContent({ unit: 'kW' }, [{ time: 1, value: 12.34 }, { time: 2, value: 19.5 }]);
  check('UI-22 the range of a chart is written as its value is', /12,34/.test(h) && !/12\.3/.test(h), h.slice(-200));
  const v = a._vbmsPreviewHtml({ packs: [{ id: 'p1', eligible: true, values: { soc: 55.5, voltage: 52.31, current: -12.5 } }], sends: { soc: 55.5, pack_voltage: 52.31, battery_current: -12.5 }, sent_as: { soc: 'soc', voltage: 'pack_voltage', current: 'battery_current' }, control: { charge_current_limit: 50, charge_enable: true }, packs_live: 1, packs_total: 1 });
  check('UI-22 the virtual battery: units, and which way is +', /52,31 V/.test(v) && /-12,5 A/.test(v) && /50 A/.test(v) && /\+ înseamnă încărcare/.test(v), v);
});

await block('UI-24', async () => {
  const a = page('ro');
  const names = ['sun', 'battery', 'battery-full', 'fan', 'thermometer-half'];
  a._qaIcons = new Set(names); a._qe = { icon: 'fan' };
  for (const i of ['qe-find', 'qe-icons', 'qe-found']) el(i);
  const find = s => { els['qe-find'].value = s; a._qeIcons(); return [...els['qe-icons'].innerHTML.matchAll(/value="([^"]*)"/g)].map(m => m[1]).join(); };
  check('UI-24 found by Romanian words, with or without the marks', find('soare') === 'sun' && find('baterie') === 'battery,battery-full' && find('temperatura') === 'thermometer-half', [find('soare'), find('baterie')]);
  check('UI-24 and by the English ones', find('battery') === 'battery,battery-full');
  check('UI-24 named in Romanian', /aria-label="baterie plin"/.test(els['qe-icons'].innerHTML), els['qe-icons'].innerHTML);
});

await block('F16', async () => {
  const a = page();
  a._isAdminView = () => true; a._gwWrites = { enabled: true, credential: false };
  const r = { id: 'r1', label: 'R', mode: 'shadow', live: {} };
  check('F16 a rule cannot be armed without a login or a key, and it says why', /disabled[^>]*>[^<]*(<i[^>]*><\/i>)?\s*Arm/.test(a._rpActions(r).replace(/title="[^"]*"/g, '')), a._rpActions(r));
  a._gwWrites = { enabled: true, credential: true };
  check('F16 with one it can', !/disabled/.test(a._rpActions(r)), a._rpActions(r));
});

await block('F17', async () => {
  const a = page();
  for (const i of ['auditTableBody', 'auditCsv', 'auditStream', 'auditFilter', 'auditUser', 'auditN-checked', 'auditN-ok']) el(i);
  els.auditStream.value = 'people'; els.auditFilter.value = 'em 1'; els.auditUser.value = 'ana';
  const long = '{"note": "' + 'x'.repeat(400) + '"}';
  a._auditRows = [{ ts: 2, user: 'ana', ip: '-', action: 'PATCH /api/devices/em1', status: 'ok', checked: true, result: 'checked', detail: long }, { ts: 1, user: 'ana', ip: '-', action: 'PATCH /api/devices/em1', status: 'ok', result: 'ok', detail: '{}' }];
  a._auditRes = 'all'; a._auditPaint();
  const t = els.auditTableBody.innerHTML;
  check('F17 a preview says it only checked', (t.match(/Checked only/g) || []).length === 1 && els['auditN-checked'].textContent.toString().includes('1'), t);
  a._auditRes = 'checked'; a._auditCsvHref();
  check('F18 the CSV is what the list shows', ['stream=people', 'q=em+1', 'user=ana', 'result=checked'].every(x => els.auditCsv.href.includes(x)), els.auditCsv.href);
  a.auditOpen(0);
  check('F18 a row opens with all of it', /audit-more/.test(els.auditTableBody.innerHTML) && els.auditTableBody.innerHTML.includes('x'.repeat(400)));
});

await block('F19', async () => {
  const a = page(), none = { in_backup: false }, some = { in_backup: true, added: [], replaced: [], were_armed: [], kept_armed: [], refused: [], kept: [] };
  const said = (drm, r = some) => a._backupControlText({ rules: r, sequences: r, drm });
  check('F19 kept: said, with why, and where to look', /DRM.*not replaced.*DRM page/s.test(said({ result: 'kept', inputs: 2 })), said({ result: 'kept' }));
  check('F19 refused: with the reason', /left out.*input 1: no device/.test(said({ result: 'refused', errors: ['input 1: no device'] })));
  check('F19 added and the same', /added from the backup/.test(said({ result: 'added' })) && /same as here/.test(said({ result: 'same' })));
  check('F19 also when the backup has no rules', /no rules[^]*DRM.*added/.test(said({ result: 'added' }, none)), said({ result: 'added' }, none));
  check('F19 a backup without them says nothing', !/DRM/.test(said({ result: 'none' })));
});

await block('F20', async () => {
  const a = page(), asked = []; a.confirmAction = async o => { asked.push(o); return true; };
  check('F20 nothing runs on the old settings: no question', await a._askRestart({ restart_required: true, restart_devices: [] }, 'OK') === false && !asked.length);
  await a._askRestart({ restart_devices: [{ id: 'em1', name: 'Hall meter' }, { id: 'em2', name: '' }] }, 'OK');
  check('F20 those that do are named', /Hall meter, em2/.test(asked[0].message), asked);
  await a._askRestart({ restart_devices: [], primary_changed: true }, 'OK');
  check('F20 the main device has its own words', /main device/.test(asked[1].message));
  const M = ctx.StatusModel, s = JSON.stringify(M.assess({ status: { restart_devices: [{ id: 'em1', name: 'Hall meter' }] } }));
  check('F20 the Status page lists them until the restart', /status\.why\.oldSettings/.test(s) && /Hall meter/.test(s), s);
});

await block('F23', async () => {
  const a = page(), said = [], foot = {};
  for (const i of ['adManyState', 'adManyRows']) el(i);
  const M = ctx.AddDevModel, s = M.blank(); s.path = 'many'; s.step = 'many';
  a._ad = { s, open: true, cs: { wire: () => ({}), state: () => ({}) }, templates: [], shell: { say: x => said.push(x), setNext: l => { foot.next = l; }, setSummary() {}, el: { cancel: {}, next: {}, back: {} } } };
  a._amRefreshPanel = () => a._amRedraw();
  const b = a._amBatch(); Object.assign(b, { range: { from: 6, to: 9 }, state: 'done', note: 'Done — 1 unit answered.', mode: 'poll' });
  said.push(b.note);
  let go; a._scanStart = () => new Promise(r => { go = r; });
  a._scanPoll = async () => ({ st: { state: 'running', done: 1, total: 4, found: [{ unit_id: 6, answer: 'yes' }] } });
  const run = a._amStart('poll');
  check('F23 a second scan takes back the "Done" of the first', /Starting/.test(said.at(-1)) && /Starting/.test(els.adManyState.textContent), said);
  go({ job: 'j2', d: {} }); await run; await settle();
  b.units = [6]; a._amRedraw(); a._adFooter();
  check('F23 while it runs the way on says that it stops it', /Stop and add found units/.test(els.adManyRows.innerHTML) && foot.next === 'Stop and add found units', [foot, els.adManyRows.innerHTML.slice(-300)]);
  b.state = 'done'; a._amRedraw(); a._adFooter();
  check('F23 and not when it is over', /Add 1 selected/.test(els.adManyRows.innerHTML) && foot.next === 'Next', foot);
  clearTimeout(a._ad.scanTimer); a._ad.open = false;
});

// ── the second look, 3.120.1 ──
// B01: a scan belongs to the connection it was started with
await block('B01', async () => {
  const many = () => {
    const a = page(), stopped = [], went = [], said = [], M = ctx.AddDevModel, s = M.blank(); s.path = 'many'; s.step = 'many';
    for (const i of ['adManyState', 'adManyRows']) el(i);
    const at = { wire: { protocol: 'rtu-tcp', bridge: 'workshop', bridge_port: 4001 } };
    a._ad = { s, open: true, cs: { wire: () => at.wire, state: () => ({}) }, templates: [], shell: { say: x => said.push(x), setNext() {}, setSummary() {}, el: { cancel: {}, next: {}, back: {} } } };
    a._amRefreshPanel = () => a._amRedraw(); a._scanStop = async j => { stopped.push(j); }; a._adShow = step => went.push(step); a._adCollect = () => {};
    const starts = []; a._scanStart = (_u, body) => new Promise(r => starts.push({ body, ok: r }));
    a._scanPoll = async () => ({ st: { state: 'done', done: 32, total: 32, found: [{ unit_id: 6, answer: 'yes' }] } });
    return { a, at, b: a._amBatch(), stopped, went, said, starts };
  };
  const tcp = { protocol: 'tcp', host: 'other.invalid', port: 502 };
  let x = many(), run = x.a._amStart('poll');
  x.at.wire = tcp; x.a._amSyncKey();
  x.starts[0].ok({ job: 'j1', d: {} }); await run; await settle();
  check('B01 another connection while the start was asked: its job is stopped, nothing of it is taken', x.stopped.join() === 'j1' && !x.b.found.length && !x.b.job && x.b.state === '', [x.stopped, x.b]);
  x = many(); run = x.a._amStart('poll'); x.at.wire = tcp;          // typed, and no event told of it
  x.starts[0].ok({ job: 'j1', d: {} }); await run; await settle();
  check('B01 the same when only the answer tells', x.stopped.join() === 'j1' && !x.b.found.length, [x.stopped, x.b]);
  x = many(); run = x.a._amStart('poll'); x.starts[0].ok({ job: 'j1', d: {} }); await run; await settle();
  check('B01 the same connection: its units are listed', x.b.found.length === 1 && !x.stopped.length, x.b);
  x.b.units = [6]; x.at.wire = tcp; await x.a._adNext();
  check('B01 Review takes no unit of another connection, and says why', !x.went.length && !x.b.units.length && /another connection/.test(x.said.at(-1)), [x.went, x.said]);
  x = many(); run = x.a._amStart('poll'); x.starts[0].ok({ job: 'j1', d: {} }); await run; await settle();
  x.b.units = [6]; await x.a._adNext();
  check('B01 on the same one it goes on', x.went.join() === 'units' && x.b.conn.bridge === 'workshop', [x.went, x.b.conn]);
  x.at.wire = { ...x.at.wire, baudrate: 19200 }; x.went.length = 0; await x.a._adNext();
  check('B01 another line speed is another connection', !x.went.length, x.went);
  // B04
  x = many(); x.a._amStart('poll'); x.a._amStart('poll'); x.a._amStart('listen');
  check('B04 a scan pressed twice is sent once', x.starts.length === 1, x.starts.length);
  x.starts[0].ok({ error: 'busy' }); await settle(); x.a._amStart('poll');
  check('B04 refused: it can be pressed again', x.starts.length === 2, x.b);
});

// B02, B04: the register probe
await block('B02', async () => {
  const a = page(), w = net(), set = o => Object.entries(o).forEach(([k, v]) => { el(k).value = v; });
  for (const i of ['probeBtn', 'probeResult']) el(i);
  set({ probeDevice: 'a', probeUnit: '', probeAddr: '52', probeType: 'holding', probeCount: '2' });
  const read = { ok: true, address: 52, hex: ['4367', '1fa3'], ascii: '', interpretations: [{ type: 'float32', orders: { abcd: 231.123581 } }] };
  let p = a._runProbe(); a._runProbe(); await settle();
  check('B04 Enter twice reads once', w.open.filter(x => x.url.includes('/diagnostics/probe')).length === 1, w.open.map(x => x.url));
  w.of('/api/devices').fail(); w.of('/diagnostics/probe').ok(read); await p;
  check('B02 the template was not known: the words stay, no order is offered, and it says why', /231/.test(els.probeResult.innerHTML) && !/applyProbeOrder/.test(els.probeResult.innerHTML) && /was not known/.test(els.probeResult.innerHTML), els.probeResult.innerHTML.slice(-300));
  const n0 = w.open.length; await a.applyProbeOrder('little');
  check('B02 and none is sent', w.open.length === n0);
  p = a._runProbe(); await settle(); w.of('/diagnostics/probe').fail(); await p;
  check('B04 failed: it can be read again', els.probeBtn.disabled === false);
  p = a._runProbe(); await settle();
  w.of('/api/devices').ok({ devices: [{ id: 'a', name: 'A', template: 'ta', unit_id: 1 }] }); await settle(); w.of('/device-templates/').ok({ device_template: {} }); w.of('/diagnostics/probe').ok(read); await p;
  const q = a.applyProbeOrder('little'); await settle();
  w.of('/api/devices').ok({ devices: [{ id: 'a', name: 'A', template: 'ta', unit_id: 9 }] }); await settle(); w.of('/device-templates/').ok({ device_template: {} }); await q;
  check('B02 another unit by now: refused', /changed since/.test(String(a.said.at(-1)?.[2])), a.said);
});

await block('B04', async () => {
  const a = page(), w = net();
  for (const i of ['queryBtn', 'queryAddress', 'queryDataType', 'queryRegType', 'queryResultContainer', 'queryResult', 'queryModal', 'ssHost', 'ssResult', 'ssBtn', 'ssPort', 'ssUnit']) el(i);
  els.queryAddress.value = '5'; a.flattenRegisters = () => []; a.selectedRegisters = []; a._regDeviceIdOrNull = () => 'a';
  const of = u => w.open.filter(x => x.url.includes(u)).length;
  const p = a.queryRegister(); a.queryRegister(); await settle();
  check('B04 Query by Enter and by its button: once', of('/query/register') === 1, of('/query/register'));
  w.of('/query/register').fail(); await p; a.queryRegister(); await settle();
  check('B04 …and again after a failure', of('/query/register') === 2);
  els.ssHost.value = 'x.invalid'; const s = a._runSunspec(); a._runSunspec(); await settle();
  check('B04 the SunSpec walk: once', of('/discover/sunspec') === 1); w.of('/discover/sunspec').fail(); await s;
  ctx.DeviceStore.devWrite = (_id, _m, url) => ctx.fetch(url);
  const t = a.testDevice('a'); a.testDevice('a'); await settle();
  check('B04 Test from a menu: once', of('/api/devices/a/test') === 1, of('/api/devices/a/test')); w.of('/api/devices/a/test').fail(); await t;
  a.queryRegisterNow({ name: 'p', address: 7 }); a.queryRegisterNow({ name: 'p', address: 7 }); a.queryRegisterNow({ name: 'q', address: 8 }); await settle();
  check('B04 a row read twice: once for each row', of('/query/register') === 4, of('/query/register'));
});

// U02: one number of measurements
await block('U02', () => {
  const a = page('ro'), d = { selected_registers: 16, calculated_registers: 7 };
  check('U02 the list says the sum, with its parts', a._regCount(d) === '23 măsurători (16 citite + 7 calculate)', a._regCount(d));
  check('U02 nothing calculated: the number alone', a._regCount({ selected_registers: 4 }) === '4 măsurători');
});

// U05: the caption of the phone header
await block('U05', () => {
  const a = page('ro'), one = ctx.document.querySelector; el('navCurrentLabel');
  ctx.document.querySelector = s => (s === '.nav-tab[data-page="help"]' ? { querySelector: () => ({ textContent: words.ro['nav.help'] }), getAttribute: () => '' } : null);
  a.currentPage = 'help'; a.updateThemeIcons = () => {}; a._signDraw = () => {}; a._drmNotice = () => {}; els.navCurrentLabel.textContent = 'Dashboard';
  a.applyTranslations(); ctx.document.querySelector = one;
  check('U05 after a change of language it is still the open page', els.navCurrentLabel.textContent === words.ro['nav.help'], els.navCurrentLabel.textContent);
  check('U05 and no word of its own stands in the page', !/id="navCurrentLabel"[^>]*data-i18n/.test(shell));
});

// U03: what the pages show, and what their search finds
await block('U03', () => {
  const a = page('ro'), box = el('histRegList'); a._t = { ...words.ro, _terms: JSON.parse(readFileSync(new URL('languages/terms/ro.json', UI), 'utf8')) };
  const text = h => h.replace(/&#(\d+);/g, (_m, n) => String.fromCharCode(n)).replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&');
  const list = rows => { a.histRegisters = rows; a.histSearch = ''; a.renderHistoryRegisters();
    return new Map([...box.innerHTML.matchAll(/data-name="([^"]*)"[^]*?class="item-name">([^]*?)<\/span>/g)].map(m => [text(m[1]), text(m[2])])); };
  // every measurement of every template under its own name, then under a standard one of the same phases
  const phases = s => [...new Set(s.toLowerCase().match(/l\d/g) || [])].sort().join(), std = [...ctx.STANDARD_FIELDS], half = [], english = [];
  let all = 0;
  for (const t of templates()) {
    const rows = (t.registers || []).filter(r => isRow(r) && (r.label || r.description)).map(r => ({ name: r.name, label: r.label || r.description }))
      .filter((r, i, l) => l.findIndex(x => x.name === r.name) === i);          // a few are described twice
    const own = list(rows);
    for (const r of rows) {
      all++;
      if (own.get(r.name) === r.label) english.push(r.label);
      const as = std.find(n => phases(n) === phases(r.label));
      if (as && a._labelWord(r.label, as) !== own.get(r.name)) half.push([t.id, r.name, as, r.label]);
    }
  }
  check('U03 a measurement has one name, under the maker\'s name and under a standard one (' + all + ')', all > 1000 && !half.length, half.slice(0, 5));
  check('U03 of what the list shows, at most one in twenty is the same in both languages', english.length < all / 20, [english.length, [...new Set(english)].slice(0, 20)]);
  const jan = list([['current_l1', 'Apparent current, L1'], ['power_reactive_l1', 'Reactive power L1 (fundamental comp.)'], ['power_apparent_total', 'Sum; S = S1 + S2 + S3']].map(([name, label]) => ({ name, label })));
  check('U03 the Janitza as it is read', jan.get('current_l1') === 'Curent aparent L1' && jan.get('power_reactive_l1') === 'Putere reactivă L1 (fundamentală)' && jan.get('power_apparent_total') !== 'Sum; S = S1 + S2 + S3', [...jan]);
  check('U03 a name that somebody typed stays', a._labelWord('My boiler', 'power_active_l1') === 'My boiler' && a._labelWord('Reactive power L1 (fundamental comp.)', 'my_reading') === 'Reactive power L1 (fundamental comp.)' && a._labelWord('Reactive power L1 (fundamental comp.)', 'power_reactive_l2') === 'Reactive power L1 (fundamental comp.)');
  const finds = q => { a.histSearch = q; a.renderHistoryRegisters(); return /data-name="current_l1"/.test(box.innerHTML); };
  list([{ name: 'current_l1', label: 'Apparent current, L1', unit: 'A' }]);
  check('U03 History finds the word that is shown, without its accents too, the English one and the technical one', [finds('curent aparent'), finds('apparent'), finds('current_l1'), finds('aparent l1'), finds('tensiune')].join() === 'true,true,true,true,false', [finds('curent aparent'), finds('apparent'), finds('current_l1')]);
  const src = ['app-registers', 'app-monitor'].map(f => readFileSync(new URL('js/' + f + '.js', UI), 'utf8').split('_labelFound(').length - 1);
  check('U03 the measurements of a device and the Monitor search the same way', src.join() === '2,1', src);
});

await block('U04', () => {
  const a = page('ro'), M = ctx.AddDevModel; a._t = { ...words.ro, _terms: JSON.parse(readFileSync(new URL('languages/terms/ro.json', UI), 'utf8')) };
  const t = templates().find(x => x.id === 'delta_vfd_el'), card = a._adBadgeHtml('note', t), said = t.notes.map(n => a._saidText(n.text));
  check('U04 the card says the notes as the page does, in the title and for a screen reader', t.notes.length > 1 && said.every((s, i) => s !== t.notes[i].text && card.split(a._esc(s)).length === 3), card.slice(0, 300));
  a._ad = { s: M.blank(), templates: templates(), shell: { say() {} } }; el('adResults'); el('adCount'); a._adPlaceModels = () => {}; a._adCardHtml = x => '[' + x.id + ']';
  const finds = q => { a._ad.s.q = q; a._adDrawResults(); return els.adResults.innerHTML.includes('[delta_vfd_el]'); };
  check('U04 found by the type that the card shows, in both languages, and by its name', ['variator', 'frecvență', 'frequency drive', 'delta_vfd_el', 'contor'].map(finds).join() === 'true,true,true,true,false', ['variator', 'frecvență', 'frequency drive', 'delta_vfd_el', 'contor'].map(finds));
});

// ── UI-CHAN-CMD-1: a channel with several commands ──
await block('UI-CHAN-CMD-1', async () => {
  const a = page();
  a._devCmds = [{ name: 'frequency', label: 'Frequency', params: { hz: { unit: 'Hz' } } }, { name: 'run', label: 'Run', params: { value: { unit: '%' } } }];
  const ch = { channel: 'motor', commands: ['frequency', 'run'], winner: 'night', rules: [{ rule: 'night', command: 'run', layer: 'schedule', mode: 'armed', want: { value: 40 } }] };
  check('UI-CHAN-CMD-1 the value is said with the unit of the command the rule gives', a._channelsCardHtml([ch]).includes(a._cmdSaid(a._devCmds[1], { value: 40 })) && /40 %/.test(a._channelsCardHtml([ch])), a._channelsCardHtml([ch]).slice(0, 900));
});

console.log(failed ? failed + ' of ' + n + ' failed' : 'all ' + n + ' passed');
process.exit(failed ? 1 : 0);
