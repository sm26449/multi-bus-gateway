// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* ADR-0054 (DEV-STATE-1…6): one device state on every page. An outage
 * replayed on a real page: a heat pump not responding for hours, a
 * rule that cannot write it, a second device reconnecting. The gateway's own
 * /api/status, /api/fleet and /api/rules answers are taken and that state put
 * into them, so every page paints through its real code path.
 *
 *   tools/e2e/fixture_up.sh drive 18098
 *   MBG_URL=http://127.0.0.1:18098 CHROMIUM_PATH=<chrome> node device_states_e2e.mjs
 */
import { chromium } from 'playwright';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18098';
const results = [];
const check = (name, cond, extra = '') => { results.push({ name, ok: !!cond }); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

const DOWN = { health: 'down', data_health: 'down', connected: false, staleness_age_s: 23100,
               health_reason: 'timed out', up_since_s: 23100 };
const RECON = { health: 'degraded', data_health: 'degraded', health_cause: 'reconnecting', connected: false };

try {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 950 } });
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  let ids = null;                      // the two devices the fixture has first
  const patch = async (route, fn) => {
    let r;
    try { r = await route.fetch(); } catch (e) { return route.abort().catch(() => {}); }   // the page is closing
    let body = await r.json().catch(() => null);
    if (body == null) return route.fulfill({ response: r }).catch(() => {});
    try { body = fn(body) || body; } catch (e) { /* leave it as it came */ }
    await route.fulfill({ response: r, json: body }).catch(() => {});
  };
  await page.route('**/api/status', route => patch(route, b => {
    const ds = b.devices || [];
    if (ds.length < 2) return b;
    ids = ids || [ds[0].id, ds[1].id];
    ds.forEach(d => { if (d.id === ids[0]) Object.assign(d, DOWN, { name: 'Heat pump' }); if (d.id === ids[1]) Object.assign(d, RECON); });
    return b;
  }));
  await page.route('**/api/fleet', route => patch(route, b => {
    (b.devices || []).forEach(d => { if (ids && d.id === ids[0]) Object.assign(d, DOWN, { name: 'Heat pump', alarms: { danger: 0, warning: 2 } });
                                     if (ids && d.id === ids[1]) Object.assign(d, RECON); });
    return b;
  }));
  await page.route('**/api/rules', route => patch(route, b => {
    if (!ids) return b;
    b.rules = (b.rules || []).concat([{ id: 'heat-on-surplus', label: 'Heat on surplus', enabled: true, mode: 'armed',
      target: { device: ids[0], command: 'water_out_set' }, inputs: [], reads: [],
      live: { state: 'normal', error: 'the device did not answer the pre-write read — nothing written' } }]);
    return b;
  }));

  await page.goto(BASE + '/#/status'); await page.waitForLoadState('networkidle');
  const later = page.locator('button:has-text("Later")'); if (await later.count()) await later.first().click().catch(() => {});
  await page.waitForSelector('#stAttention .st-attn-group', { timeout: 30000 });
  check('the fixture has two devices to stand in', !!ids, ids);

  // ── Status → Needs attention ──
  const a = await page.evaluate(id => {
    const box = document.getElementById('stAttention');
    const crit = box.querySelector('.st-attn-error');
    const row = box.querySelector(`.st-issue[data-key="dev:${id}"]`);
    const rule = box.querySelector('.st-issue[data-key="rule:heat-on-surplus"]');
    const next = row && row.nextElementSibling;
    return {
      critHead: crit && crit.querySelector('.st-attn-gh').textContent,
      groupsOrder: [...box.querySelectorAll('.st-attn-group')].map(g => g.className.includes('st-attn-error') ? 'error' : 'warn'),
      rowInCrit: !!(crit && row && crit.contains(row)),
      chip: row && row.querySelector('.state-chip') && row.querySelector('.state-chip').dataset.state,
      chipText: row && row.querySelector('.state-chip') && row.querySelector('.state-chip').textContent.trim(),
      kind: row && row.querySelector('.st-kind') && row.querySelector('.st-kind').textContent.trim(),
      lastRead: row && /last read \d/.test(row.textContent),
      reason: row && /timed out/.test(row.textContent),
      ruleIsChild: !!(rule && rule.classList.contains('st-issue-child')),
      ruleRightAfter: next === rule,
      because: rule && /because Heat pump is not responding/.test(rule.textContent),
      ruleOwnText: rule && /pre-write read/.test(rule.textContent),
      bg: row && getComputedStyle(row).borderLeftWidth,
    };
  }, ids && ids[0]);
  check('a Critical group comes first, then Warning', a.groupsOrder[0] === 'error' && /Critical · \d/.test(a.critHead || ''), a);
  check('the heat pump is in the Critical group with its state chip', a.rowInCrit && a.chip === 'down' && a.chipText === 'Not responding', a);
  check('its row names its kind and the time of its last read', a.kind === 'Device' && a.lastRead, a);
  check('the driver\'s reason is in its detail', a.reason);
  check('a critical row carries a bar on its left (not colour alone)', a.bg === '3px', a.bg);
  check('the rule that cannot write it is drawn right under it, indented', a.ruleIsChild && a.ruleRightAfter, a);
  check('it says why, and keeps its own text', a.because && a.ruleOwnText, a);
  const recon = await page.locator(`#stAttention .st-issue[data-key="dev:${ids[1]}"] .state-chip`).getAttribute('data-state').catch(() => null);
  check('a device reconnecting says so (not "degraded")', recon === 'reconnecting', recon);

  // ── the menu's one sign: what the page counts, at the worst level ──
  const tb = await page.evaluate(() => { const e = document.querySelector('#mainNav [data-status-sign]');
    return { level: e.dataset.statusSign, n: e.querySelector('.sign-badge').textContent.trim(), aria: e.getAttribute('aria-label'),
      page: document.querySelectorAll('#stAttention .st-issue').length, head: document.querySelector('.st-head-title').textContent.trim() }; });
  check('the menu counts what the page lists, critical', tb.level === 'error' && tb.n === String(tb.page) && tb.aria.includes(tb.head), tb);

  // ── the device table on Status ──
  await page.evaluate(() => app.statusTab && app.statusTab('devices'));
  const td = await page.locator(`#statusView tr[data-key="${ids[0]}"] .state-chip, tr[data-key="${ids[0]}"] .state-chip`).first().getAttribute('data-state').catch(() => null);
  check('the Status device table paints the same state', td === 'down', td);

  // ── Dashboard → fleet Needs attention ──
  await page.goto(BASE + '/#/dashboard'); await page.waitForSelector('.fleet-attn', { timeout: 30000 });
  const f = await page.evaluate(id => {
    const it = document.querySelector(`.fleet-attn-item[data-id="${id}"]`);
    return { comm: it && [...it.querySelectorAll('.state-chip')].map(c => c.dataset.state || (c.classList.contains('fleet-alarm') ? 'alarm' : '?')),
             alarmText: it && (it.querySelector('.fleet-alarm') || {}).textContent,
             first: (document.querySelector('.fleet-attn-item') || {}).dataset?.id,
             dot: (document.querySelector(`.fleet-row[data-id="${id}"] .state-dot`) || {}).dataset?.state };
  }, ids[0]);
  check('fleet: the communication state and the alarms are two chips', JSON.stringify(f.comm) === '["down","alarm"]' && /2 warnings/.test(f.alarmText || ''), f);
  check('fleet: the critical device is listed first', f.first === ids[0], f);
  check('fleet: its row paints the same shape', f.dot === 'down', f);

  // ── the banner names the device ──
  await page.goto(BASE + `/#/dashboard/${encodeURIComponent(ids[0])}`);
  await page.waitForSelector('#devStaleBadge', { timeout: 30000 });
  const bn = await page.evaluate(() => {
    const b = document.getElementById('devStaleBadge');
    const live = b.querySelector('[role="status"]');
    return { text: b.textContent.replace(/\s+/g, ' ').trim(), liveText: live.textContent.replace(/\s+/g, ' ').trim(),
             btnOutside: !live.contains(b.querySelector('.dsb-open')), down: b.classList.contains('dsb-down'),
             action: b.querySelector('.dsb-open').getAttribute('data-action') };
  });
  check('banner: names the device and its state', /Heat pump/.test(bn.text) && /Not responding/.test(bn.text), bn.text);
  check('banner: for how long and the time of the last read', /for 6 h 25 min/.test(bn.text) && /last read \d/.test(bn.text), bn.text);
  check('banner: the live region holds no clock (said once per change)', !/last read/.test(bn.liveText), bn.liveText);
  check('banner: the open button is outside the live region and opens the device', bn.btnOutside && bn.action === 'openDeviceDetail', bn);
  check('banner: not responding is critical', bn.down);

  // ── phone width: no horizontal scroll on Status ──
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(BASE + '/#/status'); await page.waitForSelector('#stAttention .st-attn-group');
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: the attention list does not scroll sideways', over <= 0, over);

  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await ctx.close();
} catch (e) { check('script ran to the end', false, String(e).slice(0, 300)); }
finally {
  await browser.close();
  const n = results.filter(x => !x.ok).length; console.log(`\n${results.length - n}/${results.length} passed`); process.exit(n ? 1 : 0);
}
