// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* UX-07: a rule's page separates routine reading from consequential actions. What it
 * decided is read on the page itself (Now) and one tab away (History); Pause (or Arm)
 * and Edit are at hand; the overrides, the mode, on/off, copy, export and delete live
 * under one explicit menu, Delete last and marked (ui/js/app-rule-page.js, ADR-0088).
 * Driven for real on a rule the page is given by routes: nothing is sent.
 *
 *   tools/e2e/fixture_up.sh drive 18098
 *   MBG_URL=http://127.0.0.1:18098 CHROMIUM_PATH=<chrome> node rules_action_menu_e2e.mjs
 */
import { chromium } from 'playwright';
import { openRule } from './lib/rules.mjs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18098';
const results = [];
const check = (name, cond, extra = '') => { results.push({ name, ok: !!cond }); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

try {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 950 } });
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  await page.goto(BASE + '/'); await page.waitForLoadState('networkidle');
  await page.waitForFunction(() => typeof app !== 'undefined' && app.currentPage);       // the page is up, also on a busy host
  const later = page.locator('button:has-text("Later")'); if (await later.count()) await later.first().click().catch(() => {});

  const rule = { id: 'ov-inv1', label: 'OV u1', kind: 'steps', enabled: true, mode: 'armed', target: { device: 'vfd1', command: 'run_at' },
                 signal: 'x', inputs: [], reads: [], rivals: [], steps: [{ label: 't', at: 253, value: 80 }], timing: {}, params: {},
                 release_below: 250, normal: { value: 100 }, live: { signal: 246, state: 'normal', units: {} } };
  const decision = { ts: Date.now() / 1000 - 60, device: 'vfd1', action: 'hold', reason: 'normal: want value 100', state: 'normal', signal: 246, want: { value: 100 } };
  const writes = [];
  await page.route(/\/api\/rules(\/.*)?$/, r => {
    const path = new URL(r.request().url()).pathname;
    if (r.request().method() !== 'GET') { writes.push(path); return r.fulfill({ status: 409, json: { detail: 'not in this test' } }); }
    if (path === '/api/rules') return r.fulfill({ json: { rules: [rule] } });
    return r.fulfill({ status: 404, json: { detail: 'not in this test' } });
  });
  await page.route(/\/api\/rules\/ov-inv1\/decisions/, r => r.fulfill({ json: { decisions: [decision] } }));

  const box = await openRule(page, 'ov-inv1');
  // reading: no menu, no action
  check('the last decisions are on the page itself', /normal/i.test(await box.locator('.rp-panel', { hasText: 'Last decisions' }).locator('li').first().innerText()));
  await box.locator('#rpTab-history').click();
  await box.locator('table.rp-dec tbody tr').first().waitFor();
  check('all the decisions are one tab away', await box.locator('table.rp-dec tbody tr').count() === 1);
  await box.locator('#rpTab-now').click();

  const look = () => box.evaluate(el => {
    const say = b => b.textContent.trim().replace(/\s+/g, ' ');
    const items = [...el.querySelectorAll('#rpMenu > *')];
    return { loose: [...el.querySelectorAll('.header-actions > button')].map(say), primary: el.querySelectorAll('.header-actions .btn-primary, .header-actions .btn-danger').length,
             items: items.filter(i => i.matches('[role=menuitem]')).map(say), last: say(items.at(-1)), danger: items.filter(i => i.matches('.mbg-menu-danger')).map(say),
             apart: items.at(-2)?.className, names: [...el.querySelectorAll('.header-actions > .mbg-menu-wrap > button')].map(b => b.getAttribute('aria-label')) };
  });
  let s = await look();
  check('armed: only Pause and Edit are at hand, none pushed forward', s.loose.join('|') === 'Pause…|Edit' && s.primary === 0, s);
  check('one named menu holds the rest', s.names.join('|') === 'More actions', s.names);
  check('force, clamp, shadow, disable, copy, export and delete are its items',
        s.items.join('|') === 'Force…|Clamp…|To shadow|Disable|Copy as a new rule…|Export this rule (YAML)|Delete', s.items);
  check('Delete is the last one, marked and set apart', s.last === 'Delete' && s.danger.join() === 'Delete' && /mbg-menu-sep/.test(s.apart), s);

  // the menu opens for real, holds through a redraw, and Escape gives the focus back
  const more = box.locator('[aria-controls="rpMenu"]'), menu = box.locator('#rpMenu');
  check('the menu starts closed', !(await menu.isVisible()) && await more.getAttribute('aria-expanded') === 'false');
  await more.click();
  check('clicking it opens it', await menu.isVisible() && await more.getAttribute('aria-expanded') === 'true');
  await page.evaluate(() => app._loadRules());
  check('it stays open when the page refreshes', await menu.isVisible() && await more.getAttribute('aria-expanded') === 'true');
  await page.keyboard.press('Escape');
  check('Escape closes it, the focus is back on its button', !(await menu.isVisible()) && await more.evaluate(b => document.activeElement === b));

  // in shadow: Arm takes the place of Pause, which moves to the menu
  rule.mode = 'shadow';
  await page.evaluate(() => app._loadRules());
  s = await look();
  check('in shadow: Arm and Edit at hand, Arm not pushed forward', s.loose.join('|') === 'Arm…|Edit' && s.primary === 0, s);
  check('in shadow: Pause is in the menu', s.items.includes('Pause…') && !s.items.includes('To shadow'), s.items);
  rule.enabled = false;
  await page.evaluate(() => app._loadRules());
  s = await look();
  check('switched off: the menu offers Enable and Arm', s.items.includes('Enable') && s.items.includes('Arm…'), s.items);
  check('nothing was sent', writes.length === 0, writes);

  await ctx.close();
} catch (e) { check('script ran to the end', false, String(e).slice(0, 300)); }
finally {
  await browser.close();
  const n = results.filter(x => !x.ok).length; console.log(`\n${results.length - n}/${results.length} passed`); process.exit(n ? 1 : 0);
}