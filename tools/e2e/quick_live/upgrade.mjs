// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// From one version to the next with writes, pauses and rules active, and back again.
//   up.sh WORK PASSWORD with MBG_TREE=<old tree> first; then: OLD=<old tree> NEW=<new tree> node upgrade.mjs
import { person, make, row, sim, wrote, until, sleep, now, gxLast, close, summary, PV, ESS, PUMP, clearLog, URL_, docker, gwUp, WORK } from './lib.mjs';
import { readFileSync, copyFileSync } from 'node:fs';
const { OLD, NEW } = process.env;
let admin = await person('admin', { at: 'dashboard' });
const start = async tree => { gwUp(tree); await admin.ctx.close(); admin = await person('admin', { at: tree === NEW ? 'actions' : 'dashboard' }); return (await admin.api('/api/status')).j?.version || (await admin.api('/health')).j?.version; };
const free = async () => { const s = await sim(); return s.inv1.pct === 10000 && s.inv2.pct === 10000 && !s.inv1.enabled && !s.inv2.enabled && gxLast() === 0; };
const RULE = { id: 'comfort', mode: 'armed', enabled: true, layer: 'schedule', target: { device: 'pump', command: 'run_at' }, kind: 'condition', when: 'between("00:00", "24:00")', then: { params: { value: 30 } }, else: null, timing: { every_s: 2, debounce: 1, min_interval_s: 0, reassert_s: 5 } };
const pause = async () => { const s = (await admin.api('/api/rules')).j.rules.find(x => x.id === 'comfort'), st = s?.state ?? s; const p = JSON.parse(JSON.stringify(st)); const f = o => o && typeof o === 'object' ? ('paused_until' in o ? o.paused_until : Object.values(o).map(f).find(x => x !== undefined)) : undefined; const u = f(p) ?? f(s); return u ? Math.round(u - now()) : 0; };
const store = () => ['rules.yaml', 'sequences.yaml'].map(f => readFileSync(WORK + '/config/' + f, 'utf8')).join('\n');
const must = async (p, b, m) => { const r = await admin.api(p, b, m); if (!r.ok) throw new Error(p + ' ' + r.status + ' ' + JSON.stringify(r.j)); return r.j; };
const errors = () => docker('logs', 'mbg-next-gw').split('\n').filter(l => /ERROR|Traceback/.test(l)).slice(0, 3).join(' / ');

await must('/api/rules', RULE); await must('/api/sequences', { id: 'soak', label: 'Udare', steps: [{ command: { device: 'pump', name: 'run_at', params: { value: 15 } } }, { wait_s: 300 }], on_abort: [{ command: { device: 'pump', name: 'run_at', params: { value: 0 } } }] });
await until(async () => (await sim()).pump.freq === 3000, 30000);
for (const how of ['kill', 'stop']) {
  await clearLog(); await must('/api/endpoints/pv/groups/inverters/commands/power_limit', { value: 40, lease_s: 600 }); await must('/api/devices/gx/commands/ess_setpoint', { value: 1500, lease_s: 600 });
  await must('/api/rules/comfort/override', { seconds: 900 }); await must('/api/devices/pump/commands/run_at', { value: 22, lease_s: 600 });
  const files = store(), before = await pause(), s0 = await sim(); let t = now();
  if (how === 'kill') docker('kill', 'mbg-next-gw'); else docker('stop', '-t', '25', 'mbg-next-gw');
  const v = await start(NEW), ok = await until(free, 40000); await sleep(4000); const s = await sim(), after = await pause();
  row('upgrade after a ' + how + ': leases end, the pause and the rules stay', s0.inv1.pct === 4000 && ok && s.pump.word === 1 && s.pump.freq === 0 && after > 700 && files === store(), 'version ' + v + ', pause ' + before + ' s, then ' + after + ' s', await wrote(t), errors());
  await must('/api/rules/comfort/override', { seconds: 0 }); row('…the pause is lifted: the rule drives', await until(async () => (await sim()).pump.freq === 3000, 30000), 'pause ' + await pause(), await wrote(t));
  if (how === 'kill') { docker('stop', '-t', '25', 'mbg-next-gw'); await start(OLD); await until(async () => (await sim()).pump.freq === 3000, 30000); }
}
// back to the old version for a sequence cut in two by the upgrade
docker('stop', '-t', '25', 'mbg-next-gw'); let v = await start(OLD); await sleep(6000); row('the old version starts on the new one\'s directory', (await admin.api('/api/rules')).j.rules.length === 1, 'version ' + v, '', errors());
await must('/api/sequences/soak/run', {}); await until(async () => (await sim()).pump.freq === 1500, 20000); await sleep(1500); let p = await pause(), t = now(); docker('kill', 'mbg-next-gw'); v = await start(NEW);
let back = await until(async () => (await sim()).pump.freq === 3000, 30000); row('upgrade in the middle of a sequence: its pause is lifted', back, 'version ' + v + ', pause ' + p + ' s, then ' + await pause(), await wrote(t), errors());

for (const how of ['kill', 'stop']) {
  await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 300 }); await make(admin, { id: 'g', label: 'Încarcă', target: ESS(3000), duration_s: 300 }); await make(admin, { id: 'pp', label: 'Pompa', target: PUMP(20), duration_s: 300, pause_rules: true });
  await sleep(1500); for (const id of ['a', 'g', 'pp']) await must(URL_ + '/' + id + '/run', {});
  const on = await until(async () => { const s = await sim(); return s.inv1.pct === 0 && s.inv2.pct === 0 && s.pump.freq === 2000 && gxLast() === 3000; }, 30000); await sleep(2000); t = now(); const files = store();
  if (how === 'kill') docker('kill', 'mbg-next-gw'); else docker('stop', '-t', '25', 'mbg-next-gw');
  copyFileSync(WORK + '/config/rules_state.json', WORK + '/out/rules_state_' + how + '.json');
  v = await start(OLD); const ok = await until(free, 40000); await sleep(6000); const left = await pause(), s = await sim();
  row('rollback after a ' + how + ' with actions active: the values go back', on && ok && s.pump.freq !== 2000 && files === store(), 'version ' + v, await wrote(t), errors());
  row('…and the rule that was paused drives again', s.pump.freq === 3000 || left <= 0, 'still paused for ' + left + ' s; the pump is at ' + s.pump.freq, await wrote(t));
  docker('stop', '-t', '25', 'mbg-next-gw'); v = await start(NEW); const drives = await until(async () => (await sim()).pump.freq === 3000, 20000);
  row('…forward again: the actions are there', (await admin.api(URL_)).j.quick_actions.length === 3 && drives, 'version ' + v + ', pause ' + await pause() + ' s', await wrote(t), errors());
}
await close(); process.exit(summary() ? 1 : 0);
