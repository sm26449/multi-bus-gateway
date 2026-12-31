// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* UI-LATE-1: a dialog closed, or opened for something else, while the gateway was still answering the first
 * question: the late answer must change nothing in the dialog that is on the screen now, nor in what it would send.
 *
 *   RUN_ONLY=late_answers_e2e tools/e2e/run_all.sh        (the unchanged_save sandbox)
 */
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18095';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok || extra === '' ? '' : ' — ' + JSON.stringify(extra)}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

const J = o => ({ status: 200, contentType: 'application/json', body: JSON.stringify(o) });
try {
  const ctx = await browser.newContext({ viewport: { width: 1300, height: 900 }, bypassCSP: true });
  await ctx.addInitScript(() => localStorage.setItem('mbg-lang', 'en'));
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => check('no page error', false, e.message));
  const mock = (re, fn) => page.route(re, async r => {
    if (r.request().method() === 'GET' || fn.length > 1) return r.fulfill(J(fn(r.request().url(), r.request())));
    return r.continue();
  });
  const idOf = u => /-?(one|two)\b/.exec(u)?.[1];
  // every "device" one / two answers in its own words
  await mock(/\/api\/devices\/[^/]+\/write-info\//, () => ({ declared: true, data_type: 'uint16', write_min: 0, write_max: 5000 }));
  await mock(/\/api\/devices\/[^/]+\/write$/, (u, q) => ({ written: q.postDataJSON().value, read_back: q.postDataJSON().value, verified: true }));
  await mock(/\/template-changes$/, u => ({ pending: true, units_total: 1, templates: [{ name: 'T' }], new: [], changes: [{ field: 'field-' + idOf(u), key: 'label', before: 'a', after: 'b', units: 1 }] }));
  await mock(/\/api\/vbms\/(one|two)$/, u => ({ id: idOf(u), name: 'Name ' + idOf(u), packs: [] }));
  await mock(/\/api\/sequences\/(one|two)\/yaml$/, u => ({ yaml: 'id: ' + idOf(u) }));
  await mock(/\/api\/bridges\/(one|two)\/setup$/, u => ({ steps: [], docker_run: 'run-' + idOf(u) }));
  await mock(/\/api\/bridges\/(one|two)\/scan$/, u => ({ hostname: 'host-' + idOf(u), version: '1', ports: [] }));
  await mock(/\/api\/bridges\/(one|two)\/probe$/, (u, q) => ({ verdict: 'verdict-' + idOf(u) }));
  await mock(/\/api\/bridges\/(one|two)\/diagnostics$/, () => ({ ports: {} }));
  await mock(/\/api\/virtual-meters\/template\/(one|two)$/, u => ({ id: idOf(u), name: 'Name ' + idOf(u), byte_order: 'big', transport: { port: 1502, unit_id: 1 }, registers: [] }));
  await mock(/\/api\/query\/register$/, (u, q) => ({ address: q.postDataJSON().address, value: 1000 + q.postDataJSON().address, data_type: 'float', ts: 1 }));
  await mock(/\/api\/discover\/modbus\/scan$/, (u, q) => ({ results: [], skipped: [], scanned: 2, cidr: q.postDataJSON().cidr }));
  await mock(/\/api\/config\/snapshots\/(one|two)\/diff$/, u => ({ detail: 'x', totals: { files_changed: 0 }, files: [], who: idOf(u) }));

  await page.goto(BASE + '/#/devices');
  await appReady(page);
  await page.waitForFunction(() => window.app?._routeReady);
  await page.evaluate(() => {
    window.app._firstRunShown = true; window.app._closeFirstRun();
    // hold(re): the next request that matches is answered only after release()
    const real = window.fetch;
    window.__held = null;
    window.hold = re => { let go; const p = new Promise(r => { go = r; }); window.__held = { re, p, go, seen: false }; };
    window.release = async () => { window.__held?.go(); window.__held = null; await new Promise(r => setTimeout(r, 700)); };
    window.fetch = (u, o) => {
      const h = window.__held, out = real(u, o);
      if (!h || h.seen || !h.re.test(String(u?.url || u))) return out;
      h.seen = true;
      return out.then(async r => { await h.p; return r; });
    };
  });

  // A is asked and its answer held; its dialog is closed; B is opened; then A's answer comes.
  // first/then: what opens A and B (page code); seen: what B's dialog shows and would send.
  const race = async (name, re, first, then, seen, modal) => {
    const r = await page.evaluate(async ({ re, first, then, seen, modal }) => {
      const app = window.app, wait = ms => new Promise(r => setTimeout(r, ms)), run = code => (0, eval)('(async () => {' + code + '})()');
      window.hold(new RegExp(re));
      const a = run(first).catch(e => { window.__err = String(e); });
      await wait(400);
      const held = !!window.__held?.seen;
      if (document.getElementById(modal)?.classList.contains('active')) app.closeModal(modal);
      await run(then);
      await wait(300);
      const before = String(await run('return ' + seen));
      await window.release();
      await Promise.race([a, wait(1500)]);
      const after = String(await run('return ' + seen));
      const open = [...document.querySelectorAll('.modal.active')].map(m => m.id);
      while (document.querySelector('.modal.active')) { const m = app._modalTop(); m._dirty = null; m._keepOpen = null; app.closeModal(m.id); }
      await wait(200);
      return { held, before, after, open };
    }, { re, first, then, seen, modal });
    check(name + ': the first answer was held', r.held);
    check(name + ': the late answer changes nothing', r.before === r.after && r.open.includes(modal), r);
  };
  const ask = id => 'await app.openWriteModal("' + id + '"); document.getElementById("writeAddr").value = "40100"; document.getElementById("writeValue").value = "1000";';

  await race('write, its limits', '/write-info/', ask('hp') + 'await app.submitWrite();', 'app.openWriteModal("gwm")',
    'document.getElementById("writeResult").textContent.trim() + "|" + JSON.stringify(app._pendingWrite)', 'writeModal');
  await race('write, its result', '/write$', ask('hp') + 'await app.submitWrite(); await app.confirmWrite();', ask('gwm') + 'await app.submitWrite();',
    'document.getElementById("writeResult").textContent.trim() + "|" + JSON.stringify(app._pendingWrite) + app._writing', 'writeModal');
  await race('template update', 'one/template-changes', 'app.openTemplateUpdate("device", "one")', 'app.openTemplateUpdate("device", "two")',
    'document.getElementById("tplUpdateBody").textContent + JSON.stringify(app._tplUpdate)', 'tplUpdateModal');
  await race('Virtual BMS', '/api/vbms/one$', 'app.openVbmsModal("one")', 'app.openVbmsModal("two")',
    'document.getElementById("vbfName").value + app._vbmsEditing', 'vbmsModal');
  await race('sequence', '/sequences/one/', 'app.openSequenceModal("one")', 'app.openSequenceModal("two")',
    'document.getElementById("seqText").value + app._seqEdit', 'seqModal');
  await race('bridge', '/api/bridges$', 'app.openBridgeModal("ws")', 'app.openBridgeModal("gw")',
    'document.getElementById("brName").value + app._bridgeEdit.id', 'bridgeModal');
  await race('bridge set-up', '/one/setup', 'app.bridgeSetup("one")', 'app.bridgeSetup("two")',
    'document.getElementById("brRun").textContent + app._brRun.full', 'bridgeInfoModal');
  await race('bridge buses', '/one/scan', 'app.bridgeScan("one")', 'app.bridgeScan("two")',
    'document.getElementById("bridgeInfoBody").textContent', 'bridgeInfoModal');
  await race('bridge mode check', '/one/probe', 'app.askValue = async () => 1; app.bridgeProbe("one", 1)', 'app.bridgeSetup("two")',
    'document.getElementById("bridgeInfoBody").textContent', 'bridgeInfoModal');
  await race('line health', '/one/diagnostics', 'app.openBridgeHealth("one", 1)', 'app.bridgeSetup("two")',
    'document.getElementById("bridgeInfoBody").textContent', 'bridgeInfoModal');
  await race('virtual meter template', '/template/one$', 'app.openTemplateEditor("one")', 'app.openTemplateEditor("two")',
    'document.getElementById("vmfId").value + document.getElementById("vmTplTitle").textContent', 'vmTemplateModal');
  await race('template, seen', '/device-templates/samsung_mim_b19n$', 'app.viewTemplate("samsung_mim_b19n")', 'app.viewTemplate("fronius_smart_meter_65a")',
    'document.getElementById("tmViewTitle").textContent', 'tmViewModal');
  await race('template, edited', '/device-templates/samsung_mim_b19n$', 'app.openTplEditor("samsung_mim_b19n", true)', 'app.openTplEditor("fronius_smart_meter_65a", true)',
    'document.getElementById("tplId").value + app._tplEdit.data.id', 'devTplModal');
  await page.evaluate(() => window.app._loadRules());
  await page.waitForFunction(() => (window.app._rules || []).length > 2);
  await race('rule', '/api/endpoints$', 'app.openRuleModal("ov-inv1")', 'app.openRuleModal("night")',
    'document.getElementById("rlLabel").value + app._ruleEdit.id', 'ruleModal');
  await race('snapshot', '/snapshots/one/', 'app.diffSnapshot("one")', 'app._snapDiffHtml = d => d.who; await app.diffSnapshot("two")',
    'document.getElementById("snapDiffBody").textContent', 'snapDiffModal');

  await race('read a register', '/query/register$', 'app.openQueryModal(); document.getElementById("queryAddress").value = "7"; await app.queryRegister();',
    'app.openQueryModal(); document.getElementById("queryAddress").value = "8"; await app.queryRegister();', 'document.getElementById("queryResult").textContent', 'queryModal');
  await race('find devices', '/discover/modbus/scan$', 'app.openDiscoverModal(); document.getElementById("discoverMethod").value = "modbus"; document.getElementById("discoverCidr").value = "127.0.0.0/30"; await app.runDiscover()',
    'app.openDiscoverModal()', 'document.getElementById("discoverResult").textContent', 'discoverModal');

  await page.evaluate(() => window.app.openEndpointDetail('pv'));
  await page.waitForFunction(() => window.app._endpointDetail?.id === 'pv');
  await race('group', '/api/device-templates$', 'app.openGroupModal("pv", "inverters")', 'app.openGroupModal("pv", "site")',
    'document.getElementById("grpId").value + app._grpEditId', 'endpointModal');
  await race('group, then its installation', '/api/device-templates$', 'app.openGroupModal("pv", "inverters")', 'app.openEndpointModal("pv")',
    'document.getElementById("endpointModalBody").textContent + app._endpointEditId', 'endpointModal');
  await race('source', '/api/device-templates$', 'app.openSourceModal("pv", "sunspec", "inverters")', 'app.openSourceModal("pv", "", "site")',
    'document.getElementById("srcId").value + app._srcEditId + app._srcGroupId', 'endpointModal');
  await race('command', '/api/devices/pv-u1', 'app.openCommandModal("pv", "inverters", "pv-u1", "power_limit")', 'app.openGroupModal("pv", "site")',
    'document.getElementById("endpointModalTitle").textContent', 'endpointModal');

  // not a dialog, the same fault: a command asked on one device's page, confirmed on another's
  const cmd = await page.evaluate(async () => {
    const app = window.app, wait = ms => new Promise(r => setTimeout(r, ms));
    await app.openDeviceDetail('pv-u1');
    await app._initDeviceCommands('pv-u1');
    for (let i = 0; i < 40 && !document.querySelector('#deviceDetailView .cmd-card[data-cmd="power_limit"] .cmd-out'); i++) await wait(100);
    app._cmdReadParams = () => ({ params: { value: 50 } });
    window.hold(/\/api\/channels\/pv-u1$/);
    app._runDeviceCommandNow('pv-u1', 'power_limit', false);
    await wait(300);
    const held = !!window.__held?.seen;
    await app.openDeviceDetail('pv-u2');
    await window.release();
    return { held, asked: !!document.querySelector('#appDialog.active'), on: app._devDetail?.id };
  });
  check('a command is not confirmed on the page of another device', cmd.held && !cmd.asked && cmd.on === 'pv-u2', cmd);
} catch (e) { check('ran to its end', false, String(e).slice(0, 400)); }
await browser.close();
process.exit(bad ? 1 : 0);
