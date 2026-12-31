// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* What a live audit of the interface found (2026-12): a menu cut off by its card
 * (H2), a field redrawn under the typing hand (H3), the first device's dashboard
 * empty (H4), an open formula draft the page's Save did not see (M7), rule
 * formulas shown in one line (M9), pages opening half-way down (M10), a phone
 * header with no status (M11).
 *
 *   MBG_FX_NAME=a tools/e2e/fixture_up.sh qa 18087 --writes
 *   MBG_FX_NAME=b tools/e2e/fixture_up.sh cmdui 18088 --writes
 *   MBG_URL=http://127.0.0.1:18087 CMD_URL=http://127.0.0.1:18088 CHROMIUM_PATH=<chrome> node live_audit_e2e.mjs
 */
import { chromium } from 'playwright';
import { appReady, openPage } from './lib/nav.mjs';
import { openRule, ruleAction } from './lib/rules.mjs';
import { openAdd, pickModel, answer } from './lib/add-device.mjs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087';
const CMD = process.env.CMD_URL || 'http://127.0.0.1:18088';
const SHOTS = process.env.SHOTS || '';
const DRAFT = `p1_kw_${Date.now() % 100000}`;
const results = [];
const check = (n, c, e = '') => { results.push(!!c); console.log(`${c ? 'PASS' : 'FAIL'} ${n}${e !== '' ? ' — ' + JSON.stringify(e) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

async function open(url, phone = false) {
  const ctx = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, locale: 'en-GB' }
    : { viewport: { width: 1440, height: 900 }, locale: 'en-GB' });
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => check('no script error', false, String(e).slice(0, 200)));
  await page.goto(url);
  await appReady(page);
  return page;
}
async function part(name, url, phone, fn) {
  let page = null;
  try { page = await open(url, phone); await fn(page); } catch (e) { check(`${name}: ran to its end`, false, String(e).slice(0, 300)); }
  if (SHOTS && page) await page.screenshot({ path: `${SHOTS}/${name}.png` }).catch(() => {});
  await page?.context().close();
}
// every item of the open menu can be reached: painted where it is, in the window
const menuSeen = page => page.evaluate(() => {
  const m = document.querySelector('.mbg-menu:not([hidden])');
  if (!m) return { open: false };
  const bad = [], box = m.getBoundingClientRect();
  if (box.top < 0 || box.bottom > innerHeight + 1) bad.push('the menu leaves the window');
  for (const it of m.querySelectorAll('[role="menuitem"]')) {
    // only the menu itself scrolls: a clipped page has no wheel to bring it back
    const at = it.getBoundingClientRect();
    if (m.scrollHeight > m.clientHeight + 1) m.scrollTop += at.top - m.getBoundingClientRect().top - (m.clientHeight - at.height) / 2;
    const r = it.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (!hit || !it.contains(hit)) bad.push(it.textContent.trim().slice(0, 30));
  }
  return { open: true, n: m.querySelectorAll('[role="menuitem"]').length, bad };
});

for (const phone of [false, true]) {
  await part(`h2-menu${phone ? '-phone' : ''}`, BASE + '/#/devices', phone, async page => {
    const btns = page.locator('#devicesList [aria-haspopup="menu"]');
    await btns.first().waitFor();
    await page.waitForTimeout(800);
    const n = await btns.count();
    for (const i of [0, Math.floor(n / 2), n - 1]) {
      const b = btns.nth(i);
      await b.scrollIntoViewIfNeeded();
      await b.click();
      await page.waitForTimeout(300);
      const s = await menuSeen(page);
      check(`H2 ${phone ? 'phone' : 'desktop'} row ${i + 1}/${n}: every item of the menu is in sight or scrolls in`, s.open && s.n > 5 && !s.bad.length, s);
      if (i === n - 1) {
        if (SHOTS) await page.screenshot({ path: `${SHOTS}/h2-last${phone ? '-phone' : ''}.png` });
        await page.keyboard.press('End');
        check('H2 End: the last item has the focus, in sight', await page.evaluate(() => {
          const a = document.activeElement, r = a.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return a.getAttribute('role') === 'menuitem' && !!hit && a.contains(hit);
        }));
      }
      await page.keyboard.press('Escape');
      check('H2 Escape closes it and the focus is back on its button', await page.evaluate(() => !document.querySelector('.mbg-menu:not([hidden])')
        && document.activeElement?.getAttribute('aria-haspopup') === 'menu'));
    }
  });
}

for (const how of ['mouse', 'tab', 'slow']) {
  await part(`h3-unit-${how}`, BASE + '/#/devices', false, async page => {
    await openAdd(page);
    await pickModel(page, 'sdm120', 'eastron_sdm120');
    await answer(page, 'PortKind', 'ethernet');
    const host = page.locator('#csAddHost'), unit = page.locator('#csAddUnit');
    await host.waitFor();
    await host.fill('127.0.0.1');
    // the port names a bus whose units 1 and 2 are taken: leaving it proposes 3
    await page.locator('#csAddPort').click();
    await page.keyboard.press('Control+A');
    await page.keyboard.type('15502');
    const was = await unit.inputValue();
    // a hand scrolls to a field that lies under the dialog's buttons, and aims where it stays
    // (what is on the bus is said above it a moment after the port is typed)
    const aim = async () => {
      for (let i = 0, last = null; ; i++) {
        await unit.evaluate(e => e.scrollIntoView({ block: 'center' }));
        const b = await unit.boundingBox();
        if (i > 20 || (last && Math.abs(last.y - b.y) < 1)) return b;
        last = b;
        await page.waitForTimeout(500);
      }
    };
    if (how === 'tab') {
      for (let i = 0; i < 12 && await page.evaluate(() => document.activeElement?.id) !== 'csAddUnit'; i++) { await page.keyboard.press('Tab'); await page.waitForTimeout(30); }
    } else if (how === 'mouse') {
      const r = await aim();
      await page.mouse.dblclick(r.x + 15, r.y + r.height / 2);
    } else {
      const r = await aim();
      await page.mouse.move(r.x + 14, r.y + r.height / 2);
      for (const c of [1, 2]) { await page.mouse.down({ clickCount: c }); await page.waitForTimeout(how === 'slow' ? 120 : 20); await page.mouse.up({ clickCount: c }); await page.waitForTimeout(how === 'slow' ? 120 : 20); }
    }
    check(`H3 ${how}: the Unit field has the focus`, await page.evaluate(() => document.activeElement?.id) === 'csAddUnit');
    await page.waitForTimeout(how === 'slow' ? 1200 : 300);
    await page.keyboard.type('5');
    await page.waitForTimeout(400);
    check(`H3 ${how}: 5 typed over the prefilled ${was} is 5`, await unit.inputValue() === '5', await unit.inputValue());
    check(`H3 ${how}: the address typed before stays`, await host.inputValue() === '127.0.0.1' && await page.locator('#csAddPort').inputValue() === '15502');
  });
}

// every field of both forms: typed over after the field before it was left,
// by mouse and by Tab — what is typed is what stands
async function sweep(page, root, name) {
  const ids = await page.evaluate(r => [...document.querySelectorAll(`${r} input:not([type=radio]):not([type=checkbox]):not([type=password]), ${r} textarea`)]
    .filter(e => e.id && e.offsetParent && !e.disabled && !e.readOnly && !e.closest('.cbx')).map(e => [e.id, e.type]), root);
  const bad = [];
  for (const [id, type] of ids) {
    const f = page.locator('#' + id);
    if (!await f.isVisible()) continue;
    const v = type === 'number' ? (/Port/.test(id) ? '15502' : '7') : /Host/.test(id) ? '127.0.0.1' : 'abc';
    await f.scrollIntoViewIfNeeded();
    const r = await f.boundingBox();
    await page.mouse.click(r.x + 14, r.y + r.height / 2, { clickCount: 3 });
    await page.waitForTimeout(150);
    await page.keyboard.type(v, { delay: 25 });
    const got = await f.inputValue(), on = await page.evaluate(() => document.activeElement?.id);
    if (got !== v || on !== id) bad.push([id, v, got, on]);
    await page.keyboard.press('Tab');
    await page.waitForTimeout(250);
    const next = await page.evaluate(() => document.activeElement?.tagName);
    if (next === 'BODY') bad.push([id, 'the focus is lost after Tab']);
  }
  check(`H3 ${name}: each of ${ids.length} fields keeps what is typed and its focus`, ids.length > 0 && !bad.length, bad);
}
for (const kind of ['ethernet']) {
  await part(`h3-sweep-${kind}`, BASE + '/#/devices', false, async page => {
    await openAdd(page);
    await pickModel(page, 'sdm120', 'eastron_sdm120');
    await answer(page, 'PortKind', kind);
    await page.waitForTimeout(400);
    await sweep(page, '#adConnHost', `Add Device, ${kind}`);
  });
}
for (const id of ['em1', 'rtu1', 'brpoll']) {
  await part(`h3-sweep-edit-${id}`, BASE + `/#/devices/${id}`, false, async page => {
    await page.waitForFunction(i => window.app._devDetail?.id === i, id);
    await page.evaluate(() => window.app.devEditOpen('connection'));
    await page.locator('#devEditModal.active, .modal.active').first().waitFor();
    await page.waitForTimeout(1000);
    await sweep(page, '.modal.active', `Edit connection of ${id}`);
  });
}

await part('h4-dashboard', BASE + '/', false, async page => {
  const row = page.locator('#fleetList, #dashboardPage').getByText('Cabinet meter', { exact: true }).last();
  await row.waitFor();
  await page.waitForTimeout(800);
  await row.click();
  await page.waitForTimeout(1500);
  const s = await page.evaluate(() => ({ rows: window.app.dashRegisters.length, none: /No measurements on this dashboard yet/.test(document.querySelector('.page.active').innerText), hash: location.hash }));
  check('H4 the first device\'s dashboard has its measurements', s.rows > 0 && !s.none, s);
});

await part('m7-draft', BASE + '/#/devices/em1', false, async page => {
  await page.waitForFunction(() => window.app._devDetail?.id === 'em1');
  await page.waitForTimeout(800);
  await page.locator('#ddvActions').click();
  await page.locator('.mbg-menu:not([hidden]) [role="menuitem"]', { hasText: 'Calculated' }).click();
  await page.locator('#ddvEditBar').waitFor();
  const save = page.locator('#ddvEditBar button:has-text("Save")');
  await page.locator('[data-action="calcAdd"]').first().click();
  await page.locator('#calcExpr').waitFor();
  await page.locator('#calcExpr').fill('power_active_l1 / 1000');
  await save.click();
  await page.waitForTimeout(600);
  const bar = await page.locator('#ddvEditBar').innerText();
  check('M7 Save with an unfinished draft says that it is open', /still open/.test(bar) && !/Nothing to save/i.test(bar), bar);
  check('M7 …and goes to what it needs', await page.evaluate(() => document.activeElement?.id) === 'calcName');
  await page.locator('#calcName').fill(DRAFT);
  const put = page.waitForResponse(r => r.request().method() !== 'GET' && /calculated/.test(r.url()));
  await save.click();
  check('M7 Save takes the finished draft with it', (await put).ok());
  await page.waitForTimeout(800);
  const stored = await page.evaluate(async () => JSON.stringify(await (await fetch('/api/devices/em1/calculated')).json()));
  check('M7 …it is stored', stored.includes(DRAFT));
});

await part('m9-formula', CMD + '/', false, async page => {
  await page.evaluate(() => window.app._fetchDevices(true));
  const when = Array.from({ length: 14 }, (_, i) => `vfd1.output_frequency > ${i}`).join(' and ');
  const made = await page.evaluate(async w => {
    const cmds = await (await fetch('/api/devices/vfd1/commands')).json();
    const c = cmds.commands.find(x => Object.keys(x.params || {}).length) || cmds.commands[0];
    const [k, p] = Object.entries(c.params || {})[0] || [];
    await window.DeviceStore.devWrite('vfd1', 'PUT', `/api/devices/vfd1/commands/${c.name}/enabled`, { enabled: true });
    const params = k ? { [k]: p.min ?? 0 } : {};
    const r = await fetch('/api/rules', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: 'audit_long', label: 'Long formula', kind: 'condition', mode: 'shadow', when: w, target: { device: 'vfd1', command: c.name }, then: { params }, safe_params: params }) });
    return [r.status, (await r.text()).slice(0, 300)];
  }, when);
  if (![200, 201, 409].includes(made[0])) check('M9 the rule was made', false, made);
  await openPage(page, 'rules');
  await openRule(page, 'audit_long');
  await ruleAction(page, 'audit_long', 'openRuleModal');
  const box = page.locator('#ruleModal textarea').filter({ visible: true }).first();
  await box.waitFor();
  await page.waitForTimeout(600);
  const s = await page.evaluate(() => [...document.querySelectorAll('#ruleModal textarea')].filter(t => t.offsetParent && t.value.length > 100)
    .map(t => ({ id: t.id, h: t.clientHeight, needs: t.scrollHeight })));
  check('M9 a long formula shows whole', s.length > 0 && s.every(x => x.h >= x.needs - 1 && x.h > 40), s);
});

await part('m10-top', BASE + '/#/devices', false, async page => {
  const btns = page.locator('#devicesList [aria-haspopup="menu"]');
  await btns.first().waitFor();
  await page.waitForTimeout(800);
  await page.setViewportSize({ width: 1440, height: 600 });
  await btns.last().scrollIntoViewIfNeeded();
  const top = () => page.evaluate(() => document.getElementById('mainContent').scrollTop);
  const before = await top();
  await page.locator('#devicesList').getByText('Sunfield PV unit 2', { exact: true }).first().click();
  await page.waitForFunction(() => window.app._devDetail?.id === 'sunfield-u2');
  await page.waitForTimeout(800);
  check('M10 a device opened from a low row starts at its top', before > 0 && await top() === 0, { before, after: await top() });
  await openPage(page, 'status');
  await page.waitForTimeout(1000);
  await page.locator('#stTabs button', { hasText: 'Events' }).click();
  await page.waitForTimeout(500);
  const vis = await page.evaluate(() => { const r = document.querySelector('#statusContent .st-panel:not([hidden])').getBoundingClientRect(), b = document.getElementById('mainContent').getBoundingClientRect(); return { top: r.top, bottom: b.bottom, h: b.height }; });
  check('M10 Status: the tab opened is in sight', vis.top < vis.bottom - vis.h / 4, vis);
});

await part('m11-phone', BASE + '/', true, async page => {
  await page.waitForTimeout(2500);
  const s = await page.evaluate(() => {
    const at = id => { const e = document.getElementById(id); if (!e) return null; const r = e.getBoundingClientRect(); return { shown: !!e.offsetParent, w: r.width, h: r.height, right: r.right, name: e.getAttribute('aria-label'), text: e.innerText.trim() }; };
    return { all: at('statusAll'), n: (window.app._sign?.m?.issues || []).length, over: document.documentElement.scrollWidth - innerWidth };
  });
  check('M11 one status sign in the phone header, with its words', s.all?.shown && s.all.h >= 40 && s.all.w >= 40 && s.all.right <= 390 && /:/.test(s.all.name), s.all);
  check('M11 with the number of problems when there are some', !s.n || /\d/.test(s.all.text), s);
  check('M11 nothing runs off the screen', s.over <= 0, s.over);
  await page.locator('#statusAll').tap();
  await page.waitForTimeout(500);
  check('M11 it opens the details', await page.evaluate(() => location.hash.startsWith('#/status')));
});

await browser.close();
const bad = results.filter(x => !x).length;
console.log(`${results.length - bad}/${results.length} passed`);
process.exit(bad ? 1 : 0);
