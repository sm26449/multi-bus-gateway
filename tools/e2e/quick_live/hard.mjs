// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What can go wrong around a quick action: two people, a device that goes away, another controller, rules,
// a changed definition, roles, a lost login, writes off, a step of the clock.   node hard.mjs [case …]
import { person, make, row, sim, wrote, until, sleep, now, gxLast, close, summary, PV, ESS, PUMP, clearLog, fault, poke, mqttPub, GX, URL_, docker, WORK, writeFileSync, rows, gwLog } from './lib.mjs';
const only = process.argv.slice(2), admin = await person('admin'), oper = await person('oper', { width: 390 });
const ALWAYS = 'between("00:00", "24:00")';
const rule = (id, layer, then, over = {}) => ({ id, mode: 'armed', enabled: true, layer, target: { device: 'pump', command: 'run_at' }, kind: 'condition', when: ALWAYS, then: { params: { value: then } }, else: null,
  timing: { every_s: 2, debounce: 1, min_interval_s: 0, reassert_s: 5 }, ...over });
const lim = (s, a, b = a) => s.inv1.pct === a * 100 && s.inv2.pct === b * 100, free = s => s.inv1.enabled === 0 && s.inv2.enabled === 0;
const active = (p, id, ms = 20000) => until(async () => /Activ/.test(await p.line(id)), ms), idle = (p, id, ms = 30000) => until(async () => !/Activ|Se trimite|Se încheie/.test(await p.line(id)), ms);
const calm = async () => { for (const u of ['inv1', 'inv2', 'pump']) await fault(u); for (const a of (await admin.api(URL_)).j.quick_actions) await admin.api(URL_ + '/' + a.id + '/stop', {}); await sleep(2500); };
const gone = r => admin.api('/api/rules/' + r, null, 'DELETE');
const put = async r => { await gone(r.id); const x = await admin.api('/api/rules', r); if (!x.ok) throw new Error(JSON.stringify(x.j)); };
const leases = async () => (await admin.api('/api/writes/leases')).j;
const C = {
  async again() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 20 });
    const t = now(); await oper.press('a'); await active(oper, 'a'); await sleep(10000);
    const before = (await oper.one('a')).active.remaining_s; const said = 'over the API: ' + (await oper.api(URL_ + '/a/run', {})).status; await sleep(1500);   // the tile itself has only Stop
    const l = (await oper.one('a')).active?.remaining_s, line = await oper.line('a');
    row('press again while active: the time starts again', before < 11 && l > 16 && lim(await sim(), 0), 'before ' + before + ' s; asked: ' + said.slice(0, 90) + ' | ' + line, await wrote(t));
    await sleep(12000); const mid = await sim();
    row('…and the first end does not come', lim(mid, 0) && mid.inv1.enabled === 1, await oper.line('a'), '');
    await idle(oper, 'a'); row('…one end', free(await sim()) && (await wrote(t)).filter(x => /10000/.test(x)).length === 2, await oper.line('a'), await wrote(t));
  },
  async two() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 20 });
    await make(admin, { id: 'b', label: 'Jumătate', target: PV(50), duration_s: 20 });
    await until(() => admin.tile('b').count()); await until(() => oper.tile('b').count());
    for (const u of ['inv1', 'inv2']) await fault(u, 'slow');
    let t = now(); await Promise.all([oper.press('a'), admin.press('a')]);
    await sleep(400); const lines = [await oper.line('a'), await admin.line('a')]; await sleep(9000);
    const toasts = [await oper.toast(), await admin.toast()]; const w = await wrote(t);
    row('two browsers press the same action at once', w.filter(x => /40232=\[0/.test(x)).length === 2 && lim(await sim(), 0), lines.join(' / ') + ' | toasts: ' + toasts.join(' / ') + ' | then ' + await oper.line('a') + ' / ' + await admin.line('a'), w);
    await calm(); t = now();
    await Promise.all([oper.press('a'), admin.press('b')]); await sleep(6000);
    const s = await sim(), rowsA = [await oper.line('a'), await oper.line('b')], who = lim(s, 0) ? 'a' : lim(s, 50) ? 'b' : 'mixed ' + s.inv1.pct + '/' + s.inv2.pct;
    const v = [await oper.one('a'), await oper.one('b')];
    const truth = ['inv1', 'inv2'].every((u, i) => { const held = s[u].pct === 0 ? 0 : 1; return v[held].active?.units.includes(u) && !v[1 - held].active?.units.includes(u); });
    row('two actions on one setting at once: active is what the device holds', truth, 'a: ' + rowsA[0] + ' | b: ' + rowsA[1], [...await wrote(t), 'holds ' + who], 'a: ' + v[0].last?.reason + ' / b: ' + v[1].last?.reason);
    await sleep(20000); row('…and both end once', free(await sim()), await oper.line('a') + ' | ' + await oper.line('b'), await wrote(t));
  },
  async away() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 14 });
    await until(() => oper.tile('a').count());
    for (const u of ['inv1', 'inv2']) await fault(u, 'silent');
    let t = now(); await oper.press('a'); await until(async () => /Nu a reușit/.test(await oper.line('a')), 60000);
    row('devices away before the press', /Nu a reușit: dispozitivul nu răspunde/.test(await oper.line('a')) && !(await wrote(t)).length && !(await oper.one('a')).active, await oper.line('a') + ' after ' + Math.round(now() - t) + ' s | toast: ' + await oper.toast(), await wrote(t) + ' (nothing)', (await oper.one('a')).last?.reason);
    await calm(); await sleep(3000);
    t = now(); await oper.press('a'); await active(oper, 'a'); for (const u of ['inv1', 'inv2']) await fault(u, 'silent'); await sleep(5000);
    const mid = await oper.line('a'); for (const u of ['inv1', 'inv2']) await fault(u);
    await sleep(3000); await idle(oper, 'a', 40000); row('away during, back before the end', free(await sim()), 'while away: ' + mid + ' | after: ' + await oper.line('a'), await wrote(t));
    t = now(); await sleep(2500); await oper.press('a'); await active(oper, 'a'); for (const u of ['inv1', 'inv2']) await fault(u, 'silent');
    await until(async () => /Se încheie/.test(await oper.line('a')), 40000); await sleep(12000); const end = await oper.line('a'), held = await sim();
    const again = await oper.api(URL_ + '/a/stop', {});
    row('away at the end: it stays "ending"', /Se încheie: valoarea sigură nu este încă confirmată/.test(end) && lim(held, 0), end + ' | Stop meanwhile: ' + again.status + ' ' + again.j?.reason, await wrote(t));
    for (const u of ['inv1', 'inv2']) await fault(u); const b = now(); await idle(oper, 'a', 60000);
    row('…back: the safe value goes out', free(await sim()), 'after ' + Math.round(now() - b) + ' s: ' + await oper.line('a'), await wrote(b));
  },
  async gxaway() {
    await make(admin, { id: 'g', label: 'Încarcă acum', target: ESS(3000), duration_s: 14 });
    await until(() => oper.tile('g').count());
    docker('pause', 'mbg-next-gxsim'); await sleep(26000);
    let t = now(); await oper.press('g'); await until(async () => /Nu a reușit|Activ/.test(await oper.line('g')), 40000);
    const l1 = await oper.line('g'), v1 = await oper.one('g'); docker('unpause', 'mbg-next-gxsim'); await sleep(4000);
    row('GX away before the press', /Nu a reușit/.test(l1), l1 + ' | lease: ' + JSON.stringify(v1.active), await wrote(t), v1.last?.reason);
    await until(async () => (await admin.api('/api/devices/gx')).j && true); await calm(); await sleep(6000);
    t = now(); await oper.press('g'); await active(oper, 'g'); docker('pause', 'mbg-next-gxsim');
    await until(async () => /Se încheie/.test(await oper.line('g')), 60000); await sleep(8000); const end = await oper.line('g');
    row('GX away at the end: "ending"', /Se încheie/.test(end), end, await wrote(t));
    docker('unpause', 'mbg-next-gxsim'); await idle(oper, 'g', 60000); await sleep(1000);
    row('…back: the GX has the safe value', gxLast() === 0, await oper.line('g'), await wrote(t));
    t = now(); await sleep(2000); await oper.press('g'); await active(oper, 'g'); docker('stop', '-t', '1', 'mbg-next-broker'); await sleep(18000);
    const l3 = await oper.line('g'); docker('start', 'mbg-next-broker'); await idle(oper, 'g', 90000); await sleep(1500);
    row('the broker goes away during, back after the end', gxLast() === 0, 'without the broker: ' + l3 + ' | after: ' + await oper.line('g'), await wrote(t));
  },
  async oneunit() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 45 });      // the silent unit is waited for about 30 s
    await until(() => oper.tile('a').count());
    await fault('inv2', 'silent'); let t = now(); await oper.press('a'); await until(async () => (await sim()).inv1.enabled === 1, 8000); await until(async () => /Activă/.test(await oper.line('a')), 6000); let l = await oper.line('a'); const v0 = await oper.one('a');
    await oper.stop('a'); await until(async () => !(await oper.one('a')).active && !(await oper.one('a')).sending, 12000); const took = Math.round(now() - t); await sleep(1500); const l1 = await oper.line('a'); let s = await sim();
    row('…Stop can be used while the other unit is waited for', /Activă, mai sunt/.test(l) && v0.sending && v0.active?.units.join() === 'inv1' && took < 20 && !/Se trimite/.test(l1) && (free(s) || /Se încheie/.test(l1)), l + ' | after Stop, ' + took + ' s after the press: ' + l1 + ' | toast: ' + await oper.toast(), await wrote(t), (await oper.one('a')).last);
    // both are on one line: while the silent one holds it, the end of the other waits for it, and says so
    await sleep(Math.max(0, 40000 - (now() - t) * 1000)); s = await sim(); row('…the written unit gets its safe value as soon as the line is free', free(s), await oper.line('a'), await wrote(t));
    await fault('inv2'); await sleep(35000); s = await sim(); row('…and the unit that waited is not written later', free(s) && !(await wrote(t)).some(x => x.startsWith('inv2')), await oper.line('a'), await wrote(t));
    await fault('inv2', 'silent'); t = now(); await oper.press('a'); await until(async () => /Nu a reușit/.test(await oper.line('a')), 90000); await sleep(500); l = await oper.line('a'); s = await sim();
    row('one unit of the group away', /1 din 2/.test(l) && s.inv1.pct === 0 && s.inv2.pct === 10000, l + ' | toast: ' + await oper.toast(), await wrote(t));
    await fault('inv2'); await oper.stop('a'); await idle(oper, 'a'); row('…Stop', free(await sim()), await oper.line('a'), await wrote(t)); await sleep(2500);
    await fault('inv2', 'deaf'); t = now(); await oper.press('a'); await active(oper, 'a', 60000); await sleep(1500); l = await oper.line('a'); s = await sim();
    row('one unit applies and never answers', s.inv2.pct === 0 && (await oper.one('a')).active?.units.includes('inv2'), l, await wrote(t));
    await fault('inv2', 'silent'); await oper.stop('a'); await sleep(16000); l = await oper.line('a');
    row('…Stop while it is away: ending', /Se încheie/.test(l), l + ' | toast: ' + await oper.toast(), await wrote(t));
    await fault('inv2'); await idle(oper, 'a', 60000); row('…back: both free', free(await sim()), await oper.line('a'), await wrote(t));
    await sleep(2000); await fault('inv2', 'refuse'); t = now(); await oper.press('a'); await active(oper, 'a', 40000); await sleep(800); l = await oper.line('a');
    row('one unit refuses the write', /1 din 2/.test(l) && !(await oper.one('a')).active?.units.includes('inv2'), l, await wrote(t));
    await fault('inv2', 'ignore'); await oper.press('a'); await sleep(6000); l = await oper.line('a');
    row('one unit answers and keeps its value', /1 din 2/.test(l), l, await wrote(t)); await fault('inv2'); await calm();
  },
  async outside() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 20 });
    await make(admin, { id: 'g', label: 'Încarcă acum', target: ESS(3000), duration_s: 16 });
    await until(() => oper.tile('g').count());
    let t = now(); await oper.press('a'); await active(oper, 'a');
    const r = await admin.api('/api/devices/inv1/commands/power_limit', { value: 50, revert_s: 0 }); await sleep(5000); let l = await oper.line('a');
    row('another controller writes one unit through the gateway', /Invertor 1/.test(l) && (await sim()).inv1.pct === 5000, r.status + ' | ' + l, await wrote(t));
    await idle(oper, 'a', 40000); await sleep(1500); let s = await sim();
    row('…the end touches only what is still the action\'s', s.inv1.pct === 5000 && s.inv1.enabled === 1 && s.inv2.enabled === 0, await oper.line('a'), await wrote(t));
    await admin.api('/api/devices/inv1/commands/power_limit', { value: 100, revert_s: 0 }); await sleep(2500);
    t = now(); await oper.press('a'); await active(oper, 'a'); await poke('inv1', 40232, 5000); await mqttPub(GX, '{"value": -2000}'); await sleep(5000); l = await oper.line('a');
    row('another controller writes directly to the inverter', /Activ/.test(l), l, await wrote(t));
    await idle(oper, 'a', 40000); row('…the end writes the safe value over it, as it said', free(await sim()), await oper.line('a'), await wrote(t));
    t = now(); await oper.press('g'); await active(oper, 'g'); await mqttPub(GX, '{"value": -2000}'); await sleep(4000); l = await oper.line('g'); await idle(oper, 'g', 40000); await sleep(800);
    row('another controller writes directly to the GX', gxLast() === 0, l + ' | after: ' + await oper.line('g'), await wrote(t));
  },
  async rules() {
    await put(rule('comfort', 'schedule', 30)); await until(async () => (await sim()).pump.freq === 3000, 20000);
    await make(admin, { id: 'p', label: 'Pompa la 20 Hz', target: PUMP(20), duration_s: 16 });
    await make(admin, { id: 'pp', label: 'Pompa la 20 Hz, cu pauză', target: PUMP(20), duration_s: 16, pause_rules: true });
    await until(() => oper.tile('pp').count());
    let t = now(), said = await oper.press('p'); await until(async () => /Nu a reușit/.test(await oper.line('p')));
    row('a rule holds the setting, no pause option', /regulă/.test(await oper.line('p')) && !(await wrote(t)).some(x => /2000/.test(x)), said.slice(0, 330) + ' | ' + await oper.line('p'), await wrote(t));
    t = now(); said = await oper.press('pp'); await active(oper, 'pp'); await sleep(8000); const during = (await sim()).pump.freq;
    await idle(oper, 'pp', 30000); await until(async () => (await sim()).pump.freq === 3000 && (await sim()).pump.word === 6, 15000); let s = await sim();
    row('with the pause option: the rule waits, then drives again', during === 2000 && s.pump.freq === 3000, said + ' | ' + await oper.line('pp'), await wrote(t));
    t = now(); await oper.press('pp'); await active(oper, 'pp'); await oper.stop('pp'); await idle(oper, 'pp'); const ok = await until(async () => (await sim()).pump.freq === 3000, 15000);
    row('…Stop gives the rule back at once', ok, await oper.line('pp'), await wrote(t));
    t = now(); await oper.press('pp'); await active(oper, 'pp'); await admin.api('/api/devices/pump/commands/run_at', { value: 25, override_s: 60 }); await sleep(4000); const l = await oper.line('pp'); s = await sim();
    await sleep(20000); const s2 = await sim();
    row('…taken over by a controller that pauses the rule itself', /mai devreme/.test(l), l + ' | later: ' + await oper.line('pp'), [...await wrote(t), 'at 4 s: ' + s.pump.freq, 'at 24 s: ' + s2.pump.freq]);
    await gone('comfort'); await sleep(3000); await admin.api('/api/devices/pump/commands/run_at', { value: 0 }); await sleep(1500);
    await put(rule('guard', 'safety', 10)); await until(async () => (await sim()).pump.freq === 1000, 20000); await sleep(1500);
    t = now(); said = await oper.press('pp'); await until(async () => /Nu a reușit/.test(await oper.line('pp')));
    row('a safety rule holds it: refused also with the pause option', /siguranță|protecție/i.test(await oper.line('pp')) && !(await wrote(t)).some(x => /2000/.test(x)), said.slice(0, 400) + ' | ' + await oper.line('pp'), await wrote(t));
    await gone('guard'); await sleep(3000); await admin.api('/api/devices/pump/commands/run_at', { value: 0 }); await sleep(1500);
    t = now(); await oper.press('p'); await active(oper, 'p'); await put(rule('guard', 'safety', 10)); const took = await until(async () => (await sim()).pump.freq === 1000, 15000); await sleep(3500); const l4 = await oper.line('p'); await sleep(16000); s = await sim();
    row('a safety rule armed during the action takes it, and the end does not undo it', took && s.pump.freq === 1000 && s.pump.word === 6, l4 + ' | later: ' + await oper.line('p'), await wrote(t));
    await gone('guard'); await sleep(3000); await admin.api('/api/devices/pump/commands/run_at', { value: 0 });
  },
  async sequence() {
    await admin.api('/api/sequences/soak', null, 'DELETE');
    const q = await admin.api('/api/sequences', { id: 'soak', label: 'Udare', steps: [{ command: { device: 'pump', name: 'run_at', params: { value: 15 } } }, { wait_s: 8 }, { command: { device: 'pump', name: 'run_at', params: { value: 0 } } }], on_abort: [{ command: { device: 'pump', name: 'run_at', params: { value: 0 } } }] });
    if (!q.ok) throw new Error(JSON.stringify(q.j));
    await make(admin, { id: 's', label: 'Udare', target: { sequence: 'soak' } }); await until(() => oper.tile('s').count());
    let t = now(), said = await oper.press('s'); await until(async () => /pasul/.test(await oper.line('s'))); const l = await oper.line('s'); await idle(oper, 's', 40000); await until(async () => !/pasul/.test(await oper.line('s')), 40000);
    let s = await sim(); row('a sequence runs to its end', s.pump.word === 1 && (await wrote(t)).some(x => /1500/.test(x)), said + ' | ' + l + ' | ' + await oper.line('s'), await wrote(t));
    t = now(); await oper.press('s'); await until(async () => /pasul/.test(await oper.line('s')) && (await sim()).pump.freq === 1500); await oper.stop('s'); await sleep(1000); await until(async () => !/pasul|Se trimite/.test(await oper.line('s')), 30000); await sleep(500);
    row('…Stop runs its undo steps', (await sim()).pump.word === 1, await oper.line('s'), await wrote(t));
  },
  async roles() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 30 }); const view = await person('view'); await until(() => view.tile('a').count());
    let t = now(); const shut = await view.tile('a').locator('.qa-go').isDisabled(), r = await view.api(URL_ + '/a/run', {}), r2 = await view.api(URL_ + '/a/stop', {});
    row('viewer', shut && r.status === 403 && r2.status === 403 && !(await wrote(t)).length, 'disabled=' + shut + ', run ' + r.status + ', stop ' + r2.status + ': ' + (await view.page.locator('#actionsPage').innerText()).slice(0, 160), await wrote(t) + ' (nothing)');
    const m = [await oper.api(URL_, { label: 'x', target: PV(1) }), await oper.api(URL_ + '/a', { label: 'x', target: PV(1) }, 'PUT'), await oper.api(URL_ + '/a', null, 'DELETE'), await oper.api(URL_ + '/order', { ids: ['a'] }, 'PUT')].map(x => x.status);
    row('operator: presses, never defines', m.every(x => x === 403) && await oper.page.locator('#actionsAdd').isHidden(), 'create/edit/delete/order: ' + m, '');
    await oper.press('a'); await active(oper, 'a'); await until(async () => /Activ/.test(await view.line('a')), 8000);
    row('a viewer sees it active, without Stop', /Activ/.test(await view.line('a')) && !(await view.tile('a').locator('.qa-stop:not([disabled])').count()), await view.line('a'), await wrote(t));
    const anon = await fetch('http://10.231.77.10:8080' + URL_ + '/a/run', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' } }); row('nobody logged in', anon.status === 401, anon.status, '');
    await admin.stop('a'); await idle(admin, 'a'); await view.ctx.close();
  },
  async login() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 30 }); const p = await person('oper'); await until(() => p.tile('a').count());
    p.dlg.manual = true; const t = now(); await p.tile('a').locator('.qa-go').click(); await until(() => p.dlg.seen.length); await p.ctx.clearCookies();
    await p.page.evaluate(() => window.app._dialogAnswer(true)); await sleep(3000);
    const said = (await p.page.locator('body').innerText()).replace(/\s+/g, ' '), where = p.page.url();
    row('the login ends while the question is open', !(await wrote(t)).length && /Autentific|Conect|parol/i.test(said), where + ' | toast: ' + await p.toast() + ' | ' + said.slice(0, 200), await wrote(t) + ' (nothing)'); await p.ctx.close();
  },
  async writesoff() {
    await make(admin, { id: 'a', label: 'Fără export', target: PV(0), duration_s: 20 }); await until(() => oper.tile('a').count());
    const sec = (await admin.api('/api/config/security')).j, set = on => admin.api('/api/config/security', { ...sec, allow_writes: on });
    let t = now(), r = await set(false); await oper.press('a'); await sleep(2500);
    row('writes off: a press is refused', /scri/i.test(await oper.toast()) && !(await wrote(t)).length, r.status + ' ' + await oper.line('a') + ' | toast: ' + await oper.toast(), await wrote(t) + ' (nothing)');
    await set(true); await sleep(500); t = now(); await oper.press('a'); await active(oper, 'a'); await set(false); await oper.stop('a'); await idle(oper, 'a');
    row('writes turned off during: Stop still returns it', free(await sim()), await oper.line('a'), await wrote(t));
    await set(true); await sleep(2500); t = now(); await oper.press('a'); await active(oper, 'a'); await set(false); await sleep(20000); await idle(oper, 'a');
    row('…and so does the natural end', free(await sim()), await oper.line('a'), await wrote(t)); await set(true);
  },
  async clock() {
    const step = v => writeFileSync(WORK + '/clock/offset', String(v)); await put(rule('comfort', 'schedule', 30)); await until(async () => (await sim()).pump.freq === 3000, 20000);
    await make(admin, { id: 'pp', label: 'Pompa la 20 Hz, cu pauză', target: PUMP(20), duration_s: 30, pause_rules: true }); await until(() => oper.tile('pp').count());
    for (const v of [3600, -3600]) {
      const t = now(); await oper.press('pp'); await active(oper, 'pp'); await sleep(3000); step(v); await sleep(12000); const s = await sim(), l = await oper.line('pp');
      await idle(oper, 'pp', 40000); const took = Math.round(now() - t), back = await until(async () => (await sim()).pump.freq === 3000, 15000);
      row('the clock steps by ' + v + ' s during an action with a paused rule', s.pump.freq === 2000 && took > 26 && took < 42 && back, l + ' | ended after ' + took + ' s: ' + await oper.line('pp'), await wrote(t));
      step(0); await sleep(6000); if (!(await oper.login()).ok) throw new Error('login'); }
    await gone('comfort'); await sleep(2000); await admin.api('/api/devices/pump/commands/run_at', { value: 0 });
  },
};
for (const k of Object.keys(C)) { if (only.length && !only.includes(k)) continue; try { await calm(); await clearLog(); await C[k](); } catch (e) { row('case ' + k + ' ran to the end', false, String(e).slice(0, 400), ''); } }
for (const p of [admin, oper]) row(p.user + ': console errors', !p.errs.filter(e => !/40[139]|50[23]|422/.test(e)).length, [...new Set(p.errs)].join(' | ') || 'none', '');
await calm(); await close(); process.exit(summary() ? 1 : 0);
