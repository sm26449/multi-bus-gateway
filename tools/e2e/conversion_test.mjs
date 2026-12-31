// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What is done to a raw value is said as the gateway does it (raw × 10^SF ÷ scale + offset,
// multibus/codec/value_decode.py): the stored scale divides, wherever it is shown. No browser.
//
//   node tools/e2e/conversion_test.mjs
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



guard('conversion', () => {
  const a = app('en'), ro = app('ro'), of = o => a._conversion(o);
  check('taken as read', [of({}), of({ scale: 1, offset: 0 })], ['', '']);
  check('a scale divides', of({ scale: 10 }), '÷ 10');
  check('a scale under one multiplies', [of({ scale: 0.1 }), of({ scale: 0.001 }), of({ scale: 0.3 })], ['× 10', '× 1000', '÷ 0.3']);
  check('a sign', [of({ scale: -1 }), of({ scale: -100 })], ['× −1', '÷ −100']);
  check('the offset is part of it', [of({ scale: 10, offset: -273.15 }), ro._conversion({ scale: 10, offset: -273.15 }), of({ offset: 5 })], ['÷ 10 − 273.15', '÷ 10 − 273,15', '+ 5']);
  check('a scale factor register, then the fixed scale', of({ scale_from: 'pf_sf', scale: 100 }), '× 10^pf_sf ÷ 100');
  check('a state is not calculated', of({ enum: { 1: 'On' }, scale: 10 }), '');
  check('the list of measurements says the same', /÷ 10/.test(a._regWhere({ address: 5, data_type: 'int16', scale: 10 })) && !/×/.test(a._regWhere({ address: 5, scale: 10 })));
  check('a JSON path and a topic say it too', [a._regWhere({ json_path: 'x.y', scale: 0.001 }), a._regWhere({ topic: 't/x', scale: 0.001 })].map(h => /× 1000/.test(h)), [true, true]);
  check('a very small scale is not zero', of({ scale: 0.0000003 }), '÷ 0.0000003');
});

console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
