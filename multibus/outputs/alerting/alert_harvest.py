# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Event/alert harvester, extracted whole from create_api (P0.8b squeeze).

EventHarvester holds the harvest loop (run): it folds new subsystem events into the
persisted log every ~5s and fires alerts off them (source read failures, per-device
up/down with a down-grace, MQTT/InfluxDB connect transitions, sustained latency,
InfluxDB backlog, virtual-meter last errors, template alarms). Kept as a closure built
in __init__ so the body is verbatim; collaborators are an explicit keyword constructor.
The _display_of / _unit_alarms endpoint facades arrive as late-bound thunks (they are
bound after the harvester is built, as in the original closure).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Dict, Set

from multibus import __version__
from multibus.core import storage
from multibus.core.expressions import newest_by_name
from multibus.core.why import said

logger = logging.getLogger("multibus.api")  # preserve caplog logger name

_clock = time.monotonic        # the virtual-meter alert clock (a patch point in tests)
_wall = time.time              # the device/sink grace clock (a patch point in tests)


class EventHarvester:
    """The event/alert harvester (ADR-0038 service)."""

    def __init__(self, *, config, app, alert_mgr, event_log, registry, gw_role, threshold_engine, modbus_client, _pub, harvester_stop, client_is_live, _display_of, _unit_alarms):
        def _harvest_events():
            """Fold new subsystem events into the persisted log (~every 5s) and fire
            alerts off them: source read failures, per-device up/down, MQTT/InfluxDB
            connect transitions, sustained high latency, InfluxDB buffer backlog and
            virtual-meter last errors. Deduped so an event/alert is emitted once."""
            seen: Dict[str, Set] = {}         # source → what its ring held at the last look
            drop_prev = {"schema": None, "buffer": None}
            last_err: Dict[str, str] = {"msg": ""}
            disk_was = [None]                 # what storage.look said last

            def note(src, evs, skip=(), key=None):
                key = key or src                  # two devices may carry one name
                before, seen[key] = seen.get(key, set()), set()
                for e in (evs or []):
                    k = (round(e.get('ts') or 0, 1), e.get('message') or e.get('kind') or '')
                    seen[key].add(k)
                    if k in before or e.get('kind') in skip:
                        continue
                    event_log.add(e.get('level', 'warn'), src,
                                  e.get('message') or e.get('kind') or 'event',
                                  e.get('kind', ''), e.get('ts'))

            # device and sink up/down, each a Klopot episode (ADR-0053); the 45 s grace
            # against a datalogger's blinks lives in link_alerts.py
            from multibus.outputs.alerting.link_alerts import LinkAlertTracker
            from multibus.core.sun import elevation_at as sun_elevation_at
            from multibus.outputs.alerting import sun_sleep

            def _sleeper_sun(did):
                """The sun's elevation at a device that sleeps with it (NIGHT-DEV-1), else None."""
                treg = getattr(app.state, 'template_registry', None)
                if treg is None or not sun_sleep.sleeps_with_sun(_device_config(did), treg.get):
                    return None
                return sun_elevation_at(did)

            def _sleeper_sun_low(did):
                try:
                    return sun_sleep.sun_low(_sleeper_sun(did))
                except Exception:  # noqa: BLE001 — a probe callback never stops the reconcile
                    return False

            links = LinkAlertTracker(lambda *a, **k: alert_mgr.fire(*a, **k), event_log,
                                     clock=lambda: _wall(), sun=lambda pk: _sleeper_sun(pk[4:]))
            # template alarms (display.alarms) → alerts; see alarm_alerts.py
            from multibus.outputs.alerting.alarm_alerts import AlarmTracker
            alarm_tracker = AlarmTracker(lambda *a, **k: alert_mgr.fire(*a, **k))
            alarm_seen: Set[str] = set()
            alarm_evaluated: Set[str] = set()
            # virtual meters: not serving / held / consumer lost (VM-ALERT-1)
            from multibus.outputs.alerting.vmeter_alerts import VMeterAlertTracker
            vm_tracker = VMeterAlertTracker(lambda *a, **k: alert_mgr.fire(*a, **k))

            # Klopot episodes no tracker will close (ADR-0053 D7/D8): carried from an
            # earlier run, or whose object left the configuration / signal went off / standby
            from types import SimpleNamespace

            from multibus.outputs.alerting.episode_probes import probe as _episode_probe
            from multibus.outputs.alerting.episode_reconcile import EpisodeReconciler
            boot_wall, boot_mono = _wall(), time.monotonic()
            clients: Dict[str, object] = {}

            def _device_config(did):
                if did == 'modbus':
                    return SimpleNamespace(id='modbus', enabled=True) if modbus_client else None
                return next((d for d in (getattr(config, 'devices', None) or [])
                             if getattr(d, 'id', None) == did), None)

            def _sink_configured(name):
                sect = getattr(config, 'mqtt' if name == 'mqtt' else 'influxdb', None)
                return bool(getattr(sect, 'enabled', False))

            def _sink_stats(name):
                pub = _pub.mqtt if name == 'mqtt' else _pub.influx
                return pub.get_stats() if pub else None

            def _alarm_declared(did, field):
                dev_cfg = _device_config(did)
                try:
                    display = _display_of(dev_cfg) or {}
                except Exception:  # noqa: BLE001 — unresolved template: unknown
                    return None
                if not display:
                    return None
                return any(isinstance(a, dict) and a.get('field') == field
                           for a in (display.get('alarms') or []))

            def _alarm_now(did, field):
                dev_cfg = _device_config(did)
                try:
                    from multibus.catalog.display import is_fresh
                    store = registry.store_for(did) or {}
                    fresh = any(e.get('name') == field and is_fresh(e) for e in store.values())
                    active = next((a.get('value') for a in (_unit_alarms(dev_cfg)['active'] or [])
                                   if a.get('field') == field), None)
                except Exception:  # noqa: BLE001
                    return None
                return (fresh, active)

            def _episode_context():
                return SimpleNamespace(
                    active=gw_role.active, boot_wall=boot_wall, boot_mono=boot_mono,
                    now_mono=time.monotonic(),
                    signals={'device': alert_mgr.sig_device, 'sink': alert_mgr.sig_sink,
                             'alarm': alert_mgr.sig_alarm, 'bridge': alert_mgr.sig_bridge,
                             'vmeter': alert_mgr.sig_vmeter, 'rules': True},
                    device_config=_device_config, device_client=clients.get,
                    sun_low=_sleeper_sun_low, live_for=lambda did: links.live_for('dev:' + did),
                    client_is_live=client_is_live,
                    sink_configured=_sink_configured, sink_stats=_sink_stats,
                    alarm_declared=_alarm_declared, alarm_now=_alarm_now,
                    vmeter_manager=getattr(app.state, 'vmeter_manager', None),
                    vmeter_limits=lambda s: {**alert_mgr.vmeter_thresholds, **(s.get('alerts') or {})},
                    bridge_diag=getattr(app.state, 'bridge_diag', None),
                    rules=getattr(app.state, 'rules_runtime', None))

            def _episode_forget(entry):
                ep, c = entry.get('episode') or '', entry.get('context') or {}
                if ep.startswith('dev:'):
                    links.forget(ep)
                elif ep.startswith('sink:'):
                    links.forget(ep[len('sink:'):])
                elif ep.startswith('alarm:'):
                    alarm_tracker.forget(c.get('device_id'), c.get('field'))
                elif ep.startswith('vmeter:'):
                    _p, vid, cond = ep.split(':', 2)
                    vm_tracker.forget(vid, cond)
                elif ep.startswith('bridge:'):
                    bd = getattr(app.state, 'bridge_diag', None)
                    if bd is not None:
                        bd.forget_alert(ep)

            def _episode_held(entry):
                """Does this run's tracker still hold the episode? (None: not ours to say.)"""
                ep, c = entry.get('episode') or '', entry.get('context') or {}
                if ep.startswith('dev:'):
                    return ep in links.alerted_down
                if ep.startswith('sink:'):
                    return ep[len('sink:'):] in links.alerted_down
                if ep.startswith('alarm:'):
                    st = alarm_tracker.state.get(f"alarm:{c.get('device_id')}:{c.get('field')}")
                    return bool(st) and str(st.get('open')) == str(c.get('value'))
                if ep.startswith('vmeter:'):
                    _p, vid, cond = ep.split(':', 2)
                    return vm_tracker.holds(vid, cond)
                return None

            reconciler = EpisodeReconciler(
                alert_mgr, lambda e: _episode_probe(e, ctx_holder['ctx']), forget=_episode_forget,
                held=_episode_held)
            ctx_holder: Dict[str, object] = {}

            def _reconcile_episodes():
                episodes = getattr(alert_mgr, 'episodes', None)
                if episodes is None or not episodes.counts().get('open'):
                    return
                try:
                    ctx_holder['ctx'] = _episode_context()
                    reconciler.run_once()
                except Exception:  # noqa: BLE001 — never stop the harvester
                    logger.debug("episode reconcile failed", exc_info=True)

            def _sweep_alarms():
                """The alarm list's own look at what nobody will clear (ADR-0073)."""
                alarms = getattr(alert_mgr, 'alarms', None)
                if alarms is None:
                    return
                try:
                    if alarms.counts()['active']:
                        ctx = _episode_context()
                        alarms.sweep(probe=lambda e: _episode_probe(e, ctx), held=_episode_held,
                                     forget=_episode_forget,
                                     edges=threshold_engine.bands() if alert_mgr.sig_threshold and gw_role.active else {})
                    alarms.flush()
                except Exception:  # noqa: BLE001 — never stop the harvester
                    logger.debug("alarm sweep failed", exc_info=True)

            def _alarm_transitions(dev_cfg, name, seen):
                try:
                    decl = [a for a in (_display_of(dev_cfg).get('alarms') or [])
                            if isinstance(a, dict) and a.get('field')]
                    if decl:
                        from multibus.catalog.display import is_fresh
                        entries = list((registry.store_for(dev_cfg.id) or {}).values())
                        known = {e.get('name') for e in entries if e.get('name') and is_fresh(e)}
                        alarm_tracker.update(dev_cfg.id, name, decl, _unit_alarms(dev_cfg)['active'], seen,
                                             known=known)
                        alarm_evaluated.add(dev_cfg.id)
                except Exception:  # noqa: BLE001 — an alarm check must not stop the harvester
                    logger.debug("alarm check for %s failed", dev_cfg.id, exc_info=True)

            def _health_said(client):
                """(status, reason) of a client, '' for what it does not say."""
                try:
                    hv = client.data_health() or {}
                    return str(hv.get('status') or ''), str(hv.get('reason') or '')
                except Exception:  # noqa: BLE001 — a health probe never stops the harvester
                    return '', ''

            def transition(pk, src, connected, signal, idle=False, why=''):
                links.update(pk, src, connected, signal,
                             enabled=(signal == 'device' and alert_mgr.sig_device) or
                                     # one that is switched off is not down, and once on again it is judged anew
                                     (signal == 'sink' and alert_mgr.sig_sink and _sink_configured(pk)),
                             idle=idle, why=why)

            def _vmeter_alerts(mgr):
                """Fire/clear the virtual-meter conditions. A standby serves only
                its balanced meters and does not judge them; switched off, the
                state is dropped (no orphan "back to normal")."""
                if not mgr or not alert_mgr.sig_vmeter or not gw_role.active:
                    vm_tracker.reset()
                    return
                try:
                    samples = mgr.alert_samples()
                except Exception:  # noqa: BLE001
                    logger.debug("vmeter alert samples failed", exc_info=True)
                    return
                now = _clock()
                for s in samples:
                    vm_tracker.update(s, {**alert_mgr.vmeter_thresholds,
                                          **(s.get("alerts") or {})}, now)
                vm_tracker.retain(s.get("id") for s in samples)

            def _tell_disabled(live_pairs) -> None:
                """A device switched off is not online: its retained liveness says so — nobody polls
                it, so nobody else would (AUD-DEV-1). Said once, on change."""
                m = _pub.mqtt
                if not m or not gw_role.active:
                    return
                # a disabled device stays in the registry, without a client
                used = {getattr(c, 'mqtt_topic_prefix', '') for c, cl in live_pairs if c is not None and cl is not None}
                for d in list(config.devices):
                    if d.enabled or not d.mqtt_topic_prefix or d.mqtt_topic_prefix in used or d.primary:
                        continue
                    m.publish_device_availability(d.mqtt_topic_prefix, False)
                    m.publish_device_runtime(d.mqtt_topic_prefix, False, None)

            while not harvester_stop.is_set():
                try:
                    pairs = registry.pairs() or ([(None, modbus_client)] if modbus_client else [])
                    if not gw_role.active:
                        # a standby does not poll its devices on purpose: no "down"
                        # alert, no availability published over the active one's,
                        # no alarm or threshold from values it only heard. What it
                        # knew is forgotten, so becoming active starts clean.
                        pairs = []
                        links.drop_devices()
                    # keep the threshold engine's tunables in sync with live config
                    threshold_engine.deadband_pct = alert_mgr.threshold_deadband_pct
                    threshold_engine.alert_on_start = alert_mgr.threshold_alert_on_start
                    thr_seen: Set = set()
                    for dev_cfg, client in pairs:
                        if not client or not hasattr(client, 'get_stats'):
                            continue
                        try:
                            st = client.get_stats()
                        except Exception:  # noqa: BLE001
                            continue
                        did = dev_cfg.id if dev_cfg else 'modbus'
                        clients[did] = client
                        name = (dev_cfg.name or dev_cfg.id) if dev_cfg else 'Modbus'
                        # a device the page shows down says its return once, below, with its length
                        note(name, st.get('events'), skip=('recovered',) if links.prev.get('dev:' + did) is False else (), key='dev:' + did)
                        # ONE liveness verdict (see device_registry.client_is_live):
                        # data freshness, not socket state. The transport flag said
                        # "connected" for hours after an endpoint vanished, so a
                        # dark datalogger looked identical to a producing one.
                        live = client_is_live(client)
                        # a device with nothing selected is not live but not down:
                        # it must not raise a boot "down" (A3-02, ADR-0060)
                        word, why = ('', '') if live else _health_said(client)
                        idle = not live and links.prev.get('dev:' + did) is None and word == 'idle'
                        transition('dev:' + did, name, live, 'device', idle=idle, why=why)
                        # feed the per-device HA connectivity binary_sensor (publishes
                        # only on change). The PRIMARY publishes too (audit DP-1): it
                        # was the only device without an availability topic, so its
                        # retained data values had no liveness signal at all — a dead
                        # Janitza looked identical to a steady one on the broker.
                        if _pub.mqtt:
                            _avail_prefix = (_pub.mqtt.config.topic_prefix
                                             if (dev_cfg is None or dev_cfg.primary)
                                             else dev_cfg.mqtt_topic_prefix)
                            _pub.mqtt.publish_device_availability(
                                _avail_prefix, live)
                            _seen_ts = st.get('last_success_ts')
                            _pub.mqtt.publish_device_runtime(
                                _avail_prefix, live,
                                datetime.fromtimestamp(_seen_ts).isoformat()
                                if _seen_ts else None,
                                read_errors=st.get('failed_reads'))
                        if alert_mgr.sig_alarm and dev_cfg is not None and live:
                            _alarm_transitions(dev_cfg, name, alarm_seen)
                        lat = st.get('last_latency_ms')
                        if alert_mgr.sig_latency and lat and lat > alert_mgr.latency_ms:
                            alert_mgr.fire('warn', 'lat:' + did, name,
                                           f'read latency {lat} ms exceeds {int(alert_mgr.latency_ms)} ms')
                        # per-register threshold crossings → alert events (off by
                        # default). Read-only over the device's live value store, so
                        # this never touches the poll hot path.
                        if alert_mgr.sig_threshold:
                            store = registry.store_for(did) or {}
                            from multibus.outputs.alerting.threshold_engine import gate_open
                            _now = newest_by_name(store)
                            judged: Set = set()
                            for reg in getattr(client, 'registers', None) or []:
                                # a unit read two ways: one limit per name, the first source's row (the
                                # one its page shows), on the value whichever source brought it
                                if reg.name in judged:
                                    continue
                                judged.add(reg.name)
                                th = getattr(reg, 'thresholds', None)
                                entry = _now.get(reg.name) if th else None
                                if not entry:
                                    continue
                                key = f'thr:{did}:{reg.key}'
                                thr_seen.add(key)
                                # suppress on stale data: don't alarm on a value the
                                # device stopped refreshing (down/frozen) — the band
                                # holds and resumes cleanly on reconnect
                                _mono = entry.get('mono')
                                _iv = entry.get('interval') or 5
                                if _mono is not None and (time.monotonic() - _mono) > max(2.5 * _iv, 15):
                                    continue
                                ev = threshold_engine.evaluate(
                                    key, entry.get('value'), th, source=name,
                                    label=(reg.label or reg.name),
                                    unit=getattr(reg, 'unit', ''),
                                    gated=not gate_open(th, lambda n: (_now.get(n) or {}).get('value')))
                                if ev:
                                    # band CHANGES are edge-triggered: the clear
                                    # must not be swallowed by the per-key rate
                                    # limit the alarm just armed
                                    alert_mgr.fire(ev['severity'], ev['key'],
                                                   ev['source'], ev['message'],
                                                   transition=True)
                    _tell_disabled(pairs)
                    if alert_mgr.sig_threshold:
                        # drop band state for registers/devices that went away, so a
                        # removed threshold can't leave a stuck alarm behind
                        threshold_engine.retain(thr_seen)
                    else:                       # switched on again, it judges anew
                        threshold_engine.retain(set())
                    # deleted devices, and alarms a template no longer declares
                    alarm_tracker.retain({d.id for d, _c in pairs if d is not None},
                                         seen=alarm_seen, evaluated=alarm_evaluated)
                    alarm_seen.clear()
                    alarm_evaluated.clear()
                    # a config that failed to load (self-healed to snapshot/defaults)
                    # is a loud, operator-actionable condition — surface it (rate-
                    # limited per key so it doesn't spam)
                    if getattr(config, '_load_failed', False):
                        alert_mgr.fire('error', 'config', 'Config',
                                       ('config.yaml could not be reloaded — the running '
                                        'configuration was kept; saves disabled until repaired')
                                       if getattr(config, '_reload_refused', False) else
                                       'config.yaml failed to load — running on '
                                       'last-known-good/defaults; saves disabled until repaired')
                    disk = storage.look_at(config)
                    if not disk['ok']:
                        alert_mgr.fire('error', 'config-storage', 'Config', disk['text'])
                    elif disk['state'] == 'low':
                        alert_mgr.fire('warn', 'config-storage', 'Config', disk['text'])
                    if disk['state'] != disk_was[0]:         # the event log: once, on the change
                        if disk['state'] != 'ok':
                            event_log.add('error' if not disk['ok'] else 'warn', 'config', disk['text'])
                        elif disk_was[0] is not None:
                            event_log.add('info', 'config', 'there is room on the disk again' if disk_was[0] == 'low'
                                          else 'the configuration directory can be written again')
                        disk_was[0] = disk['state']
                    if getattr(config, 'config_written_by_newer', False):
                        # downgrade detected: the file carries a newer gateway's
                        # stamp — a save from this version silently drops any
                        # settings that version introduced (audit MEDIUM-2)
                        alert_mgr.fire('warn', 'config-downgrade', 'Config',
                                       f'config.yaml written by '
                                       f'{config.config_written_by} but '
                                       f'{__version__} is running — saving from '
                                       f'this version drops newer settings')
                    if _pub.mqtt:
                        mst = _pub.mqtt.get_stats()
                        err = mst.get('last_error')
                        # the broker's own name and port, never a login written before it
                        at = f"{str(mst.get('broker') or '').rsplit('@', 1)[-1]}:{mst.get('port')}"
                        transition('mqtt', 'MQTT', bool(mst.get('connected')), 'sink',
                                   why=said(err, at) if err else '')
                    if _pub.influx:
                        ist = _pub.influx.get_stats()
                        transition('influx', 'InfluxDB', bool(ist.get('connected')), 'sink',
                                   why=ist.get('last_error') or '')
                        if ist.get('auth_failed'):
                            # rotated token / missing bucket: writes 401/403/404
                            # while /ping stays green (audit DP-3) — the operator
                            # must act; points are buffering meanwhile
                            alert_mgr.fire('error', 'influx-auth', 'InfluxDB',
                                           'InfluxDB rejects writes (auth/bucket) — '
                                           'token rotated or bucket missing; points '
                                           'are buffering until fixed')
                        if alert_mgr.sig_buffer:
                            worker = getattr(app.state, 'history_archive', None)
                            for bucket, wrong in (worker.troubles() if worker else []):
                                alert_mgr.fire('warn', f'archive:{bucket}', 'InfluxDB', f'{bucket}: {wrong}' if bucket else wrong)
                            bp = ist.get('buffer_points') or 0
                            if bp > alert_mgr.buffer_points:
                                alert_mgr.fire('warn', 'buffer', 'InfluxDB',
                                               f'store-and-forward buffer {bp} points exceeds {alert_mgr.buffer_points}')
                            # drops are split by cause (A-MED-3): a schema/field-type
                            # refusal is NOT a buffer-overflow and points the operator
                            # at a different fix (field types / the template, not the
                            # buffer size). Fall back to the total when a stats source
                            # has no breakdown.
                            _sch = ist.get('dropped_schema')
                            _buf = ist.get('dropped_buffer')
                            if _sch is None and _buf is None:
                                _buf = ist.get('dropped_total') or 0   # legacy: attribute to buffer
                                _sch = 0
                            _sch, _buf = _sch or 0, _buf or 0
                            if drop_prev['schema'] is not None and _sch > drop_prev['schema']:
                                alert_mgr.fire('error', 'dropped-schema', 'InfluxDB',
                                               f'{_sch - drop_prev["schema"]} point(s) rejected by InfluxDB '
                                               f'(field-type/schema conflict) — check the field types, not the buffer')
                            if drop_prev['buffer'] is not None and _buf > drop_prev['buffer']:
                                alert_mgr.fire('error', 'dropped-buffer', 'InfluxDB',
                                               f'{_buf - drop_prev["buffer"]} point(s) dropped '
                                               f'(store-and-forward buffer full or too old) — raise the buffer size/retention')
                            drop_prev['schema'], drop_prev['buffer'] = _sch, _buf
                    mgr = getattr(app.state, 'vmeter_manager', None)
                    if mgr:
                        try:
                            for i in mgr.overview():
                                le = i.get('last_error')
                                nm = i.get('name') or i.get('template') or ''
                                if le:
                                    note('vMeter ' + nm, [{'level': 'error', **le}], key=f"vm:{i.get('id') or nm}")
                        except Exception:  # noqa: BLE001
                            pass
                    _vmeter_alerts(mgr)
                    _reconcile_episodes()
                    _sweep_alarms()
                    last_err["msg"] = ""               # a clean pass resets the dedupe
                except Exception as e:  # noqa: BLE001
                    # Inner operations already guard themselves, so a top-level error
                    # here is a real bug — surface it (deduped, so no 5s spam).
                    msg = f"{type(e).__name__}: {e}"
                    if msg != last_err["msg"]:
                        logger.warning("event harvest error: %s", msg)
                        last_err["msg"] = msg
                harvester_stop.wait(5)

        # --- public surface -------------------------------------------------
        self.run = _harvest_events
