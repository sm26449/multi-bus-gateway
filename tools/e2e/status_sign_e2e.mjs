// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* One status sign (ADR-0080 A) and the clock (C), against a real gateway:
 *  - /api/attention and the Status page's own nine answers are judged alike; the menu's number is the page's
 *  - lost, incomplete and well each look and read their own way, in both languages
 *  - on a phone the sign stays in the bar, 44 px, and leads to what needs attention
 *  - the clock: the setting is checked and saved; a wrong clock is on the page and in the count
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/status_sign_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080', OUT = process.env.OUT;
let bad = 0, n = 0;
const check = (name, ok, extra) => { n++; if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${!ok && extra !== undefined ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];

async function open({ width = 1360, height = 860, lang = 'en', theme = 'dark', touch = false } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, bypassCSP: true, hasTouch: touch, isMobile: touch });
  await ctx.addInitScript(([l, th]) => { try { localStorage.setItem('mbg-lang', l); localStorage.setItem('mbg-theme', th); } catch (e) { /* */ } }, [lang, theme]);
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + '/');
  await page.waitForFunction(() => window.app?._sign?.m, null, { timeout: 30000 });
  return page;
}
const sign = (page, sel = '#mainNav [data-status-sign]') => page.evaluate(s => {
  const e = document.querySelector(s), b = e.querySelector('.sign-badge'), r = e.getBoundingClientRect();
  return { level: e.dataset.statusSign, shown: !b.hidden, n: b.textContent.trim(), name: e.getAttribute('aria-label'), visible: r.width > 0, w: r.width, h: r.height,
    right: r.right, ink: getComputedStyle(b).color };
}, sel);
const shot = async (page, name) => { if (OUT) await page.screenshot({ path: `${OUT}/${name}.png` }); };

// ── the same judgement from both sets of answers ──
{
  const page = await open();
  const two = await page.evaluate(async () => {
    const get = async u => { const r = await fetch(u); return r.status === 503 && u === '/api/opcua' ? { unavailable: true } : r.json(); };
    const [status, health, fleet, alarmList, vm, res, rules, sequences, bridges, opcua, alerts, att] = await Promise.all(['/api/status', '/health', '/api/fleet',
      '/api/alarms?history=0', '/api/virtual-meters', '/api/status/resources', '/api/rules', '/api/sequences', '/api/bridges', '/api/opcua', '/api/alerts?limit=10', '/api/attention'].map(get));
    const judge = D => { const keep = app._st; app._st = { memo: {} }; try { return app._stJudge(D, {}, 1); } finally { app._st = keep; } };
    const say = m => m.issues.map(i => i.sev + ' ' + i.key).sort();
    return { page: say(judge({ status, health, fleet, alarmList, vm, res, rules, sequences, bridges, opcua, alerts })), sign: say(judge({ ...att, status })),
      bytes: JSON.stringify(att).length, all: JSON.stringify([fleet, alarmList, vm, res, rules, sequences, bridges, opcua, alerts]).length, failed: att.failed };
  });
  check('the small answer gives the page\'s own issues, one by one', two.page.length > 0 && JSON.stringify(two.page) === JSON.stringify(two.sign), two);
  check(`…and is much smaller (${two.bytes} of ${two.all} bytes)`, two.bytes < two.all / 3 && !two.failed.length, two);

  const s = await sign(page);
  check('the menu entry carries the number and the worst level', s.shown && Number(s.n) > 0 && ['error', 'warn'].includes(s.level), s);
  check('its name says it in words', /^Status: .*\d+ (error|warning)/.test(s.name), s.name);
  check('no sign beside a menu in sight', !(await sign(page, '#statusAll')).visible);
  await shot(page, 'sign-1360-dark');

  // no Status feed is fetched by the other pages
  const asked = [];
  page.on('request', r => asked.push(new URL(r.url()).pathname));
  await page.evaluate(() => app.navigateTo('templates'));
  await page.waitForTimeout(12000);
  check('another page asks only the small answer', asked.includes('/api/attention') && !asked.some(p => ['/api/rules', '/api/sequences', '/api/bridges', '/api/opcua', '/health'].includes(p)), asked);

  await page.click('#mainNav [data-status-sign]');
  await page.waitForSelector('#stAttention .st-issue');
  await page.waitForTimeout(3500);
  const both = await page.evaluate(() => ({ list: /\d+$/.exec(document.querySelector('.st-attn-title').textContent.trim())?.[0],
    head: document.querySelector('.st-head-title').textContent.trim(), badge: document.querySelector('#mainNav .sign-badge').textContent.trim(),
    name: document.querySelector('#mainNav [data-status-sign]').getAttribute('aria-label') }));
  check('on the Status page the number is the list\'s, the words are the headline\'s', both.badge === both.list && both.name.includes(both.head), both);
  await shot(page, 'status-1360-dark');

  // ── the clock on the page ──
  let now = null;
  await page.route('**/api/status', async r => {
    try { const x = await r.fetch(); await r.fulfill({ response: x, json: { ...(await x.json()), ntp: now } }); } catch (e) { /* the page is closing */ }
  });
  const clock = async ntp => {
    now = ntp;
    await page.waitForTimeout(4500);
    return page.evaluate(() => ({ card: document.querySelector('#stGateway [data-key="clock"]')?.innerText.replace(/\s+/g, ' '),
      row: document.querySelector('#stAttention [data-key="clock"]')?.innerText.replace(/\s+/g, ' ') || '', badge: document.querySelector('#mainNav .sign-badge').textContent.trim(),
      listed: /\d+$/.exec(document.querySelector('.st-attn-title')?.textContent.trim() || '')?.[0] || '' }));
  };
  await page.evaluate(() => app.statusTab('gateway'));
  const off = await clock({ server: '', state: 'off' });
  check('clock off: said, no problem', /Not compared/.test(off.card) && !off.row, off);
  const ok = await clock({ server: '192.0.2.1', state: 'ok', offset_s: -0.012, age_s: 40, delay_ms: 3, stratum: 2 });
  check('clock right: server, difference, when asked', /192\.0\.2\.1/.test(ok.card) && /12 ms ahead/.test(ok.card) && /Last answer/i.test(ok.card) && !ok.row, ok);
  const wrong = await clock({ server: '192.0.2.1', state: 'wrong', offset_s: 7.4, age_s: 40 });
  check('clock wrong: a warning in the list and in the menu\'s number', /7\.4 s behind/.test(wrong.card) && /7\.4 s behind/.test(wrong.row) && wrong.badge === wrong.listed, { ok, wrong });
  await shot(page, 'clock-wrong-1360-dark');
  await page.locator('#stGateway [data-key="clock"]').scrollIntoViewIfNeeded();
  await shot(page, 'clock-card-1360-dark');
  const silent = await clock({ server: 'ntp.lan', state: 'silent', offset_s: 0.1, age_s: 4000, error: 'x', why: { code: 'timed_out', where: 'ntp.lan' } });
  check('clock silent: why, in words', /over an hour/.test(silent.row) && /ntp\.lan does not answer/.test(silent.card), silent);
  await page.context().close();
}

// ── the setting ──
{
  const page = await open();
  await page.evaluate(() => app.openSettingsTab('general'));
  await page.waitForFunction(() => !document.querySelector('[data-action="saveGeneralConfig"]').disabled);
  const save = async v => { await page.fill('#cfgNtpServer', v); const [r] = await Promise.all([page.waitForResponse(x => x.url().endsWith('/api/config/general') && x.request().method() === 'POST'),
    page.click('[data-action="saveGeneralConfig"]')]); await page.waitForTimeout(300); return { code: r.status(), say: await page.textContent('#generalSaveFeedback') }; };
  const no = await save('192.0.2.1:123');
  check('a server with a port is refused, in words', no.code === 422 && /without a port/.test(no.say), no);
  const yes = await save('127.0.0.1');
  const st = await (await fetch(BASE + '/api/status')).json();
  check('a good one is saved and in effect', yes.code === 200 && st.ntp.server === '127.0.0.1' && st.ntp.state === 'waiting', { yes, ntp: st.ntp });
  await page.locator('#cfgNtpServer').scrollIntoViewIfNeeded();
  await shot(page, 'settings-1360-dark');
  check('emptied, it is off', (await save('')).code === 200 && (await (await fetch(BASE + '/api/status')).json()).ntp.state === 'off');
  await page.context().close();
}

// ── lost, incomplete, well ──
for (const lang of ['en', 'ro']) {
  const page = await open({ lang, theme: 'light' });
  await shot(page, `sign-1360-light-${lang}`);
  const words = { en: [/the gateway does not answer — last known: /, /may be more/, /^Status: All systems operational$/], ro: [/gateway-ul nu răspunde — ultima stare cunoscută: /, /pot fi mai multe/, /^Stare|^Status/] }[lang];
  await page.route('**/api/status', r => r.abort());
  await page.waitForFunction(() => document.querySelector('#mainNav [data-status-sign]').dataset.statusSign === 'lost', null, { timeout: 20000 });
  const lost = await sign(page);
  check(lang + ' lost: its own look, no number, last known in words', lost.shown && lost.n === '' && words[0].test(lost.name), lost);
  await page.evaluate(() => document.querySelectorAll('.toast').forEach(t => t.remove()));
  await shot(page, `lost-1360-light-${lang}`);
  await page.unroute('**/api/status');
  await page.waitForFunction(() => document.querySelector('#mainNav [data-status-sign]').dataset.statusSign !== 'lost', null, { timeout: 20000 });
  check(lang + ' answered again: the number is back', Number((await sign(page)).n) > 0);
  const drawn = await page.evaluate(() => {
    const m = { errors: 0, warnings: 2, alarmsKnown: true }, well = { errors: 0, warnings: 0, alarmsKnown: true }, st = app.status; const out = {};
    const see = () => { const e = document.querySelector('#mainNav [data-status-sign]'); return [e.dataset.statusSign, e.querySelector('.sign-badge').textContent.trim(), e.getAttribute('aria-label')]; };
    app._signSet(m, true); out.partial = see();
    app._signSet({ ...well, alarmsKnown: false, alarmsFailed: true }, true); out.unknown = see();
    app.status = { ...st, alarms: { unacknowledged: 0 } }; app._signSet(well, false); out.well = see(); app.status = st;
    return out;
  });
  check(lang + ' an answer missing: "at least", never well', drawn.partial[1] === '2+' && words[1].test(drawn.partial[2]) && drawn.unknown[0] === 'unknown' && drawn.unknown[1] === '', drawn);
  check(lang + ' well: no badge, and said', drawn.well[0] === 'ok' && words[2].test(drawn.well[2]), drawn.well);
  await page.context().close();
}

// ── the phone ──
for (const [lang, theme] of [['ro', 'dark'], ['en', 'light']]) {
  const page = await open({ width: 390, height: 844, lang, theme, touch: true });
  const s = await sign(page, '#statusAll');
  check(`${lang} phone: the sign is in the bar, 44 px, inside the screen`, s.visible && s.shown && s.w >= 44 && s.h >= 44 && s.right <= 390, s);
  check(`${lang} phone: nothing off the screen`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await shot(page, `phone-${lang}-${theme}`);
  await page.tap('.nav-disclosure');
  check(`${lang} phone: the opened menu carries it too`, (await sign(page)).visible && (await sign(page)).shown);
  await shot(page, `phone-menu-${lang}-${theme}`);
  await page.keyboard.press('Escape');
  await page.focus('#statusAll');
  await page.keyboard.press('Enter');
  await page.waitForSelector('#statusPage.active #stAttention .st-issue');
  await page.waitForTimeout(400);
  const y = () => page.evaluate(() => { const r = document.getElementById('stAttention').getBoundingClientRect(); return { top: r.top, h: innerHeight, scroll: document.getElementById('mainContent').scrollTop }; });
  const p = await y();
  check(`${lang} phone: it leads to what needs attention`, p.top > 0 && p.top < p.h, p);
  await page.evaluate(() => { document.getElementById('mainContent').scrollTop = 600; });
  await page.tap('#statusAll');
  await page.waitForTimeout(300);
  check(`${lang} phone: from lower on the page as well`, (await y()).scroll === 0, await y());
  await shot(page, `phone-status-${lang}-${theme}`);
  await page.context().close();
}
check('no page error', !errors.length, errors);
await browser.close();
console.log(`${n - bad}/${n} passed`);
process.exit(bad ? 1 : 0);
