/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// What needs attention, judged once. Pure: no
// DOM, no fetch — the Status page, its pills, its tab markers, its attention
// list and the menu's one sign all read this, and Node tests it directly.
(function (root) {
    'use strict';

    // the one device state (ADR-0054): Node requires it, the page has it loaded first
    const DS = (typeof module !== 'undefined' && module.exports)
        ? require('./device-state.js') : root.DeviceState;
    const RANK = { error: 3, warn: 2, info: 1, ok: 0 };
    const LEVEL_SEV = { critical: 'error', warning: 'warn' };
    // what an issue is about, from its key's prefix — the row's kind tag
    const KIND = { dev: 'device', alarm: 'device', lane: 'device', inst: 'installation', bridge: 'bridge', broker: 'broker',
                   rule: 'rule', seq: 'rule', rules: 'rule', mqtt: 'output', influx: 'output',
                   vm: 'output', opcua: 'output', config: 'gateway', drm: 'drm' };
    const kindOf = key => KIND[String(key).split(/[:.]/)[0]] || 'gateway';
    const worst = (a, b) => ((RANK[a] || 0) >= (RANK[b] || 0) ? a : b);
    const TABS = ['devices', 'installations', 'outputs', 'automation', 'gateway'];
    const SEQ_RECENT_S = 3600;          // an aborted sequence matters for an hour
    const FAILING_S = 300;              // a read that failed this lately is happening now
    const GROWTH_HOLD_S = 60;           // a counter that grew stays a warning this long
    const OPCUA_GRACE_S = 30;           // OPC UA starts after the web server
    const INFLUX_SILENT_S = 300;        // queued points and nothing confirmed for 5 min

    // event and alert levels arrive as info / warn / warning / error / critical
    function normLevel(l) {
        l = String(l || '').toLowerCase();
        if (l === 'error' || l === 'critical') return 'error';
        if (l === 'warn' || l === 'warning') return 'warn';
        return 'info';
    }

    // one word per device: disabled, asleep, standby, or its health
    function deviceWord(d, standby) {
        if (d.enabled === false) return 'disabled';
        if (d.asleep) return 'asleep';
        if (standby) return 'standby';
        return d.health || d.data_health || 'idle';
    }

    // the page's one count (device-state.js). A standby polls nothing on
    // purpose: its devices are accounted for
    const onlineCount = (devices, standby) => DS.count(devices, { standby });

    const brokerHost = b => String(b || '').replace(/^[a-z]+:\/\//i, '').replace(/^.*@/, '');

    // how far apart two clocks are, in one unit
    const apart = (sec, one = v => v.toFixed(1)) => {
        const x = Math.abs(sec);
        return x < 10 ? `${one(x)} s` : x < 120 ? `${Math.round(x)} s` : x < 7200 ? `${Math.round(x / 60)} min`
            : x < 172800 ? `${Math.round(x / 3600)} h` : `${Math.round(x / 86400)} d`;
    };

    // whether stable version a comes after b, the one that runs (a candidate of a comes before a)
    function newer(a, b) {
        const parts = v => /^v?(\d+)\.(\d+)\.(\d+)(.*)$/.exec(String(v || ''));
        const x = parts(a), y = parts(b);
        if (!x || !y) return false;
        for (let i = 1; i < 4; i++) if (Number(x[i]) !== Number(y[i])) return Number(x[i]) > Number(y[i]);
        return !x[4] && !!y[4];
    }

    // the new versions to say (ADR-0081). nodesRuns: what the ESP nodes service told the page
    function newsOf(st, nodesRuns) {
        const u = (st && st.updates) || {};
        return !u.on ? [] : Object.entries(u.projects || {}).map(([project, p]) => {
            const running = p.running || nodesRuns || '';
            return { ...p, project, running, new: p.new != null ? p.new : newer(p.latest, running),
                security: p.security != null ? p.security : newer(p.security_in, running) };
        }).filter(p => p.new && !p.hidden);
    }

    // a counter that grew since the last poll, remembered for GROWTH_HOLD_S
    function grew(memo, key, value, now) {
        memo.cnt = memo.cnt || {};
        memo.grewAt = memo.grewAt || {};
        const prev = memo.cnt[key];
        memo.cnt[key] = value;
        if (typeof value === 'number' && typeof prev === 'number' && value > prev) memo.grewAt[key] = now;
        const at = memo.grewAt[key];
        return at != null && now - at < GROWTH_HOLD_S;
    }

    /**
     * snap: {now (s), status (/api/status), health (/health), vm (instances),
     *        res, rules, sequences, bridges, opcua ({unavailable:true} on 503),
     *        alerts (/api/alerts), events, fleet (/api/fleet: the value alarms),
     *        fleetFailed (its last request failed),
     *        alarmList (/api/alarms: the Alarms page's own list), alarmListState
     *        ('waiting' | 'failed' | undefined)}
     * memo: an object kept between calls (latency streaks, counters, first seen)
     */
    function assess(snap, memo) {
        memo = memo || {};
        const now = snap.now || Date.now() / 1000;
        const st = snap.status || {};
        const roleInfo = (snap.health && snap.health.role) || {};
        const standby = roleInfo.role === 'standby';
        const issues = [];
        const add = (sev, tab, key, name, what, extra) =>
            issues.push(Object.assign({ sev, tab, key, name, what, kind: kindOf(key) }, extra || {}));
        const tabSev = { devices: 'ok', installations: 'ok', outputs: 'ok', automation: 'ok', gateway: 'ok' };
        const mark = (tab, sev) => { tabSev[tab] = worst(tabSev[tab], sev); };

        // ── the grid operator's stop ── on a standby too, and before everything: it stands until a person ends it. An order
        // in percent is no problem. No tab holds it, so none is marked; its page is DRM
        const stop = (st.drm || {}).stop;
        if (stop) {
            const off = stop.kind === 'disconnect', carried = st.drm.carried || {};
            add('error', '', 'drm', 'DRM', {
                k: off ? 'status.why.drmDisconnect' : 'status.why.drmStop', d: off ? 'the plant is to stop and leave the grid, asked by: {by}' : 'the plant is to stop, asked by: {by}',
                drm: stop, gaps: ['stop', 'disconnect'].filter(m => (m === 'stop' || off) && ['none', 'held'].includes(carried[m])).map(m => [m, carried[m]]) },
                { onset: stop.since, open: { method: 'navigateTo', args: ['drm'] } });
        }

        // ── devices ──
        memo.lat = memo.lat || {};
        // a streak counts polls, not paints: a search keystroke repaints too
        const newSample = snap.sample == null || snap.sample !== memo.latSample;
        memo.latSample = snap.sample;
        const latLimit = Number((((snap.alerts || {}).status || {}).thresholds || {}).latency_ms) || 0;
        const devices = (st.devices || []).map(d => {
            const word = deviceWord(d, standby);
            let over = false;
            if ((word === 'ok' || word === 'degraded') && d.last_latency_ms != null) {
                const tmo = Math.min(...(d.read_via || []).map(r => Number(r.timeout_s)).filter(x => x > 0));
                const lim = isFinite(tmo) ? tmo * 500 : latLimit > 0 ? latLimit : null;
                over = lim != null && d.last_latency_ms > lim;
            }
            if (newSample) memo.lat[d.id] = over ? (memo.lat[d.id] || 0) + 1 : 0;
            const slow = memo.lat[d.id] >= 2;              // one slow answer is noise
            const state = DS.of(d, { standby, slow });
            const sev = LEVEL_SEV[DS.level(state)] || 'ok';
            // a count since the start is no fault: only failures of the last minutes are,
            // and never those of a device that sleeps
            const grows = grew(memo, 'fails.' + d.id, d.failed_reads, now);
            const failing = state !== 'asleep' && !!d.failed_reads
                && (grows || (d.last_failure_age_s != null && d.last_failure_age_s < FAILING_S));
            return Object.assign({}, d, { word, slow, state, sev, failing });
        });
        // value alarms, counted by the gateway for the fleet: a device that
        // reads fine may still say something is wrong (UI-TRUTH-1). A fact of
        // its own beside the communication state, by the dashboard's rule
        const alarmsOf = new Map((((snap.fleet || {}).devices) || []).map(f => [f.id, f.alarms || {}]));
        devices.forEach(d => {
            const a = alarmsOf.get(d.id);
            if (!a || !((a.danger || 0) + (a.warning || 0)) || !DS.alarmsCount(d, { standby })) return;
            d.alarms = a;
            d.alarmSev = a.danger > 0 ? 'error' : 'warn';
        });
        const byId = new Map(devices.map(d => [d.id, d]));
        Object.keys(memo.lat).forEach(id => { if (!byId.has(id)) delete memo.lat[id]; });
        const folded = new Set();
        const asleepAll = ids => ids.length > 0 && ids.every(id => (byId.get(id) || {}).word === 'asleep');

        // what a rule reads there is quiet with the sun: the whole device, or one source of it (NIGHT-SRC-1)
        const nightAll = ids => ids.length > 0 && ids.every(id => { const d = byId.get(id) || {}; return d.word === 'asleep' || (d.sources_asleep || []).length > 0; });

        // a bridge offline explains the devices behind it
        const bridges = (snap.bridges || []).map(b => {
            const ids = [];
            (b.ports || []).forEach(p => (p.devices || []).forEach(x => ids.push(x.id)));
            const enabledIds = ids.filter(id => byId.has(id) && byId.get(id).enabled !== false);
            const status = (b.state || {}).status || 'unknown';
            // a bridge whose devices all sleep is offline by night, not broken
            const quiet = standby || asleepAll(enabledIds);
            const sev = quiet ? 'ok' : status === 'offline' ? 'error' : status === 'degraded' ? 'warn' : 'ok';
            return Object.assign({}, b, { ids: enabledIds, sev, quiet });
        });
        if (!standby) {
            bridges.forEach(b => {
                if (b.sev === 'ok') return;
                const down = b.ids.filter(id => byId.get(id).sev === 'error');
                if (b.sev === 'error') down.forEach(id => folded.add(id));
                add(b.sev, 'gateway', 'bridge:' + b.id, b.name || b.id,
                    { k: b.sev === 'error' ? 'status.why.bridgeOffline' : 'status.why.bridgeDegraded',
                      d: b.sev === 'error' ? 'bridge offline · {n} device(s) behind it' : 'bridge degraded',
                      p: { n: down.length } },
                    { open: { method: 'openBridge', args: [b.id] } });
                mark('gateway', b.sev);
            });

            // every device of one MQTT input broker down: the broker, once
            const byBroker = {};
            devices.forEach(d => {
                if (d.enabled === false || !d.mqtt_in_broker) return;
                (byBroker[d.mqtt_in_broker] = byBroker[d.mqtt_in_broker] || []).push(d);
            });
            Object.entries(byBroker).forEach(([broker, list]) => {
                const live = list.filter(d => d.word !== 'asleep');
                if (live.length < 2 || !live.every(d => d.word === 'down')) return;
                live.forEach(d => folded.add(d.id));
                add('error', 'devices', 'broker:' + broker, brokerHost(broker),
                    { k: 'status.why.brokerDown', d: 'MQTT broker unreachable · {n} device(s)', p: { n: live.length } },
                    { open: { method: 'statusTab', args: ['devices'] } });
            });
        }

        // a wire whose oldest waiting command is past half its max age: the
        // commands there are about to expire unwritten (ADR-0018 D14). The
        // gateway lists only those; the lane names a device when it is one's
        if (!standby) {
            (st.command_lanes || []).forEach(l => {
                const m = /^(?:dev:|mqtt:)([^/]+)/.exec(String(l.lane || ''));
                const dev = m && byId.get(m[1]);
                add('warn', 'devices', 'lane:' + l.lane, dev ? (dev.name || dev.id) : String(l.lane || '').replace(/^bus:/, ''),
                    { k: 'status.why.laneLate', d: '{n} command(s) waiting, the oldest {s} s of its {max} s',
                      p: { n: l.pending, s: Math.round(l.oldest_s), max: Math.round(l.max_age_s) } },
                    { open: dev ? { method: 'openDeviceDetail', args: [dev.id] } : { method: 'statusTab', args: ['devices'] } });
                mark('devices', 'warn');
            });
        }

        // ── installations ──
        const installations = (st.endpoints || []).map(e => {
            let word = e.enabled === false ? 'disabled' : standby ? 'standby' : (e.status || 'unknown');
            const sev = word === 'offline' ? 'error' : word === 'partial' ? 'warn' : 'ok';
            // the page's one count, out of the units themselves
            const mine = devices.filter(d => d.endpoint_id === e.id);
            const c = mine.length ? onlineCount(mine, standby) : { online: e.units_online || 0, total: e.units_total || 0 };
            return Object.assign({}, e, { word, sev, on: c.online, of: c.total });
        });
        installations.forEach(e => {
            if (e.sev === 'ok') return;
            if (e.sev === 'error') devices.forEach(d => { if (d.endpoint_id === e.id && d.sev === 'error') folded.add(d.id); });
            const noSun = e.units_asleep == null && e.inverters !== false;   // no location: no inverter can sleep
            add(e.sev, 'installations', 'inst:' + e.id, e.name || e.id,
                e.sev === 'error'
                    ? (noSun ? { k: 'status.why.instOfflineNoSun', d: 'offline · 0/{n} units — at night? set the plant location so inverters can sleep', p: { n: e.units_total || 0 } }
                             : { k: 'status.why.instOffline', d: 'offline · 0/{n} units', p: { n: e.units_total || 0 } })
                    : { k: 'status.why.instPartial', d: 'partial · {on}/{n} units', p: { on: e.on, n: e.of } },
                { open: { method: 'openEndpointDetail', args: [e.id] } });
            mark('installations', e.sev);
        });

        devices.forEach(d => {
            if (d.sev === 'ok') return;
            mark('devices', d.sev);
            if (folded.has(d.id)) return;
            // the state chip says what; the text adds what is known beyond it
            const what = d.word === 'ok'                     // ok and slow: the latency is the news
                ? { k: 'status.why.slow', d: 'slow · {ms} ms', p: { ms: Math.round(d.last_latency_ms) } }
                : { k: 'state.' + d.state, d: DS.word(d.state), extra: d.health_reason || '', of: d };
            add(d.sev, 'devices', 'dev:' + d.id, d.name || d.id, what,
                { since: d.up_since_s, state: d.state, lastReadAge: d.staleness_age_s,
                  open: { method: 'openDeviceDetail', args: [d.id] } });
        });

        devices.forEach(d => {
            // one that is down has its own critical row; the chips beside its
            // state still say what its last values raised
            if (!d.alarmSev || d.state === 'down') return;
            mark('devices', d.alarmSev);
            const n = d.alarmSev === 'error' ? d.alarms.danger : d.alarms.warning;
            const alarms = (d.alarms.active || []).filter(a => a.severity === (d.alarmSev === 'error' ? 'danger' : 'warning'));
            add(d.alarmSev, 'devices', 'alarm:' + d.id, d.name || d.id,
                d.alarmSev === 'error' ? { k: 'status.why.alarms', d: 'alarms active: {n}', p: { n }, alarms }
                                       : { k: 'status.why.alarmWarnings', d: 'warnings active: {n}', p: { n }, alarms },
                { open: { method: 'openDeviceDetail', args: [d.id] } });
        });

        // ── outputs ──
        const mqtt = st.mqtt || {}, influx = st.influxdb || {};
        if (mqtt.enabled && !mqtt.connected) {
            add('error', 'outputs', 'mqtt', 'MQTT', { k: 'status.why.disconnected', d: 'disconnected' },
                { since: mqtt.disconnected_for_s, open: { method: 'statusTab', args: ['outputs'] } });
            mark('outputs', 'error');
        }
        if (mqtt.enabled) {
            const g1 = grew(memo, 'mqtt.failed', mqtt.messages_failed, now);
            const g2 = grew(memo, 'mqtt.drops', mqtt.publish_drops, now);
            if (g1 || g2) {
                add('warn', 'outputs', 'mqtt.loss', 'MQTT', { k: 'status.why.mqttLoss', d: 'messages failing or dropped' },
                    { open: { method: 'statusTab', args: ['outputs'] } });
                mark('outputs', 'warn');
            }
        }
        if (influx.enabled) {
            const iss = [];
            if (!influx.connected && !influx.auth_failed) iss.push(['error', 'influx', { k: 'status.why.disconnected', d: 'disconnected' }]);
            if (influx.auth_failed) iss.push(['error', 'influx.auth', { k: 'status.why.authFailed', d: 'the token is refused' }]);
            const buffered = influx.buffer_points || 0;
            // never confirmed at all: silent since the gateway started
            const silent = influx.last_confirm_age_s != null ? influx.last_confirm_age_s
                : (snap.res && snap.res.uptime_s) || 0;
            if (buffered > 0 && silent > INFLUX_SILENT_S)
                iss.push(['error', 'influx.silent', { k: 'status.why.influxSilent', d: '{n} points queued, nothing confirmed for {m} min', p: { n: buffered, m: Math.round(silent / 60) } }]);
            else if (buffered > 0)
                iss.push(['warn', 'influx.buffer', { k: 'status.why.buffering', d: 'buffering · {n} points', p: { n: buffered } }]);
            if ((influx.dropped_total || 0) > 0)
                iss.push(['warn', 'influx.dropped', { k: 'status.why.dropped', d: '{n} points dropped since start', p: { n: influx.dropped_total } }]);
            if (grew(memo, 'influx.failed', influx.writes_failed, now))
                iss.push(['warn', 'influx.failed', { k: 'status.why.writesFailing', d: 'writes failing' }]);
            iss.forEach(([sev, key, what]) => {
                add(sev, 'outputs', key, 'InfluxDB', what, { open: { method: 'statusTab', args: ['outputs'] } });
                mark('outputs', sev);
            });
        }
        const vms = snap.vm || [];
        if (!standby) {
            vms.forEach(i => {
                if (!i.enabled || i.running || i.waits_for_active) return;
                add('error', 'outputs', 'vm:' + (i.name || i.template) + ':' + i.port, (i.name || i.template),
                    { k: 'status.why.stopped', d: 'stopped' }, { open: { method: 'navigateTo', args: ['vmeters'] } });
                mark('outputs', 'error');
            });
        }
        const op = snap.opcua;
        const uptime = snap.res && snap.res.uptime_s != null ? snap.res.uptime_s : 0;   // unknown: still starting
        if (op && !op.unavailable && op.enabled && !op.running && uptime > OPCUA_GRACE_S) {
            add('error', 'outputs', 'opcua', 'OPC UA', { k: 'status.why.opcuaDown', d: 'enabled, not running', extra: op.error || '' },
                { open: { method: 'statusTab', args: ['outputs'] } });
            mark('outputs', 'error');
        }

        // ── automation ──
        const rules = (snap.rules || []).map(r => {
            const live = r.live || {};
            const armed = r.mode === 'armed';
            let word = live.state || 'unbound', sev = 'ok';
            if (r.enabled === false) { word = 'disabled'; }
            else if (standby) { word = 'standby'; }
            else if (live.error) { word = 'cannotRun'; sev = armed ? 'error' : 'warn'; }
            else if (armed && (r.inputs || []).some(p => p.problem === 'no_device')) {
                // an armed rule reading a device that is not here can only ever
                // be stale: a protection that does not protect (one row, not
                // a second beside the stale one)
                word = 'inputsGone'; sev = 'error';
            }
            else if ((r.inputs || []).length) { word = 'inputsUnknown'; sev = 'warn'; }
            else if (armed && live.state === 'stale') {
                // a rule on sleeping inverters is stale by night, not broken
                if (!nightAll((r.reads || []).length ? r.reads : Object.keys(live.units || {}))) sev = 'warn';
            }
            return Object.assign({}, r, { word, sev, armed });
        });
        const inputsText = r => (r.inputs || []).map(p => p.ref).join(', ');
        rules.forEach(r => {
            if (r.sev === 'ok') return;
            add(r.sev, 'automation', 'rule:' + r.id, r.label || r.id,
                r.word === 'cannotRun'
                    ? { k: 'status.why.ruleError', d: 'cannot run', extra: String((r.live || {}).error || '') }
                    : r.word === 'inputsGone'
                        ? { k: 'status.why.ruleInputsGone', d: 'armed, reads a device that is not here', extra: inputsText(r) }
                        : r.word === 'inputsUnknown'
                            ? { k: 'status.why.ruleInputs', d: 'reads names this gateway does not have', extra: inputsText(r) }
                            : { k: 'status.why.ruleStale', d: 'armed, its signal is stale' },
                { open: { method: 'openRule', args: [r.id] } });
            mark('automation', r.sev);
        });
        const sequences = snap.sequences || [];
        if (!standby) {
            sequences.forEach(s => {
                const last = s.running || (s.last || [])[0];
                if (!last || last.status !== 'aborted') return;
                if (now - (last.ended || last.started || 0) > SEQ_RECENT_S) return;
                add('warn', 'automation', 'seq:' + s.id, s.label || s.id,
                    { k: 'status.why.seqAborted', d: 'aborted', extra: last.reason || '' },
                    { open: { method: 'showAutomations', args: ['sequences'] } });
                mark('automation', 'warn');
            });
        }
        // ADR-0022: a channel's pace has held a rule's drift for minutes
        if (Array.isArray(st.rules_drift_held) && st.rules_drift_held.length) {
            add('warn', 'automation', 'rules:drift-held', st.rules_drift_held.join(', '),
                { k: 'status.why.driftHeld', d: 'the channel\'s pace has held this rule\'s correction for over 5 minutes — someone else writes the channel faster than its pace' },
                { open: { method: 'navigateTo', args: ['rules'] } });
            mark('automation', 'warn');
        }

        // ── gateway ──
        // after an import or a restore these go on as they were started, until a restart (F20)
        if (Array.isArray(st.restart_devices) && st.restart_devices.length) {
            add('warn', 'gateway', 'restart-devices', st.restart_devices.map(d => d.name || d.id).join(', '),
                { k: 'status.why.oldSettings', d: 'still read with the settings from before the restore; restart the gateway' },
                { open: { method: 'navigateTo', args: ['devices'] } });
            mark('gateway', 'warn');
        }
        const cfg = st.config || {};
        if (cfg.saves_disabled) {
            add('error', 'gateway', 'config', 'config.yaml', { k: 'status.why.savesDisabled', d: 'the configuration did not load — saving is refused' },
                { open: { method: 'statusTab', args: ['gateway'] } });
            mark('gateway', 'error');
        } else if (cfg.healed_from_snapshot || cfg.written_by_newer) {
            add('warn', 'gateway', 'config', 'config.yaml',
                cfg.healed_from_snapshot ? { k: 'status.why.healed', d: 'restored from a snapshot at start' }
                                         : { k: 'status.why.newer', d: 'written by a newer gateway version' },
                { open: { method: 'statusTab', args: ['gateway'] } });
            mark('gateway', 'warn');
        }
        if (st.storage && st.storage.state && st.storage.state !== 'ok') {
            const sev = st.storage.ok ? 'warn' : 'error', { code, ...p } = st.storage.why || {};
            add(sev, 'gateway', 'storage', 'config/', { k: 'why.' + (code || 'disk_full'), d: st.storage.text || st.storage.state, p },
                { open: { method: 'statusTab', args: ['gateway'] } });
            mark('gateway', sev);
        }
        // the clock against the NTP server's (ADR-0080): only said, never set
        const clk = st.ntp || {};
        if (clk.state === 'wrong' || clk.state === 'silent') {
            add('warn', 'gateway', 'clock', 'NTP', clk.state === 'silent'
                ? { k: 'status.why.clockSilent', d: 'no answer from {server} for over an hour', p: { server: clk.server } }
                : clk.offset_s > 0 ? { k: 'status.why.clockBehind', d: "this gateway's clock is {s} behind {server}", p: { s: apart(clk.offset_s, snap.one), server: clk.server } }
                    : { k: 'status.why.clockAhead', d: "this gateway's clock is {s} ahead of {server}", p: { s: apart(clk.offset_s, snap.one), server: clk.server } },
                { open: { method: 'statusTab', args: ['gateway'] } });
            mark('gateway', 'warn');
        }
        // a new version is no problem, one that closes a security hole is (ADR-0081)
        const upd = newsOf(st).find(x => x.project === 'gateway' && x.security);
        if (upd) {
            add('warn', 'gateway', 'update', upd.latest,
                { k: 'status.why.securityUpdate', d: 'a new version closes a security problem; {running} runs here', p: { running: upd.running } },
                { open: { method: 'statusTab', args: ['gateway'] } });
            mark('gateway', 'warn');
        }
        if (st.event_log && st.event_log.ok === false) {
            add('error', 'gateway', 'event-log', 'events.jsonl',
                { k: 'status.why.eventLog', d: 'the event log cannot be written ({why}): {n} events are only in memory',
                  p: { why: st.event_log.error || '?', n: st.event_log.not_stored || 0 } },
                { open: { method: 'statusTab', args: ['gateway'] } });
            mark('gateway', 'error');
        }
        if ((cfg.ignored_blocks || []).length) {
            add('warn', 'gateway', 'config:blocks', 'config.yaml',
                { k: 'status.why.ignoredBlocks', d: 'a device block could not be read and was ignored: {what}',
                  p: { what: cfg.ignored_blocks.map(b => b.where).join(', ') } },
                { open: { method: 'statusTab', args: ['gateway'] } });
            mark('gateway', 'warn');
        }

        // ── the alarm list (the Alarms page's own source) ──
        // an alarm that is also a row above gives that row its start; one that
        // no row says is a row of its own, so the two pages never disagree
        const rowOf = a => {
            const [head, id] = String(a.key || '').split(':');
            return ({ dev: ['dev:' + id], lat: ['dev:' + id], alarm: ['alarm:' + id], thr: ['alarm:' + id], mqtt: ['mqtt'], influx: ['influx'],
                'influx-auth': ['influx.auth'], buffer: ['influx.silent', 'influx.buffer'], 'dropped-schema': ['influx.dropped'],
                'dropped-buffer': ['influx.dropped'], config: ['config'], 'config-downgrade': ['config'], 'config-storage': ['storage'],
                rule: ['rule:' + id], 'rule-fail': ['rule:' + id], bridge: ['bridge:' + (a.about || {}).id], drm: id === 'stop' ? ['drm'] : [] })[head] || [];
        };
        const TAB = { device: 'devices', rule: 'automation', rules: 'automation', sequence: 'automation', virtual_meter: 'outputs',
            settings: 'outputs', bridge: 'gateway', status: 'gateway' };
        (((snap.alarmList || {}).alarms) || []).filter(a => !a.cleared).forEach(a => {
            const keys = rowOf(a), row = issues.find(i => keys.includes(i.key));
            // a row that counts its own time keeps it: an alarm is raised only after a wait
            if (row) { if (row.since == null && a.raised) row.onset = Math.min(row.onset || a.raised, a.raised); return; }
            const about = a.about || {}, tab = TAB[about.type] || 'gateway', sev = a.severity === 'error' ? 'error' : 'warn';
            // that it does not answer, or slowly, is said once: by its bridge, broker or
            // installation. An alarm of its own (a value, a word it says) is nobody else's
            if (about.type === 'device' && folded.has(about.id) && /^(dev|lat):/.test(a.key)) return;
            add(sev, tab, 'list:' + a.key, a.source || about.id || a.key, { alarm: a }, {
                kind: { devices: 'device', automation: 'rule', outputs: 'output' }[tab] || (about.type === 'bridge' ? 'bridge' : 'gateway'),
                onset: a.raised || undefined, open: { method: 'navigateTo', args: ['alarms'] } });
            mark(tab, sev);
        });

        // ── order and "since" ──
        memo.first = memo.first || {};
        const seenNow = new Set();
        issues.forEach(i => {
            seenNow.add(i.key);
            if (memo.first[i.key] == null) memo.first[i.key] = now;
            if (i.onset && i.since == null) i.since = Math.max(0, Math.round(now - i.onset));
            if (i.since == null) { i.since = Math.max(0, Math.round(now - memo.first[i.key])); i.seen = true; }
        });
        Object.keys(memo.first).forEach(k => { if (!seenNow.has(k)) delete memo.first[k]; });
        issues.sort((a, b) => ((b.key === 'drm') - (a.key === 'drm')) || (RANK[b.sev] - RANK[a.sev]) || ((b.since || 0) - (a.since || 0)) || String(a.name).localeCompare(String(b.name)));

        // ── a consequence beside its cause (annotated, never removed) ──
        // a rule with a problem that writes or reads a device with its own
        // critical row is drawn under that row; its own text and the counts
        // stay as they are
        const byKey = new Map(issues.map(i => [i.key, i]));
        rules.forEach(r => {
            const i = byKey.get('rule:' + r.id);
            if (!i) return;
            const ids = [(r.target || {}).device, ...Object.keys((r.live || {}).units || {}), ...(r.reads || [])];
            const cause = ids.map(id => id && byKey.get('dev:' + id)).find(c => c && c.sev === 'error');
            if (cause) { i.causedBy = cause.key; i.causeName = cause.name; }
        });
        const kids = new Map();
        issues.forEach(i => { if (i.causedBy) (kids.get(i.causedBy) || kids.set(i.causedBy, []).get(i.causedBy)).push(i); });
        const threaded = [];
        issues.forEach(i => {
            if (i.causedBy) return;
            i.group = i.sev;
            threaded.push(i);
            (kids.get(i.key) || []).forEach(k => { k.group = i.sev; threaded.push(k); });
        });
        issues.length = 0;
        threaded.forEach(i => issues.push(i));

        const rowSev = d => RANK[worst(d.sev, d.alarmSev || 'ok')];
        devices.sort((a, b) => (rowSev(b) - rowSev(a)) || String(a.name || a.id).localeCompare(String(b.name || b.id)));

        // ── the pills ──
        const oc = onlineCount(devices, standby);
        const asleepN = devices.filter(d => d.word === 'asleep').length;
        const instOn = installations.filter(e => ['online', 'asleep'].includes(e.word)).length;
        const instEnabled = installations.filter(e => e.word !== 'disabled').length;
        const outs = [
            ['MQTT', mqtt.enabled, mqtt.connected],
            ['InfluxDB', influx.enabled, influx.connected && !influx.auth_failed],
            ['OPC UA', op && !op.unavailable && op.enabled, op && op.running],
            ['vMeters', vms.some(i => i.enabled), vms.every(i => !i.enabled || i.running || i.waits_for_active)],
        ].filter(o => o[1]);
        const armedN = rules.filter(r => r.enabled !== false && r.armed).length;
        const shadowN = rules.filter(r => r.enabled !== false && !r.armed).length;
        const pills = {
            devices: { sev: tabSev.devices, n: oc.online, of: oc.total, asleep: asleepN },
            installations: { sev: tabSev.installations, n: instOn, of: instEnabled },
            outputs: { sev: tabSev.outputs, n: outs.filter(o => o[2]).length, of: outs.length },
            automation: { sev: tabSev.automation, armed: armedN, shadow: shadowN, seqRunning: sequences.filter(s => s.running).length },
            gateway: { sev: tabSev.gateway, cpu: snap.res && snap.res.cpu_pct, rss: snap.res && snap.res.rss_mb },
        };

        return {
            standby, role: roleInfo, issues,
            // without the fleet's answer "all is well" cannot be said
            alarmsKnown: standby || (!!snap.fleet && !snap.fleetFailed && !snap.alarmListState),
            alarmsFailed: !!snap.fleetFailed || snap.alarmListState === 'failed', pills, devices, installations, rules, bridges,
            errors: issues.filter(i => i.sev === 'error').length,
            warnings: issues.filter(i => i.sev === 'warn').length,
        };
    }

    const api = { assess, newer, newsOf, deviceWord, onlineCount, normLevel, worst, RANK, TABS };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.StatusModel = api;
})(typeof window !== 'undefined' ? window : globalThis);
