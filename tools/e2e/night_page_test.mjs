// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The dashboard at night, with no browser (the page's own scripts in a sandbox):
//   the tile, the list and the Status page give one count; a state's age is in words and apart
//   from it; no internal name on a value not read yet; a measurement keeps its decimals; a
//   reason comes in the page's language.
//
//   node tools/e2e/night_page_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const strip = { innerHTML: '', style: {}, classList: { toggle() {}, add() {}, remove() {} } };
const ctx = {
  console, Intl, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: () => null, body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['device-state', 'connform-model', 'device-view-model', 'status-model', 'app-core', 'app-dashboard', 'app-devices', 'app-fleet', 'app-dialogs', 'app-history', 'app-status', 'app-bridges', 'app-endpoints'])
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
const text = h => h.replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();

const units = [...['i1', 'i2', 'i3', 'site'].map(id => ({ id, name: id, endpoint_id: 'pv', enabled: true, health: 'down', asleep: true })),
  { id: 'm', name: 'm', endpoint_id: 'pv', enabled: true, health: 'down', staleness_age_s: 3180 }];

guard('count', () => {
  const a = app('en');
  a.fleetData = { devices: units, endpoints: [{ id: 'pv', name: 'PV', units_total: 5, units_online: 0, units_asleep: 4, status: 'offline' }] };
  a._fleetVisible = () => true;
  a._overviewPins = () => [];
  a._morph = (el, html) => { el.innerHTML = html; };
  strip._siteWired = true;
  ctx.document.getElementById = () => strip;
  a.renderSiteStrip(a.fleetData);
  ctx.document.getElementById = () => null;
  check('the tile and the list give one count', [/4\/5/.test(text(strip.innerHTML)), /0\/5/.test(text(strip.innerHTML)), /4\/5/.test(text(a._onlineHtml(units)))], [true, false, true]);
});
guard('age', () => {
  const a = app('ro');
  check('an age is in words', [45, 3180, 11100, 7200, 300000].map(s => a._span(s)), ['45 s', '53 min', '3 h 5 min', '2 h', '3 zile']);
  check('how long ago, in one way', [0.4, 5, 3260.9, null].map(s => a._ago(s)), ['chiar acum', 'acum 5 s', 'acum 54 min', '']);
  check('every older name says the same', [a._stDur(3260.9), a._secsText(3260.9), a._fmtDuration(3260.9)], ['54 min', '54 min', '54 min']);
  check('apart from the state, with its word', a._fleetForHtml(3180), ' <span class="fleet-age">de 53 min</span>');
  a._overviewPins = () => [];
  check('the row says it so', / de 53 min/.test(text(a._fleetRow({ ...units[4], alarms: {}, hero: [] }))));
});
guard('names', () => {
  const a = app('en');
  check('a bare name is not shown', [a._fleetMetricLabel({ name: 'battery_power', label: 'battery_power' }), a._fleetMetricLabel({ name: 'x', label: 'Pack' })].map(x => /_/.test(x)), [false, false]);
});
guard('decimals', () => {
  const a = app('en');
  const say = (v, u) => { const f = a.formatValueWithUnit(v, u); return a._fmtNum(f.value, f.decimals, f.keep); };
  check('a measurement keeps its decimals, a count does not', [say(50, 'Hz'), say(50.02, 'Hz'), say(230, 'V'), say(21, '°C'), say(0, 'W'), say(80, '%')], ['50.00', '50.02', '230.00', '21.0', '0', '80']);
});
guard('sleep', () => {
  const a = app('ro');
  const via = a._endpointReadViaHtml({ read_via: [{ id: 'sunspec', protocol: 'tcp', address: 'h:502', status: 'asleep', units_ok: 0, units_total: 4, fail_pct_5m: 100 }] });
  check('a source asleep is not down', [/Adormit/.test(via), /Nu răspunde/.test(via), /100 %/.test(via)], [true, false, false]);
  const unit = asleep => a._unitReadViaLines([{ id: 's', protocol: 'http', status: 'down', provides: 1 }], asleep);
  check('nor on the page of its unit; by day it is', [/Adormit/.test(unit(true)), /Nu răspunde/.test(unit(false))], [true, true]);
});
guard('alarms', () => {
  const a = app('ro');
  const al = [{ field: 'voltage_l1_n', label: 'Tensiune L1', severity: 'danger', value: 256.4, unit: 'V', side: 'above', limit: 253 }];
  check('an alarm says what, how much and the limit', a._stWhat({ what: { k: 'status.why.alarms', d: '', p: { n: 1 }, alarms: al } }), 'Tensiune L1 = 256,4 V, peste limita de 253 V');
  a._overviewPins = () => [];
  check('its chip too', /peste limita de 253 V/.test(a._fleetAlarmChips({ health: 'ok', enabled: true, alarms: { danger: 1, warning: 0, active: al } })));
});
guard('failures', () => {
  const now = 1000, m = d => ctx.StatusModel.assess({ now, status: { devices: [{ id: 'd', enabled: true, health: 'ok', failed_reads: 4600, ...d }], endpoints: [] } }, {}).devices[0].failing;
  check('a count since the start is no fault; one of the last minutes is, unless it sleeps',
    [m({}), m({ last_failure_age_s: 4000 }), m({ last_failure_age_s: 20 }), m({ last_failure_age_s: 20, health: 'down', asleep: true })], [false, false, true, false]);
});
guard('reasons', () => {
  const a = app('ro'), d = { detail: { error: 'english', why: { code: 'db_failed', where: 'db:8086' } } };
  const want = DICT.ro['why.db_failed'].replace('{where}', 'db:8086');
  check('a reason comes in the page\'s language', [a._errMsg(d), a._respError({ status: 502 }, d)], [want, want]);
});
console.log(`${n - failed}/${n}`);
process.exit(failed ? 1 : 0);
