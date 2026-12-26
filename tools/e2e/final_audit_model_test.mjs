// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The Measurements page, with no browser: its own scripts in a sandbox.
//   - the map of the previous device is never shown under the next one
//   - an old failure does not mark a newer calculated list failed
//   - Edit offers the poll groups of the row's own device
//
//   node tools/e2e/final_audit_model_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const els = {};
const ctx = {
  console: { ...console, error() {} }, Intl, setTimeout, clearTimeout,
  localStorage: { getItem: () => null, setItem: () => {} },
  document: { getElementById: id => els[id] || null, querySelector: () => null, querySelectorAll: () => [], body: {},
              documentElement: { setAttribute() {} }, createElement: () => ({ style: {}, dataset: {} }) },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['js/app-core.js', 'js/app-registers.js', 'js/app-calculated.js'])
  vm.runInContext(readFileSync(new URL(f, UI), 'utf8'), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);

let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond && extra !== '' ? ' — ' + JSON.stringify(extra) : ''}`);
};
const page = () => {
  const a = Object.create(ctx.JM.prototype);
  Object.assign(a, { _t: {}, _tEn: {}, _lang: 'en', allRegisters: {}, selectedRegisters: [], pollGroups: {}, said: [] });
  a.showToast = (...x) => a.said.push(x);
  a._loadWhy = e => String(e);
  a._getJson = async u => (await ctx.fetch(u)).json();
  for (const k of ['populateCategories', 'populateRegisterCategories', 'renderRegisters', 'renderRegistersTable', 'updateRegisterCount'])
    if (typeof a[k] === 'function') a[k] = () => {};
  return a;
};

// 1. A's map loaded, then B's fails
{
  const a = page();
  let dev = 'a';
  a._regDeviceQS = () => '?device=' + dev;
  a.allRegisters = { measurements: { x: 1 } }; a._allRegQs = '?device=a';
  ctx.fetch = async () => { throw new Error('down'); };
  await a.loadAllRegisters();
  check('a failed refresh of the same device keeps its map', !!a.allRegisters.measurements);
  dev = 'b';
  await a.loadAllRegisters();
  check('a failed load of another device leaves no map', !a.allRegisters.measurements, a.allRegisters);
  check('and it is said', a.said.length >= 1);
}

// 2. an old load of the calculated list fails after a newer one started
{
  const a = page();
  const load = '_initCalculated';
  {
    let fail;
    ctx.fetch = () => new Promise((_, rej) => { fail = rej; });
    const newer = { deviceId: 'a', items: [] };
    a._calc = { deviceId: 'a', items: [] };
    const p = a[load]('a');
    for (let i = 0; i < 5 && !fail; i++) await null;
    const older = a._calc;
    a._calc = newer;
    if (fail) fail(new Error('old'));
    await Promise.resolve(p).catch(() => {});
    check('an old failure leaves the newer list alone', !!fail && older !== newer && a._calc === newer && !newer.failed, newer);
  }
}

// 3. the groups offered in Edit
{
  const a = page();
  a.selectedRegisters = [{ poll_group: 'meas_grp' }];
  a._dashRegs = () => [{ poll_group: 'dash_grp' }];
  a.flattenRegisters = () => [];
  a.pollGroups = { own_grp: {} };
  const seen = dash => {
    const opts = [];
    els.editPollGroup = { value: '', replaceChildren: (...o) => opts.push(...o) };
    a._fillPollGroups('editPollGroup', 'mine', dash);
    return opts.map(o => o.value);
  };
  const d = seen(true), m = seen(false);
  check('from the dashboard: that device\'s groups', d.includes('dash_grp') && d.includes('mine') && !d.includes('meas_grp') && !d.includes('own_grp'), d);
  check('from Measurements: this device\'s groups', m.includes('meas_grp') && m.includes('own_grp') && m.includes('mine') && !m.includes('dash_grp'), m);
}

console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
