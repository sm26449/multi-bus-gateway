// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The status sign against the Status page in every state, the menu at every width, keyboard and focus.
//   node page.mjs [sign menu keys]      OUT=<dir> keeps a picture of the menu at each width
import { person, make, row, sim, wrote, until, sleep, now, close, summary, PV, ESS, PUMP, fault, URL_, docker, WORK } from './lib.mjs';
const only = process.argv.slice(2), OUT = process.env.OUT;
const admin = await person('admin'), stat = await person('admin', { at: 'status' });
const signOf = p => p.page.evaluate(() => { const of = s => { const e = document.querySelector(s), b = e?.querySelector('.sign-badge'); return e && { level: e.dataset.statusSign, n: b.hidden ? '' : b.textContent.trim(), name: e.getAttribute('aria-label') }; }; return { menu: of('#mainNav [data-status-sign]'), bar: of('#statusAll') }; });
const pageOf = () => stat.page.evaluate(() => ({ n: /\d+$/.exec(document.querySelector('.st-attn-title')?.textContent.trim() || '')?.[0] || '0', head: document.querySelector('.st-head-title')?.textContent.trim() || '', issues: [...document.querySelectorAll('#stAttention .st-issue')].map(e => e.textContent.replace(/\s+/g, ' ').trim().slice(0, 110)) }));
// the sign (on another page) and the Status page (in another browser) are read until they agree, or for 60 s
async function agree(name, want, wantIssue) {
  let a, b, ok = false; const t = now();
  await until(async () => { a = await signOf(admin); b = await pageOf(); ok = want.test(a.menu.level) && a.menu.level === a.bar.level && a.menu.n === a.bar.n && (a.menu.level === 'lost' || (a.menu.n.replace('+', '') || '0') === b.n) && (!wantIssue || b.issues.some(i => wantIssue.test(i))); return ok; }, 75000, 500);
  row('sign: ' + name, ok, 'sign: ' + a.menu.level + ' "' + a.menu.n + '" ' + a.menu.name + ' | Status page: ' + b.head + ' (' + b.n + ') ' + b.issues.join(' ; ').slice(0, 260), 'agreed after ' + Math.round(now() - t) + ' s');
}
const C = {
  async sign() {
    await agree('as it starts', /ok|warn|error/);
    for (const u of ['inv1', 'inv2']) await fault(u, 'silent'); await agree('two devices do not answer', /error|warn/, /Invertor|Parc|inv/i);
    for (const u of ['inv1', 'inv2']) await fault(u); await agree('they answer again', /^ok$/);
    const r = await admin.api('/api/alarms'); const ids = (r.j.alarms || []).filter(x => !x.acked && !x.acknowledged).map(x => x.id); const k = await admin.api('/api/alarms/ack', { ids }); await agree('alarms acknowledged (' + ids.length + ', ' + k.status + ')', /^ok$/);
    docker('stop', '-t', '2', 'mbg-next-broker'); await agree('the broker is away', /error/, /MQTT/i); docker('start', 'mbg-next-broker'); await agree('the broker is back', /^ok$/);
    const s = await admin.api('/api/config/general', { timezone: 'Europe/Paris', ntp_server: '10.231.77.99' }); await agree('a silent time server is said only after an hour (' + s.status + ')', /^ok$/);
    await admin.api('/api/config/general', { timezone: 'Europe/Paris', ntp_server: '' }); await agree('no time server', /^ok$/);
    await admin.page.route('**/api/attention', x => x.fulfill({ status: 500, body: '{}' })); await until(async () => (await signOf(admin)).menu.level !== 'ok', 40000); let a = await signOf(admin); row('sign: its answer fails: never "all well"', a.menu.level !== 'ok', JSON.stringify(a.menu), ''); await admin.page.unroute('**/api/attention');
    docker('pause', 'mbg-next-gw'); const lost = await until(async () => (await signOf(admin)).menu.level === 'lost', 60000); a = await signOf(admin); docker('unpause', 'mbg-next-gw'); row('sign: the gateway does not answer', lost, JSON.stringify(a.menu), ''); await agree('…and again', /^ok$/);
  },
  async menu() {
    for (const lang of ['ro', 'en']) for (const w of [390, 600, 820, 1024, 1280, 1366, 1920]) {
      const p = await person('admin', { width: w, lang }); await sleep(1200);
      const m = await p.page.evaluate(() => { const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }; const tabs = [...document.querySelectorAll('#mainNav .nav-tab')].filter(vis).map(e => { const r = e.getBoundingClientRect(); return { t: e.textContent.replace(/\s+/g, ' ').trim(), l: r.left, r: r.right, y: Math.round((r.top + r.bottom) / 8), cut: e.scrollWidth > e.clientWidth + 1 }; });
        const bar = [...document.querySelectorAll('.titlebar > *, .titlebar-right > *')].filter(vis).map(e => e.getBoundingClientRect()); const right = document.querySelector('.titlebar-right').getBoundingClientRect();
        return { over: document.documentElement.scrollWidth - innerWidth, tabs, out: bar.filter(r => r.right > innerWidth + 1 || r.left < -1).length, clash: tabs.some((x, i) => tabs.some((y, j) => i < j && x.y === y.y && x.r > y.l + 1 && y.r > x.l + 1)) || (tabs.length && Math.max(...tabs.map(x => x.r)) > right.left + 1 && Math.abs(tabs[0].y - right.top) < 30), rows: new Set(tabs.map(x => x.y)).size, sign: [...document.querySelectorAll('[data-status-sign]')].filter(vis).length }; });
      let menu = m.tabs.length + ' entries in the bar'; let ok = m.over <= 0 && !m.out && !m.clash && m.sign >= 1 && !m.tabs.some(x => x.cut) && m.rows <= 1;
      if (!m.tabs.length) { const b = p.page.locator('#navDisclosure').first(); await b.click(); await sleep(400); const n = await p.page.evaluate(() => [...document.querySelectorAll('.nav-tab, .nav-menu-item, #mainNav a')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right <= innerWidth + 1; }).map(e => e.textContent.replace(/\s+/g, ' ').trim())); menu = 'folded, opens with: ' + n.join(', '); ok = ok && n.some(x => /Acțiuni|Actions/.test(x)); }
      if (OUT) await p.page.screenshot({ path: OUT + '/menu-' + lang + '-' + w + '.png', clip: { x: 0, y: 0, width: w, height: m.tabs.length ? 220 : 844 } });
      row('menu ' + lang + ' ' + w + ' px', ok && !p.errs.length, menu + ' | overflow ' + m.over + ', outside ' + m.out + ', overlap ' + !!m.clash + ', rows ' + m.rows + ', signs in sight ' + m.sign + (p.errs.length ? ' | console: ' + p.errs.join(' ') : ''), ''); await p.ctx.close();
    }
  },
  async keys() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 30 }); const p = await person('oper'); await until(() => p.tile('a').count()); const K = p.page.keyboard, at = () => p.page.evaluate(() => { const e = document.activeElement; return (e.closest('[data-qa]')?.dataset.qa || '') + ' ' + e.tagName + '.' + [...e.classList].join('.') + ' "' + (e.getAttribute('aria-label') || e.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60) + '"'; });
    const path = []; for (let i = 0; i < 40; i++) { await K.press('Tab'); path.push(await at()); if (/^a .*qa-go/.test(path.at(-1))) break; } const ring = await p.page.evaluate(() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle + ' ' + s.outlineWidth + ' ' + s.boxShadow.slice(0, 40); });
    row('keys: Tab reaches the button and it shows', /^a .*qa-go/.test(path.at(-1)) && !/^none 0px none$|^none .* none$/.test(ring), path.length + ' tabs: ' + path.at(-1) + ' | ' + ring, '');
    let t = now(); p.dlg.manual = true; p.dlg.seen.length = 0; await K.press('Enter'); await sleep(1000); const ask = await at(); await K.press('Escape'); await sleep(600); const esc = await at(); row('keys: Escape writes nothing and gives the focus back', /^a .*qa-go/.test(esc) && !(await wrote(t)).length, 'in the question: ' + ask + ' | after Escape: ' + esc, await wrote(t)); if (!/^a .*qa-go/.test(esc)) await p.tile('a').locator('.qa-go').focus();
    t = now(); await K.press('Enter'); await sleep(800); if (!/appDialogOk|btn-primary/.test(await p.page.evaluate(() => document.activeElement.id + document.activeElement.className))) await p.page.locator('#appDialogOk').focus(); await K.press('Enter'); await sleep(2500); row('keys: Enter asks, and the answer writes', p.dlg.seen.length > 0 && await until(async () => (await sim()).inv1.pct === 0, 8000), 'asked ' + p.dlg.seen.length + ' | focus then: ' + await at(), await wrote(t));
    await until(async () => /Activ/.test(await p.line('a'))); await sleep(800); const f = await at(); row('keys: after the press the focus is still in the tile', /^a /.test(f), f, '');
    const path2 = [f]; for (let i = 0; i < 6 && !/qa-stop/.test(path2.at(-1)); i++) { await K.press('Tab'); path2.push(await at()); } if (!/qa-stop/.test(path2.at(-1))) for (let i = 0; i < 12 && !/qa-stop/.test(path2.at(-1)); i++) { await K.press('Shift+Tab'); path2.push(await at()); }
    t = now(); await K.press('Enter'); await until(async () => (await sim()).inv1.pct === 10000, 10000); await until(async () => !/Activ|încheie|trimite/.test(await p.line('a'))); await sleep(800); const f2 = await at(); row('keys: Stop by keyboard, the focus is not lost', (await sim()).inv1.pct === 10000 && !/BODY/.test(f2), path2.length - 1 + ' more tabs to Stop | focus after: ' + f2, await wrote(t));
    const said = await p.page.locator('#quickLive').innerText(); row('keys: the outcome is said to a screen reader', said.trim().length > 0, said, '');
    await admin.page.locator('#actionsManage').focus(); await admin.page.keyboard.press('Enter'); await sleep(500); const inside = await admin.page.evaluate(() => !!document.activeElement.closest('#quickModal')); let held = true; for (let i = 0; i < 40; i++) { await admin.page.keyboard.press('Tab'); if (!await admin.page.evaluate(() => !!document.activeElement.closest('#quickModal'))) { held = false; break; } } await admin.page.keyboard.press('Escape'); await sleep(500); const ret = await admin.page.evaluate(() => document.activeElement.id);
    row('keys: the window keeps the focus and gives it back', inside && held && ret === 'actionsManage', 'inside ' + inside + ', kept ' + held + ', back on ' + ret, '');
    row('keys: console errors', !p.errs.length, p.errs.join(' | ') || 'none', '');
  },
};
for (const k of Object.keys(C)) { if (only.length && !only.includes(k)) continue; try { await C[k](); } catch (e) { row('case ' + k + ' ran to the end', false, String(e).slice(0, 500), ''); } }
await admin.api(URL_ + '/a/stop', {}); await close(); process.exit(summary() ? 1 : 0);
