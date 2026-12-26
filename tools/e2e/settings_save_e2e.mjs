// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// Settings never save what the operator did not choose (ADR-0064): a section that
// could not be read is not saveable, a number is never replaced by a default, 0 is
// a value, 1,5 is 1.5.
//
//   MBG_URL=http://127.0.0.1:18087 node tools/e2e/settings_save_e2e.mjs
import { chromium } from 'playwright';
import { watchDialogs } from './lib/dialogs.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087';
const OUT = process.env.OUT || process.env.SHOTS_DIR || '';
let failed = 0, n = 0;
const check = (name, cond, extra = '') => { n++; if (!cond) failed++; console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];

// section → [GET it depends on, tab, a field, save()]
const SECTIONS = {
  mqtt: ['/api/config/mqtt', 'mqtt', 'cfgMqttPort', "app.saveAndApply('mqtt')"],
  influx: ['/api/config/influxdb', 'influxdb', 'cfgInfluxWriteInterval', "app.saveAndApply('influx')"],
  general: ['/api/config/general', 'general', 'cfgTimezone', 'app.saveGeneralConfig()'],
  preview: ['/api/config/preview', 'modbus', 'cfgPreviewListen', 'app.savePreviewBudget()'],
  opcua: ['/api/opcua', 'opcua', 'cfgOpcUaPort', 'app.saveOpcUa()'],
  security: ['/api/config/ui-security', 'security', 'cfgLockoutN', 'app.saveSecurity()'],
  alerts: ['/api/config/alerts', 'alerts', 'cfgAlertLatency', 'app.saveAlerts()'],
};

for (const locale of ['en', 'ro']) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: locale === 'ro' ? 'ro-RO' : 'en-GB' });
  await ctx.addInitScript(l => localStorage.setItem('mbg-lang', l), locale);
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e)));
  const dlg = await watchDialogs(page);          // "leave without saving?" is answered yes, unless a step says no
  const down = new Set(), sent = [];
  let hold = null;
  await page.route('**/api/**', async r => {
    const q = r.request(), path = new URL(q.url()).pathname;
    if (q.method() !== 'GET') {
      if (Object.values(SECTIONS).some(s => s[0] === path) || path === '/api/config/security') { sent.push([q.method(), path, q.postDataJSON()]); return r.fulfill({ json: { status: 'ok', channels: [], results: {} } }); }
      if (path === '/api/config/apply') return r.fulfill({ json: { status: 'ok', results: { mqtt: true, influxdb: true } } });
      return r.continue();
    }
    if (down.has(path)) return r.fulfill({ status: 500, json: { detail: 'boom' } });
    if (hold && hold.path === path) await hold.until;
    return r.continue();
  });
  const btn = name => page.evaluate(x => { const f = app._cfgForm(x); return { off: f.btn.disabled, state: f.state }; }, name);
  const open = async () => {
    await page.goto(BASE + '/#/devices');
    await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true');
    await page.evaluate(() => { location.hash = '#/config'; });
    await page.waitForFunction(() => window.app && app._cfgFormsNow && app._cfgFormsNow.mqtt && app._cfgFormsNow.mqtt.state !== 'loading' && app._cfgFormsNow.security && app._cfgFormsNow.security.state !== 'loading');
  };
  const tab = async t => {
    await page.click(`#configSubtabs [data-cfgtab="${t}"]`);
    await page.waitForFunction(x => app._cfgTab === x, t);
  };

  await open();
  // 1. a section that cannot be read
  for (const [name, [url, t, field, save]] of Object.entries(SECTIONS)) {
    down.clear(); down.add(url); sent.length = 0;
    await tab('general');
    await page.evaluate(() => app.loadSettingsConfig({ force: true }));
    await tab(t);
    await page.waitForFunction(x => app._cfgForm(x).state === 'failed', name);
    const said = await page.evaluate(x => app._cfgForm(x).root.querySelector('.cfg-load-failed')?.innerText || '', name);
    check(`${locale} ${name}: says it could not be read`, (locale === 'ro' ? /nu au putut fi citite/ : /could not be read/).test(said) && /500/.test(said), said);
    check(`${locale} ${name}: Save is off`, (await btn(name)).off);
    await page.evaluate(s => eval(s), save);
    check(`${locale} ${name}: …and the save function sends nothing`, sent.length === 0, sent);
    if (OUT && (name === 'alerts' || name === 'security')) await page.screenshot({ path: `${OUT}/settings-failed-${name}-${locale}.png` });
    if (name === 'influx') check(`${locale} influx down: MQTT stays saveable`, (await btn('mqtt')).state === 'ready');
    down.clear();
    await page.click(`[data-cfgpanel="${t}"] .cfg-load-failed button`);
    await page.waitForFunction(x => app._cfgForm(x).state === 'ready', name);
    const now = await btn(name);
    check(`${locale} ${name}: Try again brings it back`, !now.off && await page.inputValue('#' + field) !== '', now);
  }

  // 2. the comma, zero, blank
  await tab('alerts');
  await page.waitForFunction(() => app._cfgForm('alerts').state === 'ready');
  const type = async (id, text) => { await page.fill('#' + id, ''); await page.click('#' + id); await page.keyboard.type(text); return page.inputValue('#' + id); };
  check(`${locale}: 1,5 is 1.5`, await type('cfgAlertBridgeLine', '1,5') === '1.5', await page.inputValue('#cfgAlertBridgeLine'));
  check(`${locale}: 0,25 is 0.25`, await type('cfgAlertBridgeLine', '0,25') === '0.25', await page.inputValue('#cfgAlertBridgeLine'));
  const paste = async (id, text) => {
    await page.fill('#' + id, ''); await page.click('#' + id);
    await page.evaluate(t => { const i = document.createElement('textarea'); i.id = '__c'; i.value = t; document.body.append(i); i.select(); document.execCommand('copy'); i.remove(); }, text);
    await page.click('#' + id); await page.keyboard.press('Control+V');
    return page.inputValue('#' + id);
  };
  check(`${locale}: 2,5 pasted is 2.5`, await paste('cfgAlertBridgeLine', '2,5') === '2.5', await page.inputValue('#cfgAlertBridgeLine'));
  check(`${locale}: 1,000 pasted is not guessed`, await paste('cfgAlertBridgeLine', '1,000') === '', await page.inputValue('#cfgAlertBridgeLine'));
  await type('cfgAlertBridgeLine', '1,5');
  const whole = await type('cfgAlertBuffer', '1,5');
  sent.length = 0;
  await page.click('[data-action="saveAlerts"]');
  await page.waitForFunction(() => !app._cfgForm('alerts').busy);
  check(`${locale}: 1,5 in a whole number is not 15: refused`, whole === '1.5' && sent.length === 0, { whole, sent });
  await type('cfgAlertBuffer', '0');
  sent.length = 0;
  await page.click('[data-action="saveAlerts"]');
  await page.waitForFunction(() => !app._cfgForm('alerts').busy);
  const b = sent.at(-1)?.[2] || {};
  check(`${locale}: 0 and 1.5 are sent as typed`, b.buffer_points === 0 && b.bridge?.line_errors_per_min === 1.5, b);
  sent.length = 0;
  for (const [id, text, why] of [['cfgAlertLatency', '', 'blank'], ['cfgAlertMinInterval', '0', 'under the minimum'], ['cfgAlertLatency', '1e', 'unreadable']]) {
    await page.evaluate(() => app.loadAlerts({ force: true }));
    await type(id, text);
    await page.click('[data-action="saveAlerts"]');
    await page.waitForFunction(() => !app._cfgForm('alerts').busy);
    const st = await page.evaluate(x => ({ inv: document.getElementById(x).getAttribute('aria-invalid'), focus: document.activeElement?.id, fb: document.getElementById('alertsSaveFeedback').textContent }), id);
    check(`${locale}: ${why} is refused and named`, sent.length === 0 && st.inv === 'true' && st.focus === id && st.fb.length > 10, { st, sent });
    if (OUT && why === 'blank') await page.screenshot({ path: `${OUT}/settings-refused-${locale}.png` });
  }
  // the InfluxDB rewrite interval: blank keeps, unreadable is refused
  await tab('influxdb');
  await page.evaluate(() => { app.toggleSettingsBody('influx', true); });
  await type('cfgInfluxHeartbeat', '1e');
  sent.length = 0;
  await page.evaluate(() => app.saveAndApply('influx'));
  check(`${locale}: an unreadable rewrite interval is not taken for blank`, sent.length === 0, sent);
  await page.fill('#cfgInfluxHeartbeat', '');
  await page.fill('#cfgInfluxWriteInterval', '0');
  await page.evaluate(() => app.saveAndApply('influx'));
  check(`${locale}: write interval 0 is sent, a blank rewrite interval is not`, sent.at(-1)?.[2].write_interval === 0 && !('heartbeat_interval' in sent.at(-1)[2]), sent);

  // 3. edits and late answers
  await tab('alerts');
  await page.evaluate(() => app.loadAlerts({ force: true }));
  await page.fill('#cfgAlertLatency', '777');
  let asked = dlg.seen.length;
  dlg.answers.push(false);
  await page.click('#configSubtabs [data-cfgtab="general"]');
  await page.waitForTimeout(400);
  check(`${locale}: a tab switch asks, and "stay" keeps the edit`, dlg.seen.length === asked + 1
        && await page.evaluate(() => app._cfgTab) === 'alerts' && await page.inputValue('#cfgAlertLatency') === '777', dlg.seen.slice(asked));
  await tab('general');
  check(`${locale}: "leave" drops it: nothing is left to ask about`, dlg.seen.length === asked + 2
        && await page.evaluate(() => app._cfgDirtyForms().length) === 0, dlg.seen.slice(asked));
  await tab('alerts');
  await page.waitForFunction(() => app._cfgForm('alerts').state === 'ready');
  check(`${locale}: …and the stored value is back`, await page.inputValue('#cfgAlertLatency') !== '777');
  let go; hold = { path: '/api/config/alerts', until: new Promise(res => { go = res; }) };
  await page.evaluate(() => { app._cfgForm('alerts').dirty = false; app.loadAlerts(); });
  await page.fill('#cfgAlertLatency', '888');
  go(); hold = null;
  await page.waitForTimeout(500);
  check(`${locale}: an answer that comes late does not overwrite what was typed`, await page.inputValue('#cfgAlertLatency') === '888');

  // the page left with an edit and opened again on a slow gateway: neither the
  // abandoned edit nor the old value can be saved while the answer is awaited
  await tab('mqtt');
  const port = await page.inputValue('#cfgMqttPort');
  await page.fill('#cfgMqttPort', '2222');
  await page.evaluate(() => { location.hash = '#/devices'; });
  await page.waitForFunction(() => document.getElementById('configPage').offsetParent === null);
  hold = { path: '/api/config/mqtt', until: new Promise(res => { go = res; }) };
  sent.length = 0;
  await page.evaluate(() => { location.hash = '#/config'; });
  await page.waitForFunction(() => app._cfgForm('mqtt').state === 'loading');
  await page.evaluate(() => app.saveAndApply('mqtt'));
  check(`${locale}: nothing is saved while the section is read again`, sent.length === 0 && (await btn('mqtt')).off
        && await page.evaluate(() => app._cfgForm('mqtt').root.inert), sent);
  go(); hold = null;
  await page.waitForFunction(() => app._cfgForm('mqtt').state === 'ready');
  check(`${locale}: …then it shows what is stored`, await page.inputValue('#cfgMqttPort') === port
        && !(await page.evaluate(() => app._cfgForm('mqtt').root.inert)));

  // 4. security in two steps: the network first when login is being turned on
  await tab('security');
  await page.waitForFunction(() => app._cfgForm('security').state === 'ready');
  sent.length = 0;
  await page.evaluate(() => { document.getElementById('cfgAuthEnabled').checked = true; return app.saveSecurity(); });
  check(`${locale}: turning login on is sent last`, sent.map(x => x[1]).join() === '/api/config/security,/api/config/ui-security', sent.map(x => x[1]));
  await page.waitForFunction(() => app._cfgForm('security').state === 'ready');
  // …the second refused
  await page.route('**/api/config/security', r => r.request().method() === 'POST' ? r.fulfill({ status: 422, json: { detail: { errors: ['invalid IP/CIDR: x'] } } }) : r.continue());
  await page.evaluate(() => app.saveSecurity());
  const half = await page.evaluate(() => document.getElementById('securitySaveFeedback').textContent);
  check(`${locale}: half a security save says which half`, (locale === 'ro' ? /au fost salvate/ : /were saved/).test(half) && /CIDR/.test(half), half);
  await ctx.close();
}
check('no page errors', errors.length === 0, errors);
await browser.close();
console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
