// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* Actions (ADR-0080 B): a page of their own, one menu entry away; the first one is added there, a duration that would not be
 * true is refused in words, the confirmation says what is written, a double tap is one press, a
 * failure says why, a running sequence shows Stop, the order changes by button and by drag, a viewer
 * sees them disabled, nothing runs over at 390 px, in light and dark and in Romanian. The dashboard has
 * none by default, one line for each that is active, and the tiles that ask to be there. The menu fits.
 *
 *   MBG_FX_NAME=mbg-fx-quick tools/e2e/fixture_up.sh cmdui 18192 --writes --login <pass>
 *   MBG_URL=http://127.0.0.1:18192 MBG_USER=admin MBG_PASS=<pass> CHROMIUM_PATH=<chrome> node quick_actions_e2e.mjs
 *
 * Nothing answers in the fixture, so a write fails: an active lease with its time left is shown from
 * a stand-in answer of GET /api/quick-actions (SHOTS=<dir> also saves pictures of every state).
 */
import { chromium } from 'playwright';
import { watchDialogs } from './lib/dialogs.mjs';
import { appReady } from './lib/nav.mjs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18192', SHOTS = process.env.SHOTS;
const results = [];
const check = (name, cond, extra = '') => { results.push({ name, ok: !!cond }); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra && !cond ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
const page = await ctx.newPage();
page.setDefaultTimeout(20000);
let reloading = false;                 // a reload cuts the polls that are on their way: no page error
const errs = []; page.on('console', m => { if (m.type() === 'error' && !(reloading && /Failed to fetch/.test(m.text())) && !/40[1349]|422|50[0-9]/.test(m.text())) errs.push(m.text()); }); page.on('pageerror', e => errs.push(String(e)));
const dlg = await watchDialogs(page);
const URL_ = '/api/quick-actions';
const api = (path, body, method = 'POST') => ctx.request.fetch(BASE + path, { method, data: body ? JSON.stringify(body) : undefined, headers: { 'Content-Type': 'application/json' } });
const list = async () => (await (await api(URL_, null, 'GET')).json()).quick_actions;
const tile = id => page.locator(`#quickActions [data-qa="${id}"]`);
const text = l => l.innerText().catch(() => '');
const shot = async (name, where = page) => { if (SHOTS) await where.screenshot({ path: `${SHOTS}/${name}.png` }); };
async function until(fn, ms = 20000) { const end = Date.now() + ms; while (Date.now() < end) { if (await fn()) return true; await page.waitForTimeout(250); } return false; }
const theme = v => page.evaluate(x => document.documentElement.setAttribute('data-theme', x), v);
const wide = sel => page.evaluate(s => { const e = document.querySelector(s); return e.scrollWidth - e.clientWidth; }, sel);
const four = async name => {
  for (const w of [1360, 390]) {
    await page.setViewportSize({ width: w, height: w === 390 ? 1180 : 900 });
    // a change of theme fades the buttons in: a picture before that shows none
    for (const t of ['dark', 'light']) { await theme(t); await page.waitForTimeout(600); await shot(`${name}-${w}-${t}`); }
  }
  await theme('dark'); await page.setViewportSize({ width: 1360, height: 900 });
};
try {
  check('logged in', (await api('/api/auth/login', { username: process.env.MBG_USER || 'admin', password: process.env.MBG_PASS })).ok());
  for (const a of await list()) { await api(`${URL_}/${a.id}/stop`, {}); await until(async () => (await api(`${URL_}/${a.id}`, null, 'DELETE')).ok(), 8000); }
  await api('/api/sequences', { id: 'qsoak', label: 'Soak', steps: [{ wait_s: 60 }] });
  await page.goto(BASE + '/'); await appReady(page);
  const later = page.locator('button:has-text("Later")'); if (await later.count()) await later.first().click().catch(() => {});

  // ── the first one
  const strip = page.locator('#actionsPage'), dash = page.locator('#quickDash');
  check('with none, the dashboard says nothing', await dash.isHidden());
  await page.locator('#mainNav > .nav-tab[data-page="actions"]').click();
  await page.locator('#actionsFirst').waitFor();
  check('one click away, with its own address', await page.evaluate(() => location.hash) === '#/actions' && /^Actions/.test(await page.title()), await page.title());
  const own = 'button:visible:not(.help-q)';      // the "?" of every page aside
  check('the empty page says what an action is, and has one button', (await strip.locator(own).count()) === 1 && /An action is a button that sends one command/.test(await text(strip)), await text(strip));
  await shot('empty-1360-dark');
  await page.evaluate(() => { document.body.classList.add('role-viewer'); window.app.renderQuick(); });
  check('empty, for one who may not add: who does', await strip.locator(own).count() === 0 && /An administrator adds them/.test(await text(strip)), await text(strip));
  await page.evaluate(() => { document.body.classList.remove('role-viewer'); window.app.renderQuick(); });
  await page.locator('#actionsFirst').click();
  await page.locator('#qe-label').waitFor();
  check('not on the dashboard unless asked', !(await page.isChecked('#qe-dashboard')) && /Show on the dashboard too/.test(await text(page.locator('#quickBody'))));
  check('no target and no value is proposed', (await page.inputValue('#qe-place')) === '' && !(await page.locator('#qe-params input').count()));
  await page.click('#quickSave');
  check('a missing name is said and has the focus', /Name: required/.test(await text(page.locator('#quickFeedback'))) && await page.evaluate(() => document.activeElement.id === 'qe-label'));
  await page.fill('#qe-label', 'No export');
  await page.selectOption('#qe-place', 'g:sunfield/inverters');
  await page.selectOption('#qe-command', 'power_limit');
  check('the value waits for a person, with its bounds', (await page.inputValue('#qep_value')) === '' && /0\.\.100/.test(await text(page.locator('#qe-params'))));
  check('the safe value is said before saving', /safe value: 100 %/.test(await text(page.locator('#qe-dur-hint'))), await text(page.locator('#qe-dur-hint')));
  await page.fill('#qep_value', '0');
  await page.fill('#qe-dur', '30');
  check('one time, not two: the device timer is not asked, and what happens to it is said', !(await page.locator('#qep_revert_s').isVisible())
        && /own return is set with it, one minute later/.test(await text(page.locator('#qe-dur-hint'))), await text(page.locator('#qe-dur-hint')));
  await page.fill('#qe-dur', '');
  check('without a duration the device timer is asked again', await page.locator('#qep_revert_s').isVisible());
  await page.fill('#qe-dur', '30');
  await page.fill('#qe-find', 'slash circle');
  await page.locator('.qe-icon[title="slash-circle"]').click();
  await page.locator('.qe-color.qa-c-amber').click();
  check('the preview follows', await page.locator('#qe-preview .qa-c-amber .bi-slash-circle').count() === 1 && /No export[\s\S]*0 % for 30 min/.test(await text(page.locator('#qe-preview'))), await text(page.locator('#qe-preview')));
  await page.focus('.qe-color input:checked'); await page.keyboard.press('ArrowRight');
  check('colours are chosen by keyboard', await page.locator('#qe-preview .qa-c-orange').count() === 1);
  await page.keyboard.press('ArrowLeft');
  await page.locator('#quickBody').evaluate(e => { e.closest('.modal-content').scrollTop = 0; e.scrollTop = 0; });
  await four('editor');
  await page.setViewportSize({ width: 390, height: 844 });
  check('the editor does not run over at 390 px', await wide('#quickModal .modal-content') <= 0 && await wide('#quickBody') <= 0, [await wide('#quickModal .modal-content'), await wide('#quickBody')]);
  await page.setViewportSize({ width: 1360, height: 900 });
  await page.click('#quickSave');
  check('saved: back on the page, on the new action', await until(async () => await page.locator('#quickModal.active').count() === 0 && await page.evaluate(() => document.activeElement.closest('[data-qa]')?.dataset.qa === 'no-export'), 8000), await text(page.locator('#quickFeedback')));
  const gx = { label: 'Charge now', icon: 'battery-charging', color: 'green', group: 'Battery', target: { device: 'gx', command: 'ess_setpoint', params: { value: 3000 } } };
  check('two times that contradict each other are refused by the API too', /drops the value by itself after 600 s/.test(await (await api(URL_, { label: 'x', duration_s: 1800,
    target: { endpoint: 'sunfield', group: 'inverters', command: 'power_limit', params: { value: 0, revert_s: 600 } } })).text()));
  check('a duration without a safe value is refused', /no safe value/.test(await (await api(URL_, { ...gx, duration_s: 600 })).text()));
  for (const a of [gx, { label: 'Pump at 20 Hz, one hour', icon: 'droplet', color: 'blue', duration_s: 3600, target: { device: 'vfd1', command: 'run_at', params: { value: 20 } } },
    { label: 'Soak', icon: 'water', color: 'violet', target: { sequence: 'qsoak' } }]) check(`saved: ${a.label}`, (await api(URL_, a)).ok());

  // ── the order
  const order = async () => (await list()).map(a => a.id).join();
  await until(async () => await page.locator('#quickActions .qa-tile').count() === 4);
  await page.click('#actionsManage');
  await until(async () => await page.locator('#quickList .qm-row').count() === 4);
  await page.locator('#quickList [data-id="soak"] .qm-btns button').first().click();
  check('moved up by its button', await until(async () => await order() === 'no-export,charge-now,soak,pump-at-20-hz-one-hour', 5000), await order());
  check('the keyboard stays on the row', await page.evaluate(() => document.activeElement.closest('.qm-row')?.dataset.id === 'soak'));
  await page.locator('#quickList [data-id="soak"]').dragTo(page.locator('#quickList [data-id="no-export"]'));
  check('moved to the front by dragging', await until(async () => await order() === 'soak,no-export,charge-now,pump-at-20-hz-one-hour', 5000), await order());
  check('every row has up, down, edit and delete in sight, without the pointer on it', await page.locator('#quickList .qm-btns button:visible').count() === 16
        && await page.locator('#quickList .qm-btns button').evaluateAll(b => b.every(x => x.tabIndex === 0 && x.getAttribute('aria-label') && getComputedStyle(x).opacity > 0.2)));
  await four('list');
  await page.click('#quickModal .modal-close');

  // ── a button that exists becomes a switch, and what it is told by survives an edit (QS-18)
  check('an old button to edit', (await api(URL_, { label: 'Old button', target: { device: 'vfd1', command: 'run_at', params: { value: 20 } } })).ok());
  const oldOne = async () => (await list()).find(a => a.id === 'old-button'), editOld = async () => {
    await until(async () => await page.locator('#quickActions .qa-tile').count() === 5);
    if (!await page.locator('#quickList').isVisible()) await page.click('#actionsManage');
    await page.locator('#quickList [data-id="old-button"] [data-action="quickEdit"]').click();
    await page.locator('#qe-label').waitFor(); };
  await editOld();
  await page.locator('.qe-kind input[value="switch"]').check();
  await page.locator('#qeo_value').fill('0');
  await page.locator('#qe-field').waitFor();
  await page.click('#quickSave');
  check('a button that exists is saved as a switch', await until(async () => (await oldOne()).type === 'switch', 5000), await text(page.locator('#quickFeedback')));
  // the equipment of this fixture does not answer: one reading is given to the list
  const reading = 'output_frequency';
  await page.route('**/api/values?device=vfd1', r => r.fulfill({ json: { values: { [reading]: { name: reading, label: 'Output frequency', value: 0 } } } }));
  await editOld();
  await page.locator('#qe-field').waitFor();
  await page.selectOption('#qe-field', reading);
  await page.fill('#qe-on', '20');
  await page.click('#quickSave');
  check('a reading is chosen for it', await until(async () => (await oldOne()).reads?.field === reading, 5000), await text(page.locator('#quickFeedback')));
  await editOld();
  await page.locator('#qe-on').waitFor();
  check('edited again, its reading is still there', await page.inputValue('#qe-field') === reading && await page.inputValue('#qe-on') === '20');
  check('the pause of rules is off unless asked', !(await page.isChecked('#qe-hold')) && await page.locator('#qe-hold-box').isHidden());
  await page.check('#qe-hold');
  await page.fill('#qe-hold-n', '30');
  await page.click('#quickSave');
  check('a pause out of range is said in words', /from 1 minute to 24 hours/.test(await text(page.locator('#quickFeedback'))), await text(page.locator('#quickFeedback')));
  await page.selectOption('#qe-hold-per', '60');
  await page.fill('#qe-label', 'Old switch');
  await page.click('#quickSave');
  check('a new name keeps the reading', await until(async () => { const a = await oldOne(); return a.label === 'Old switch' && a.reads?.field === reading && a.reads.on === 20; }, 5000), await text(page.locator('#quickFeedback')));
  await page.click('#quickModal .modal-close');
  check('…with its pause of rules', (await oldOne()).pause_s === 1800, await oldOne());
  // what the tile says while the rules wait, and the way to end that
  const heldRow = { ...await oldOne(), problem: null, switch: { on: true, why: null }, holding: { rules: ['comfort'], until: 0, remaining_s: 1500 } };
  let resumed = 0;
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: [heldRow] } }) : r.continue()));
  await page.route('**/api/quick-actions/old-button/stop', r => { resumed++; return r.fulfill({ json: { status: 'resumed' } }); });
  const heldTile = page.locator('#quickActions [data-qa="old-button"]');
  check('the tile says which rules wait and how long', await until(async () => /On\. Rules paused for 2[45] min more: comfort/.test(await text(heldTile)), 8000), await text(heldTile));
  await four('held');
  await heldTile.locator('[data-key="resume"]').click();
  check('the rules can be resumed at once', await until(async () => resumed === 1, 3000));
  await page.unroute('**/api/quick-actions/old-button/stop');
  await page.unroute('**/api/quick-actions');
  await page.unroute('**/api/values?device=vfd1');
  await api(URL_ + '/old-button', null, 'DELETE');
  await until(async () => await page.locator('#quickActions .qa-tile').count() === 4);

  // ── the address is kept, the menu fits
  reloading = true; await page.reload(); await appReady(page); reloading = false;
  check('a reload stays on the page', await until(async () => await page.locator('#actionsPage.active .qa-tile').count() === 4));
  // every entry of the row, in the state it has at that width
  const menuFits = () => page.evaluate(() => {
    const folded = !!document.getElementById('navDisclosure').offsetParent;
    if (folded && document.getElementById('navDisclosure').getAttribute('aria-expanded') !== 'true') document.getElementById('navDisclosure').click();
    const on = [...document.querySelectorAll('.nav-disclosure, #mainNav .nav-tab')].filter(e => e.offsetParent).map(e => ({ e, r: e.getBoundingClientRect() }));
    const bad = on.filter(({ e, r }) => r.left < 0 || r.right > innerWidth || e.scrollWidth > e.clientWidth + 1 || r.height > 48).map(({ e, r }) => [e.dataset.page || e.id, Math.round(r.left), Math.round(r.right), Math.round(r.height)]);
    const seen = on.some(({ e }) => e.dataset.page === 'actions');
    if (folded) document.getElementById('navDisclosure').click();
    return { bad, seen, over: document.documentElement.scrollWidth - innerWidth };
  });
  const menu = async lang => { for (const w of [1440, 1280, 1024, 820, 390]) {
    await page.setViewportSize({ width: w, height: 844 }); await page.waitForTimeout(250);
    const m = await menuFits();
    check(`the menu fits at ${w} px, ${lang}`, m.seen && !m.bad.length && m.over <= 0, m);
  } await page.setViewportSize({ width: 1360, height: 900 }); };
  await menu('en');

  // ── a press
  await until(async () => await page.locator('#quickActions .qa-tile').count() === 4);
  dlg.answer = false;
  await tile('no-export').locator('.qa-go').click();
  await until(async () => dlg.seen.length > 0);
  const said = (dlg.seen[0]?.details || []).join('\n');
  check('it says what is written, for how long and what comes after', /Writes Active power limit to .*unit 1.*: Limit 0 %/.test(said) && /For 30 min\. Then the gateway writes the safe value: 100 %/.test(said), said);
  check('it says that an outside controller cannot be seen', /outside controller/.test(said));
  check('it says that the end writes over another controller', /writes it even if another controller wrote directly to the device/.test(said), said);
  check('cancelled: nothing ran', !(await list()).find(a => a.id === 'no-export').last);
  // changed while the question was open: what was confirmed is not what it does now
  dlg.answer = true;
  await page.route('**/api/quick-actions/no-export', async r => { const a = await r.fetch(); await r.fulfill({ json: { ...await a.json(), version: 'as-it-was' } }); });
  await tile('no-export').locator('.qa-go').click();
  check('an action changed after the question is not sent, and it is said', await until(async () => /changed meanwhile: nothing was sent/.test(await text(page.locator('#toast-container'))), 10000), await text(page.locator('#toast-container')));
  check('and it is no failure of the action', (await list()).find(a => a.id === 'no-export').state === 'idle');
  await page.unroute('**/api/quick-actions/no-export');
  let runs = 0; page.on('request', r => { if (/\/run$/.test(r.url())) runs++; });
  dlg.answer = true;
  const slow = async r => { await new Promise(x => setTimeout(x, 1200)); await r.continue(); };
  await page.route('**/api/quick-actions/*/run', slow);
  await tile('no-export').locator('.qa-go').evaluate(b => { b.click(); b.click(); });
  check('while it is sent, the tile says so and takes no other press', await until(async () => /Sending/.test(await text(tile('no-export'))) && await tile('no-export').locator('.qa-go').isDisabled(), 5000));
  await shot('sending-1360-dark');
  check('the failure stays on the tile, with its reason', await until(async () => /Failed: the device does not answer \(2 of 2 devices\)/.test(await text(tile('no-export'))), 60000), await text(tile('no-export')));
  check('two taps were one press', runs === 1, runs);
  check('and is announced', /No export: Failed/.test(await page.locator('#quickLive').textContent()));
  await page.unroute('**/api/quick-actions/*/run');
  dlg.answer = false; dlg.seen.length = 0;
  await tile('no-export').locator('.qa-go').click();
  await until(async () => dlg.seen.length > 0);
  check('the next question has the technical text', /Technical text: 2 of 2 units: the device did not answer the pre-write read/.test((dlg.seen[0]?.details || []).join()), dlg.seen[0]?.details);
  dlg.answer = true;
  await tile('soak').locator('.qa-go').click();
  check('a running sequence is active, with Stop', await until(async () => /Running, step 1 of 1/.test(await text(tile('soak'))) && await tile('soak').locator('.qa-stop').count() === 1), await text(tile('soak')));
  await tile('soak').locator('.qa-stop').click();
  check('stopped', await until(async () => (await list()).find(a => a.id === 'soak').state === 'idle' && await tile('soak').locator('.qa-stop').count() === 0));

  // ── a lease with its time left, and one that went away: a stand-in answer
  const real = await list();
  const fake = real.map(a => (a.id === 'charge-now' ? { ...a, lease_s: 3600, state: 'active', active: { remaining_s: 3541, units: ['gx'], returning: false } }
    : a.id === 'pump-at-20-hz-one-hour' ? { ...a, problem: { code: 'command_off', text: 'x', name: 'run_at', device: 'vfd1' } } : a));
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: fake } }) : r.continue()));
  check('active, with the time left and Stop', await until(async () => /Active, 59 min left/.test(await text(tile('charge-now'))) && await tile('charge-now').locator('.qa-stop').isVisible()), await text(tile('charge-now')));
  check('one whose command is off is disabled and says why', /run_at is not enabled on vfd1/.test(await text(tile('pump-at-20-hz-one-hour'))) && await tile('pump-at-20-hz-one-hour').locator('.qa-go').isDisabled());
  await four('page');
  await page.setViewportSize({ width: 390, height: 844 }); await page.waitForTimeout(200);
  const box = await Promise.all(['soak', 'no-export'].map(i => tile(i).boundingBox()));
  check('two columns at 390 px, nothing runs over', Math.abs(box[0].y - box[1].y) < 2 && box[1].x > box[0].x + 100 && await wide('#quickActions') <= 0 && await wide('html') <= 0, box);
  await page.setViewportSize({ width: 1360, height: 900 });
  await page.evaluate(() => { document.body.classList.add('role-viewer'); window.app.renderQuick(); });
  check('a viewer sees them disabled, with why', await page.locator('#quickActions button:not([disabled])').count() === 0
        && await page.locator('#actionsManage, #actionsAdd').evaluateAll(b => b.every(x => x.hidden)) && /can only look/.test(await text(strip)));

  // ── the dashboard: nothing but what is active, unless an action asks to be there
  const go = async where => { await page.evaluate(h => { location.hash = h; }, '#/' + where); await page.waitForTimeout(400); };
  await page.evaluate(() => { document.body.classList.remove('role-viewer'); });
  await go('dashboard');
  check('the dashboard has one line for the active one, with the time left and Stop, and no tiles', await until(async () => await dash.locator('.qa-now').count() === 1 && /Charge now[\s\S]*Active, 5\d min left[\s\S]*Stop/.test(await text(dash)))
        && await dash.locator('.qa-tile').count() === 0, await text(dash));
  check('its name leads to the page', await dash.locator('.qa-now a').getAttribute('href') === '#/actions');
  await four('dash');
  await page.setViewportSize({ width: 390, height: 844 });
  check('and it fits a phone', await wide('#quickDash') <= 0 && await wide('html') <= 0);
  await page.setViewportSize({ width: 1360, height: 900 });
  let stops = 0;
  await page.route('**/api/quick-actions/charge-now/stop', r => { stops++; return r.fulfill({ json: { status: 'done' } }); });
  const ending = fake.map(a => (a.id === 'charge-now' ? { ...a, active: { ...a.active, returning: true } } : a.id === 'soak' ? { ...a, dashboard: true } : a));
  await page.unroute('**/api/quick-actions');
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: ending } }) : r.continue()));
  await dash.locator('.qa-stop').click();
  check('Stop works from there', await until(async () => stops === 1));
  check('an end that is not confirmed stays said', await until(async () => /Charge now[\s\S]*safe value is not confirmed yet/.test(await text(dash))), await text(dash));
  check('one that asks to be there has its tile', await until(async () => await dash.locator('.qa-tile').count() === 1 && await dash.locator('[data-qa="soak"]').count() === 1));
  await page.unroute('**/api/quick-actions');
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: ending.map(a => (a.id === 'charge-now' ? { ...a, dashboard: true } : a)) } }) : r.continue()));
  await page.waitForTimeout(6000);
  check('one that is active and asks to be there is there once: its line', await dash.locator('.qa-now').count() === 1 && await dash.locator('.qa-tile').count() === 1 && (await text(dash)).split('Charge now').length === 2, await text(dash));
  await page.evaluate(() => { document.body.classList.add('role-viewer'); window.app.renderQuick(); });
  check('a viewer sees the line, without Stop', await dash.locator('.qa-now').count() === 1 && await dash.locator('.qa-stop').count() === 0);
  await page.evaluate(() => { document.body.classList.remove('role-viewer'); });
  await page.unroute('**/api/quick-actions/charge-now/stop');
  await page.unroute('**/api/quick-actions');
  check('none active: the dashboard is quiet again', await until(async () => await dash.isHidden()), await text(dash));
  await go('actions');
  const [one, two] = real.find(a => a.id === 'no-export').last.units.map(u => u.device);
  const part = real.map(a => (a.id !== 'no-export' ? a : { ...a, state: 'active', active: { remaining_s: 1741, units: [two], returning: false }, last: { status: 'taken_over', taken: [one], at: 1 } }));
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: part } }) : r.continue()));
  check('a unit that was taken over is named', await until(async () => /Active, 29 min left\. Ended early on \S/.test(await text(tile('no-export')))), await text(tile('no-export')));
  await shot('taken-1360-dark', tile('no-export'));
  await page.unroute('**/api/quick-actions');

  // ── Romanian
  await page.evaluate(() => localStorage.setItem('mbg-lang', 'ro'));
  reloading = true; await page.reload(); await appReady(page); reloading = false;
  await until(async () => await page.locator('#quickActions .qa-tile').count() === 4);
  const ro = await text(strip);
  check('in Romanian', /Acțiuni/.test(ro) && /Administrează/.test(ro) && /Nu a reușit: dispozitivul nu răspunde \(2 din 2 dispozitive\)/.test(ro) && !/did not/.test(ro) && !/qa\./.test(ro), ro);
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: fake } }) : r.continue()));
  await until(async () => /Activă, mai sunt 59 min/.test(await text(tile('charge-now'))));
  await four('page-ro');
  // the labels of a template that have a translation are said in it, in the question too
  await page.unroute('**/api/quick-actions');
  dlg.answer = false; dlg.seen.length = 0;
  await tile('pump-at-20-hz-one-hour').locator('.qa-go').click();
  await until(async () => dlg.seen.length > 0);
  const roSaid = (dlg.seen[0]?.details || []).join('\n');
  check('the question is in Romanian, the labels of the drive too', roSaid.length > 0 && !/Run forward|Frequency|\bstop\b/.test(roSaid), roSaid);
  dlg.answer = true;
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: fake } }) : r.continue()));
  await menu('ro');
  for (const [w, id, what] of [[1360, 'charge-now', 'active'], [1360, 'no-export', 'failed'], [390, 'charge-now', 'active'], [390, 'no-export', 'failed']]) {
    await page.setViewportSize({ width: w, height: 1180 }); await page.waitForTimeout(400); await shot(`${what}-ro-${w}`, tile(id));
  }
  await go('dashboard');
  await until(async () => await dash.locator('.qa-now').count() === 1);
  await four('dash-ro');
  await page.unroute('**/api/quick-actions');
  await page.route('**/api/quick-actions', r => (r.request().method() === 'GET' ? r.fulfill({ json: { quick_actions: [] } }) : r.continue()));
  await go('actions');
  await until(async () => /Încă nu există acțiuni/.test(await text(strip)));
  await four('empty-ro');
  await page.unroute('**/api/quick-actions');
  await until(async () => await page.locator('#quickActions .qa-tile').count() === 4);
  await page.click('#actionsManage');
  await four('list-ro');
  await page.locator('#quickList [data-id="no-export"] [data-key="edit"]').click();
  await page.locator('#qe-label').waitFor();
  await four('editor-ro');
  await page.click('#quickBack');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#quickList [data-id="soak"] [data-key="del"]').click();
  check('deleted after a question', await until(async () => !(await list()).some(a => a.id === 'soak'), 6000));
  await page.evaluate(() => localStorage.setItem('mbg-lang', 'en'));
  check('no page errors', errs.length === 0, errs.slice(0, 3));
} catch (e) { check('script ran to the end', false, String(e).slice(0, 600)); await shot('crash'); }
finally {
  for (const a of await list().catch(() => [])) await api(`${URL_}/${a.id}`, null, 'DELETE');
  await api('/api/sequences/qsoak', null, 'DELETE');
  await browser.close(); const f = results.filter(r => !r.ok).length; console.log(`\n${results.length - f}/${results.length} passed`); process.exit(f ? 1 : 0);
}
