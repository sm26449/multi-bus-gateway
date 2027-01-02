// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* A rule somebody holds: the way back is the first button, one tap, sent once. A force right after it is set and right
 * after it ends: one value. A quick action once it is over: what the device has; one that will be refused has no Send now.
 * Add Device: what the search finds is right under the field.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/asked_has_e2e.mjs
 * The rules and the quick actions are given by the script: nothing is sent to a device. SHOT=<prefix> also saves pictures.
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok || !extra ? '' : ' — ' + (typeof extra === 'string' ? extra : JSON.stringify(extra))}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [], soon = () => Date.now() / 1000 + 900;
const shot = async (page, name) => { if (process.env.SHOT) await page.screenshot({ path: `${process.env.SHOT}-${name}.png` }); };
const text = async l => (await l.innerText()).replace(/\s+/g, ' ');

async function open({ w = 1440, h = 900, lang = 'en', theme = 'dark', reducedMotion = 'no-preference' }, routes, at) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion, bypassCSP: true });
  await ctx.addInitScript(([l, t]) => { localStorage.setItem('mbg-lang', l); localStorage.setItem('mbg-theme', t); }, [lang, theme]);
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => errors.push(e.message));
  await routes(page);
  await page.goto(BASE + '/#/' + at);
  await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true');
  return page;
}

// the engine as the page sees it: what is asked changes at once, what it decided at the next evaluation
const unit = { state: 'normal', want: { value: 100 }, actual: 100, actual_age_s: 2, forced: null, paused_until: null };
const rule = { id: 'ov', label: 'Voltage limit', kind: 'steps', enabled: true, mode: 'armed', target: { device: 'pv-u1', command: 'power_limit' }, signal: 'x.y', inputs: [], reads: [], rivals: [],
  steps: [{ label: 't', at: 253, value: 80 }], timing: {}, params: {}, release_below: 250, normal: { value: 100 }, turn: null, next_in_s: 2, asks: { command: 'Power limit', param: 'value', label: 'Limit', unit: '%', min: 0, max: 100 } };
const view = () => ({ ...rule, live: { signal: 246, state: unit.state, force_id: unit.forced && String(unit.forced.until), pause_id: unit.paused_until && String(unit.paused_until),
  units: { 'pv-u1': { ...unit, forced_left_s: unit.forced && unit.forced.until - Date.now() / 1000, paused_left_s: unit.paused_until && unit.paused_until - Date.now() / 1000, clamp_left_s: null } } } });
const sent = [];
const tick = () => { rule.turn = null; if (unit.forced) { unit.state = 'forced'; unit.want = unit.forced.params; } else { unit.state = 'normal'; unit.want = { value: 100 }; } };
const ruleRoutes = page => page.route(/\/api\/rules(\/.*)?(\?.*)?$/, async r => {
  const q = r.request(), path = new URL(q.url()).pathname, m = q.method();
  if (m === 'GET') return path === '/api/rules' ? r.fulfill({ json: { rules: [view()] } }) : path.endsWith('/decisions') ? r.fulfill({ json: { decisions: [] } }) : path.endsWith('/now') ? r.fulfill({ json: { values: [], formulas: [] } }) : r.fulfill({ status: 404, json: {} });
  sent.push(m + ' ' + path.split('/').pop());
  await new Promise(f => setTimeout(f, 500));
  if (path.endsWith('/force')) { const b = m === 'POST' ? q.postDataJSON() : null; unit.forced = b && b.seconds ? { params: { value: b.value }, until: soon() } : null; rule.turn = unit.forced ? 'force' : 'end_force'; }
  if (path.endsWith('/override')) unit.paused_until = q.postDataJSON().seconds ? soon() : null;
  setTimeout(tick, 2300);
  await r.fulfill({ json: { status: 'ok', rule: view() } });
});

try {
  let page = await open({}, ruleRoutes, 'rules/ov');
  const box = page.locator('#rulePage'), first = box.locator('.header-actions > button').first();
  await box.locator('.rp-said').waitFor();
  check('nobody holds it: Pause is first', /Pause…/.test(await text(first)));
  await box.locator('[aria-controls="rpMenu"]').click();
  await box.locator('#rpMenu [data-action="openRuleForce"]').click();
  await page.fill('#appDialogFields [data-field="value"]', '40');
  await page.click('#appDialogOk');
  await page.waitForFunction(() => /Forced to/.test(document.querySelector('#rulePage .rp-said')?.textContent || ''));
  let s = await text(box.locator('.rp-panel').first());
  check('just forced: what is asked now, and when it acts', /Forced to 40 %\. The gateway acts on it at its next evaluation, (in \d s|in a moment)\./.test(s) && /Asks for 40 %/.test(s), s);
  await shot(page, 'forced');
  await page.waitForFunction(() => /it asks for 40 %/.test(document.querySelector('#rulePage .rp-said')?.textContent || ''), null, { timeout: 6000 });
  check('once judged, it follows by itself', true);
  check('forced: End the force is first', /End the force/.test(await text(first)));
  sent.length = 0;
  await first.dblclick();
  check('it waits and says so', await first.getAttribute('aria-busy') === 'true');
  await page.waitForFunction(() => /The force has ended/.test(document.querySelector('#rulePage .rp-said')?.textContent || ''));
  s = await text(box.locator('.rp-panel').first());
  check('just ended: one value, sent once', sent.join() === 'DELETE force' && /It asks for 40 % until the next evaluation/.test(s) && !/100 %.*Asks for/.test(s), s + sent.join());
  await page.waitForFunction(() => /^It asks for 100 %/.test(document.querySelector('#rulePage .rp-said')?.textContent || ''), null, { timeout: 6000 });
  check('and it is free again', /Pause…/.test(await text(first)) && await first.getAttribute('aria-busy') === null);

  // the pause, and 0 in its window
  await first.click();
  await page.click('#appDialogOk');
  await page.waitForFunction(() => /End the pause/.test(document.querySelector('#rulePage .header-actions button')?.textContent || ''));
  await box.locator('[aria-controls="rpMenu"]').click();
  await box.locator('#rpMenu [data-action="openRuleOverride"]').click();
  await page.fill('#appDialogFields input', '0');
  await page.click('#appDialogOk');
  await page.waitForFunction(() => /Pause…/.test(document.querySelector('#rulePage .header-actions button')?.textContent || ''));
  check('0 in the pause window still lifts it', unit.paused_until === null);
  await page.context().close();

  // in the list
  for (const o of [{ lang: 'ro', theme: 'light' }, { w: 820, h: 1100 }, { w: 390, h: 844, lang: 'ro', reducedMotion: 'reduce' }]) {
    unit.paused_until = soon(); sent.length = 0;
    page = await open(o, ruleRoutes, 'rules');
    const end = page.locator('#rulesContent .rl-end button'), n = `${o.w || 1440} ${o.lang || 'en'}`;
    await end.waitFor();
    const g = await end.evaluate(e => ({ name: e.getAttribute('aria-label'), h: e.getBoundingClientRect().height, inLink: !!e.closest('a'), side: document.getElementById('mainContent').scrollWidth - document.getElementById('mainContent').clientWidth }));
    check(`${n}: the list has it, beside the link`, (o.lang === 'ro' ? 'Încheie pauza: Voltage limit' : 'End the pause: Voltage limit') === g.name && !g.inLink && g.side <= 0, g);
    await shot(page, 'list-' + n.replace(' ', '-'));
    await end.click();
    await page.waitForFunction(() => !document.querySelector('#rulesContent .rl-end'));
    check(`${n}: one tap`, sent.join() === 'POST override' && unit.paused_until === null && page.url().endsWith('#/rules'), sent.join());
    await page.context().close();
  }

  // forced and paused at once: two ends, a finger wide each
  for (const o of [{ w: 320, h: 568, lang: 'ro' }, { w: 390, h: 844 }]) {
    unit.paused_until = soon(); unit.forced = { params: { value: 40 }, until: soon() }; tick(); sent.length = 0;
    page = await open(o, ruleRoutes, 'rules');
    const ends = page.locator('#rulesContent .rl-end button');
    await ends.nth(1).waitFor();
    const g = await ends.evaluateAll(l => ({ h: l.map(e => e.getBoundingClientRect().height), side: document.getElementById('mainContent').scrollWidth - document.getElementById('mainContent').clientWidth }));
    check(`${o.w} ${o.lang || 'en'}: both ends in the list`, g.h.length === 2 && g.h.every(h => h >= 43) && g.side <= 0, g);
    await shot(page, 'both-' + o.w);
    await ends.first().click();
    await page.waitForFunction(() => document.querySelectorAll('#rulesContent .rl-end button').length === 1);
    check(`${o.w}: the force ended, the pause stands and is named`, sent.join() === 'DELETE force' && (o.lang === 'ro' ? /în pauză până la/ : /paused until/).test(await text(page.locator('#rulesContent'))), sent.join());
    unit.paused_until = null;
    await page.context().close();
  }

  // ── quick actions ──
  const P = v => [{ name: 'value', label: 'Frequency', unit: 'Hz', value: v }], has = (v, o = {}) => ({ device: 'pump', ok: true, why: null, field: 'f', value: v, age_s: 1, plain: true, params: P(v), ...o });
  let a = { id: 'run', label: 'Pump at 20 Hz', kind: 'device', type: 'button', color: 'teal', icon: 'fan', group: '', dashboard: false, confirm: true, duration_s: 600, problem: null, writes: P(20), lease_s: 600, command: 'freq', command_label: 'Frequency', devices: ['Pump'], safe: { value: 0 }, version: 'v',
    state: 'active', sending: false, active: { remaining_s: 500, units: ['pump'], returning: false }, last: { status: 'done', at: Date.now() / 1000 - 90 }, readback: { what: 'active', at: Date.now() / 1000 - 90, units: [has(20)] } };
  let plan = { kind: 'command', pause_rules: false, pause_s: 0, units: [{ device: 'pump', name: 'Pump', command: 'freq', label: 'Frequency', params: P(20), lease_s: 600, safe: { value: 0 }, rules: [{ rule: 'night', layer: 'optimize', pausable: true }], owner: 'night', safety_holder: null }] }, runs = 0;
  const qa = async page => {
    await page.route(u => u.pathname === '/api/quick-actions', r => r.fulfill({ json: { quick_actions: [a] } }));
    await page.route(u => u.pathname === '/api/quick-actions/run', r => r.fulfill({ json: { ...a, plan } }));
    await page.route(u => u.pathname.endsWith('/run/run'), r => { runs++; return r.fulfill({ json: { status: 'done' } }); });
    await page.route(u => u.pathname.endsWith('/run/stop'), async r => { await new Promise(f => setTimeout(f, 500));
      a = { ...a, state: 'idle', active: null, last: { status: 'stopped', at: Date.now() / 1000 }, readback: { what: 'stopped', at: Date.now() / 1000, units: [has(null, { ok: null, why: 'wait' })] } }; await r.fulfill({ json: { status: 'stopped' } }); });
  };
  page = await open({ w: 390, h: 844 }, qa, 'actions');
  await page.evaluate(() => { app._cmdNoCredential = () => ''; app.renderQuick(); });           // as with an account
  const tile = page.locator('#quickActions .qa-tile');
  await tile.waitFor();
  check('running: what the device has', /The device has 20 Hz/.test(await text(tile)), await text(tile));
  await shot(page, 'running');
  await tile.locator('.qa-stop').dblclick();
  await page.waitForFunction(() => /Stopped at/.test(document.querySelector('#quickActions .qa-tile').textContent));
  check('stopped: not "0 Hz" before the device was read', /Stopped at \d.*waiting for the device to be read/.test(await text(tile)) && !/has 0 Hz/.test(await text(tile)), await text(tile));
  a = { ...a, readback: { ...a.readback, units: [has(0)] } };
  await page.waitForFunction(() => /the device has 0 Hz/.test(document.querySelector('#quickActions .qa-tile').textContent), null, { timeout: 9000 });
  check('then what it has', true);
  await shot(page, 'stopped');

  await tile.locator('.qa-go').click();
  const okb = page.locator('#appDialogOk');
  await page.waitForFunction(() => /will be refused/.test(document.getElementById('appDialog').textContent));
  check('it will be refused: no Send now, and why', await okb.isDisabled() && /The rule night controls this now/.test(await text(page.locator('#appDialogErr'))), await text(page.locator('#appDialog')));
  await shot(page, 'refused');
  await page.keyboard.press('Enter');
  await page.waitForTimeout(200);
  if (await page.locator('#appDialog.active').count()) await page.click('#appDialogCancel');
  check('nothing was sent, by Enter either', runs === 0, String(runs));
  plan = { ...plan, pause_rules: true };
  await tile.locator('.qa-go').click();
  await page.waitForFunction(() => document.getElementById('appDialog').classList.contains('active') && !document.getElementById('appDialogOk').disabled);
  check('when it pauses the rule, it can be sent', await page.locator('#appDialogErr').isHidden());
  await page.click('#appDialogCancel');
  await page.context().close();

  // ── Add Device ──
  for (const o of [{}, { w: 390, h: 844, lang: 'ro', theme: 'light' }]) {
    page = await open(o, async () => {}, 'devices');
    const n = `${o.w || 1440} ${o.lang || 'en'}`;
    await page.evaluate(() => app.openAddDevice({}));
    await page.waitForSelector('#adQ');
    const order = () => page.evaluate(() => { const y = s => { const e = document.querySelector(s); return e && e.offsetParent ? e.getBoundingClientRect().top : null; }, dom = (a, b) => !!(document.querySelector(a).compareDocumentPosition(document.querySelector(b)) & 4);
      return { q: y('#adQ'), res: y('#adResults'), chips: y('#adChips'), under: dom('#adQ', '#adResults') && dom('#adResults', '#adChips'), zero: [...document.querySelectorAll('#adChips [role="radio"]')].filter(b => b.offsetParent && b.querySelector('.find-chip-n').textContent === '0').length, focus: document.activeElement.id,
        stops: [...document.querySelectorAll('#adResults [role="option"]')].length }; });
    const was = await order();
    check(`${n}: without a search, as before`, !was.under && was.res > was.chips, was);
    await page.locator('#adQ').pressSequentially('deye', { delay: 30 });
    await page.waitForTimeout(400);
    const g = await order();
    check(`${n}: what is found stands under the field, in every order`, g.under && g.res < g.chips && g.stops > 0 && g.res - g.q < 110, g);
    check(`${n}: no type with nothing in it; the typing goes on`, g.zero === 0 && g.focus === 'adQ', g);
    await shot(page, 'add-' + n.replace(' ', '-'));
    await page.keyboard.press('ArrowDown');
    check(`${n}: the arrow goes to the first model`, await page.evaluate(() => document.activeElement.getAttribute('role') === 'option'));
    await page.fill('#adQ', '');
    await page.waitForTimeout(400);
    const back = await order();
    check(`${n}: emptied, as before`, !back.under && back.res > back.chips && back.stops === was.stops, back);
    await page.context().close();
  }
  check('no error in the page', !errors.length, errors.join(' | '));
} catch (e) { bad++; console.log('FAIL', e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
