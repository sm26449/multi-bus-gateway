// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// ADR-0082, on equipment that answers: an on / off switch made through the page, pressed on the page and over
// MQTT, moved by somebody else at the pump; a button over MQTT; what is refused.   OUT=<dir> node switch.mjs
import { person, make, row, sim, wrote, until, sleep, now, poke, fault, docker, mqttPub, close, summary, PV, URL_ } from './lib.mjs';
const OUT = process.env.OUT, a = await person('admin'), shot = (p, n) => OUT && p.page.screenshot({ path: OUT + '/' + n + '.png' });
const kept = t => { try { return JSON.parse(docker('exec', 'mbg-next-broker', 'mosquitto_sub', '-t', t, '-C', '1', '-W', '3')); } catch (e) { return null; } };
await fault('pump'); await poke('pump', 8192, 1);                   // stopped, whatever ran before
const old = await a.one('pompa'); if (old?.id) await a.api(URL_ + '/pompa', null, 'DELETE');
const P = a.page, box = P.locator('#quickModal');

// made in the window
if (await P.locator('#actionsFirst').count()) await P.locator('#actionsFirst').click(); else await P.locator('#actionsAdd').click();
await box.locator('#qe-label').fill('Pompa');
await box.locator('input[name=qe-type][value=switch]').check();
await box.locator('#qe-place').selectOption('d:pump');
await box.locator('#qe-command').selectOption('run');
await box.locator('#qep_value').selectOption('1'); await box.locator('#qeo_value').selectOption('0');
await until(async () => (await box.locator('#qe-now').innerText()).length > 0, 8000);
await box.locator('#qe-mqtt').check();
const said = await box.locator('#qe-now').innerText();
await box.locator('.qe-type').scrollIntoViewIfNeeded(); await shot(a, 'editor-comutator'); await box.locator('#qe-now').scrollIntoViewIfNeeded(); await shot(a, 'editor-stare'); await box.locator('#qe-topics').scrollIntoViewIfNeeded(); await shot(a, 'editor-mqtt');
row('the window says what the pump is now', /Acum: Oprit/.test(said), said, (await sim()).pump.word);
await box.locator('#quickSave').click(); await until(async () => !(await P.locator('#quickModal.active').count()), 8000);
const made = await a.one('pompa'); row('saved', made?.type === 'switch' && made.mqtt === true, await P.locator('#quickFeedback').innerText(), '', JSON.stringify(made?.off));
if (!made?.id) { await close(); summary(); process.exit(1); }

const sw = p => p.tile('pompa').locator('[role=switch]'), checked = async p => (await sw(p).count()) ? sw(p).getAttribute('aria-checked') : 'none';
await until(async () => (await checked(a)) === 'false', 10000);
let t = now(); a.dlg.manual = true; a.dlg.seen.length = 0; await sw(a).click(); await until(() => a.dlg.seen.length, 8000); await sleep(400);
const focus = await P.evaluate(() => document.activeElement.id); await shot(a, 'intrebare-pornire');
await P.locator('#appDialog .modal-body').click(); await P.keyboard.press('Enter'); await sleep(1200);
row('the question has Cancel under the keyboard, and Enter from its body sends nothing', focus === 'appDialogCancel' && !(await wrote(t)).length && await P.locator('#appDialog.active').count() === 1, focus + ' | ' + a.dlg.seen[0].details.join(' '), await wrote(t));
await P.locator('#appDialogOk').click(); a.dlg.manual = false;
await until(async () => (await checked(a)) === 'true', 20000);
row('on, from the page', (await checked(a)) === 'true' && (await sim()).pump.word === 6, await a.line('pompa'), await wrote(t));
await shot(a, 'pornit');
let k; await until(() => (k = kept('mbg/actions/pompa/state'))?.state === 'ON', 10000); row('…and the broker says ON', k?.state === 'ON', JSON.stringify(k), '');

// somebody else, at the pump
await poke('pump', 8192, 1); await until(async () => (await checked(a)) === 'false', 40000); row('stopped at the pump: the switch follows', (await checked(a)) === 'false', await a.line('pompa'), 'word=' + (await sim()).pump.word);

// from another program
t = now(); mqttPub('mbg/actions/pompa/set', 'ON'); await until(async () => (await sim()).pump.word === 6, 15000); await until(async () => (await checked(a)) === 'true', 15000);
row('ON over MQTT', (await sim()).pump.word === 6 && (await checked(a)) === 'true', await a.line('pompa'), await wrote(t));
t = now(); const msg = '{"do":"off","id":"press-' + Math.round(t) + '","source":"ha"}'; mqttPub('mbg/actions/pompa/set', msg); await until(async () => (await sim()).pump.word === 1, 15000); const once = (await wrote(t)).length; mqttPub('mbg/actions/pompa/set', msg); await sleep(3000);
row('OFF over MQTT, delivered twice, is one press', (await sim()).pump.word === 1 && (await wrote(t)).length === once, await a.line('pompa'), await wrote(t));
t = now(); mqttPub('mbg/actions/pompa/set', 'TOGGLE'); await sleep(3000);
row('TOGGLE writes nothing', !(await wrote(t)).length, '', await wrote(t));
// the last word wins, whatever is under way
await fault('pump', 'slow'); t = now(); mqttPub('mbg/actions/pompa/set', 'ON'); await sleep(300); mqttPub('mbg/actions/pompa/set', 'OFF'); await until(async () => (await wrote(t)).some(x => /8192=\[6\]/.test(x)) && (await sim()).pump.word === 1, 60000); await sleep(2000);
row('OFF while ON is being sent: it ends off', (await sim()).pump.word === 1, await a.line('pompa'), await wrote(t)); await fault('pump');
await until(async () => (await checked(a)) === 'false', 40000);
const ha = kept('homeassistant/switch/mbg_actions/pompa/config'); row('Home Assistant finds it', ha?.command_topic === 'mbg/actions/pompa/set', ha?.name, '');

// not read any more
await fault('pump', 'silent'); await until(async () => (await a.tile('pompa').locator('.qa-two').count()) > 0, 90000);
row('a pump that does not answer is not said to be on or off', await a.tile('pompa').locator('.qa-two button').count() === 2, await a.line('pompa'), '');
await shot(a, 'stare-necunoscuta');
a.dlg.seen.length = 0; await a.tile('pompa').locator('.qa-two button').first().click(); await sleep(1500); await a.settled('pompa', 60000); await sleep(500);
row('a press then says why it failed', /Nu a reușit|Neconfirmată/.test(await a.line('pompa')), await a.line('pompa') + ' | ' + await a.toast(), ''); await fault('pump');

// a button with a time, with what Stop writes; and pictures
await make(a, { id: 'fara-export', label: 'Fără export', icon: 'sun', color: 'amber', target: PV(0), duration_s: 1800, mqtt: true });
await make(a, { id: 'jumatate', label: 'Invertoare la 50 %', icon: 'speedometer2', color: 'blue', target: PV(50), duration_s: 3600 });
t = now(); mqttPub('mbg/actions/fara-export/set', 'PRESS'); await until(async () => /Activ/.test(await a.line('fara-export')), 20000); await sleep(1500);
const more = await a.tile('fara-export').innerText(), body = await a.tile('fara-export').locator('button').count();
row('an active button: only Stop can be pressed, and it says what it writes', body === 1 && /La oprire se scrie/.test(more), more, await wrote(t));
await until(async () => (await sw(a).count()) === 1, 60000); mqttPub('mbg/actions/pompa/set', 'ON'); await until(async () => (await checked(a)) === 'true', 20000); await sleep(1000);
await shot(a, 'actiuni-desktop-intunecat');
for (const [width, theme] of [[1360, 'light'], [390, 'dark'], [390, 'light']]) { const p = await person('oper', { width, theme }); await until(() => p.tile('pompa').count()); await sleep(2500); await shot(p, 'actiuni-' + (width < 500 ? 'telefon' : 'desktop') + '-' + (theme === 'dark' ? 'intunecat' : 'luminos'));
  const wide = await p.page.evaluate(() => document.documentElement.scrollWidth - innerWidth); row(width + ' ' + theme + ' fits', wide <= 0 && !p.errs.length, String(wide), '', p.errs.join('|')); }
mqttPub('mbg/actions/fara-export/set', 'STOP'); await until(async () => !/Activ/.test(await a.line('fara-export')), 20000); mqttPub('mbg/actions/pompa/set', 'OFF'); await until(async () => (await sim()).pump.word === 1, 15000);
row('STOP over MQTT returns the safe value', (await sim()).inv1.pct === 10000 && !/Activ/.test(await a.line('fara-export')), await a.line('fara-export'), '');
await until(async () => (await a.one('fara-export')).state === 'idle', 30000); t = now(); mqttPub('mbg/actions/fara-export/set', 'PRESS'); mqttPub('mbg/actions/fara-export/set', 'STOP'); await sleep(9000);
{ const s = await sim(), v = await a.one('fara-export'); row('STOP right behind PRESS: nothing is left active', s.inv1.pct === 10000 && s.inv2.pct === 10000 && !v.active, v.state, await wrote(t)); }
await until(async () => (await a.api(URL_ + '/fara-export', null, 'DELETE')).ok, 20000); await sleep(1500); row('deleted: nothing is left on the broker', kept('mbg/actions/fara-export/state') === null, '', '');
row('no error in the page', !a.errs.filter(x => !/50[0-9]|409|422/.test(x)).length, a.errs.join(' | '), '');
await close(); process.exit(summary() ? 1 : 0);
