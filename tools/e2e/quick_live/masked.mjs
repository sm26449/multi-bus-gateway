// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// A safe value that cannot be written for a minute must raise its alarm, also while another controller
// goes on asking for the same setting and gets nothing through.   node masked.mjs [asks: 0|1] [silent|refuse]
import { person, sim, fault, sleep, now, until, close } from './lib.mjs';
const asks = process.argv[2] !== '0', a = await person('admin', { at: 'dashboard' });
await a.api('/api/rules/comfort', null, 'DELETE'); await fault('pump'); await sleep(3000);
const r = await a.api('/api/devices/pump/commands/run_at', { value: 20, lease_s: 10 }); console.log('lease', r.status, (await sim()).pump.freq);
await sleep(2000); await fault('pump', process.argv[3] || 'silent'); const t = now(); let raised = null, said = [];
while (now() - t < 150) { if (asks) { const x = await a.api('/api/devices/pump/commands/run_at', { value: 25, lease_s: 60 }); said.push(x.status + ' ' + (x.j?.reason || x.j?.status || '')); } else await sleep(3000);
  const al = JSON.stringify((await a.api('/api/alarms')).j) + JSON.stringify((await a.api('/api/alerts?limit=50')).j.alerts); if (!raised && /lease|safe value/i.test(al)) { raised = Math.round(now() - t); console.log(al.match(/[^{]*(?:lease|safe value)[^}]*/i)[0].slice(0, 300)); } await sleep(3000); }
console.log(asks ? 'with a controller asking' : 'alone', '| alarm raised after', raised, 's | the asks said:', [...new Set(said)].slice(0, 4).join(' ; '), '| the pump still holds', (await sim()).pump.freq);
await fault('pump'); await until(async () => (await sim()).pump.word === 1, 30000); console.log('back: pump', JSON.stringify((await sim()).pump)); await close(); process.exit(0);
