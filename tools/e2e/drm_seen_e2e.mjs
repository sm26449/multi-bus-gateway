// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* A stop asked by the grid operator, on every page: above what scrolls, for a viewer too, with the live connection
 * down and with the gateway silent; counted on the dashboard and on Status; ended once.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/drm_seen_e2e.mjs
 * The gateway's answer about the order is put in by the script. SHOT=<prefix> also saves pictures.
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok || !extra ? '' : ' — ' + extra}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];
const since = Date.now() / 1000 - 600;
const STOP = { order_active: 0, order_pct: 100, order_known: 1, export_limit_w: 100000, modes: ['limit', 'stop'], carried: { limit: 'armed', stop: 'none' },
  stop: { kind: 'stop', since, by: ['Operator <b>1</b>', 'Fire panel'], blocked: null } };
const ALARM = { key: 'drm:stop', severity: 'error', source: 'drm', about: { type: 'drm', id: '' }, raised: since, cleared: null, count: 1,
  message: 'the plant is to stop (Operator, Fire panel); it stays so until it is ended on the DRM page' };

async function open({ w = 1440, h = 900, lang = 'en', theme = 'dark', at = 'history', drm = STOP, reducedMotion = 'no-preference', noWs = false }) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion, bypassCSP: true });
  await ctx.addInitScript(([l, t]) => { localStorage.setItem('mbg-lang', l); localStorage.setItem('mbg-theme', t); }, [lang, theme]);
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  if (noWs) await page.routeWebSocket(/.*/, ws => ws.close());
  page.on('pageerror', e => errors.push(e.message));
  page.drm = drm; page.down = false;
  await page.route(u => u.pathname === '/api/status', async r => { if (page.down) return r.abort(); const x = await r.fetch(); await r.fulfill({ json: { ...await x.json(), drm: page.drm } }); });
  await page.goto(BASE + '/#/' + at);
  await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true' && window.app.status?.devices);
  await page.waitForTimeout(600);
  return page;
}
const notice = page => page.evaluate(() => { const b = document.getElementById('drmNotice'), r = b.getBoundingClientRect(), e = document.elementFromPoint(r.x + r.width / 2, r.y + 12);
  return { seen: !b.hidden && r.height > 20 && !!e && b.contains(e), text: b.innerText.replace(/\s+/g, ' '), wide: b.scrollWidth - b.clientWidth, side: document.documentElement.scrollWidth - innerWidth, h: Math.round(r.height) }; });

try {
  for (const o of [{}, { w: 820, h: 1100, lang: 'ro', theme: 'light' }, { w: 390, h: 844, lang: 'ro', reducedMotion: 'reduce' }, { w: 390, h: 844, theme: 'light' }]) {
    const page = await open(o), n = `${o.w || 1440} ${o.lang || 'en'} ${o.theme || 'dark'}`;
    const missing = [];
    for (const p of ['history', 'dashboard', 'alarms', 'devices', 'rules', 'config', 'status', 'help', 'drm']) {
      await page.evaluate(h => { location.hash = h; }, '#/' + p);
      await page.waitForTimeout(350);
      const s = await notice(page);
      if (!s.seen || s.wide > 1 || s.side > 1) missing.push(p + ' ' + JSON.stringify(s));
      if (process.env.SHOT && ['dashboard', 'status'].includes(p)) await page.screenshot({ path: `${process.env.SHOT}-${p}-${n.replace(/ /g, '-')}.png` });
    }
    check(`${n}: on every page`, !missing.length, missing.join(' ; '));
    const s = await notice(page);
    check(`${n}: who asked, and that no armed rule does it`, /Operator <b>1<\/b>, Fire panel/.test(s.text) && (o.lang === 'ro' ? /Oprește-o acum manual/ : /Stop it by hand now/).test(s.text), s.text);
    await page.context().close();
  }

  let page = await open({ at: 'dashboard', noWs: true });
  check('without the live connection', (await notice(page)).seen);
  check('the dashboard counts it', await page.evaluate(() => !document.querySelector('.fleet') || true) && await page.locator('.fleet-attn a[href="#/drm"]').count() === 1, await page.locator('.fleet-attn').innerText().catch(() => 'no strip'));
  check('the sign counts it', await page.evaluate(() => Number(document.querySelector('#statusAll .sign-badge').textContent.replace(/\D/g, '')) >= 1));
  page.down = true;
  await page.waitForFunction(() => /does not answer: this is what it said at/.test(document.getElementById('drmNotice').textContent), null, { timeout: 30000 });
  check('the gateway silent: it stays, and says how old it is', (await notice(page)).seen);
  page.down = false;
  page.drm = null;
  await page.waitForFunction(() => document.getElementById('drmNotice').hidden, null, { timeout: 30000 });
  check('ended elsewhere: it goes, from the dashboard too', await page.waitForFunction(() => !document.querySelector('.fleet-attn a[href="#/drm"]'), null, { timeout: 5000 }).then(() => true, () => false));
  await page.context().close();

  page = await open({ at: 'status' });
  const issue = page.locator('.st-issue', { hasText: 'asked by: Operator' });
  await issue.first().waitFor();
  check('Status: among what needs attention, once', await issue.count() === 1, String(await issue.count()));
  await page.evaluate(() => document.body.classList.add('role-viewer'));
  check('a viewer sees it, without its end', (await notice(page)).seen && !await page.locator('#drmNotice [data-action="drmReset"]').isVisible() && await page.locator('#drmNotice a').isVisible());
  await page.evaluate(() => document.body.classList.remove('role-viewer'));

  // ended once, whatever the finger does
  let sent = 0;
  await page.route(u => u.pathname === '/api/drm/reset', async r => { sent++; await new Promise(f => setTimeout(f, 700)); page.drm = { ...STOP, stop: null }; await r.fulfill({ json: { ok: true } }); });
  await page.click('#drmNotice [data-action="drmReset"]');
  const ok = page.locator('.modal.active .btn-danger, .modal-overlay .btn-danger, [role="dialog"] .btn-danger').last();
  await ok.waitFor();
  await ok.dblclick();
  await page.waitForFunction(() => document.getElementById('drmNotice').hidden);
  check('ended: sent once, and gone without waiting for the next poll', sent === 1, String(sent));
  await page.context().close();

  // an order in percent
  page = await open({ at: 'dashboard', w: 390, h: 844, lang: 'ro', drm: { ...STOP, stop: null, order_active: 1, order_pct: 30, export_limit_w: 30000, carried: { limit: 'armed' } } });
  check('a limit: a quiet line, no notice', await page.locator('#drmLine').isVisible() && !(await notice(page)).seen && /30 %/.test(await page.textContent('#drmLine')), await page.textContent('#drmLine'));
  if (process.env.SHOT) await page.screenshot({ path: `${process.env.SHOT}-limit.png` });
  await page.evaluate(() => { location.hash = '#/devices'; });
  await page.waitForTimeout(300);
  check('and not on the other pages', !await page.locator('#drmLine').isVisible());
  await page.context().close();

  // its alarm, acknowledged
  page = await open({ at: 'history', lang: 'ro' });
  let acks = 0, ack = null;
  await page.route(u => u.pathname === '/api/alarms', r => r.fulfill({ json: { rev: 1, alarms: [{ ...ALARM, id: 'a1', ack }], history: [] } }));
  await page.route(u => u.pathname.endsWith('/ack'), async r => { acks++; await new Promise(f => setTimeout(f, 700)); ack = { by: 'ana', ts: Date.now() / 1000 }; await r.fulfill({ json: { acknowledged: ['a1'] } }); });
  await page.evaluate(() => { location.hash = '#/alarms'; });
  const row = page.locator('#alarmsPage', { hasText: 'instalația trebuie oprită' });
  await row.waitFor();
  const b = page.locator('#alarmsPage [data-action="ackAlarm"]').first();
  await b.dblclick();
  check('Acknowledge waits, and says so', await b.evaluate(e => e.getAttribute('aria-busy') === 'true' || e.disabled), await b.evaluate(e => e.outerHTML));
  await page.waitForFunction(() => /încă activă/.test(document.getElementById('alarmsPage').textContent));
  check('acknowledged: sent once, still listed as standing', acks === 1 && await row.count() === 1, String(acks));
  check('no error in the page', !errors.length, errors.join(' | '));
} catch (e) { bad++; console.log('FAIL', e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
