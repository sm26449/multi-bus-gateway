// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* What a page shows can be read and what a finger aims at can be hit, measured on the drawn pages:
 * every text 4.5:1 on its real ground (opacity counted) in both themes, every control 44 px on a
 * phone, no strip of tabs cut off, the folded menu whole, the pencils of the cards in sight.
 * The rules themselves are checked without a browser by tests/ui/test_legible.py.
 *
 *   tools/e2e/fixture_up.sh safety 18087 --login pw
 *   MBG_URL=http://127.0.0.1:18087 MBG_PASS=pw node tools/e2e/legible_e2e.mjs
 */
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087';
const PAGES = ['dashboard', 'devices', 'status', 'config', 'vmeters', 'rules', 'templates', 'drm', 'points', 'check', 'alarms', 'diagnostics', 'history'];
const results = [];
const check = (name, cond, extra = '') => {
  results.push(!!cond);
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`);
};

// in the page: the texts under 4.5:1, the controls under 44 px, the strips that are cut off
const measure = () => {
  const cx = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
  const rgba = c => { cx.clearRect(0, 0, 1, 1); cx.fillStyle = c; cx.fillRect(0, 0, 1, 1); const d = cx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const ratio = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  const up = function* (e) { for (; e; e = e.parentElement) yield e; };
  const ground = e => {
    const layers = [];
    for (const n of up(e)) { const c = rgba(getComputedStyle(n).backgroundColor); if (c[3]) layers.push(c); if (c[3] > 0.99) break; }
    return layers.reverse().reduce((b, c) => over(c, b), document.documentElement.dataset.theme === 'light' ? [232, 232, 237, 1] : [26, 26, 46, 1]);
  };
  const name = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + [...e.classList].slice(0, 3).map(c => '.' + c).join('');
  const seen = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getClientRects().length;
  const low = new Set(), small = new Set();
  for (const e of document.body.querySelectorAll('*')) {
    // what is switched off takes no input and is exempt (WCAG 1.4.3); the skip link shows on focus only
    if (!seen(e) || e.closest(':disabled, [aria-disabled=true], .settings-card-body.disabled, .skip-link, .cbx-native')) continue;
    if ([...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) {
      const g = ground(e), c = rgba(getComputedStyle(e).color);
      for (const n of up(e)) c[3] *= +getComputedStyle(n).opacity;
      const r = ratio(over(c, g), g);
      if (r < 4.5) low.add(`${name(e)} ${r.toFixed(2)}`);
    }
    if (!e.matches('a[href], button, select, textarea, input:not([type=hidden]), [role=button], [role=tab], [role=menuitem], summary, .toggle-switch')) continue;
    // a link inside a sentence is as tall as its line (WCAG 2.5.8, inline)
    if (e.matches('a') && getComputedStyle(e).display === 'inline' && e.parentElement.textContent.trim().length > e.textContent.trim().length + 3) continue;
    const t = (e.matches('input') && e.closest('label')) || e, box = t.getBoundingClientRect(), tap = getComputedStyle(t, '::after');
    const h = Math.max(box.height, tap.content !== 'none' && tap.position === 'absolute' ? parseFloat(tap.height) || 0 : 0);
    if (box.width && h < 43.5) small.add(`${name(e)} ${Math.round(box.width)}×${Math.round(h)}`);
  }
  const cut = [...document.querySelectorAll('[role=tablist], .config-main-tabs, .st-tabs')].filter(e => seen(e) && e.scrollWidth > e.clientWidth + 1).map(name);
  return { low: [...low], small: [...small], cut, wide: document.documentElement.scrollWidth - innerWidth };
};

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  for (const phone of [false, true]) for (const theme of ['light', 'dark']) {
    const at = `${phone ? 'phone' : 'desktop'} ${theme}`;
    const ctx = await browser.newContext({ colorScheme: theme, viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 950 }, hasTouch: phone, isMobile: phone });
    const page = await ctx.newPage();
    page.setDefaultTimeout(20000);
    await page.goto(BASE + '/');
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
    await page.evaluate(t => window.app.applyTheme(t), theme);
    const look = async (what, m) => {
      m ??= await page.evaluate(measure);
      check(`${at}: ${what}: every text is 4.5:1`, !m.low.length, m.low.slice(0, 6).join(', '));
      check(`${at}: ${what}: nothing cut off`, !m.cut.length && m.wide <= 1, m.cut.join(', ') || (m.wide > 1 ? `${m.wide} px too wide` : ''));
      if (phone) check(`${at}: ${what}: every control is 44 px`, !m.small.length, m.small.slice(0, 6).join(', '));
    };
    for (const p of PAGES) {
      await page.evaluate(x => { location.hash = '#/' + x; }, p);
      await page.waitForTimeout(1200);
      await look(p);
      if (p !== 'dashboard') continue;
      // the gateway stops answering: old values, still read
      await page.evaluate(() => document.body.classList.add('fleet-stale', 'ws-stale'));
      await look('last values');
      await page.evaluate(() => document.body.classList.remove('fleet-stale', 'ws-stale'));
      // a pinned device's card: its pencil is there without a mouse over it
      const pin = page.locator('.fleet-pin').first();
      const wasOn = await pin.evaluate(e => e.classList.contains('active'));
      if (!wasOn) await pin.click();
      const pencil = page.locator('.site-card-edit').first();
      await pencil.waitFor({ state: 'attached' });
      await page.mouse.move(2, 2);
      const q = await pencil.evaluate(e => ({ o: getComputedStyle(e).opacity, w: e.offsetWidth, h: e.offsetHeight,
        hit: (e.scrollIntoView({ block: 'center' }), (r => document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest('.site-card-edit') === e)(e.getBoundingClientRect())) }));
      check(`${at}: a card's pencil is in sight${phone ? ' and 44 px' : ''}`, q.o === '1' && q.hit && (!phone || (q.w >= 44 && q.h >= 44)), JSON.stringify(q));
      if (process.env.SHOTS_DIR) await page.screenshot({ path: `${process.env.SHOTS_DIR}/pinned-${at.replace(' ', '-')}.png` });
      if (!wasOn) await page.locator('.fleet-pin.active').first().click();
      if (phone) {
        await page.click('#navDisclosure');
        await page.waitForTimeout(300);
        const m = await page.evaluate(() => { const n = document.getElementById('mainNav'), a = n.querySelector('.nav-tab'); n.scrollTop = 0;
          return { first: Math.round(a.getBoundingClientRect().top - n.getBoundingClientRect().top), bottom: Math.round(n.getBoundingClientRect().bottom), h: innerHeight }; });
        check(`${at}: the menu starts at its first entry and ends on the screen`, m.first >= 0 && m.bottom <= m.h, JSON.stringify(m));
        await look('menu');
        await page.setViewportSize({ width: 390, height: 520 });
        const s = await page.evaluate(() => { const n = document.getElementById('mainNav'); n.scrollTop = 0; const top = n.querySelector('.nav-tab').getBoundingClientRect().top - n.getBoundingClientRect().top;
          n.scrollTop = 9999; const l = [...n.querySelectorAll('.nav-tab')].pop().getBoundingClientRect(); return { top: Math.round(top), last: Math.round(n.getBoundingClientRect().bottom - l.bottom) }; });
        check(`${at}: on a short screen both ends of the menu are reached`, s.top >= 0 && s.last >= 0, JSON.stringify(s));
        await page.setViewportSize({ width: 390, height: 844 });
        await page.click('#navDisclosure');
      }
    }
    // the rules: the list, a rule's page with each of its tabs and its menu, the sequences
    const rules = [{ id: 'legible-steps', label: 'Limit the feed-in while the grid voltage is over its band', kind: 'steps', signal: 'max(sunfield-u1.voltage_l1_n, sunfield-u1.voltage_l2_n)', signal_unit: 'V',
      steps: [{ at: 250, value: 80, label: 'Warning' }, { at: 253, value: 50, label: 'Emergency', fast: true }], release_below: 248, normal: { value: 100 } },
      { id: 'legible-cond', label: 'By the clock', kind: 'condition', when: 'between("00:00", "24:00") and sunfield-u1.voltage_l1_n > 200', then: { params: { value: 60 } }, else: { params: { value: 100 } } }];
    const made = await page.evaluate(async list => { const out = [];
      for (const r of list) out.push((await fetch('/api/rules', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'shadow', target: { device: 'sunfield-u1', command: 'power_limit' }, params: { revert_s: 0 }, ...r }) })).status);
      return out; }, rules);
    check(`${at}: two rules to look at`, made.every(s => s === 200), made.join(', '));
    for (const p of ['rules', 'rules/legible-steps', 'rules/legible-steps/history', 'rules/legible-steps/logic', 'rules/legible-steps/versions', 'rules/legible-cond', 'sequences']) {
      await page.evaluate(x => { location.hash = '#/' + x; }, p);
      await page.waitForTimeout(1500);
      if (p === 'rules') await page.locator('.rl-fold').first().click();
      await look(p);
      if (p !== 'rules/legible-cond') continue;
      await page.click('#rulePage [aria-controls="rpMenu"]');
      await page.waitForTimeout(300);
      await look("a rule's menu");
      await page.keyboard.press('Escape');
    }
    await page.evaluate(async list => { for (const r of list) await fetch('/api/rules/' + r.id, { method: 'DELETE' }); }, rules);
    await page.evaluate(() => { location.hash = '#/devices'; });
    await page.waitForTimeout(1000);
    for (const what of ['Add bridge', 'Add Device']) {
      await page.locator(`button:has-text("${what}")`).first().click();
      await page.waitForTimeout(900);
      await look(what);
      if (process.env.SHOTS_DIR) await page.screenshot({ path: `${process.env.SHOTS_DIR}/${what.replace(' ', '-')}-${at.replace(' ', '-')}.png` });
      await page.reload();
      await appReady(page);
      await page.evaluate(t => window.app.applyTheme(t), theme);
      await page.waitForTimeout(1000);
    }
    const id = await page.evaluate(async () => { const j = await (await fetch('/api/devices')).json(); return (j.devices || j)[0].id; });
    await page.evaluate(x => { location.hash = '#/devices/' + x; }, id);
    await page.waitForTimeout(1800);
    await look('a device');
    await ctx.close();
  }
} catch (e) {
  check('the script ran to the end', false, String(e).slice(0, 300));
} finally {
  await browser.close();
}
const bad = results.filter(r => !r).length;
console.log(`\n${results.length - bad}/${results.length} passed`);
process.exit(bad ? 1 : 0);
