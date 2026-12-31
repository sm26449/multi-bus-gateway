// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The page never says something false when it does not know (ADR-0061):
// a list the server refused, a frozen gateway, an alarm, the dark charts, a moment.
//
//   MBG_FX_NAME=mbg-fx-truth tools/e2e/fixture_up.sh safety 18087
//   MBG_URL=http://127.0.0.1:18087 MBG_FX_NAME=mbg-fx-truth node tools/e2e/ui_truth_e2e.mjs
// The freeze is a `docker pause` of that throwaway container.
import { chromium } from 'playwright';
import { execFileSync } from 'child_process';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087';
const FX = process.env.MBG_FX_NAME || 'mbg-fx-safety';
const OUT = process.env.OUT || process.env.SHOTS_DIR || '';
let failed = 0, n = 0;
const check = (name, cond, extra = '') => { n++; if (!cond) failed++; console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];
const open = async (hash = '', prep = null) => {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'en-GB' });
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e)));
  if (prep) await prep(page);
  await page.goto(BASE + '/' + hash);
  await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true');
  await page.waitForTimeout(2500);
  return page;
};
const shot = (page, name) => OUT ? page.screenshot({ path: `${OUT}/truth-${name}.png` }) : null;
const fail500 = r => r.fulfill({ status: 500, body: 'boom' });
const text = (page, sel) => page.evaluate(s => document.querySelector(s)?.innerText || '', sel);

try {
  // ── A7-01: the device list was refused ──
  {
    const page = await open('#/devices', p => p.route('**/api/devices', fail500));
    const t = await text(page, '#devicesListView');
    check('500 on the first load: never "No devices configured."', !/No devices configured/.test(t), t.slice(0, 300));
    check('…it says the devices could not be loaded, and why', /could not/i.test(t) && /500/.test(t), t.slice(0, 300));
    check('…no installation claims to hold 0 units', !/0\/0/.test(t) && !/No units/i.test(t), t.slice(0, 300));
    await shot(page, 'devices-500');
    await page.unroute('**/api/devices');
    await page.locator('#devicesList button', { hasText: 'Try again' }).first().click();
    await page.waitForSelector('#devicesList .device-row', { timeout: 10000 });
    check('Try again draws the list', !/could not/i.test(await text(page, '#devicesListView')));

    // the list is there; the next refresh fails
    const rows = await page.locator('#devicesList .device-row').count();
    await page.route('**/api/devices', fail500);
    await page.evaluate(() => app.renderDevicesList());
    await page.waitForTimeout(800);
    check('a failed refresh keeps the last list', await page.locator('#devicesList .device-row').count() === rows, rows);
    check('…under a notice', /could not/i.test(await text(page, '#devNotice')));
    await page.evaluate(() => { document.getElementById('devicesList').hidden = true; });      // as List view does
    check('…seen in List view too', await page.locator('#devNotice .stale-badge').isVisible());
    await page.evaluate(() => { document.getElementById('devicesList').hidden = false; });
    await shot(page, 'devices-refresh-500');
    await page.unroute('**/api/devices');
    await page.route('**/api/endpoints', fail500);
    await page.evaluate(() => app.renderDevicesList());
    await page.waitForTimeout(800);
    check('installations refused: the notice names them, they stay', /installations/i.test(await text(page, '#devNotice'))
      && await page.locator('#devicesList .device-row').count() === rows);
    await page.context().close();
  }
  // ── UI-TRUTH-1: an alarm is not "all operational" ──
  {
    const bat = { id: 'bat', name: 'Battery', enabled: true, protocol: 'tcp', health: 'ok', data_health: 'ok', connected: true, successful_reads: 9 };
    const st = { version: 'x', devices: [bat], endpoints: [], modbus: {}, mqtt: { enabled: false }, influxdb: { enabled: false } };
    let fleet = 'none';
    const answer = { none: r => r.abort(), bad: fail500,
      calm: r => r.fulfill({ json: { devices: [{ ...bat, alarms: { danger: 0, warning: 0 }, hero: [] }], endpoints: [] } }),
      alarm: r => r.fulfill({ json: { devices: [{ ...bat, alarms: { danger: 2, warning: 0 }, hero: [] }], endpoints: [] } }) };
    const page = await open('#/status', async p => {
      await p.route('**/api/status', r => r.fulfill({ json: st }));
      await p.route('**/api/fleet', r => answer[fleet](r));
      for (const [u, j] of [['rules', { rules: [] }], ['sequences', { sequences: [] }], ['bridges', { bridges: [] }], ['virtual-meters', { instances: [] }]]) await p.route('**/api/' + u, r => r.fulfill({ json: j }));
    });
    const now = async f => { fleet = f; await page.evaluate(() => app.renderStatus(true)); await page.waitForTimeout(700); return text(page, '#stHead'); };
    const bad = await now('bad');
    check('alarms not read: never "All systems operational"', !/All systems operational/.test(bad) && /unknown/i.test(bad), bad);
    const calm = await now('calm');
    check('read, and none: all operational', /All systems operational/.test(calm), calm);
    const al = await now('alarm');
    check('a device alarm: no longer all operational', !/All systems operational/.test(al) && /1 error/i.test(al), al);
    check('…the list names the device and its alarms', /Battery/.test(await text(page, '#stAttention')) && /alarms active: 2/i.test(await text(page, '#stAttention')), await text(page, '#stAttention'));
    const row = page.locator('#stDevices tr[data-key="bat"]');
    check('…its row carries the chip, and says it by name', await row.locator('.fleet-alarm').count() === 1 && /alarms active/.test(await row.getAttribute('aria-label') || ''));
    await page.click('#stDevFilter [data-v="problems"]');
    check('…the Problems filter keeps it', await row.count() === 1);
    await shot(page, 'status-alarm');
    // the status itself refused: said, not covered by the last good answer
    await page.unroute('**/api/status'); await page.route('**/api/status', fail500);
    const http = await now('calm');
    check('status refused: the headline says HTTP 500', /HTTP 500/.test(http) && !/All systems operational/.test(http), http);
    await page.context().close();
  }
  // ── toasts: one per outage, also where the socket never opens (a proxy without WebSocket) ──
  {
    const page = await open('#/dashboard', p => p.addInitScript(() => {
      window.WebSocket = class { constructor() { setTimeout(() => this.onclose && this.onclose(), 50); } close() {} send() {} };
      window.WebSocket.OPEN = 1;
    }));
    await page.evaluate(() => { window.__t = []; const o = app.showToast.bind(app); app.showToast = (k, ...a) => { __t.push(k); return o(k, ...a); }; });
    await page.waitForTimeout(6000);
    check('no WebSocket: the fleet stays undimmed and without a badge', await page.evaluate(() => !document.body.classList.contains('fleet-stale') && !document.getElementById('staleBadge')));
    await page.route('**/api/status', fail500);
    await page.waitForTimeout(11500);
    check('no WebSocket: the outage is announced once', (await page.evaluate(() => __t.filter(k => k === 'error').length)) === 1, await page.evaluate(() => __t));
    await page.unroute('**/api/status');
    await page.waitForTimeout(6000);
    check('…and its end', (await page.evaluate(() => __t.filter(k => k === 'success').length)) === 1, await page.evaluate(() => __t));
    await page.context().close();
  }
  // ── UI-TRUTH-2: chart text can be read in both themes ──
  {
    const page = await open('#/energy');
    for (const theme of ['dark', 'light']) {
      const lum = await page.evaluate(th => {
        app.applyTheme(th);
        const out = {};
        const read = c => {
          const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
          let best = null;
          for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 120) { const l = (d[i] + d[i + 1] + d[i + 2]) / 3; if (best === null || (th === 'dark' ? l > best : l < best)) best = l; }
          return best;
        };
        const c1 = document.createElement('canvas'); app.drawEnergyBars(c1, { daily: [], totals: [] }); out.energy = read(c1);
        const c2 = document.createElement('canvas');
        const pts = [0, 1, 2].map(i => ({ t: Date.now() - i * 6e4, time: Date.now() - i * 6e4, v: 5 }));
        out.history = null;
        try { app._renderHistory(null, { canvas: c2, series: [{ label: 'x', unit: 'V', color: 'rgba(0,0,0,0)', mean: pts }] }); out.history = read(c2); } catch (e) { out.err = String(e); }
        return out;
      }, theme);
      const ok = v => v !== null && (theme === 'dark' ? v > 150 : v < 110);
      check(`${theme}: Energy text stands out from the background`, ok(lum.energy), lum);
      check(`${theme}: History text stands out from the background`, ok(lum.history), lum);
    }
    const re = await page.evaluate(() => {
      const c = document.createElement('canvas'); c.style.cssText = 'width:400px;height:200px'; document.body.append(c);
      const max = () => { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let m = -1; for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 120) m = Math.max(m, d[i]); return m; };
      app.applyTheme('light'); app.drawEnergyBars(c, { daily: [], totals: [] });
      const light = max(); app.applyTheme('dark'); const dark = max();
      app._clearCanvas(c); app.applyTheme('light'); const cleared = max(); c.remove();
      return { light, dark, cleared };
    });
    check('a theme change redraws a chart on screen', re.light < 110 && re.dark > 150, re);
    check('…but never one that was cleared', re.cleared === -1, re);
    // ── UI-TRUTH-3: a moment is a date, a duration stays one ──
    const f = await page.evaluate(() => ({ na: app._fmtValue(2147483647, 's'), a: app._fmtValue(1798102298, 's'), b: app._displayValue(1798102298, { unit: 's' }),
      sec: app._fmtValue(1798102298, 'sec'), dur: app._fmtValue(7200, 's'), wh: app._fmtValue(1798102298, 'Wh'), days: app._fmtValue(86400 * 3650, 's') }));
    check('an instant reads as a date, in UTC', /2026/.test(f.a.text) && f.a.unit === 'UTC' && /8:51/.test(f.a.text), f.a);
    check('…the same on a widget', f.b.text === f.a.text && f.b.unit === 'UTC', f.b);
    check('…and with the unit "sec"', f.sec.text === f.a.text, f.sec);
    check('a duration stays a duration', f.dur.text === '2 h 0 min' && /3650 d/.test(f.days.text), f);
    check('INT32 "not available" is no date', f.na.unit !== 'UTC', f.na);
    check('an energy is never a date', /Wh/.test(f.wh.unit), f.wh);
    await page.context().close();
  }
  // ── A7-02: the gateway freezes ──
  {
    const page = await open('#/dashboard');
    check('before: connected', /connected/.test(await text(page, '#connectionStatus')) && !(await page.evaluate(() => document.body.classList.contains('ws-stale'))));
    await page.evaluate(() => { window.__t = []; const o = app.showToast.bind(app); app.showToast = (k, ...a) => { __t.push(k); return o(k, ...a); }; });
    execFileSync('docker', ['pause', FX]);
    let took = null;
    try {
      const t0 = Date.now();
      await page.waitForFunction(() => document.body.classList.contains('ws-stale'), null, { timeout: 45000 }).catch(() => {});
      took = (Date.now() - t0) / 1000;
      const word = await text(page, '#connectionStatus');
      check('frozen: the status bar stops saying connected, within 30 s', /not answering/i.test(word) && took < 30, { word, took });
      await page.waitForSelector('#staleBadge', { timeout: 20000 }).catch(() => {});
      const badge1 = await text(page, '#staleBadge');
      await page.waitForTimeout(16000);
      check('…"values as of" keeps the time of the last data', /\d:\d\d/.test(badge1) && await text(page, '#staleBadge') === badge1, { badge1, now: await text(page, '#staleBadge') });
      check('…the menu\'s sign says the gateway does not answer', await page.evaluate(() => { const e = document.querySelector('#mainNav [data-status-sign]'); return e.dataset.statusSign === 'lost' && /does not answer/i.test(e.getAttribute('aria-label')); }));
      await shot(page, 'frozen-dashboard');
      await page.evaluate(() => app.navigateTo('devices'));
      await page.waitForTimeout(16500);
      check('…Devices says so instead of an empty page', /could not/i.test(await text(page, '#devicesListView')), await text(page, '#devicesListView'));
      await shot(page, 'frozen-devices');
      await page.evaluate(() => app.navigateTo('status'));
      await page.waitForTimeout(1500);
      const stHead = await text(page, '#statusContent');
      check('…Status never says all is well', !/All systems operational/.test(stHead), stHead.slice(0, 200));
      await page.waitForTimeout(9000);
      check('…it says the gateway is not answering, even opened during the freeze', /not answering/i.test(await text(page, '#stHead')), await text(page, '#stHead'));
      await shot(page, 'frozen-status');
    } finally { execFileSync('docker', ['unpause', FX]); }
    await page.waitForFunction(() => !document.body.classList.contains('ws-stale'), null, { timeout: 75000 }).catch(() => {});
    check('back: connected again by itself', /^\s*connected/.test(await text(page, '#connectionStatus')), await text(page, '#connectionStatus'));
    await page.waitForTimeout(7000);
    const ts = await page.evaluate(() => __t);
    check('one outage: one loss and one recovery announced', ts.filter(k => k === 'error').length === 1 && ts.filter(k => k === 'success').length === 1, ts);
    check('…and the menu\'s sign is live again', await page.evaluate(() => { const e = document.querySelector('#mainNav [data-status-sign]'); return e.dataset.statusSign !== 'lost' && !/does not answer/i.test(e.getAttribute('aria-label')); }));
    await page.context().close();
  }
  check('no page error', errors.length === 0, errors);
} catch (e) { check('script ran to the end', false, String(e).slice(0, 400)); }
finally {
  await browser.close();
  console.log(`\n${n - failed}/${n} passed`);
  process.exit(failed ? 1 : 0);
}
