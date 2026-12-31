// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What the Status page calls a problem (ui/js/status-model.js), with no
// browser: night, standby, a cold start, rules, folding, outputs, config.
//
//   node tools/e2e/status_model_test.mjs
import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const M = require('../../ui/js/status-model.js');

let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond && extra ? ' — ' + JSON.stringify(extra) : ''}`);
};
const dev = (id, o = {}) => ({ id, name: id, enabled: true, health: 'ok', data_health: 'ok', connected: true, ...o });
const keys = m => m.issues.map(i => i.key);
const run = (snap, memo = {}) => M.assess({ now: 1000, ...snap }, memo);

// night: inverters the aggregator counted asleep are no problem, nor is their installation
{
  const m = run({ status: { devices: [dev('pv-u1', { endpoint_id: 'pv', health: 'down', asleep: true }), dev('pv-u2', { endpoint_id: 'pv', health: 'down', asleep: true }), dev('umg')],
                            endpoints: [{ id: 'pv', status: 'asleep', units_online: 0, units_total: 2, units_asleep: 2 }] } });
  check('night: no issue', m.issues.length === 0, keys(m));
  check('night: asleep counts online in the pill', m.pills.devices.n === 3 && m.pills.devices.asleep === 2, m.pills.devices);
  check('night: installation counts as up', m.pills.installations.n === 1);
}
// dusk: they still answer over one way and the other is quiet with the sun; the rules that read it are stale by night (NIGHT-SRC-1)
{
  const rule = { id: 'ov', mode: 'armed', enabled: true, live: { state: 'stale', units: { 'pv-u1': {} } } };
  const go = o => run({ status: { devices: [dev('pv-u1', o)] }, rules: [rule] });
  check('dusk: a rule on a sleeping source is no problem', go({ sources_asleep: ['api_3p'] }).issues.length === 0);
  check('day: the same rule is said', keys(go({})).includes('rule:ov'));
  const meter = run({ status: { devices: [dev('pv-u1', { sources_asleep: ['api_3p'] }), dev('grid')] }, rules: [{ ...rule, reads: ['grid'] }] });
  check('night: a rule that reads a device that does not sleep is said', keys(meter).includes('rule:ov'));
}
// night without a location: the installation is offline, said once, with the hint; its units fold into it
{
  const m = run({ status: { devices: [dev('pv-u1', { endpoint_id: 'pv', health: 'down' }), dev('pv-u2', { endpoint_id: 'pv', health: 'down' })],
                            endpoints: [{ id: 'pv', name: 'PV', status: 'offline', units_online: 0, units_total: 2, units_asleep: null, inverters: true }] } });
  check('no location: one line for the installation', keys(m).join() === 'inst:pv', keys(m));
  check('no location: the hint', m.issues[0].what.k === 'status.why.instOfflineNoSun');
  check('no location: devices tab still marked', m.pills.devices.sev === 'error');
  const bank = run({ status: { devices: [], endpoints: [{ id: 'b', status: 'offline', units_total: 2, units_asleep: null, inverters: false }] } });
  check('no inverters: no sleep hint', bank.issues[0].what.k === 'status.why.instOffline');
}
// standby: nothing polls, nothing is red
{
  const m = run({ health: { role: { role: 'standby' } },
                  status: { devices: [dev('a', { health: 'down' }), dev('b')], endpoints: [{ id: 'pv', status: 'offline', units_total: 2 }] },
                  vm: [{ name: 'vm', port: 502, enabled: true, running: false }],
                  rules: [{ id: 'r', enabled: true, mode: 'armed', live: { state: 'stale', error: 'x' } }] });
  check('standby: no issues', m.issues.length === 0, keys(m));
  check('standby: flagged', m.standby === true);
  check('standby: rule word', m.rules[0].word === 'standby');
}
// a virtual meter waiting for the active gateway is not stopped
{
  const m = run({ status: { devices: [] }, vm: [{ name: 'vm', port: 502, enabled: true, running: false, waits_for_active: true }] });
  check('waits_for_active: no issue', m.issues.length === 0, keys(m));
}
// cold start: health (the Devices page word) wins over data_health
{
  const m = run({ status: { devices: [dev('a', { health: 'degraded', data_health: 'ok', connected: false })] } });
  check('cold start: degraded is a warning', m.issues.length === 1 && m.issues[0].sev === 'warn', m.issues);
}
// disabled devices and rules are never problems, whatever their last state
{
  const m = run({ status: { devices: [dev('a', { enabled: false, health: 'idle' })] },
                  rules: [{ id: 'r', enabled: false, mode: 'armed', live: { state: 'lowering', error: 'old' } }] });
  check('disabled: no issue', m.issues.length === 0, keys(m));
  check('disabled rule reads disabled', m.rules[0].word === 'disabled');
  check('disabled device out of the count', m.pills.devices.of === 0);
}
// rules: an error is an error when armed, a warning in shadow; stale only while its devices are awake
{
  const memo = {};
  const m = run({ status: { devices: [dev('pv-u1', { asleep: true, health: 'down' }), dev('inv2')] },
                  rules: [{ id: 'armed-err', enabled: true, mode: 'armed', live: { error: 'bad expr' } },
                          { id: 'shadow-err', enabled: true, mode: 'shadow', live: { error: 'bad expr' } },
                          { id: 'night', enabled: true, mode: 'armed', live: { state: 'stale', units: { 'pv-u1': {} } } },
                          { id: 'day', enabled: true, mode: 'armed', live: { state: 'stale', units: { 'inv2': {} } } },
                          { id: 'shadow-stale', enabled: true, mode: 'shadow', live: { state: 'stale', units: { 'inv2': {} } } }] }, memo);
  const sev = Object.fromEntries(m.issues.map(i => [i.key, i.sev]));
  check('armed rule error is an error', sev['rule:armed-err'] === 'error', sev);
  check('shadow rule error is a warning', sev['rule:shadow-err'] === 'warn', sev);
  check('stale on sleeping inverters is quiet', !('rule:night' in sev), sev);
  check('stale by day is a warning', sev['rule:day'] === 'warn', sev);
  check('shadow stale is quiet', !('rule:shadow-stale' in sev), sev);
  check('errors before warnings', m.issues[0].sev === 'error');
}
// rules reading what is not here: an armed one reading a missing device is
// red in one row (not beside its stale one); a missing field, or a shadow
// rule, is amber
{
  const gone = { in: 'signal', ref: 'nosuch.x', problem: 'no_device' };
  const field = { in: 'signal', ref: 'pv-u1.voltage_l1', problem: 'no_field', hint: 'voltage_l1_n' };
  const m = run({ status: { devices: [dev('pv-u1')] },
                  rules: [{ id: 'armed-gone', enabled: true, mode: 'armed', inputs: [gone], live: { state: 'stale', units: { 'pv-u1': {} } } },
                          { id: 'armed-field', enabled: true, mode: 'armed', inputs: [field], live: { state: 'normal' } },
                          { id: 'shadow-gone', enabled: true, mode: 'shadow', inputs: [gone], live: { state: 'stale' } },
                          { id: 'off-gone', enabled: false, mode: 'armed', inputs: [gone], live: {} }] });
  const sev = Object.fromEntries(m.issues.map(i => [i.key, i.sev]));
  check('inputs: armed rule reading a missing device is an error', sev['rule:armed-gone'] === 'error', sev);
  check('inputs: one row for it, not a second beside stale', keys(m).filter(k => k === 'rule:armed-gone').length === 1, keys(m));
  check('inputs: names what it reads', m.issues.find(i => i.key === 'rule:armed-gone').what.k === 'status.why.ruleInputsGone');
  check('inputs: a missing field is a warning', sev['rule:armed-field'] === 'warn', sev);
  check('inputs: a shadow rule is a warning', sev['rule:shadow-gone'] === 'warn', sev);
  check('inputs: a disabled rule is quiet', !('rule:off-gone' in sev), sev);
}
// rtu_tap stale is a warning; down an error
{
  const m = run({ status: { devices: [dev('tap', { health: 'stale' }), dev('x', { health: 'down' })] } });
  check('stale warns, down errs', m.issues.map(i => i.sev).join() === 'error,warn', m.issues);
}
// a bridge offline folds the devices behind it — unless they all sleep
{
  const devices = [dev('h1', { health: 'down' }), dev('h2', { health: 'down' }), dev('other', { health: 'down' })];
  const bridges = [{ id: 'br', name: 'Bridge', state: { status: 'offline' }, ports: [{ port: 1, devices: [{ id: 'h1' }, { id: 'h2' }] }] }];
  const m = run({ status: { devices }, bridges });
  check('bridge: one line + the unrelated device', keys(m).sort().join() === 'bridge:br,dev:other', keys(m));
  check('bridge: counts its down devices', m.issues.find(i => i.key === 'bridge:br').what.p.n === 2);
  const asleep = [dev('h1', { asleep: true, health: 'down' }), dev('h2', { asleep: true, health: 'down' })];
  check('bridge of sleeping devices: quiet', run({ status: { devices: asleep }, bridges }).issues.length === 0);
}
// every device of one MQTT input broker down: the broker, once
{
  const devices = [dev('m1', { health: 'down', mqtt_in_broker: 'user:pw@192.0.2.9' }), dev('m2', { health: 'down', mqtt_in_broker: 'user:pw@192.0.2.9' })];
  const m = run({ status: { devices } });
  check('broker: folded into one line', keys(m).join() === 'broker:user:pw@192.0.2.9', keys(m));
  check('broker: no credentials in the name', m.issues[0].name === '192.0.2.9', m.issues[0].name);
}
// latency: one slow answer is noise, two in a row a warning
{
  const memo = {};
  const snap = sample => ({ sample, status: { devices: [dev('a', { last_latency_ms: 2500, read_via: [{ timeout_s: 3 }] })] } });
  check('latency: first slow poll is quiet', run(snap(1), memo).issues.length === 0);
  check('latency: a repaint of the same poll is no second sample', run(snap(1), memo).issues.length === 0);
  const m = run(snap(2), memo);
  check('latency: second is a warning', m.issues.length === 1 && m.issues[0].what.k === 'status.why.slow', m.issues);
  const alerts = { status: { thresholds: { latency_ms: 500 } } };
  const memo2 = {};
  const s2 = sample => ({ sample, status: { devices: [dev('b', { last_latency_ms: 800 })] }, alerts });
  run(s2(1), memo2);
  check('latency: alerts threshold for a standalone device', run(s2(2), memo2).issues.length === 1);
}
// outputs: InfluxDB judged on confirmations, auth and drops
{
  const base = { enabled: true, connected: true };
  const k = influx => keys(run({ status: { devices: [], influxdb: { ...base, ...influx } } })).join();
  check('influx: auth failed, one line', k({ auth_failed: true, connected: false }) === 'influx.auth');
  check('influx: never confirmed since start errs', keys(run({ status: { devices: [], influxdb: { ...base, buffer_points: 9, last_confirm_age_s: null } }, res: { uptime_s: 900 } })).join() === 'influx.silent');
  check('influx: buffering warns', k({ buffer_points: 40, last_confirm_age_s: 5 }) === 'influx.buffer');
  check('influx: silent too long errs', k({ buffer_points: 40, last_confirm_age_s: 900 }) === 'influx.silent');
  check('influx: dropped is persistent', k({ dropped_total: 7 }) === 'influx.dropped');
  const memo = {};
  run({ status: { devices: [], mqtt: { enabled: true, connected: true, messages_failed: 1 } } }, memo);
  const m = M.assess({ now: 1002, status: { devices: [], mqtt: { enabled: true, connected: true, messages_failed: 3 } } }, memo);
  check('mqtt: failures growing warn', keys(m).join() === 'mqtt.loss', keys(m));
  const later = M.assess({ now: 1100, status: { devices: [], mqtt: { enabled: true, connected: true, messages_failed: 3 } } }, memo);
  check('mqtt: and stop warning once they stop', later.issues.length === 0, keys(later));
}
// OPC UA: a grace period after start; a 503 is not a failure
{
  const op = { enabled: true, running: false, error: '' };
  check('opcua: grace at start', run({ status: { devices: [] }, opcua: op, res: { uptime_s: 10 } }).issues.length === 0);
  check('opcua: error later', keys(run({ status: { devices: [] }, opcua: op, res: { uptime_s: 120 } })).join() === 'opcua');
  check('opcua: unknown uptime is still the grace', run({ status: { devices: [] }, opcua: op }).issues.length === 0);
  check('opcua: unavailable is quiet', run({ status: { devices: [] }, opcua: { unavailable: true } }).issues.length === 0);
}
// configuration
{
  check('config: saves disabled errs', run({ status: { devices: [], config: { saves_disabled: true } } }).issues[0].sev === 'error');
  const disk = storage => run({ status: { devices: [], storage } }).issues[0];
  check('disk: full errs, with the code the page translates', disk({ ok: false, state: 'full', why: { code: 'disk_full', where: 'config' } }).sev === 'error');
  check('disk: almost full warns', disk({ ok: true, state: 'low', why: { code: 'disk_low', mb: 40 } }).sev === 'warn');
  check('disk: fine is none', !disk({ ok: true, state: 'ok', why: null }));
  check('config: healed warns', run({ status: { devices: [], config: { healed_from_snapshot: true } } }).issues[0].sev === 'warn');
}
// a sequence aborted within the hour
{
  const seq = ended => [{ id: 's', last: [{ status: 'aborted', ended }] }];
  check('sequence: recent abort warns', run({ status: { devices: [] }, sequences: seq(900) }).issues.length === 1);
  check('sequence: old abort quiet', run({ status: { devices: [] }, sequences: seq(-5000) }).issues.length === 0);
}
// "since": the device's own time in state, else when the page first saw it
{
  const memo = {};
  const snap = now => M.assess({ now, status: { devices: [dev('a', { health: 'down', up_since_s: 240 })], mqtt: { enabled: true, connected: false } } }, memo);
  snap(1000);
  const m = snap(1030);
  const byKey = Object.fromEntries(m.issues.map(i => [i.key, i]));
  check('since: device uses up_since_s', byKey['dev:a'].since === 240 && !byKey['dev:a'].seen);
  check('since: others are seen for 30 s', byKey.mqtt.since === 30 && byKey.mqtt.seen === true, byKey.mqtt);
  check('since: older first within a severity', m.issues[0].key === 'dev:a');
}
// a command lane falling behind (ADR-0018 D14): one warning per lane, named
// after its device when the lane is one's, nothing on a standby
{
  const lanes = [{ lane: 'mqtt:gx/default', pending: 3, running: true, oldest_s: 17.4, max_age_s: 30 },
                 { lane: 'bus:/dev/ttyUSB0', pending: 1, running: false, oldest_s: 20, max_age_s: 30 }];
  const m = run({ status: { devices: [dev('gx', { name: 'Victron GX' })], command_lanes: lanes } });
  const byKey = Object.fromEntries(m.issues.map(i => [i.key, i]));
  const gx = byKey['lane:mqtt:gx/default'], bus = byKey['lane:bus:/dev/ttyUSB0'];
  check('lane: a warning per lane', gx && bus && gx.sev === 'warn' && bus.sev === 'warn', keys(m));
  check('lane: named after its device, opens it', gx.name === 'Victron GX' && gx.open.method === 'openDeviceDetail' && gx.open.args[0] === 'gx', gx);
  check('lane: a bus by its wire', bus.name === '/dev/ttyUSB0' && bus.open.method === 'statusTab', bus);
  check('lane: the numbers said', gx.what.k === 'status.why.laneLate' && gx.what.p.n === 3 && gx.what.p.s === 17 && gx.what.p.max === 30, gx.what);
  check('lane: devices tab marked', m.pills.devices.sev === 'warn');
  const sb = run({ status: { devices: [], command_lanes: lanes }, health: { role: { role: 'standby' } } });
  check('lane: a standby says nothing', !sb.issues.some(i => i.key.startsWith('lane:')), keys(sb));
  check('lane: none listed, nothing said', !run({ status: { devices: [] } }).issues.length);
}
// rules.recheck / commands.raw_lanes were removed in 3.97: an old status
// still carrying them says nothing
{
  check('removed switches: nothing said',
        !run({ status: { devices: [], rules_recheck: 'off', raw_lanes: 'off' } }).issues.length);
}
// levels and the titlebar count
{
  check('levels', ['warn', 'warning', 'error', 'critical', 'info', ''].map(M.normLevel).join() === 'warn,warn,error,error,info,info');
  const c = M.onlineCount([dev('a'), dev('b', { health: 'down' }), dev('c', { enabled: false }), dev('d', { asleep: true })]);
  check('titlebar: answering or asleep, of the enabled', c.online === 2 && c.total === 3, c);
}

// ADR-0054: every issue says its kind; a device issue carries its state, the
// cause of a degraded verdict and the age of its last read
{
  const m = run({ status: { devices: [dev('hp', { name: 'Heat pump', health: 'down', staleness_age_s: 23100, health_reason: 'timed out' }),
                                      dev('m', { health: 'degraded', health_cause: 'partial' }),
                                      dev('r', { health: 'degraded', health_cause: 'reconnecting' })] } });
  const by = Object.fromEntries(m.issues.map(i => [i.key, i]));
  check('state: down', by['dev:hp'].state === 'down' && by['dev:hp'].kind === 'device', by['dev:hp']);
  check('state: the cause names it', by['dev:m'].state === 'partial' && by['dev:r'].state === 'reconnecting');
  check('state: a partial device is a warning, a down one an error', by['dev:m'].sev === 'warn' && by['dev:hp'].sev === 'error');
  check('state: the last read age rides along', by['dev:hp'].lastReadAge === 23100);
  check('state: the driver reason is in the detail', String(by['dev:hp'].what.extra).includes('timed out'), by['dev:hp'].what);
}
// two rules blocked by the heat pump are drawn
// under it, nothing is hidden, the counts do not move
{
  const rules = [
    { id: 'heat-on-surplus', label: 'Heat on surplus', enabled: true, mode: 'armed', target: { device: 'hp', command: 'water_out_set' },
      live: { state: 'normal', error: 'the device did not answer the pre-write read' }, reads: ['umg'] },
    { id: 'floor-heat', label: 'Floor on PV', enabled: true, mode: 'shadow', target: { device: 'relay' },
      live: { state: 'normal', error: 'x' }, reads: ['hp', 'umg'] },
    { id: 'other', label: 'Other', enabled: true, mode: 'armed', target: { device: 'pv-u1' },
      live: { state: 'normal', error: 'bad param' }, reads: [] },
  ];
  const m = run({ status: { devices: [dev('hp', { name: 'Heat pump', health: 'down' }), dev('umg'), dev('relay'), dev('pv-u1')] }, rules });
  const k = keys(m);
  const at = k.indexOf('dev:hp');
  check('causes: the device first, both its rules right after it',
        [k[at + 1], k[at + 2]].sort().join() === 'rule:floor-heat,rule:heat-on-surplus', k);
  const kids = m.issues.filter(i => i.causedBy === 'dev:hp').map(i => i.key).sort();
  check('causes: a rule writing it and a rule reading it', kids.join() === 'rule:floor-heat,rule:heat-on-surplus', kids);
  check('causes: an unrelated rule stands alone', !m.issues.find(i => i.key === 'rule:other').causedBy);
  check('causes: nothing hidden, the counts unchanged', m.issues.length === 4 && m.errors === 3 && m.warnings === 1, { n: m.issues.length, e: m.errors, w: m.warnings });
  check('causes: a shadow rule under a critical device is grouped with it', m.issues.find(i => i.key === 'rule:floor-heat').group === 'error');
  check('causes: its own text stays', m.issues.find(i => i.key === 'rule:heat-on-surplus').what.extra.includes('pre-write read'));
  check('causes: the automation tab is still marked', m.pills.automation.sev === 'error');
}
// a rule on an installation target: its units are what it writes
{
  const rules = [{ id: 'ov', enabled: true, mode: 'armed', target: { endpoint: 'pv', group: 'g' },
                   live: { state: 'normal', error: 'x', units: { 'pv-u2': {} } }, reads: [] }];
  const m = run({ status: { devices: [dev('pv-u2', { health: 'down' })] }, rules });
  check('causes: live.units count as written', m.issues.find(i => i.key === 'rule:ov').causedBy === 'dev:pv-u2');
}
// a device that is not down does not adopt rules
{
  const rules = [{ id: 'r', enabled: true, mode: 'armed', target: { device: 'm' }, live: { error: 'x' }, reads: [] }];
  const m = run({ status: { devices: [dev('m', { health: 'degraded', health_cause: 'slow' })] }, rules });
  check('causes: only a critical device', !m.issues.find(i => i.key === 'rule:r').causedBy);
}

// UI-TRUTH-1: a value alarm is a problem here too, as on the dashboard
{
  const fl = (id, danger, warning, o = {}) => ({ id, enabled: true, health: 'ok', alarms: { danger, warning }, ...o });
  const st = { devices: [dev('bat'), dev('umg'), dev('off', { health: 'down' })] };
  const m = run({ status: st, fleet: { devices: [fl('bat', 2, 1), fl('umg', 0, 3), fl('off', 1, 0, { health: 'down' })] } });
  const by = k => m.issues.find(i => i.key === k);
  check('alarm: a danger alarm is an error', by('alarm:bat')?.sev === 'error', keys(m));
  check('alarm: a warning is a warning', by('alarm:umg')?.sev === 'warn', keys(m));
  check('alarm: a device that is down says only that', !by('alarm:off') && !!by('dev:off'), keys(m));
  check('alarm: …and keeps its counts beside its state', m.devices.find(d => d.id === 'off').alarms?.danger === 1);
  check('alarm: none for an inverter asleep', !run({ status: { devices: [dev('pv', { asleep: true })] }, fleet: { devices: [fl('pv', 1, 0)] } }).issues.length);
  check('alarm: the row is a device row that opens it', by('alarm:bat')?.kind === 'device' && by('alarm:bat')?.open?.args?.[0] === 'bat');
  check('alarm: the devices tab is marked', m.pills.devices.sev === 'error');
  check('alarm: the device carries its counts', m.devices.find(d => d.id === 'bat').alarms?.danger === 2);
  check('alarm: the communication state is untouched', m.devices.find(d => d.id === 'bat').state === 'ok');
  check('alarm: known when the fleet answered', m.alarmsKnown === true);
  check('alarm: unknown when it did not', run({ status: st }).alarmsKnown === false);
  const sb = run({ health: { role: { role: 'standby' } }, status: st, fleet: { devices: [fl('bat', 2, 0)] } });
  check('alarm: none on a standby', sb.issues.length === 0, keys(sb));
  const dis = run({ status: { devices: [dev('bat', { enabled: false })] }, fleet: { devices: [fl('bat', 2, 0, { enabled: false })] } });
  check('alarm: none for a disabled device', dis.issues.length === 0, keys(dis));
}

// CX-RES-02: a disk that takes no more events is a problem of the gateway
{
  const m = run({ status: { devices: [], event_log: { ok: false, error: 'No space left on device', not_stored: 3 } } });
  const i = m.issues.find(x => x.key === 'event-log');
  check('event log: not written is an error', i?.sev === 'error' && m.pills.gateway.sev === 'error', keys(m));
  check('event log: written is none', !run({ status: { devices: [], event_log: { ok: true } } }).issues.length);
}

// the clock against an NTP server's (ADR-0080): over two seconds apart, or no answer for an hour
{
  const at = ntp => run({ status: { devices: [], ntp } }), one = m => m.issues.find(i => i.key === 'clock');
  check('clock: off, waiting or close is no problem', [{ state: 'off', server: '' }, { state: 'waiting', server: 'r' }, { state: 'ok', server: 'r', offset_s: 0.2 }, undefined]
    .every(x => !at(x).issues.length));
  const m = at({ state: 'wrong', server: 'r', offset_s: 3.25 });
  check('clock: apart is a warning of the gateway, with how much', one(m)?.sev === 'warn' && one(m).kind === 'gateway' && m.pills.gateway.sev === 'warn'
    && one(m).what.k === 'status.why.clockBehind' && /^3\.\d s$/.test(one(m).what.p.s), one(m));
  check('clock: ahead is not behind', one(at({ state: 'wrong', server: 'r', offset_s: -7200 }))?.what.k === 'status.why.clockAhead'
    && one(at({ state: 'wrong', server: 'r', offset_s: -7200 })).what.p.s === '2 h');
  check('clock: silent for an hour', one(at({ state: 'silent', server: 'r', offset_s: 0.1 }))?.what.k === 'status.why.clockSilent');
}

// a new version is news, one that closes a security hole is a warning (ADR-0081)
{
  const at = (p, on = true) => ({ devices: [], updates: { on, projects: { gateway: { running: '3.106.0', latest: '3.107.0', new: true, hidden: false, security: false, ...p } } } });
  check('version: new is no problem', !run({ status: at({}) }).issues.length && M.newsOf(at({})).length === 1);
  check('version: off, hidden or not newer is not said', [at({}, false), at({ hidden: true, security: true }), at({ new: false, security: true }), {}, undefined]
    .every(s => !M.newsOf(s).length) && !run({ status: at({ hidden: true, security: true }) }).issues.length);
  const m = run({ status: at({ security: true }) });
  check('version: security is a warning of the gateway', m.issues.length === 1 && m.issues[0].key === 'update' && m.issues[0].sev === 'warn' && m.pills.gateway.sev === 'warn', m.issues);
  const nodes = { updates: { on: true, projects: { nodes: { latest: '0.2.0', hidden: false } } } };
  check('version: the ESP service only when the page knows what runs', !M.newsOf(nodes).length && !M.newsOf(nodes, '0.2.0').length && M.newsOf(nodes, '0.1.0')[0]?.running === '0.1.0');
  const sec = { updates: { on: true, projects: { nodes: { latest: '0.3.0', security_in: '0.2.0', hidden: false } } } };
  check('version: security of the ESP service, by what runs', M.newsOf(sec, '0.1.0')[0].security === true && M.newsOf(sec, '0.2.0')[0].security === false);
  check('version: the order', M.newer('3.10.0', '3.9.9') && M.newer('3.107.0', '3.107.0-rc1') && !M.newer('3.107.0', '3.107.0') && !M.newer('3.105.1', '3.106.0') && !M.newer('3.107.0', 'dev'));
}

console.log(`${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
