// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// Press, Stop and the natural end through the real page, at 1360 and 390 px, in Romanian and English,
// on a group of inverters, a pump and a GX: what each of them received.
import { person, make, row, sim, wrote, until, sleep, now, gxLast, close, summary, PV, ESS, PUMP, clearLog } from './lib.mjs';
const admin = await person('admin');
await make(admin, { id: 'no-export', label: 'Fără export', icon: 'slash-circle', color: 'amber', target: PV(0), duration_s: 14 });
await make(admin, { id: 'charge', label: 'Încarcă acum', icon: 'battery-charging', color: 'green', group: 'Baterie', target: ESS(3000), duration_s: 14 });
await make(admin, { id: 'pump-20', label: 'Pompa la 20 Hz', icon: 'droplet', color: 'blue', group: 'Apă', target: PUMP(20), duration_s: 14 });
const off = s => s.inv1.enabled === 0 && s.inv1.pct === 10000 && s.inv2.enabled === 0 && s.inv2.pct === 10000;
const cases = [['no-export', s => s.inv1.pct === 0 && s.inv1.enabled === 1 && s.inv2.pct === 0 && s.inv2.enabled === 1, off],
  ['charge', () => gxLast() === 3000, () => gxLast() === 0], ['pump-20', s => s.pump.word === 6 && s.pump.freq === 2000, s => s.pump.word === 1]];
for (const [width, lang] of [[1360, 'ro'], [390, 'ro'], [1360, 'en'], [390, 'en']]) {
  const p = await person('oper', { width, lang }), W = width + ' ' + lang;
  for (const [id, on, back] of cases) {
    await until(() => p.tile(id).count());
    await clearLog();
    // Stop
    let t = now();
    const said = await p.press(id);
    await until(async () => /Activă|Active,/.test(await p.line(id)), 20000);
    let line = await p.line(id), got = on(await sim());
    row(W + ' ' + id + ': press with confirm', got && /Activă|Active,/.test(line), 'asked: ' + said + ' | then: ' + line, await wrote(t));
    t = now();
    await p.stop(id);
    await until(async () => !/Activă|Active,|Se trimite|Sending/.test(await p.line(id)), 20000);
    line = await p.line(id); got = back(await sim());
    row(W + ' ' + id + ': Stop', got && !/Activă|Active,|Se încheie|Ending/.test(line), line, await wrote(t));
    await sleep(2500);
    // the natural end
    t = now();
    await p.press(id);
    await until(async () => /Activă|Active,/.test(await p.line(id)), 20000);
    const was = on(await sim()), t1 = now();
    await sleep(9000);
    const still = on(await sim()), mid = await p.line(id);
    await until(async () => !/Activă|Active,|Se încheie|Ending/.test(await p.line(id)), 25000);
    const took = Math.round(now() - t1); line = await p.line(id);
    row(W + ' ' + id + ': natural end', was && still && back(await sim()), 'at 9 s: ' + mid + ' | after ' + took + ' s: ' + line, await wrote(t));
    await sleep(2500);
  }
  row(W + ': no console errors', !p.errs.length, p.errs.join(' | ') || 'none', '');
  await p.ctx.close();
}
row('admin page: no console errors', !admin.errs.length, admin.errs.join(' | ') || 'none', '');
await close(); process.exit(summary() ? 1 : 0);
