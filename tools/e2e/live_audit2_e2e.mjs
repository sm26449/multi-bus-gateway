// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* What the second live audit of the interface found (2026-12): a command's answer
 * and the value typed wiped by the redraw (M1), a drive's 42 Hz painted as a mains
 * fault (M4), a card with its old label (M5), a double click saved twice (M7),
 * hidden buttons in sight (M8), an empty installation with nowhere to go (M9), a
 * badge that seemed dead (M13), "abc" answered in green (M14), a site attribute
 * dropped without a word (M15), and the small ones that can be held here.
 *
 *   MBG_FX_NAME=a tools/e2e/fixture_up.sh qa 18087 --writes
 *   MBG_FX_NAME=b tools/e2e/fixture_up.sh cmdui 18088 --writes
 *   MBG_URL=http://127.0.0.1:18087 CMD_URL=http://127.0.0.1:18088 CHROMIUM_PATH=<chrome> node live_audit2_e2e.mjs
 */
import { chromium } from 'playwright';
import { appReady, openPage } from './lib/nav.mjs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087';
const CMD = process.env.CMD_URL || 'http://127.0.0.1:18088';
const SHOTS = process.env.SHOTS || '';
const ONLY = (process.env.ONLY || '').split(',').filter(Boolean);
const results = [];
const check = (n, c, e = '') => { results.push(!!c); console.log(`${c ? 'PASS' : 'FAIL'} ${n}${e !== '' ? ' — ' + JSON.stringify(e) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

// a gateway writes only for a login or a key: this one answers as if it had one
// (the command itself never leaves the page)
const credential = page => page.route(/\/api\/status$/, async r => {
  const res = await r.fetch(), s = await res.json();
  await r.fulfill({ response: res, json: { ...s, writes: { ...(s.writes || {}), enabled: true, credential: true } } });
});

async function part(name, url, fn, before = null) {
  if (ONLY.length && !ONLY.includes(name)) return;
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'en-GB' });
  const page = await ctx.newPage();
  page.setDefaultTimeout(12000);
  page.on('pageerror', e => check(`${name}: no script error`, false, String(e).slice(0, 200)));
  try {
    if (before) await before(page);
    await page.goto(url);
    if (name !== 'l1-login') await appReady(page);      // no menus behind the sign-in page
    await fn(page);
  } catch (e) { check(`${name}: ran to its end`, false, String(e).slice(0, 300)); }
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` }).catch(() => {});
  await ctx.close();
}
const device = async (page, id) => { await page.waitForFunction(i => window.app._devDetail?.id === i, id); await page.waitForTimeout(700); };
const menu = async (page, words) => {
  await page.locator('#ddvActions').click();
  await page.locator('.mbg-menu:not([hidden]) [role="menuitem"]', { hasText: words }).first().click();
  await page.locator('#ddvEditBar').waitFor();
};

await part('m1-command', CMD + '/#/devices/vfd1', async page => {
  await device(page, 'vfd1');
  const cmd = await page.evaluate(async () => {
    const d = await (await fetch('/api/devices/vfd1/commands')).json();
    const c = d.commands.find(x => Object.values(x.params || {}).some(p => p.allowed)) || d.commands.find(x => Object.keys(x.params || {}).length);
    await window.DeviceStore.devWrite('vfd1', 'PUT', `/api/devices/vfd1/commands/${c.name}/enabled`, { enabled: true });
    return { name: c.name, param: Object.keys(c.params)[0], allowed: Object.values(c.params)[0].allowed };
  });
  await page.reload();
  await appReady(page);
  await device(page, 'vfd1');
  // an answer that is not the account's: the device's own refusal
  await page.route(`**/api/devices/vfd1/commands/${cmd.name}`, r => (r.request().method() === 'POST'
    ? r.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ status: 'refused', reason: 'guard: the drive listens to its keypad', detail: { status: 'refused', reason: 'guard: the drive listens to its keypad' } }) }) : r.continue()));
  await page.evaluate(() => window.app._switchDeviceTab('commands'));
  const card = page.locator(`.cmd-card[data-cmd="${cmd.name}"]`);
  await card.waitFor();
  const inp = page.locator(`#dcmd_${cmd.name}_${cmd.param}`);
  const v = cmd.allowed ? String(cmd.allowed[1]) : '7';
  if (cmd.allowed) await inp.selectOption(v); else await inp.fill(v);
  await card.locator('.cmd-run').click();
  await page.waitForTimeout(600);
  const go = page.locator('.modal.active .modal-footer .btn-primary, .modal.active .modal-footer .btn-danger').last();
  if (await go.count()) await go.click();
  await page.waitForTimeout(2500);
  check('M1 the reason of a refused command stays on its card', /listens to its keypad/.test(await card.innerText()), (await card.locator('.cmd-out').innerText()).slice(0, 200));
  check('M1 the value typed stays', await inp.inputValue() === v, await inp.inputValue());
}, credential);

await part('m4-frequency', CMD + '/', async page => {
  const s = await page.evaluate(() => {
    const c = (name, unit, thresholds) => window.app.getValueColorClass(42, { name, unit, thresholds });
    return { drive: c('output_frequency', 'Hz'), command: c('frequency_command', 'Hz'), mains: c('frequency', 'Hz'), grid: c('grid_frequency', 'Hz'),
      off: c('frequency', 'Hz', { enabled: false, dangerLow: 49 }), own: c('output_frequency', 'Hz', { enabled: true, dangerLow: 45 }) };
  });
  check('M4 a drive at 42 Hz is normal, the mains at 42 Hz is not', s.drive === 'value-normal' && s.command === 'value-normal' && s.mains === 'value-danger' && s.grid === 'value-danger', s);
  check('M4 limits switched off colour nothing; its own limits do', s.off === 'value-normal' && s.own === 'value-danger', s);
  const g = await page.evaluate(() => ({ v: window.app.getGaugeRange({ name: 'voltage_l1_n', unit: 'V' }, 230), w: window.app.getGaugeRange({ name: 'x', unit: 'W' }, 3400), p: window.app.getGaugeRange({ name: 'soc', unit: '%' }, 55) }));
  check('L7 a gauge\'s scale holds its value', g.v.min > 100 && g.v.max < 300 && g.w.max >= 3400 && g.p.min === 0 && g.p.max === 100, g);
});

await part('m5-label', BASE + '/', async page => {
  await page.locator('#fleetList, #dashboardPage').getByText('Cabinet meter', { exact: true }).last().click();
  await page.locator('#dashboardGrid .widget-card').first().waitFor();
  const card = page.locator('#dashboardGrid .widget-card').first();
  const key = await card.getAttribute('data-address');
  const label = `Audit ${Date.now() % 10000}`;
  await card.hover();
  await card.locator('.widget-edit-btn').click();
  await page.locator('#editLabel').fill(label);
  const sent = page.waitForRequest(r => r.method() !== 'GET' && /registers/.test(r.url()));
  await page.locator('#registerModal .btn-primary').last().click();
  const body = (await sent).postDataJSON();
  await page.waitForTimeout(1200);
  check('M5 the card has the new label at once', (await page.locator(`#dashboardGrid .widget-card[data-address="${key}"] .widget-label`).innerText()).trim().toLowerCase() === label.toLowerCase());
  const row = (body.registers || body).find(r => r.label === label);
  check('L9 a new label stores no thresholds and no colour nobody chose', !!row && !row.thresholds && !(row.ui_config || {}).color, row && { t: row.thresholds, u: row.ui_config });
});

await part('m7-once', BASE + '/#/devices/em1', async page => {
  await device(page, 'em1');
  const n = await page.evaluate(async () => {
    const app = window.app, was = app.saveRule;
    let calls = 0;
    app.saveRule = async () => { calls++; await new Promise(r => setTimeout(r, 300)); };
    const b = document.createElement('button');
    b.dataset.action = 'saveRule';
    document.body.append(b);
    b.click(); b.click();
    const twice = calls;
    await new Promise(r => setTimeout(r, 500));
    b.click();
    await new Promise(r => setTimeout(r, 400));
    b.remove(); app.saveRule = was;
    const names = ['attrSave', 'saveEnergyFields', 'tokenCreate', 'saveEditInstance', 'saveRule', 'saveSequence', 'saveUserField', 'submitAddInstance'];
    return { twice, after: calls, missing: names.filter(x => !app._ONCE?.test(x) || typeof app[x] !== 'function') };
  });
  check('M7 a double click on a Save sends once; the next one sends again', n.twice === 1 && n.after === 2 && !n.missing.length, n);
});

await part('m8-hidden', BASE + '/#/devices/em1', async page => {
  await device(page, 'em1');
  const seen = async () => page.evaluate(() => [...document.querySelectorAll('[hidden]')].filter(e => getComputedStyle(e).display !== 'none').map(e => e.id || e.className).slice(0, 8));
  check('M8 device page: nothing hidden is in sight', !(await seen()).length, await seen());
  await menu(page, 'Polling').catch(() => {});
  check('M8 an editor with its own Save shows no second one', !(await seen()).length, await seen());
  for (const p of ['alarms', 'config', 'status', 'rules', 'sequences', 'history']) {
    await page.goto(BASE + '/#/' + p);
    await page.waitForTimeout(700);
    const s = await seen();
    check(`M8 ${p}: nothing hidden is in sight`, !s.length, s);
  }
  await page.goto(BASE + '/#/devices');
  await page.waitForTimeout(700);
  const y = await page.evaluate(() => { const d = document.documentElement; return d.scrollHeight - d.clientHeight; });
  check('L33 the page itself does not scroll', y <= 0, y);
});

await part('m8-phone-nav', BASE + '/', async page => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#navDisclosure').click();
  await page.waitForTimeout(400);
  const s = await page.evaluate(() => [...document.querySelectorAll('#mainNav [data-page]')].map(a => [a.dataset.page, a.getBoundingClientRect().height]));
  check('M8 phone: the menu opens with every page in it', s.length > 8 && s.every(x => x[1] >= 40), s);
  await page.locator('#mainNav [data-page="rules"]').click();
  await page.waitForTimeout(500);
  check('M8 phone: a page opens from it', page.url().endsWith('#/rules'), page.url());
});

await part('m9-empty', BASE + '/', async page => {
  await page.waitForTimeout(1500);
  const add = page.locator('#dashboardGrid button', { hasText: 'Add Device' });
  check('M9 an empty installation offers Add Device and Discover', await add.isVisible() && await page.locator('#dashboardGrid button', { hasText: 'Discover' }).isVisible());
  await add.click();
  await page.locator('#addDeviceModal.active').waitFor();
  check('M9 Add Device opens', true);
}, async page => {
  await page.route(/\/api\/devices$/, r => (r.request().method() === 'GET' ? r.fulfill({ json: { devices: [] } }) : r.continue()));
  await page.route('**/api/fleet', r => r.fulfill({ json: { devices: [], total: 0 } }));
  await page.route(/\/api\/registers/, r => r.fulfill({ json: { registers: [], selected: [] } }));
});

await part('m13-usedby', BASE + '/#/devices/em1', async page => {
  await device(page, 'em1');
  await page.setViewportSize({ width: 1440, height: 600 });
  const badge = page.locator('#ddvUsedByBadge');
  await badge.waitFor();
  await badge.click();
  await page.waitForTimeout(700);
  const s = await page.evaluate(() => { const r = document.querySelector('#devUsedBy h3').getBoundingClientRect(), b = document.getElementById('mainContent').getBoundingClientRect(); return { top: r.top, from: b.top, to: b.bottom, y: document.documentElement.scrollTop }; });
  check('M13 "used by" brings its panel in sight', s.top >= s.from && s.top < s.to - 60 && s.y === 0, s);
});

await part('m14-abc', CMD + '/#/devices/vfd1', async page => {
  await device(page, 'vfd1');
  await menu(page, 'Commands');
  const f = page.locator('#deviceDetailView .cb-form [data-cb-field="min_interval_s"]').first();
  await f.waitFor({ state: 'attached' });
  await f.evaluate(e => { for (let d = e.closest('details'); d; d = d.parentElement?.closest('details')) d.open = true; });
  await f.click();
  await page.keyboard.press('Control+A');
  await page.keyboard.type('abc');
  await page.locator('#ddvEditSave').click();
  await page.waitForTimeout(800);
  const bar = await page.locator('#ddvEditFeedback').innerText();
  check('M14 a field that cannot be read is not "nothing to save"', /see the fields/i.test(bar) && !/Nothing to save/.test(bar), bar);
});

await part('m15-site', BASE + '/', async page => {
  await page.evaluate(() => window.app.openSettingsTab('plant'));
  const add = page.locator('.cfg-panel[data-cfgpanel="plant"] [data-action="attrAdd"]');
  await add.waitFor();
  await add.click();
  const inp = page.locator('.cfg-panel[data-cfgpanel="plant"] .attr-editor [data-attr-f]').first();
  await inp.waitFor();
  if (await inp.evaluate(e => e.tagName) === 'SELECT') await inp.selectOption({ index: 1 }); else await inp.fill('12');
  await page.locator('#configSubtabs [data-cfgtab="general"]').click();
  await page.waitForTimeout(500);
  const ask = page.locator('.modal.active');
  check('M15 leaving a site attribute half typed is asked about', await ask.isVisible(), await ask.innerText().catch(() => ''));
  await ask.locator('button', { hasText: 'Stay' }).click();
  check('M15 Stay keeps the tab and what was typed', await inp.isVisible());
  await page.locator('#configSubtabs [data-cfgtab="general"]').click();
  await page.locator('.modal.active button', { hasText: 'Leave' }).click();
  await page.waitForTimeout(500);
  const c = page.locator('#cfgColTemp');
  check('M15 Leave leaves', await c.isVisible());
  check('L24 a colour field shows its colour', await c.evaluate(e => e.clientHeight - parseFloat(getComputedStyle(e).paddingTop) * 2) >= 18);
});

await part('l8-down', BASE + '/#/devices/em1', async page => {
  await device(page, 'em1');
  await page.evaluate(() => window.app.devEditOpen('identity'));
  await page.locator('#devEditModal.active').waitFor();
  await page.waitForTimeout(800);
  await page.route('**/api/devices/em1?dry_run=true', r => r.abort());
  const name = page.locator('#devEditModal.active input[type="text"]:visible').first();
  await name.fill('Typed while it was down');
  await page.waitForTimeout(1200);
  const foot = await page.locator('#devEditModal').innerText();
  check('L8 a gateway that does not answer is said', /The gateway does not answer/.test(foot) && !/problem to fix/.test(foot));
  await page.unroute('**/api/devices/em1?dry_run=true');
  await page.route(/\/api\/devices\/em1$/, r => (r.request().method() === 'GET' ? r.continue() : r.abort()));   // tried, never stored
  const again = page.waitForRequest(r => r.method() === 'PATCH' && /em1/.test(r.url())).catch(() => null);
  await page.locator('#devEditModal button', { hasText: /^\s*Save/ }).click();
  check('L8 Save tries again', !!(await again));
});

await part('l25-back', BASE + '/', async page => {
  await page.route('**/api/config/alerts', r => r.abort());
  await page.evaluate(() => window.app.openSettingsTab('alerts'));
  await page.waitForTimeout(1200);
  const failed = page.locator('.cfg-panel[data-cfgpanel="alerts"] .cfg-load-failed');
  const was = await failed.count();
  await page.unroute('**/api/config/alerts');
  await page.evaluate(() => { window.app.wasDisconnected = true; window.app.ws.close(); });
  await page.waitForTimeout(5000);
  check('L25 settings that could not be read are read again when the gateway is back', was === 1 && await failed.count() === 0, { was, now: await failed.count() });
});

await part('l34-words', BASE + '/#/devices/em1', async page => {
  await device(page, 'em1');
  await page.evaluate(() => window.app.setLanguage('ro'));
  await page.waitForTimeout(800);
  const bar = await page.evaluate(() => document.querySelector('.statusbar, #statusBar, footer')?.innerText || document.getElementById('connectionStatus')?.innerText || '');
  check('L34 the footer changes language too', /conectat/.test(bar) && !/connected/.test(bar), bar.slice(0, 80));
  await page.evaluate(() => window.app.setLanguage('en'));
});

await part('l14-installation', BASE + '/#/devices', async page => {
  await page.setViewportSize({ width: 1440, height: 600 });
  await page.waitForTimeout(1000);
  await page.evaluate(() => { document.getElementById('mainContent').scrollTop = 9999; });
  await page.locator('#devicesList [data-action="openEndpointDetail"]').first().click();
  await page.waitForTimeout(1500);
  check('L14 an installation opens at its top', await page.evaluate(() => location.hash.includes('installation') || !!window.app._endpointDetail) && await page.evaluate(() => document.getElementById('mainContent').scrollTop) === 0, await page.evaluate(() => [location.hash, document.getElementById('mainContent').scrollTop]));
});

await part('l11-legend', BASE + '/#/devices/em1', async page => {
  await device(page, 'em1');
  const s = await page.evaluate(() => {
    const h = document.createElement('div');
    h.innerHTML = '<div class="legend-item"><span class="legend-color" style="background: red"></span></div><div class="color-dot" style="background: red"></div>';
    document.body.append(h);
    const w = [...h.querySelectorAll('.legend-color, .color-dot')].map(e => e.getBoundingClientRect().width);
    h.remove();
    return w;
  });
  check('L11 the legend shows its colours', s.every(w => w >= 8), s);
});

await part('l20-template', BASE + '/', async page => {
  await openPage(page, 'templates');
  await page.waitForTimeout(1000);
  await page.evaluate(() => window.app.openTplEditor(''));
  await page.locator('#devTplModal.active').waitFor();
  if (!await page.locator('#devTplModal input[data-f="name"]').count()) await page.locator('#devTplModal button', { hasText: 'Add measurement' }).click();
  const w = await page.evaluate(() => {
    const t = document.querySelector('#devTplModal .tpl-table'), box = t.closest('.table-container').getBoundingClientRect(), last = t.querySelector('tbody tr td:last-child').getBoundingClientRect();
    return { name: t.querySelector('[data-f="name"]').offsetWidth, label: t.querySelector('[data-f="label"]').offsetWidth, cut: last.right - box.right };
  });
  check('L20 the name is wide enough to read and the row\'s buttons are in sight', w.name >= 160 && w.label >= 140 && w.cut <= 1, w);
});

await part('l1-login', BASE + '/', async page => {
  await page.waitForTimeout(1200);
  const s = await page.evaluate(() => document.getElementById('loginOverlay')?.innerText || '');
  check('L1/L2 the sign-in page speaks the language chosen and says where the first password is', /docker logs/.test(s) && /parola/.test(s), s);
}, async page => {
  await page.addInitScript(() => localStorage.setItem('mbg-lang', 'ro'));
  await page.route('**/api/auth/status', r => r.fulfill({ json: { enabled: true, role: null, modules: [] } }));
});

await browser.close();
const bad = results.filter(x => !x).length;
console.log(`${results.length - bad}/${results.length} passed`);
process.exit(bad ? 1 : 0);
