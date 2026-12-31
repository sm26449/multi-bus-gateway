// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What the quick_live scripts share: people with a browser each, the equipment's own record of what it
// was told (never the page's), and one row per case: what the page said, what the equipment received.
import { execFileSync } from 'node:child_process';
import { appendFileSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { chromium } from 'playwright';
import { watchDialogs } from '../lib/dialogs.mjs';
import { appReady } from '../lib/nav.mjs';

export const GW = process.env.MBG_URL || 'http://10.231.77.10:8080', SIM = 'http://10.231.77.20:8099';
export const WORK = process.env.WORK, PASS = process.env.MBG_PASS, TREE = process.env.MBG_TREE || '';
export const HERE = new URL('.', import.meta.url).pathname;
export const URL_ = '/api/quick-actions';
export const sleep = ms => new Promise(r => setTimeout(r, ms));
export async function until(fn, ms = 20000, step = 200) { const end = Date.now() + ms; while (Date.now() < end) { try { if (await fn()) return true; } catch (e) { /* not yet */ } await sleep(step); } return false; }
export const docker = (...a) => execFileSync('docker', a, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
export const gwLog = (since = '10m') => { try { return execFileSync('sh', ['-c', 'docker logs --since ' + since + ' mbg-next-gw 2>&1'], { encoding: 'utf8', maxBuffer: 1 << 28 }); } catch (e) { return String(e); } };
export const gwUp = (tree = TREE) => execFileSync('sh', [HERE + 'up.sh', '--gw', WORK], { encoding: 'utf8', env: { ...process.env, ...(tree ? { MBG_TREE: tree } : {}) } });

// ── the equipment ──
export const sim = async () => (await fetch(SIM + '/state')).json();
const post = (p, b) => fetch(SIM + p, { method: 'POST', body: JSON.stringify(b || {}) });
export const fault = (unit, mode = null) => post('/fault', { unit, mode });
export const poke = (unit, address, value) => post('/poke', { unit, address, value });
export const clearLog = () => post('/clear');
export const gxWrites = (since = 0) => readFileSync(WORK + '/out/gx_writes.jsonl', 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l)).filter(x => x.path && x.ts >= since);
export const gxLast = () => gxWrites().at(-1)?.value;
export const mqttPub = (topic, payload) => docker('exec', 'mbg-next-broker', 'mosquitto_pub', '-t', topic, '-m', payload);
export const GX = 'W/c0ffee000001/settings/0/Settings/CGwacs/AcPowerSetPoint';
// the writes since a moment, short: "inv1 40232=[0,0,72,0,1]"
export async function wrote(since) {
  const s = await sim();
  return [...s.log.filter(x => x.ts >= since).map(x => ({ ts: x.ts, t: x.unit + ' ' + x.address + '=[' + x.values + ']' + (x.applied === true ? '' : x.applied ? ' (its own timer)' : ' (not applied)') })),
    ...gxWrites(since).map(x => ({ ts: x.ts, t: 'gx setpoint=' + x.value }))].sort((a, b) => a.ts - b.ts).map(x => x.t);
}
export const now = () => Date.now() / 1000;

// ── the rows ──
export const rows = [];
export function row(name, ok, page, plant, note = '') {
  const r = { case: name, ok: !!ok, page: String(page ?? '').replace(/\s+/g, ' ').trim().slice(0, 500), plant: Array.isArray(plant) ? plant.join('; ') : String(plant ?? ''), note: typeof note === 'string' ? note : JSON.stringify(note) };
  rows.push(r);
  console.log((r.ok ? 'PASS ' : 'FAIL ') + name + '\n   page:  ' + r.page + '\n   plant: ' + r.plant + (r.note ? '\n   note:  ' + r.note : ''));
  if (WORK) appendFileSync(WORK + '/out/rows.jsonl', JSON.stringify(r) + '\n');
}

// ── people ──
let browser;
export async function person(user, { width = 1360, lang = 'ro', theme = 'dark', at = 'actions' } = {}) {
  browser = browser || await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  const ctx = await browser.newContext({ viewport: { width, height: width < 500 ? 844 : 900 }, ...(width < 500 ? { isMobile: true, hasTouch: true } : {}) });
  await ctx.addInitScript(([l, t]) => { try { localStorage.setItem('mbg-lang', l); if (!localStorage.getItem('mbg-theme')) localStorage.setItem('mbg-theme', t); } catch (e) { /* no storage */ } }, [lang, theme]);
  const page = await ctx.newPage(), errs = [];
  page.setDefaultTimeout(15000);
  page.on('console', m => { if (m.type() === 'error') errs.push(m.text()); }); page.on('pageerror', e => errs.push('PAGEERROR ' + e));
  const dlg = await watchDialogs(page);
  const api = async (path, body, method = body === undefined ? 'GET' : 'POST') => {
    const r = await ctx.request.fetch(GW + path, { method, data: body === undefined || body === null ? undefined : JSON.stringify(body), headers: { 'Content-Type': 'application/json', ...(method === 'PATCH' ? { 'If-Match': (await ctx.request.get(GW + path)).headers()['etag'] || '*' } : {}) }, timeout: 60000 });
    let j = null; try { j = await r.json(); } catch (e) { /* not json */ }
    return { status: r.status(), ok: r.ok(), j };
  };
  const login = () => api('/api/auth/login', { username: user, password: PASS });
  const me = { user, ctx, page, dlg, errs, api, login, width, lang };
  if (!(await login()).ok) throw new Error('login ' + user);
  await page.goto(GW + '/#/' + at); await appReady(page);
  await page.evaluate(t => document.documentElement.setAttribute('data-theme', t), theme);
  const later = page.locator('button:has-text("Later"), button:has-text("Mai târziu")'); if (await later.count()) await later.first().click().catch(() => {});
  me.tile = id => page.locator('#quickActions [data-qa="' + id + '"]');
  me.line = async id => (await me.tile(id).locator('.qa-line').innerText().catch(() => '(no tile)'));
  me.toast = async () => (await page.locator('#toast-container').innerText().catch(() => '')).replace(/\s+/g, ' ');
  me.press = async id => { dlg.seen.length = 0; await me.tile(id).locator('.qa-go').click(); await until(() => dlg.seen.length > 0, 8000); return (dlg.seen[0]?.details || []).filter(Boolean).join(' '); };
  me.stop = id => me.tile(id).locator('.qa-stop').click();
  me.one = async id => (await api(URL_ + '/' + id)).j;
  me.settled = async (id, ms = 30000) => { await until(async () => { const l = await me.line(id); return !/Se trimite|Sending/.test(l) && l !== '(no tile)'; }, ms); return me.line(id); };
  return me;
}
export const close = async () => { await browser?.close(); };
export async function make(p, a) {
  const old = await p.one(a.id); if (old?.id) { await p.api(URL_ + '/' + a.id + '/stop', {}); await until(async () => (await p.api(URL_ + '/' + a.id, null, 'DELETE')).ok, 15000); }
  const r = await p.api(URL_, a); if (!r.ok) throw new Error('make ' + a.id + ': ' + JSON.stringify(r.j)); return a.id;
}
export const PV = v => ({ endpoint: 'pv', group: 'inverters', command: 'power_limit', params: { value: v } });
export const ESS = v => ({ device: 'gx', command: 'ess_setpoint', params: { value: v } });
export const PUMP = v => ({ device: 'pump', command: 'run_at', params: { value: v } });
export function summary() { const bad = rows.filter(r => !r.ok).length; console.log('\n' + (rows.length - bad) + '/' + rows.length + ' passed'); return bad; }
export { readFileSync, writeFileSync, mkdirSync };
