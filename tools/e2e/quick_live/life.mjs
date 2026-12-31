// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The gateway's own life around an active quick action: a clean stop, a kill, a kill between a write and its
// answer, a definition that changes under it, a restore and an import.   node life.mjs [case …]
import { person, make, row, sim, wrote, until, sleep, now, gxLast, close, summary, PV, ESS, PUMP, clearLog, fault, URL_, docker, gwUp, GW } from './lib.mjs';
const only = process.argv.slice(2);
let admin = await person('admin'), oper = await person('oper');
const again = async () => { await admin.ctx.close(); await oper.ctx.close(); admin = await person('admin'); oper = await person('oper'); };
const free = s => s.inv1.enabled === 0 && s.inv2.enabled === 0 && s.inv1.pct === 10000 && s.inv2.pct === 10000;
const active = (id, ms = 25000) => until(async () => /Activ/.test(await oper.line(id)), ms), idle = (id, ms = 60000) => until(async () => !/Activ|Se trimite|Se încheie/.test(await oper.line(id)), ms);
const rule = { id: 'comfort', mode: 'armed', enabled: true, layer: 'schedule', target: { device: 'pump', command: 'run_at' }, kind: 'condition', when: 'between("00:00", "24:00")', then: { params: { value: 30 } }, else: null, timing: { every_s: 2, debounce: 1, min_interval_s: 0, reassert_s: 5 } };
const calm = async () => { for (const u of ['inv1', 'inv2', 'pump']) await fault(u); for (const a of (await admin.api(URL_)).j.quick_actions) await admin.api(URL_ + '/' + a.id + '/stop', {}); await sleep(2500); };
const three = async dur => {
  await admin.api('/api/rules/comfort', null, 'DELETE'); const r = await admin.api('/api/rules', rule); if (!r.ok) throw new Error(JSON.stringify(r.j));
  await until(async () => (await sim()).pump.freq === 3000, 20000);
  await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: dur }); await make(admin, { id: 'g', label: 'Încarcă acum', target: ESS(3000), duration_s: dur });
  await make(admin, { id: 'pp', label: 'Pompa la 20 Hz, cu pauză', target: PUMP(20), duration_s: dur, pause_rules: true });
  await until(() => oper.tile('pp').count()); for (const id of ['a', 'g', 'pp']) { await oper.press(id); if (!await active(id)) throw new Error(id + ' not active: ' + await oper.line(id)); }
};
const all = async () => [await oper.line('a'), await oper.line('g'), await oper.line('pp')].join(' | ');
const back = async s => free(s) && gxLast() === 0;
const C = {
  async stopclean() {
    await three(600); let t = now(); docker('stop', '-t', '25', 'mbg-next-gw'); const s = await sim(), took = Math.round(now() - t);
    row('stopped cleanly during three actions: the values go back before it is down', await back(s) && s.pump.word === 1, 'down in ' + took + ' s', await wrote(t));
    t = now(); gwUp(); await again(); const drives = await until(async () => (await sim()).pump.freq === 3000, 20000);
    row('…started again: nothing is active, the paused rule drives', drives && !/Activ|încheie/.test(await all()), await all(), await wrote(t));
  },
  async killmid() {
    await three(600); let t = now(); docker('kill', 'mbg-next-gw'); let s = await sim();
    row('killed during three actions: the values stay while it is down', s.inv1.pct === 0 && gxLast() === 3000 && s.pump.freq === 2000, '(no gateway)', await wrote(t));
    await sleep(5000); t = now(); gwUp(); await again(); const ok = await until(async () => await back(await sim()), 40000), drives = await until(async () => (await sim()).pump.freq === 3000, 30000); await sleep(3000);
    row('…started again: every value goes back, the rule drives', ok && drives && !/Activ|încheie/.test(await all()), await all(), await wrote(t));
    s = await sim(); await sleep(8000); const s2 = await sim(); row('…and stays so', s2.pump.freq === 3000 && s2.pump.word === 6 && await back(s2), await all(), await wrote(t));
  },
  async killwrite() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 600 }); await until(() => oper.tile('a').count());
    for (const u of ['inv1', 'inv2']) await fault(u, 'deaf'); let t = now(); await oper.press('a');
    const hit = await until(async () => (await sim()).log.some(x => x.ts >= t && x.fc === 16), 20000, 30); docker('kill', 'mbg-next-gw'); const w = await wrote(t), s = await sim();
    for (const u of ['inv1', 'inv2']) await fault(u);
    row('killed between the write and its answer', hit && (s.inv1.pct === 0 || s.inv2.pct === 0), '(no gateway)', w);
    t = now(); gwUp(); await again(); const ok = await until(async () => free(await sim()), 40000); await sleep(2500);
    row('…started again: the value goes back', ok, await oper.line('a'), await wrote(t));
    await make(admin, { id: 'p', label: 'Pompa la 20 Hz', target: PUMP(20), duration_s: 600 }); await admin.api('/api/rules/comfort', null, 'DELETE'); await admin.api('/api/devices/pump/commands/run_at', { value: 0 }); await until(() => oper.tile('p').count());
    await sleep(1500); await fault('pump', 'slow'); t = now(); await oper.press('p'); const one = await until(async () => (await sim()).log.some(x => x.ts >= t && x.unit === 'pump'), 60000, 20); docker('kill', 'mbg-next-gw'); const w2 = await wrote(t); await fault('pump');
    row('killed between the two writes of the pump', one && w2.length === 1, '(no gateway)', w2);
    t = now(); gwUp(); await again(); const ok2 = await until(async () => { const x = (await sim()).pump; return x.word === 1 && x.freq === 0; }, 40000); await sleep(2500); row('…started again: the pump has its safe value', ok2, await oper.line('p'), await wrote(t));
  },
  async defs() {
    const bind = b => admin.api('/api/devices/gx/commands/ess_setpoint', b, 'PUT'), base = { enabled: true, safe: { value: 0 } };
    await bind(base); await make(admin, { id: 'g', label: 'Încarcă acum', target: ESS(3000), duration_s: 20 }); await until(() => oper.tile('g').count());
    const tried = async (name, want) => { await sleep(4500); const t = now(), l = await oper.line('g'), dis = await oper.tile('g').locator('.qa-go').isDisabled(), r = await oper.api(URL_ + '/g/run', {}); await sleep(1500);
      row(name, dis && r.status === 409 && want.test(l) && !(await wrote(t)).length, l + ' | the API: ' + r.status + ' ' + r.j?.reason, await wrote(t) + ' (nothing)'); };
    await bind({ enabled: true, safe: null }); await tried('the safe value was removed', /valoare sigură/);
    await bind({ enabled: false, safe: { value: 0 } }); await tried('the command was disabled', /nu este activat/); await bind(base);
    const dev = (await admin.api('/api/devices/gx')).j, r0 = await admin.api('/api/devices/gx', { sections: { polling: { enabled: false } } }, 'PATCH'); await tried('the device was disabled (' + r0.status + ')', /dezactivat|oprit/);
    const r1 = await admin.api('/api/devices/gx', { sections: { polling: { enabled: true }, identity: { name: 'GX nou' } } }, 'PATCH'); await sleep(8000); const t = now(), said = await oper.press('g'); await active('g'); await oper.stop('g'); await idle('g');
    row('the device was renamed (' + r1.status + ')', /GX nou/.test(said) && gxLast() === 0 && (await wrote(t)).length === 2, said.slice(0, 120), await wrote(t)); await admin.api('/api/devices/gx', { sections: { identity: { name: 'GX' } } }, 'PATCH');
  },
  async defsactive() {
    const bind = b => admin.api('/api/devices/gx/commands/ess_setpoint', b, 'PUT'), base = { enabled: true, safe: { value: 0 } };
    await bind(base); await make(admin, { id: 'g', label: 'Încarcă acum', target: ESS(3000), duration_s: 20 }); await until(() => oper.tile('g').count());
    let t = now(); await oper.press('g'); await active('g'); let r = await bind({ enabled: false, safe: { value: 0 } }); await sleep(3500); let l = await oper.line('g'); const stop = await oper.tile('g').locator('.qa-stop:not([disabled])').count(); await idle('g');
    row('the command is disabled during the action', gxLast() === 0 && stop === 1, r.status + ' | ' + l + ' | ' + await oper.line('g'), await wrote(t)); await bind(base); await sleep(3000);
    t = now(); await oper.press('g'); await active('g'); r = await bind({ enabled: true, safe: null }); await sleep(3500); l = await oper.line('g'); await sleep(24000); const l2 = await oper.line('g'), v = gxLast(), st = await oper.api(URL_ + '/g/stop', {});
    row('the safe value is removed during the action: the end still comes', v === 0, 'PUT ' + r.status + ' ' + JSON.stringify(r.j?.detail || r.j?.warnings || '') + ' | ' + l + ' | at 28 s: ' + l2 + ' | Stop: ' + st.status + ' ' + st.j?.reason, [...await wrote(t), 'holds ' + v]);
    await bind(base); await idle('g', 30000); await sleep(1500); row('…given again', gxLast() === 0, await oper.line('g'), await wrote(t));
    t = now(); await sleep(2500); await oper.press('g'); await active('g'); r = await bind({ enabled: true, safe: { value: 500 } }); await sleep(3000); l = await oper.line('g'); await idle('g', 40000); await sleep(1000);
    row('the safe value is changed during the action', gxLast() === 500 || gxLast() === 0, 'PUT ' + r.status + ' | ' + l + ' | ' + await oper.line('g'), await wrote(t), 'the end writes the new one: ' + gxLast()); await bind(base); await admin.api('/api/devices/gx/commands/ess_setpoint', { value: 0 }); await sleep(2500);
    t = now(); await oper.press('g'); await active('g'); r = await admin.api('/api/devices/gx', { sections: { polling: { enabled: false } } }, 'PATCH'); await sleep(6000); row('the device is disabled during the action', gxLast() === 0, r.status + ' ' + JSON.stringify(r.j?.detail || '') + ' | ' + await oper.line('g'), await wrote(t));
    await admin.api('/api/devices/gx', { sections: { polling: { enabled: true } } }, 'PATCH'); await sleep(8000);
  },
  async crud() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 40 }); await until(() => admin.tile('a').count()); await until(() => oper.tile('a').count());
    // it is active from its first unit on; a change waits until every unit is through (409 before)
    let t = now(); await oper.press('a'); await active('a'); await until(async () => !(await oper.one('a')).sending);
    const e = await admin.api(URL_ + '/a', { label: 'Fără export', target: PV(50), duration_s: 40 }, 'PUT'), n = await admin.api(URL_ + '/a', { label: 'Alt nume', target: PV(0), duration_s: 40 }, 'PUT'), d = await admin.api(URL_ + '/a', null, 'DELETE');
    await admin.page.click('#actionsManage'); await admin.page.locator('#quickList [data-id="a"] [data-key="del"]').click(); await sleep(800); const said = await admin.page.locator('#quickFeedback').innerText(); await admin.page.click('#quickModal .modal-close');
    row('edit and delete while active', e.status === 409 && n.status === 200 && d.status === 409 && /Oprește|oprește/.test(said) && (await sim()).inv1.pct === 0, 'values ' + e.status + ', name ' + n.status + ', delete ' + d.status + ' | the window: ' + said, await wrote(t));
    const made = await admin.api('/api/config/snapshots', { note: 'x' }); t = now();
    const r = await admin.api('/api/config/snapshots/' + made.j.snapshot.id + '/restore?lock_writes=false', {}); await sleep(3500);
    row('a restore while active: it ends first', r.ok && free(await sim()), r.status + ' | ' + await oper.line('a'), await wrote(t));
    await oper.login(); await until(async () => (await admin.api(URL_)).ok, 20000); await sleep(3000); t = now(); await oper.press('a'); const on = await active('a');
    row('…and it can be pressed after it', on && (await sim()).inv1.pct === 0, await oper.line('a') + ' ' + await oper.toast(), await wrote(t));
    const zip = await (await admin.ctx.request.get(GW + '/api/config/export')).body(); t = now();
    const i = await admin.ctx.request.post(GW + '/api/config/import?lock_writes=false', { data: zip, headers: { 'Content-Type': 'application/zip' }, timeout: 60000 }), ij = await i.json(); await sleep(3500);
    row('an import while active: it ends first', i.ok() && free(await sim()), i.status() + ' ' + JSON.stringify(ij.quick_actions || '').slice(0, 200) + ' | ' + await oper.line('a'), await wrote(t));
    const made2 = await admin.api('/api/config/snapshots', { note: 'y' }); await sleep(2500); await oper.press('a'); await active('a'); for (const u of ['inv1', 'inv2']) await fault(u, 'silent'); t = now();
    const r2 = await admin.api('/api/config/snapshots/' + made2.j.snapshot.id + '/restore?lock_writes=false', {}); const took = Math.round(now() - t); await sleep(3000); const l = await oper.line('a'); for (const u of ['inv1', 'inv2']) await fault(u); const ok = await until(async () => free(await sim()), 60000);
    row('a restore while active and the devices are away: it goes on trying', r2.ok && ok, r2.status + ' in ' + took + ' s | ' + l + ' | back: ' + await oper.line('a'), await wrote(t));
    const made3 = await admin.api('/api/config/snapshots', { note: 'z' }); await sleep(3000); t = now(); await oper.press('a'); await active('a'); const r3 = await admin.api('/api/devices/inv1', null, 'DELETE'), r4 = await admin.api('/api/endpoints/pv', null, 'DELETE'); await sleep(6000);
    row('its devices are deleted while active: they get the safe value first', free(await sim()), 'device ' + r3.status + ', installation ' + r4.status + ' | ' + await oper.line('a'), await wrote(t));
    const p = await oper.api(URL_ + '/a/run', {}); row('…a press then', p.status === 409, p.status + ' ' + p.j?.reason + ' | ' + await oper.line('a'), '');
    await admin.api('/api/config/snapshots/' + made3.j.snapshot.id + '/restore?lock_writes=false', {}); await sleep(6000);
  },
};
for (const k of Object.keys(C)) { if (only.length && !only.includes(k)) continue; try { await calm(); await clearLog(); await C[k](); } catch (e) { row('case ' + k + ' ran to the end', false, String(e).slice(0, 500), ''); await again().catch(() => {}); } }
await calm().catch(() => {}); await admin.api('/api/rules/comfort', null, 'DELETE'); await close(); process.exit(summary() ? 1 : 0);
