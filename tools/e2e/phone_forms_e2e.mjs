// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The edit forms on a phone, by finger: the numbers of a rule's steps can be read, a dialog's
 * buttons stay in it with a long refusal beside them, a refusal stays until something is changed,
 * a number that is emptied is not called "updated", a reload asks about what was typed.
 *
 *   tools/e2e/fixture_up.sh safety 18087 --login pw
 *   MBG_URL=http://127.0.0.1:18087 MBG_PASS=pw node tools/e2e/phone_forms_e2e.mjs
 */
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087', SHOTS = process.env.SHOTS;
const results = [];
const check = (name, cond, extra = '') => {
  results.push(!!cond);
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra !== '' ? ' — ' + extra : ''}`);
};
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  await page.goto(BASE + '/');
  // ── what a home screen asks for, before anyone logs in (MF-20)
  const got = await page.evaluate(async () => {
    const at = async (sel, a) => { const l = document.querySelector(sel); if (!l) return null; const r = await fetch(l[a], { credentials: 'omit' }); return { status: r.status, type: (r.headers.get('content-type') || '').split(';')[0], text: a === 'href' && /manifest/.test(l.rel) ? await r.text() : '' }; };
    const m = await at('link[rel="manifest"]', 'href'), icon = await at('link[rel="apple-touch-icon"]', 'href');
    let json = null; try { json = JSON.parse(m.text); } catch { /* not a manifest */ }
    const icons = await Promise.all((json?.icons || []).map(async i => { const r = await fetch(i.src, { credentials: 'omit' }); const b = await createImageBitmap(await r.blob()); return `${b.width}x${b.height}` === i.sizes && r.headers.get('content-type') === i.type; }));
    return { m: m && [m.status, m.type], icon: icon && [icon.status, icon.type], name: json?.name, icons, theme: [...document.querySelectorAll('meta[name="theme-color"]')].map(x => x.media) };
  });
  check('a home screen gets a name and icons without a login', got.m?.join() === '200,application/manifest+json' && got.icon?.join() === '200,image/png' && !!got.name && got.icons.length >= 2 && got.icons.every(Boolean), JSON.stringify(got));
  check('the colour of the phone bar, light and dark', got.theme.length === 2 && /light/.test(got.theme[0]) && /dark/.test(got.theme[1]));
  if (process.env.MBG_PASS) {
    await page.waitForSelector('#loginUser', { state: 'visible' });
    await page.fill('#loginUser', process.env.MBG_USER || 'admin');
    await page.fill('#loginPass', process.env.MBG_PASS);
    await page.click('#loginBtn');
    await page.waitForSelector('#loginOverlay', { state: 'hidden' });
  }
  await appReady(page);
  await page.waitForTimeout(1200);
  const later = page.locator('button:has-text("Later")');
  if (await later.count()) await later.first().click().catch(() => {});
  const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${n}.png` }); };
  const inside = sel => page.evaluate(s => {
    const box = document.querySelector(s + ' .modal-content').getBoundingClientRect();
    return [...document.querySelectorAll(s + ' .modal-footer button')].filter(b => b.offsetParent).every(b => { const r = b.getBoundingClientRect(); return r.left >= box.left - 1 && r.right <= box.right + 1 && r.bottom <= innerHeight + 1; });
  }, sel);

  // ── the steps of a rule
  await page.evaluate(() => window.app.openRuleModal(''));
  await page.waitForSelector('#ruleModal.active #rlKind');
  await page.selectOption('#rlKind', 'steps');
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    const w = await page.$$eval('#rlSteps [data-st]:not([type=checkbox])', l => l.map(e => Math.round(e.clientWidth - parseFloat(getComputedStyle(e).paddingLeft) - parseFloat(getComputedStyle(e).paddingRight))));
    check(`${width}: the numbers of a step can be read`, w.length === 3 && w.every(x => x >= 70), w.join(', '));
    const names = await page.$$eval('#rlSteps tbody tr:first-child td[data-l]', l => l.map(e => getComputedStyle(e, '::before').content));
    check(`${width}: each under its own name`, names.length === 4 && names.every(x => x.length > 3), names.join(' '));
  }
  await page.locator('#rlSteps').scrollIntoViewIfNeeded();
  await shot('steps');
  await page.selectOption('#rlKind', 'schedule');
  const sched = await page.$$eval('#rlSched [data-sc]:not([type=checkbox])', l => l.map(e => e.clientWidth));
  check('the rows of a schedule too', sched.length && sched.every(x => x >= 90), sched.join(', '));
  const tiny = await page.$$eval('#ruleModal input:not([type=checkbox]), #ruleModal select, #ruleModal textarea', l => l.filter(e => parseFloat(getComputedStyle(e).fontSize) < 16).map(e => `${e.id}.${e.className} ${getComputedStyle(e).fontSize}`));
  check('no field makes Safari zoom in', !tiny.length, tiny.join(', '));
  await page.evaluate(() => { document.getElementById('ruleFeedback').textContent = 'steps[0].at: must be a number · steps[0].value: must be a number · target: choose a device and a command'; });
  check('a long refusal pushes no button out', await inside('#ruleModal'));
  await shot('refused');
  await page.evaluate(() => { document.getElementById('ruleFeedback').textContent = ''; });
  await page.setViewportSize({ width: 844, height: 390 });
  const share = await page.evaluate(() => { const c = document.querySelector('#ruleModal .modal-content'); return (c.getBoundingClientRect().height - c.querySelector('.modal-header').offsetHeight - c.querySelector('.modal-footer').offsetHeight) / innerHeight; });
  check('on its side: most of the height is the form', share > 0.6, share.toFixed(2));
  await page.setViewportSize({ width: 390, height: 844 });

  // ── a reload asks about what was typed
  await page.fill('#rlLabel', 'typed');
  let asked = 0;
  page.once('dialog', d => { asked++; d.dismiss(); });
  await page.evaluate(() => { setTimeout(() => location.reload(), 0); });
  await page.waitForTimeout(1500);
  check('a reload asks, and what was typed is there', asked === 1 && await page.inputValue('#rlLabel') === 'typed', asked);
  await page.evaluate(() => window.app.closeModal('ruleModal'));

  // ── a virtual meter
  let sent = 0;
  await page.route('**/api/virtual-meters/tpl', r => { sent++; return r.fulfill({ status: 422, json: { detail: 'port 1502 is taken by another meter' } }); });
  await page.evaluate(() => {
    window.app._vmInsts = { tpl: { name: 'Meter', port: 1502, unit_id: 1, stale_after_s: 15, update_interval_s: 1, on_stale: 'legacy', device: '' } };
    window.app._vmPortRange = { start: 1502, end: 1512 };
    window.app.openEditInstance('tpl');
  });
  await page.waitForSelector('#vmEditInstanceModal.active');
  const save = page.locator('#vmEditInstanceModal [data-action="saveEditInstance"]'), said = page.locator('#vmEditInstanceModal .modal-said');
  await page.fill('#vmEditPort', '');
  await save.click();
  check('an emptied number is refused by its name', sent === 0 && /Port: it cannot be empty \(it was 1502\)/.test(await said.textContent()), await said.textContent());
  check('…and the field has the keyboard', await page.evaluate(() => document.activeElement.id === 'vmEditPort'));
  await page.fill('#vmEditPort', '1502');
  check('the refusal goes when it is changed', await said.count() === 0);
  await save.click();
  await said.waitFor();
  await page.waitForTimeout(5500);
  check('what the gateway refused is still there after the notice', sent === 1 && /taken by another meter/.test(await said.textContent()) && await inside('#vmEditInstanceModal'));
  await page.evaluate(() => window.app.showToast('success', 'x', 'y'));
  check('…and gone when it went well', await said.count() === 0);
  await page.fill('#vmEditPort', '1503');
  await page.evaluate(() => window.app.showToast('error', 'elsewhere', 'not about this window'));
  check('what another page was told is not written in it', await said.count() === 0);
  await shot('vm-refused');
  await page.evaluate(() => window.app.closeModal('vmEditInstanceModal'));

  // ── the dashboard's list
  await page.evaluate(() => {
    const row = n => `<div class="customize-item"><i class="bi bi-grip-vertical customize-drag-handle"></i><input type="checkbox"><div class="customize-item-info"><div class="customize-item-label">${n}</div></div><div class="customize-item-controls"><select class="customize-select"><option>Value</option></select><button class="customize-size-toggle">Wide</button><button class="btn-action customize-move">up</button><button class="btn-action customize-move">down</button></div></div>`;
    window.app.openModal('customizeDashModal');
    document.getElementById('customizeList').innerHTML = row('Voltage between phase one and the neutral');
  });
  const c = await page.evaluate(() => { const l = document.querySelector('.customize-item').getBoundingClientRect(); return { label: document.querySelector('.customize-item-label').getBoundingClientRect().width, cut: [...document.querySelectorAll('.customize-item button')].some(b => b.getBoundingClientRect().right > l.right) }; });
  check('a row to customise: its name has room and its arrows are whole', c.label > 180 && !c.cut, JSON.stringify(c));
  await shot('customize');
} finally { await browser.close(); }
console.log(`${results.filter(Boolean).length}/${results.length} passed`);
process.exit(results.every(Boolean) ? 0 : 1);
