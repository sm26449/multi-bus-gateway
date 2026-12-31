// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// Romanian pictures with the equipment answering: one action active, one ended, one failed.   OUT=<dir> node shots.mjs
import { person, make, fault, until, sleep, close, URL_, PV, ESS, PUMP } from './lib.mjs';
const OUT = process.env.OUT, a = await person('admin');
for (const x of (await a.api(URL_)).j.quick_actions) { await a.api(URL_ + '/' + x.id + '/stop', {}); await until(async () => (await a.api(URL_ + '/' + x.id, null, 'DELETE')).ok, 20000); }
await a.api('/api/rules/comfort', null, 'DELETE');
await make(a, { id: 'fara-export', label: 'Fără export', target: PV(0), duration_s: 1800, dashboard: true }); await make(a, { id: 'incarca', label: 'Încarcă bateria acum', target: ESS(3000), duration_s: 10, dashboard: true });
await make(a, { id: 'pompa', label: 'Pompa la 20 Hz', target: PUMP(20), duration_s: 900, dashboard: true }); await make(a, { id: 'jumatate', label: 'Invertoare la 50 %', target: PV(50), duration_s: 3600 });
await a.api(URL_ + '/incarca/run', {}); await until(async () => !(await a.one('incarca')).active && (await a.one('incarca')).last, 40000);
await fault('pump', 'silent'); await a.api(URL_ + '/pompa/run', {}); await a.api(URL_ + '/fara-export/run', {}); await until(async () => /Activ/.test(await a.line('fara-export'))); await sleep(3000);
for (const id of ['fara-export', 'incarca', 'pompa', 'jumatate']) console.log(id, '|', await a.line(id));
await a.page.screenshot({ path: OUT + '/actiuni-desktop-dark.png' });
const ph = await person('oper', { width: 390, theme: 'light' }); await sleep(2500); await ph.page.screenshot({ path: OUT + '/actiuni-telefon-light.png' }); await ph.page.screenshot({ path: OUT + '/actiuni-telefon-light-intreg.png', fullPage: true });
const d = await person('admin', { at: 'dashboard' }); await sleep(4000); await d.page.screenshot({ path: OUT + '/tablou-de-bord-dark.png' });
const s = await person('admin', { at: 'status' }); await sleep(6000); await s.page.screenshot({ path: OUT + '/status-dark.png' });
await fault('pump'); await a.api(URL_ + '/fara-export/stop', {}); console.log('errors', a.errs, ph.errs, d.errs, s.errs); await close(); process.exit(0);
