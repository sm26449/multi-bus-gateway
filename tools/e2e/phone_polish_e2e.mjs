// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* What was left of the forms on a phone (MF-9, 10, 19, 21, 23): the tables of registers can be read,
 * Save follows the reader once something changed, what is required is marked and an empty bridge is not
 * sent, a hint opens by finger, a register keeps its own byte order.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/phone_polish_e2e.mjs
 */
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18095', SHOTS = process.env.SHOTS;
const results = [];
const check = (name, cond, extra = '') => { results.push(!!cond); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra !== '' ? ' — ' + extra : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  await ctx.addInitScript(() => localStorage.setItem('mbg-lang', 'en'));
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  const errs = [];
  page.on('pageerror', e => errs.push(String(e)));
  await page.goto(BASE + '/#/vmeters');
  await appReady(page);
  await page.waitForTimeout(1200);
  const later = page.locator('button:has-text("Later")');
  if (await later.count()) await later.first().click().catch(() => {});
  const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${n}.png` }); };
  const ready = async sel => { await page.waitForSelector(sel); await page.waitForTimeout(200); };

  // ── the registers of a virtual meter template, one of them with its own byte order
  let sent = null;
  await page.route('**/api/virtual-meters/template/own_order', r => { if (r.request().method() !== 'GET') { sent = r.request().postDataJSON(); return r.fulfill({ json: { status: 'ok' } }); } return r.fulfill({ json: { id: 'own_order', name: 'Own order', byte_order: 'big', in_use: false,
    transport: { port: 1502, unit_id: 1, bind: '0.0.0.0' }, registers: [
      { addr: 0, address: 0, name: 'a', type: 'float', source: 1, scale: 1, order: 'inherit' },
      { addr: 2, address: 2, name: 'b', type: 'float', source: 2, scale: 1, order: 'little' }] } }); });
    await page.evaluate(() => window.app.openTemplateEditor('own_order'));
  await ready('#vmTemplateModal.active #vmRegRows tr');
  const rows = await page.evaluate(() => { const w = document.querySelector('#vmTplBody').getBoundingClientRect();
    return [...document.querySelectorAll('#vmRegRows tr')].map(tr => ({ cut: [...tr.querySelectorAll('input, select, button')].filter(x => x.offsetParent).some(x => { const r = x.getBoundingClientRect(); return r.right > w.right + 1 || r.left < w.left - 1; }),
      names: [...tr.querySelectorAll('td')].filter(td => { const c = getComputedStyle(td, '::before').content; return c && c !== 'none' && c !== 'normal' && c.length > 3; }).length })); });
  check('a register of a virtual meter is seen whole, each field under its name', rows.length === 2 && rows.every(r => !r.cut && r.names >= 7), JSON.stringify(rows));
  check('its own byte order is said', /CDAB/.test(await page.locator('#vmRegRows tr').nth(1).innerText()) && !/byte order/.test(await page.locator('#vmRegRows tr').first().innerText()));
  await page.locator('#vmRegRows').scrollIntoViewIfNeeded();
  await shot('vm-rows');
  for (const id of ['vmfId', 'vmfName', 'vmfPort', 'vmfUnit']) check(`${id} is marked as required`, await page.evaluate(i => document.getElementById(i).getAttribute('aria-required') === 'true' && getComputedStyle(document.querySelector(`label[for="${i}"]`), '::after').content.includes('*'), id));
  await page.locator('#vmTemplateModal .modal-footer .btn-primary').click();
  await page.waitForFunction(() => !document.querySelector('#vmTemplateModal.active'), null, { timeout: 5000 }).catch(() => {});
  check('a save keeps it', sent && sent.registers.length === 2 && sent.registers[1].order === 'little' && !['little'].includes(sent.registers[0].order), JSON.stringify(sent && sent.registers));
  await page.evaluate(() => document.querySelectorAll('.modal.active').forEach(m => window.app.closeModal(m.id)));

  // ── the registers of a device template
  await page.evaluate(async () => { const all = await (await fetch('/api/device-templates')).json(); const l = all.templates || all; await window.app.openTplEditor(l.find(x => (x.registers_count || x.count || 9) > 5).id); }).catch(async e => { check('the device template editor opens', false, e.message); });
  await ready('#devTplModal.active .tpl-table tbody tr');
  const first = await page.evaluate(() => { const td = document.querySelector('#devTplModal .tpl-table tbody tr td'); let box = td; while (box && !(box.scrollWidth > box.clientWidth + 40 && /auto|scroll/.test(getComputedStyle(box).overflowX))) box = box.parentElement;
    if (!box) return { no: 'nothing scrolls' }; box.scrollLeft = 500; td.scrollIntoView({ block: 'center', inline: 'nearest' }); box.scrollLeft = 500; const r = td.getBoundingClientRect(), b = box.getBoundingClientRect(); const e = document.elementFromPoint(r.x + 8, r.y + r.height / 2);
    return { left: Math.round(r.left - b.left), width: Math.round(r.width), seen: !!e && td.contains(e), moved: box.scrollLeft }; });
  check('scrolled sideways, the first column of a device template stays in sight', first.moved > 300 && Math.abs(first.left) <= 2 && first.seen && first.width < 200, JSON.stringify(first));
  await shot('device-tpl');
  await page.evaluate(() => document.querySelectorAll('.modal.active').forEach(m => window.app.closeModal(m.id)));

  // ── Save on the tabs of Settings
  for (const [tab, field] of [['mqtt', '#cfgMqttPrefix, [data-cfgpanel="mqtt"] input[type="text"]'], ['influxdb', '[data-cfgpanel="influxdb"] input[type="text"]'], ['general', '[data-cfgpanel="general"] input[type="number"], [data-cfgpanel="general"] input[type="text"]'], ['alerts', '[data-cfgpanel="alerts"] input[type="number"], [data-cfgpanel="alerts"] input[type="text"]'], ['opcua', '[data-cfgpanel="opcua"] input[type="text"], [data-cfgpanel="opcua"] input[type="number"]']]) {
    await page.goto(`${BASE}/#/config/${tab}`);
    await page.waitForTimeout(900);
    const f = page.locator(field).locator('visible=true').first();
    if (!(await f.count())) { check(`${tab}: a field to type in`, false); continue; }
    const bar = () => page.evaluate(t => { const b = [...document.querySelectorAll(`[data-cfgpanel="${t}"] .cfg-savebar`)].find(x => x.classList.contains('sec-is-dirty')); if (!b) return null;
      const s = b.querySelector('.btn-primary, button'), r = s.getBoundingClientRect(), e = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return { seen: !!e && s.contains(e), said: b.querySelector('.sec-dirty').innerText.trim() }; }, tab);
    check(`${tab}: nothing is said while nothing changed`, !(await bar()));
    await page.evaluate(() => window.app._scrollTo(0));
    await f.scrollIntoViewIfNeeded();
    const was = await f.inputValue(), num = (await f.getAttribute('type')) === 'number';
    await f.fill(num ? String(Number(was || 1) + 1) : was + 'x');
    const b = await bar();
    check(`${tab}: Save is in sight and says there is something to save`, b && b.seen && /Unsaved changes/.test(b.said), JSON.stringify(b));
    await shot('save-' + tab);
    await page.evaluate(() => window.app._cfgDiscard());
    check(`${tab}: given up, it goes`, !(await bar()));
  }

  // ── a bridge with nothing in it
  let posts = 0;
  await page.route(/api\/bridges$/, r => { if (r.request().method() === 'GET') return r.continue(); posts++; return r.fulfill({ status: 422, json: { detail: { errors: ['id: lowercase'] } } }); });
  await page.goto(BASE + '/#/devices');
  await page.waitForTimeout(600);
  await page.evaluate(() => window.app.openBridgeModal(''));
  await ready('#bridgeModal.active #brId');
  await page.locator('#bridgeModal .modal-footer .btn-primary').click();
  await page.waitForTimeout(300);
  const br = await page.evaluate(() => ({ said: document.getElementById('bridgeFeedback').textContent, on: document.activeElement.id, bad: document.querySelectorAll('#bridgeBody [aria-invalid="true"]').length, req: ['brId', 'brHost'].every(i => document.getElementById(i).getAttribute('aria-required') === 'true') }));
  check('an empty bridge is not sent: what is missing is named and marked', posts === 0 && /Id/.test(br.said) && /host/i.test(br.said) && br.bad >= 2 && br.on === 'brId' && br.req, JSON.stringify(br));
  await shot('bridge-empty');
  await page.evaluate(() => window.app.closeModal('bridgeModal'));

  // ── a rule: what its kind needs
  await page.evaluate(() => window.app.openRuleModal(''));
  await ready('#ruleModal.active #rlKind');
  const marked = () => page.evaluate(() => [...document.querySelectorAll('#ruleModal .is-required')].filter(l => l.offsetParent).map(l => l.htmlFor.replace('-pick', '')).sort().join());
  check('…the search field of the target too', await page.getAttribute('#rlTarget-pick', 'aria-required') === 'true');
  const want = { steps: 'rlCommand,rlId,rlKind,rlRelease,rlSignal,rlTarget', condition: 'rlCommand,rlId,rlKind,rlTarget,rlThen,rlWhen', trim: 'rlCommand,rlId,rlKind,rlTarget,rlTrimAbove,rlTrimBelow,rlTrimMax,rlTrimMin,rlTrimSignal,rlTrimStep', schedule: 'rlCommand,rlId,rlKind,rlTarget' };
  for (const [k, v] of Object.entries(want)) { await page.selectOption('#rlKind', k); const m = await marked(); check(`a ${k} rule marks what it needs`, m === v, m); }
  await shot('rule-required');
  await page.evaluate(() => window.app.closeModal('ruleModal'));

  // ── hints, by finger
  await page.evaluate(() => { const s = document.createElement('span'); s.id = 'hint'; s.title = 'What the word means'; s.textContent = 'word'; s.style.cssText = 'position:fixed;left:40px;top:300px;z-index:50';
    const b = document.createElement('button'); b.id = 'iconb'; b.dataset.tip = 'Move up'; b.textContent = '^'; b.style.cssText = 'position:fixed;left:140px;top:300px;width:44px;height:44px;z-index:50'; b.onclick = () => { b.dataset.did = (+b.dataset.did || 0) + 1; }; document.body.append(s, b); });
  await page.tap('#hint');
  const tip = page.locator('.tap-tip');
  check('a tap shows what the mouse hint says', await tip.count() === 1 && await tip.innerText() === 'What the word means' && await tip.evaluate(e => { const r = e.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.top >= 0; }));
  await page.tap('#iconb');
  check('the next tap takes it away and does its work', await tip.count() === 0 && await page.getAttribute('#iconb', 'data-did') === '1');
  const cdp = await ctx.newCDPSession(page);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: 160, y: 320 }] });
  await page.waitForTimeout(700);
  check('a long press on an icon says what it is', await tip.count() === 1 && await tip.innerText() === 'Move up');
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await page.waitForTimeout(200);
  check('…and does not press it', await page.getAttribute('#iconb', 'data-did') === '1');
  await page.evaluate(() => { document.getElementById('hint').remove(); document.getElementById('iconb').remove(); });
  await page.goto(BASE + '/#/devices');
  await page.waitForSelector('[data-dev-menu]');
  const id = await page.evaluate(() => window.app._devices.find(d => !d.component_of).id);
  await page.goto(`${BASE}/#/devices/${id}`);
  await page.waitForSelector('#ddvHeadActions button');
  const words = await page.$$eval('#ddvHeadActions button', l => l.filter(b => b.offsetParent).map(b => b.innerText.trim()));
  check('the buttons of a device say what they do', words.length >= 2 && words.every(w => w.length > 3), words.join(' | '));
  await page.waitForTimeout(500);
  await shot('device-head');
  check('no script error', !errs.length, errs.join(' ; '));
} catch (e) { results.push(false); console.log('FAIL', e.message); }
finally { await browser.close(); }
console.log(`${results.filter(Boolean).length}/${results.length} passed`);
process.exit(results.every(Boolean) ? 0 : 1);
