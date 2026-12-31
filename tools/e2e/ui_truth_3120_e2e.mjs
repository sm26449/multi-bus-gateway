// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* What the review of 3.120.0 found in the browser: a ceiling the command no longer takes (UI-CLAMP-1), a browser
 * without AbortSignal.timeout (UI-BOOT-2), a clock value read as the number it is (UI-HHMM-1), rows of a virtual
 * meter's template nobody asked about (UI-VMTPL-1), the devices of a bus counted the same on two pages.
 *
 *   RUN_ONLY=ui_truth_3120_e2e tools/e2e/run_all.sh        (the unchanged_save sandbox)
 */
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18095';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok || extra === '' ? '' : ' — ' + JSON.stringify(extra)}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

const open = async (lang, init, route) => {
  const ctx = await browser.newContext({ viewport: { width: 1300, height: 900 } });
  await ctx.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
  if (init) await ctx.addInitScript(init);
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  if (route) await route(page);
  await page.goto(BASE + '/#/devices');
  await appReady(page, 25000);
  await page.waitForFunction(() => window.app?._routeReady);
  await page.evaluate(() => { window.app._firstRunShown = true; window.app._closeFirstRun(); });
  return page;
};
const part = async (name, fn) => { try { await fn(); } catch (e) { check(name + ': ran to its end', false, String(e).slice(0, 300)); } };

let page;
await part('no AbortSignal.timeout', async () => {
  page = await open('en', () => { delete AbortSignal.timeout; });
  const why = await page.evaluate(async () => {
    try { await window.app._getJson('/api/auth/status'); return 'ok'; } catch (e) { return String(e); }
  });
  check('without AbortSignal.timeout: the page works and still asks', why === 'ok', why);
  // …and a gateway that never answers still ends
  await page.route('**/api/never', () => {});
  const end = await page.evaluate(async () => {
    try { await Promise.race([window.app._getJson('/api/never', 300), new Promise((_, no) => setTimeout(() => no(new Error('no end')), 4000))]); return 'ok'; }
    catch (e) { return window.app._loadWhy(e); }
  });
  check('…an unanswered question still ends, in the same words', end === 'the gateway did not answer', end);
  await page.context().close();
});

await part('clamp', async () => {
  for (const lang of ['en', 'ro']) {
    page = await open(lang);
    const sent = [];
    page.on('request', r => { if (/\/clamp$/.test(r.url())) sent.push(r.method() + ' ' + (r.postData() || '')); });
    await page.route(/\/clamp$/, r => r.fulfill({ status: 200, contentType: 'application/json', body: '{}' }));
    const go = async () => {
      await page.evaluate(() => {
        window.app._rules = [{ id: 'r', label: 'R', asks: { allowed: [0, 60, 70, 100] }, live: { units: { u: { clamp: { max: 65 } } } } }];
        window.app._loadRules = () => {};
        window.app.openRuleClamp('r');
      });
      await page.waitForSelector('#appDialog.active select');
    };
    const sel = page.locator('#appDialogFields select');
    await go();
    const shown = await sel.evaluate(s => s.selectedOptions[0]?.textContent || '');
    check(lang + ': the ceiling in force is shown, and that it is not taken any more', /65/.test(shown) && (lang === 'ro' ? /nu mai/ : /no longer/).test(shown), shown);
    await page.click('#appDialogOk');
    await page.waitForTimeout(400);
    check(lang + ': Apply without a choice sends nothing and says why', sent.length === 0 && await page.locator('#appDialog.active .field-error:visible').count() === 1, sent);
    if (await page.locator('#appDialog.active').count() === 0) await go();
    await sel.selectOption('70');
    await page.click('#appDialogOk');
    await page.waitForTimeout(400);
    check(lang + ': a value of the list is sent', sent.length === 1 && /POST .*"max":70/.test(sent[0]), sent);
    await go();
    await sel.selectOption('');
    await page.click('#appDialogOk');
    await page.waitForTimeout(400);
    check(lang + ': — on purpose removes it', sent.length === 2 && /^DELETE/.test(sent[1]), sent);
    await page.context().close();
  }
});

await part('clock values', async () => {
  const thr = (o) => ({ enabled: true, dangerLow: null, warningLow: null, warningHigh: null, dangerHigh: null, ...o });
  const row = (address, name, more) => ({ address, name, label: name, unit: '', data_type: 'uint16', poll_group: 'realtime', category: 'other', ui_show_on_dashboard: true, ui_widget: 'value', ui_config: {}, ...more });
  const rows = [
    row(901, 'clk', { thresholds: thr({ warningHigh: 600 }) }),
    row(902, 'clk_num', { thresholds: thr({ warningHigh: 600 }) }),
    row(903, 'gated', { thresholds: thr({ warningHigh: 10, onlyWhen: { field: 'clk', above: 600 } }) }),
    row(904, 'clk_gauge', { ui_widget: 'gauge', ui_config: { min: 0, max: 2400 }, thresholds: thr({ warningHigh: 600 }) }),
    row(905, 'clk_chart', { ui_widget: 'chart' }),
  ];
  page = await open('en', null, p => p.route('**/api/registers/selected*', r => (r.request().method() === 'GET' ? r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ registers: rows, display: {} }) }) : r.continue())));
  await page.evaluate(async () => { window.app.navigateTo('dashboard', { fromNav: true }); await window.app.openFleetDevice(window.app._primaryDeviceId()); });
  await page.waitForTimeout(800);
  const push = (clk, text, num) => page.evaluate(({ clk, text, num }) => {
    const v = (name, value, more) => ({ name, value, unit: '', ...more });
    window.app.handleWebSocketMessage({ type: 'data', device: window.app._primaryDeviceId(), values: {
      901: v('clk', clk), 902: v('clk_num', text, { num }), 903: v('gated', 50), 904: v('clk_gauge', clk), 905: v('clk_chart', clk) } });
  }, { clk, text, num });
  const look = () => page.evaluate(() => Object.fromEntries([901, 902, 903, 904, 905].map(a => {
    const c = document.querySelector('.widget-card[data-address="' + a + '"]') || document.querySelector('.widget-card[data-address$="' + a + '"]'), n = c?.querySelector('.value-number, .gauge-number, .chart-current');
    return [a, c && { text: n?.textContent.trim(), warn: n?.classList.contains('value-warning'), arc: c.querySelector('.gauge-value')?.style.strokeDashoffset, stroke: c.querySelector('.gauge-value')?.style.stroke, range: c.querySelector('.chart-range')?.textContent.replace(/\s+/g, ' ').trim() }];
  })));
  await push('05:55', '05:55', 555);
  let s = await look();
  const arc0 = s[904]?.arc;
  check('05:55 is under 600: no warning, on the value, the gated one and the gauge', s[901] && !s[901].warn && !s[902].warn && !s[903].warn, s);
  await push('07:30', 'half past seven', 730);
  s = await look();
  check('07:30 is over 600: the value is a warning', s[901]?.warn && s[901].text === '07:30', s[901]);
  check('…also when the server says the number beside the text', s[902]?.warn && s[902].text === 'half past seven', s[902]);
  check('…and opens the gate of a limit that waits for it', s[903]?.warn, s[903]);
  check('the gauge shows the time and moves', s[904]?.text === '07:30' && s[904].arc !== arc0 && /warning/.test(s[904].stroke), s[904]);
  await push('06:10', 'x', 610);
  s = await look();
  check('the small chart draws it and says times', s[905]?.text === '06:10' && s[905].range === '05:55 07:30', s[905]);

  const mon = await page.evaluate(() => {
    const a = window.app; a._viewDeviceId = () => a._primaryDeviceId(); a.monitorPaused = false; a.monitorData = {};
    const send = (value, ts) => { a.currentValues[901] = { name: 'clk', value, unit: '', ts }; a.updateMonitorData(); };
    a.addToMonitor({ address: 901, name: 'clk', unit: '' });
    send('05:55', 1); send('07:30', 2); send('nonsense', 3); send('06:10', 4);
    a.updateMonitorTable(); a.drawMonitorGraph();
    const i = a.monitorData[901], q = c => document.querySelector('#monitorTableBody tr[data-address="901"] ' + c)?.textContent;
    const drawn = { data: i.data.map(p => p.value), now: q('.value-cell'), min: q('.min-cell'), max: q('.max-cell') };
    send('08:00', 5); a.updateMonitorTableValues();
    return { ...drawn, then: q('.value-cell'), top: q('.max-cell') };
  });
  check('the monitor draws a time as its number, and nothing for a word', JSON.stringify(mon.data) === '[555,730,610]', mon);
  check('…its table says times, also after an update', mon.now === '06:10' && mon.min === '05:55' && mon.max === '07:30' && mon.then === '08:00' && mon.top === '08:00', mon);
  await page.context().close();
});

await part('rows of a virtual meter template', async () => {
  page = await open('en', null, p => p.route('**/api/virtual-meters/template/mine', r => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
    id: 'mine', name: 'Mine', byte_order: 'big', transport: { port: 1502, unit_id: 1 }, registers: [{ addr: 0, type: 'int16', scale: 1, source_kind: 'const', source: 1, length: 1 }, { addr: 1, type: 'int16', scale: 1, source_kind: 'const', source: 2, length: 1 }] }) })));
  for (const [what, sel] of [['nothing', ''], ['a row added', '#vmAddRowBtn'], ['a row deleted', '.vm-row-del'], ['a row duplicated', '.vm-row-dup']]) {
    await page.evaluate(() => window.app.openTemplateEditor('mine'));
    await page.waitForSelector('#vmTemplateModal.active #vmRegRows tr');
    if (sel) await page.locator('#vmTemplateModal ' + sel).first().click();
    await page.click('#vmTemplateModal .modal-close');
    await page.waitForTimeout(400);
    const asked = await page.locator('#appDialog.active').count() === 1;
    check(what + ': closing ' + (sel ? 'asks first' : 'asks nothing'), asked === !!sel);
    if (asked) await page.click('#appDialogOk');
    await page.waitForTimeout(400);
    if (await page.locator('#vmTemplateModal.active').count()) await page.evaluate(() => window.app.closeModal('vmTemplateModal'));
  }
  await page.context().close();
});

await part('devices of a bus', async () => {
  page = await open('en');
  await page.waitForSelector('.bridge-card');
  const buses = await page.evaluate(async () => (await (await fetch('/api/buses')).json()).buses.filter(b => b.kind === 'bridge').map(b => ({ v: b.bridge.id + '::' + b.port, n: (b.devices || []).length })));
  await page.evaluate(() => window.app.openDeviceEdit('hp'));
  await page.waitForFunction(() => /Panel bridge/.test(document.getElementById('ddvBus')?.textContent || ''));
  const opts = await page.locator('#ddvBus option').evaluateAll(els => els.map(e => ({ v: e.value, text: e.textContent })));
  const own = buses.find(b => b.v === 'ws::15996'), said = opts.find(o => o.v === 'ws::15996');
  check('Edit device counts the devices of a bus as the Devices page does', own?.n >= 1 && new RegExp('(^|\\D)' + own.n + ' device').test(said?.text || ''), { buses, opts });
  await page.context().close();
});
await browser.close();
process.exit(bad ? 1 : 0);
