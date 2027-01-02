// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* New versions are said (ADR-0081), against a real gateway whose answers about versions are played here,
 * so nothing is asked of GitHub:
 *  - off: nothing is said, the card tells where to switch it on; the setting is sent as a plain true
 *  - a new one: a line above the tabs, no change in the count; the notes, the command, "Not now"
 *  - one that closes a security hole counts as a warning; the ESP nodes service by what its page says
 *  - no sideways scroll on a phone, in both languages
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/version_notice_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080', OUT = process.env.OUT;
let bad = 0, n = 0;
const check = (name, ok, extra) => { n++; if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${!ok && extra !== undefined ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];
const NEW = { running: '3.106.0', latest: '3.107.0', date: '2027-01-05', url: 'https://github.com/sm26449/multi-bus-gateway/releases/tag/v3.107.0',
  security: false, hidden: false, new: true, asked_at: Math.round(Date.now() / 1000) - 7200 };

async function open(updates, { width = 1360, height = 860, lang = 'en', theme = 'dark', nodes } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, bypassCSP: true });
  await ctx.addInitScript(([l, th]) => { try { localStorage.setItem('mbg-lang', l); localStorage.setItem('mbg-theme', th); localStorage.setItem('mbg-status-tab', 'devices'); } catch (e) { /* */ } }, [lang, theme]);
  const page = await ctx.newPage(), box = { updates, posts: [] };
  page.setDefaultTimeout(20000);
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/api/status', async r => { const a = await r.fetch(); r.fulfill({ response: a, json: { ...(await a.json()), updates: box.updates } }); });
  await page.route('**/api/updates/hide', r => { const b = r.request().postDataJSON(); box.posts.push(b);
    if (box.refuse) return r.fulfill({ status: 409, json: { detail: 'another version is the latest one by now: read the page again' } });
    box.updates = { on: true, projects: { ...box.updates.projects, [b.project]: { ...box.updates.projects[b.project], hidden: true } } }; r.fulfill({ json: box.updates }); });
  // the ESP nodes service as a module, with a health address that says what it runs
  if (nodes) {
    await page.route('**/api/auth/status', async r => { const a = await r.fetch(); r.fulfill({ response: a, json: { ...(await a.json()), modules: [{ id: 'nodes', name: 'ESP nodes', icon: 'usb-plug', url: '/nodes/', health: '/nodes/api/health' }] } }); });
    await page.route('**/nodes/api/health', async r => { await new Promise(ok => setTimeout(ok, nodes.after || 0)); r.fulfill({ json: { ok: true, service: nodes.runs } }); });
  }
  await page.goto(BASE + '/#/status');
  await page.waitForSelector('#stPills *');
  await page.waitForFunction(() => window.app?._sign?.m);
  return { page, box };
}
const issues = page => page.evaluate(() => app._sign.m.issues.map(i => i.key).filter(k => k === 'update').length);
const text = (page, sel) => page.evaluate(s => (document.querySelector(s)?.innerText || '').replace(/\s+/g, ' ').trim(), sel);
const card = async page => { await page.click('#stTab-gateway'); await page.waitForSelector('[data-key="versions"]'); return text(page, '[data-key="versions"]'); };
const shot = async (page, name) => { if (OUT) await page.screenshot({ path: `${OUT}/${name}.png` }); };

{ // off, and the setting
  const { page } = await open({ on: false, projects: {} });
  check('off: nothing above the tabs', (await text(page, '#stNews')) === '');
  const c = await card(page);
  check('off: the card says what runs and where to switch it on', /Runs here \d+\.\d+\.\d+/.test(c) && /Settings → General/.test(c) && !/docker/.test(c), c);
  let sent = null;
  await page.route('**/api/config/general', r => { if (r.request().method() !== 'POST') return r.continue(); sent = r.request().postDataJSON(); r.fulfill({ json: { status: 'ok' } }); });
  await page.evaluate(() => app.openSettingsTab('general'));
  await page.waitForFunction(() => !document.querySelector('[data-action="saveGeneralConfig"]').disabled);
  check('the setting is off until somebody switches it on', !(await page.isChecked('#cfgUpdatesCheck')));
  await page.check('#cfgUpdatesCheck');
  await page.locator('#cfgUpdatesCheck').scrollIntoViewIfNeeded();
  await shot(page, 'version-setting');
  await page.click('[data-action="saveGeneralConfig"]');
  await page.waitForFunction(() => /✓/.test(document.getElementById('generalSaveFeedback').textContent));
  check('it is sent as a plain true', sent?.updates_check === true, sent);
  await page.context().close();
}
{ // a new one
  const { page, box } = await open({ on: true, projects: { gateway: NEW } });
  const line = await text(page, '#stNews');
  check('new: which one, its date and what runs', /Multi-Bus Gateway 3\.107\.0 is out/.test(line) && /2027/.test(line) && /3\.106\.0 runs here/.test(line), line);
  check('new: no problem is counted', (await issues(page)) === 0);
  const a = await page.$eval('#stNews a', e => [e.href, e.target, e.rel]);
  check('new: the notes open beside the page', a[0] === NEW.url && a[1] === '_blank' && /noopener/.test(a[2]), a);
  await shot(page, 'version-new');
  await page.click('#stNews button:has-text("How to update")');
  await page.waitForSelector('[data-key="versions"] pre');
  const c = await text(page, '[data-key="versions"]');
  check('how: the command names the version and one service, and nothing by itself', /MBG_VERSION=3\.107\.0' >> \.env docker compose pull multi-bus-gateway docker compose up -d multi-bus-gateway/.test(c) && !/git pull/.test(c) && /Nothing is installed by itself/.test(c) && /Last asked/.test(c), c);
  const ink = await page.$eval('[data-key="versions"] dd a', e => [getComputedStyle(e).color, getComputedStyle(document.documentElement).getPropertyValue('--accent-text').trim()]);
  check('the link of the card has the ink of links', ink[0] === `rgb(${ink[1].slice(1).match(/../g).map(x => parseInt(x, 16)).join(', ')})`, ink);
  await page.locator('[data-key="versions"]').scrollIntoViewIfNeeded();
  await shot(page, 'version-card');
  box.refuse = true;
  await page.click('#stNews button:has-text("Not now")');
  await page.waitForSelector('.toast');
  check('refused: said, and the line stays', /3\.107\.0/.test(await text(page, '#stNews')) && /another version/.test(await text(page, '.toast')));
  box.refuse = false;
  await page.click('#stNews button:has-text("Not now")');
  await page.waitForFunction(() => !document.getElementById('stNews').textContent.trim());
  check('"Not now" names the version it hides', JSON.stringify(box.posts.at(-1)) === JSON.stringify({ project: 'gateway', version: '3.107.0' }), box.posts);
  check('…and the focus is not lost', await page.evaluate(() => document.activeElement?.id === 'stTab-gateway'));
  await page.waitForTimeout(2600);
  check('…and it stays hidden at the next answer', (await text(page, '#stNews')) === '');
  await page.context().close();
}
{ // security, a failed question, the ESP nodes service
  const { page, box } = await open({ on: true, projects: { gateway: { ...NEW, security: true }, nodes: { latest: '0.2.0', date: '', url: 'https://github.com/x', security: false, hidden: false, asked_at: NEW.asked_at } } }, { nodes: { runs: '0.1.0', after: 5000 } });
  check('security: said and counted', /closes a security problem/.test(await text(page, '#stNews')) && (await issues(page)) === 1);
  check('the ESP service: nothing claimed while its version is not known', !/ESP/.test(await text(page, '#stNews')));
  await page.waitForFunction(() => /ESP nodes service/.test(document.getElementById('stNews').innerText));
  check('…and said once the page knows it', /ESP nodes service 0\.2\.0 is out/.test(await text(page, '#stNews')) && /0\.1\.0 runs here/.test(await text(page, '#stNews')));
  await shot(page, 'version-security');
  const both = await card(page);
  check('each has its own commands', /pull multi-bus-gateway/.test(both) && /git pull docker compose build docker compose up -d/.test(both)
    && /MBG_ESP_VERSION=[^ ]+ >> .env docker compose pull mbg-esphome esphome-compiler docker compose up -d/.test(both), both);
  await page.locator('[data-key="versions"]').scrollIntoViewIfNeeded();
  await shot(page, 'version-both');
  box.updates = { on: true, projects: { gateway: { running: '3.106.0', asked_at: NEW.asked_at, error: 'x', why: { code: 'timed_out', where: 'api.github.com' } } } };
  await page.waitForFunction(() => !document.getElementById('stNews').textContent.trim());
  const c = await card(page);
  check('no internet: why, in the card alone', /api\.github\.com does not answer/.test(c) && (await issues(page)) === 0, c);
  await page.context().close();
}
for (const lang of ['en', 'ro']) {
  const { page } = await open({ on: true, projects: { gateway: { ...NEW, security: true } } }, { width: 360, height: 780, lang, theme: 'light' });
  const line = await text(page, '#stNews');
  await card(page);
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(`${lang} on a phone: whole, in its language`, wide <= 0 && (lang === 'en' ? /is out/ : /A apărut.*închide o problemă de securitate.*Nu acum/).test(line), { wide, line });
  await page.evaluate(() => document.getElementById('stNews').scrollIntoView());
  await shot(page, 'version-360-' + lang);
  await page.context().close();
}
check('no page errors', !errors.length, errors);
await browser.close();
console.log(`${n - bad}/${n} passed`);
process.exit(bad ? 1 : 0);
