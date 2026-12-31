# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Commands from every face: API, group, HA slider, MQTT topic — one set of
gates, one verification, one audit, one read-back. The recipe is the
template's (`power_limit` on fronius_sunspec_inverter); nothing here knows a
register address."""
import json

import pytest

from multibus.config import SourceConfig
from tests.devices.test_devices import write_config
from tests.endpoints.test_endpoints import needs_tc
from tests.commands.test_commands import _Inverter

try:
    from fastapi.testclient import TestClient
except Exception:  # pragma: no cover
    TestClient = None

PLANT_YAML = """
security: { allow_writes: true }
mqtt: { allow_write_entities: true, username: gw, password: pw }   # writes over MQTT need an authenticated broker
endpoints:
  - id: pv
    name: PV
    mqtt: { topic_prefix: "pv/units/${unit_id}" }
    groups:
      - id: inverters
        role: inverter
        units: [1, 2]
        mqtt: { topic_prefix: "pv/inverters/${unit_id}" }
        commands:
          - { name: power_limit }
          - { name: restore }
        sources:
          - id: solar_api
            protocol: http
            url: "http://192.0.2.9/x.cgi?DeviceId=${unit_id}"
            template: fronius_solar_api_inverter
          - id: sunspec
            protocol: tcp
            host: 192.0.2.9
            port: 502
            template: fronius_sunspec_inverter
"""


class _Drv:
    """A Modbus driver as the facade sees it: a connection that answers model 123."""

    def __init__(self, inv):
        self.connection = inv
        self.connected = True
        # the read-back sweeps THIS driver ran — per instance: a class-level
        # list was polluted by an earlier test's rules thread sweeping its
        # own units, flaky under random order (found by the 3.83.1 release gate)
        self.swept = []

    def poll_now(self, group=None):
        self.swept.append(group)
        return 1

    # a ModbusClient is RegisterReadable (ADR-0033); this double stands in for
    # one, so it answers the whole capability, not just the poll_now the
    # read-back path happens to call
    def read_register(self, *a, **kw):
        return None

    def read_registers_batch(self, registers):
        return {}

    def get_stats(self):
        return {'connected': True, 'successful_reads': 1, 'failed_reads': 0}

    def data_health(self, *a):
        return {'status': 'ok', 'last_success_ts': 1.0, 'connected': True}


class _Facade:
    """A unit read two ways: the HTTP driver cannot write, the Modbus one can."""

    def __init__(self, inv):
        self.parts = [(SourceConfig(id='solar_api', protocol='http'), object()),
                      (SourceConfig(id='sunspec', protocol='tcp'), _Drv(inv))]
        self.connected = True

    def get_stats(self):
        return {'connected': True, 'successful_reads': 1, 'failed_reads': 0, 'sources': []}

    def data_health(self, *a):
        return {'status': 'ok', 'last_success_ts': 1.0, 'connected': True, 'sources': {}}

    def disconnect(self):
        """An installation's save restarts its units (RP-13: without it the
        save answered 500 here, a harness artefact)."""
        self.connected = False


class _Mqtt:
    connected = True

    def __init__(self):
        self.sent, self.topics = [], {}
        self.client = self

    def publish(self, topic, payload, qos=0, retain=False):
        self.sent.append((topic, payload, retain))

    def subscribe(self, topic):
        pass

    def unsubscribe(self, topic):
        pass

    def register_command(self, topic, fn):
        self.topics[topic] = fn

    def unregister_commands(self, prefix):
        self.topics = {t: f for t, f in self.topics.items() if not t.startswith(prefix)}

    def set_command_write_handler(self, fn):
        self.handler = fn

    # the rest of the publisher surface the API touches at boot
    discovery_hooks = []
    def publish_device_discovery(self, *a, **k): return 0
    def publish_ha_discovery(self): pass
    def get_stats(self): return {'connected': True}
    def publish_device_availability(self, *a, **k): pass
    def publish_device_runtime(self, *a, **k): pass
    def publish_if_changed(self, *a, **k): pass
    config = type('C', (), {'topic_prefix': 'mbg', 'ha_discovery_enabled': False})()


def _audit(tmp_path):
    """The audit's records, both streams (ADR-0057) in time order, `detail` decoded
    (it is stored as a JSON string)."""
    out = []
    lines = [ln for n in ("audit.jsonl", "audit-machine.jsonl") if (tmp_path / n).exists()
             for ln in (tmp_path / n).read_text().splitlines()]
    lines.sort(key=lambda ln: json.loads(ln).get("ts", 0) if ln.strip() else 0)
    for line in lines:
        if not line.strip():
            continue
        rec = json.loads(line)
        if isinstance(rec.get('detail'), str):
            try:
                rec['detail'] = json.loads(rec['detail'])
            except ValueError:
                pass
        out.append(rec)
    return out


def _app(tmp_path, inverters, mqtt=None):
    from multibus import auth as _authmod
    from multibus.api import create_api
    cfg = write_config(tmp_path, extra_yaml=PLANT_YAML)
    cfg.ui.auth_enabled = True
    cfg.ui.auth_username = "admin"
    cfg.ui.auth_password = _authmod.hash_password("pw")
    devices = [(d, _Facade(inverters[d.id]) if d.id in inverters else None) for d in cfg.devices]
    app, _ = create_api(cfg, None, mqtt, None, devices=devices)
    client = TestClient(app, raise_server_exceptions=False)
    client.post("/api/auth/login", json={"username": "admin", "password": "pw"})
    return cfg, app, client


def _select(cfg, reg):
    """The unit reads this register through the source that writes."""
    cfg.save_device_registers('pv-u1', [{'address': reg.address, 'name': reg.name, 'label': reg.label, 'unit': reg.unit,
                                         'data_type': reg.data_type, 'register_type': 'holding',
                                         'poll_group': reg.poll_group}], source_id='sunspec')


@needs_tc
def test_a_device_lists_what_it_can_be_told(tmp_path):
    """A controller discovers the command's parameters and bounds instead of
    hard-coding registers; a preset the operator did not bind is offered but
    disabled."""
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.get("/api/devices/pv-u1/commands")
    assert r.status_code == 200, r.text
    by = {c['name']: c for c in r.json()['commands']}
    pl = by['power_limit']
    assert pl['enabled'] is True and pl['from_template'] is True
    assert pl['mqtt_topic'] == 'pv/inverters/1/cmd/power_limit'
    value = pl['params']['value']
    assert value['min'] == 0 and value['max'] == 100 and value['unit'] == '%'
    assert pl['params']['revert_s']['default'] == 600
    assert by['restore']['alias']['command'] == 'power_limit'
    assert pl['last'] is None
    # unbind: still listed, not runnable
    app.state.registry.find('pv-u1')[1].commands = []
    r = client.get("/api/devices/pv-u1/commands")
    assert {c['name']: c['enabled'] for c in r.json()['commands']} == {'power_limit': False, 'restore': False}
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 60})
    assert r.status_code == 403 and 'not enabled' in r.json()['reason'] and inv.writes == []


@needs_tc
def test_the_api_runs_a_command_and_audits_it(tmp_path):
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 60, "revert_s": 300})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d['status'] == 'success' and d['before']['power_limit_pct'] == 100.0 and d['after']['power_limit_pct'] == 60.0
    assert d['scale_factors'] == {'wmaxlimpct_sf': -2} and d['frames_sent'] == 1
    assert inv.writes == [(40232, [6000, 0, 300, 0, 1])]
    # audited: who, what, before → after, which face
    a = [x for x in _audit(tmp_path) if x.get('action') == 'command'][-1]
    assert a['user'] == 'admin' and a['target'] == 'pv-u1 power_limit' and a['status'] == 'success'
    assert a['detail']['params']['value'] == 60.0 and a['detail']['via'] == 'api'
    assert a['detail']['frames'][0]['address'] == 40232
    # the last result is on the device's command list, and in the history
    last = next(c for c in client.get("/api/devices/pv-u1/commands").json()['commands'] if c['name'] == 'power_limit')['last']
    assert last['status'] == 'success' and last['by'] == 'admin'
    h = client.get("/api/commands/history?device=pv-u1").json()['history']
    assert h and h[0]['target'] == 'pv-u1 power_limit' and h[0]['detail']['params']['value'] == 60.0
    # the unit's Logs carry it too
    assert any(e.get('kind') == 'command' for e in inv.events) if hasattr(inv, 'events') else True


@needs_tc
def test_the_legacy_action_route_and_field_names_still_work(tmp_path):
    """3.72.0 spoke of `limit_pct` on `…/actions/power_limit`; Node-RED may
    still. Same command underneath."""
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/actions/power_limit", json={"limit_pct": 60, "revert_s": 300})
    assert r.status_code == 200, r.text
    assert r.json()['status'] == 'success' and inv.writes == [(40232, [6000, 0, 300, 0, 1])]


@needs_tc
def test_a_dry_run_reads_but_never_writes(tmp_path):
    inv = _Inverter(sf=-1)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    cfg.security.allow_writes = False                     # a dry run needs no write permission
    r = client.post("/api/devices/pv-u1/commands/power_limit/dry-run", json={"value": 42.5})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d['status'] == 'dry_run' and inv.writes == [] and inv.reads >= 1
    assert d['frames'] == [{'address': 40232, 'type': 'holding', 'words': [425, 0, 600, 0, 1],
                            'registers': ['power_limit_pct', 'power_limit_win_s', 'power_limit_revert_s',
                                          'power_limit_ramp_s', 'power_limit_enabled'],
                            'values': {'power_limit_pct': 42.5, 'power_limit_win_s': 0, 'power_limit_revert_s': 600,
                                       'power_limit_ramp_s': 0, 'power_limit_enabled': 1}}]
    assert d['guard'] == {'controls_model_id': 123, 'wmaxlimpct_sf': -1}
    # a dry run is not audited as a write, and leaves no "last result"
    assert not [x for x in _audit(tmp_path) if x.get('action') == 'command']


@needs_tc
def test_gates_hold_for_commands_too(tmp_path):
    inv = _Inverter()
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    cfg.security.allow_writes = False
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 50})
    assert r.status_code == 403 and inv.writes == []
    # refused in words, and with what the guided dialog needs (ADR-0046)
    assert r.json()['detail']['errors'] and [p['id'] for p in r.json()['detail']['prerequisites']] == ['allow_writes']
    cfg.security.allow_writes = True
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 150})
    assert r.status_code == 422 and 'value' in r.json()['reason'] and inv.writes == []
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 50, "bogus": 1})
    assert r.status_code == 422 and 'bogus' in r.json()['reason'] and inv.writes == []
    r = client.post("/api/devices/pv-u1/commands/no_such", json={"value": 50})
    assert r.status_code == 404
    # a unit with no Modbus source cannot be written, and says so
    r = client.post("/api/devices/pv-u2/commands/power_limit", json={"value": 50})
    assert r.status_code == 409 and 'Modbus' in r.json()['reason']
    # write-locked device
    app.state.registry.find('pv-u1')[1].write_locked = True
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 50})
    assert r.status_code == 403 and 'write-locked' in r.json()['reason']


@needs_tc
def test_a_refusing_guard_is_rejected_and_audited(tmp_path):
    inv = _Inverter(model_id=7)                           # not model 123 → the recipe does not apply
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 50})
    assert r.status_code == 422 and r.json()['status'] == 'rejected' and inv.writes == []
    a = [x for x in _audit(tmp_path) if x.get('action') == 'command'][-1]
    assert a['status'] == 'rejected' and 'controls_model_id' in a['detail']['reason']


@needs_tc
def test_the_group_route_does_every_inverter_and_reports_each(tmp_path):
    a, b = _Inverter(sf=-2), _Inverter(sf=-1, model_id=7)      # b is not model 123
    cfg, app, client = _app(tmp_path, {'pv-u1': a, 'pv-u2': b})
    r = client.post("/api/endpoints/pv/groups/inverters/commands/power_limit", json={"value": 70})
    assert r.status_code == 200, r.text
    d = r.json()
    by = {u['device']: u for u in d['units']}
    assert by['pv-u1']['status'] == 'success' and a.writes[0][1][0] == 7000
    assert by['pv-u2']['status'] == 'rejected' and b.writes == []
    assert d['ok'] is False
    # the legacy group route too
    r = client.post("/api/endpoints/pv/groups/inverters/actions/power_limit", json={"limit_pct": 65})
    assert r.status_code == 200 and a.writes[-1][1][0] == 6500


@needs_tc
def test_a_lease_runs_the_safe_recipe_when_the_controller_goes_quiet(tmp_path):
    """The gateway's own dead-man: a controller that limited and then died
    must not leave the plant throttled — when the lease it asked for runs
    out, the gateway runs the command's `safe` parameters itself."""
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40, "lease_s": 5})
    assert r.status_code == 200 and inv.writes[-1][1][0] == 4000
    mgr = app.state.lease_manager
    lease = next(l for l in mgr.snapshot() if l['device'] == 'pv-u1')
    assert lease['address'] == 40232 and 0 < lease['remaining_s'] <= 5
    # fire the revert as the dead-man would (the lease is still current)
    mgr._leases[('pv-u1', 'command', 40232)]['revert'](lambda: True)
    assert inv.writes[-1][1] == [10000, 0, 0, 0, 0]          # safe: 100 %, revert 0, enable cleared
    vias = [x['detail']['via'] for x in _audit(tmp_path) if x.get('action') == 'command']
    assert vias[-1] == 'lease-revert'
    # a write of the safe value clears any lease
    client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40, "lease_s": 5})
    client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 100})
    assert not [l for l in mgr.snapshot() if l['device'] == 'pv-u1']


@needs_tc
def test_the_ha_slider_and_the_mqtt_topic_go_through_the_same_command(tmp_path):
    inv = _Inverter(sf=-2)
    mq = _Mqtt()
    cfg, app, client = _app(tmp_path, {'pv-u1': inv}, mqtt=mq)
    # the command topics exist for the unit and its group
    assert 'pv/inverters/1/cmd/power_limit' in mq.topics and 'pv/inverters/cmd/power_limit' in mq.topics
    assert 'pv/inverters/1/cmd/restore' in mq.topics
    # (an MQTT / HA command is handed to its device's lane and the handler
    # returns at once, ADR-0018: each call below is followed by a drain)
    # a controller's command, legacy field names included
    mq.topics['pv/inverters/1/cmd/power_limit']('{"limit_pct": 55, "revert_timeout": 120, "source": "ov"}'); app.state.command_dispatch.drain()
    assert inv.writes[-1][1] == [5500, 0, 120, 0, 1]
    topic, payload, retain = [x for x in mq.sent if x[0].endswith('/cmd/result')][-1]
    assert topic == 'pv/inverters/1/cmd/result' and retain is False
    res = json.loads(payload)
    assert res['status'] == 'success' and res['command'] == 'power_limit' and res['device'] == 'pv-u1'
    assert res['by'] == 'ov' and res['via'] == 'mqtt'
    # the last applied command is retained for a controller that restarts
    topic, payload, retain = [x for x in mq.sent if x[0].endswith('/cmd/power_limit/state')][-1]
    assert topic == 'pv/inverters/1/cmd/power_limit/state' and retain is True
    assert json.loads(payload)['params']['value'] == 55.0
    # the legacy collector's envelope (command, device_id) is tolerated: Node-RED's OV node speaks it
    mq.topics['pv/inverters/1/cmd/power_limit']('{"command": "set_power_limit", "device_id": 1, "limit_pct": 65, "revert_timeout": 0, "ramp_time": 10, "source": "nodered-ov"}'); app.state.command_dispatch.drain()
    assert inv.writes[-1][1] == [6500, 0, 0, 10, 1]
    mq.topics['pv/inverters/1/cmd/restore']('{"command": "restore_power_limit", "device_id": 1, "source": "nodered-ov"}'); app.state.command_dispatch.drain()
    assert inv.writes[-1][1] == [10000, 0, 0, 0, 0]
    # a bare number is the value
    mq.topics['pv/inverters/1/cmd/power_limit']('70'); app.state.command_dispatch.drain()
    assert inv.writes[-1][1] == [7000, 0, 600, 0, 1]
    # restore (an alias: power_limit with its parameters filled in)
    mq.topics['pv/inverters/1/cmd/restore'](''); app.state.command_dispatch.drain()
    assert inv.writes[-1][1] == [10000, 0, 0, 0, 0]
    # the group topic reaches every unit of the group
    mq.topics['pv/inverters/cmd/power_limit']('{"value": 90}'); app.state.command_dispatch.drain()
    assert inv.writes[-1][1] == [9000, 0, 600, 0, 1]
    # the HA number entity for power_limit_pct is the command, not a bare write
    from multibus.device_template import TemplateRegistry
    reg = next(r for r in TemplateRegistry().get('fronius_sunspec_inverter').registers if r.name == 'power_limit_pct')
    _select(cfg, reg)
    app.state.mqtt_write_command('pv-u1', reg, '80'); app.state.command_dispatch.drain()
    assert inv.writes[-1][1] == [8000, 0, 600, 0, 1]
    # audited with the face
    vias = [x['detail']['via'] for x in _audit(tmp_path) if x.get('action') == 'command']
    assert vias[-7:] == ['mqtt'] * 6 + ['ha']
    # writes over MQTT off → the topic is ignored, nothing on the wire
    n = len(inv.writes)
    cfg.mqtt.allow_write_entities = False
    mq.topics['pv/inverters/1/cmd/power_limit']('20'); app.state.command_dispatch.drain()
    assert len(inv.writes) == n


@needs_tc
def test_a_non_numeric_ha_command_publishes_a_rejection(tmp_path):
    """REFAC-NUM-1: a command-backed HA number entity given a non-numeric value must
    PUBLISH a rejection on cmd/result, not silently drop it. The bare-register path
    already refuses; the command-backed branch used to only log and return."""
    inv = _Inverter(sf=-2)
    mq = _Mqtt()
    cfg, app, client = _app(tmp_path, {'pv-u1': inv}, mqtt=mq)
    from multibus.device_template import TemplateRegistry
    reg = next(r for r in TemplateRegistry().get('fronius_sunspec_inverter').registers
               if r.name == 'power_limit_pct')
    _select(cfg, reg)
    before = len(inv.writes)
    app.state.mqtt_write_command('pv-u1', reg, 'abc'); app.state.command_dispatch.drain()
    results = [json.loads(p) for t, p, _ in mq.sent if t.endswith('/cmd/result')]
    assert results and results[-1]['status'] == 'rejected', mq.sent
    assert 'number' in results[-1]['reason'].lower()
    assert len(inv.writes) == before            # nothing was written


@needs_tc
@pytest.mark.parametrize('operation', ['import', 'restore'])
def test_a_bundle_lock_binds_the_running_registry(tmp_path, operation):
    """REFAC-LOCK-1: a write-lock a restore/import brings back must take effect on
    the RUNNING registry at once (not only in the on-disk config, and not only on a
    full apply) — a lock is safety-critical. Before the fix the config showed locked
    but the stale registry device was still unlocked, so a command still wrote."""
    import io
    import zipfile

    import yaml
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    assert client.post('/api/devices/pv-u1/write-lock', json={'locked': True}).status_code == 200
    sid = client.post('/api/config/snapshots', json={'label': 'locked'}).json()['snapshot']['id']
    assert client.post('/api/devices/pv-u1/write-lock', json={'locked': False}).status_code == 200
    if operation == 'restore':
        r = client.post(f'/api/config/snapshots/{sid}/restore?apply=false')
    else:
        doc = yaml.safe_load(cfg.config_path.read_text())
        doc['endpoints'][0]['write_locked'] = True
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as z:
            z.writestr('config.yaml', yaml.safe_dump(doc))
        r = client.post('/api/config/import?apply=false', content=data.getvalue())
    assert r.status_code == 200, r.text
    assert cfg.get_device('pv-u1').write_locked                         # config reflects the lock
    assert app.state.registry.find('pv-u1')[1].write_locked, "running registry not re-bound"
    command = client.post('/api/devices/pv-u1/commands/power_limit', json={'value': 60})
    assert command.status_code == 403 and not inv.writes               # the lock is enforced


@needs_tc
@pytest.mark.parametrize('apply_flag', [False, True])
def test_a_retargeted_device_refuses_writes_until_restart(tmp_path, apply_flag):
    """REFAC-RETARGET-1 / ADR-0042: an import/restore that moves a device's wire does
    not rebuild a non-primary client, so a write would hit the OLD physical device. The
    head refuses it (restart required) instead of writing the old wire; the config and
    restart_required already reflect the move."""
    import io
    import zipfile

    import yaml
    old_wire = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': old_wire})
    cfg.save_yaml_config()
    old_client = app.state.registry.find('pv-u1')[2]
    doc = yaml.safe_load(cfg.config_path.read_text())
    for src in doc['endpoints'][0]['groups'][0]['sources']:
        if src.get('protocol') == 'tcp':
            src['host'] = '192.0.2.99'
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('config.yaml', yaml.safe_dump(doc))
    # lock_writes=false isolates the ADR-0042 RETARGET guard: with F20's default
    # (ADR-0041 L2) the import would also write-lock the device, so a write would be
    # refused as LOCKED (safer, but it would shadow the retarget-specific refusal this
    # test is about). F20's own locking is covered in tests/config/test_snapshots.py.
    r = client.post('/api/config/import?lock_writes=false&apply=' + str(apply_flag).lower(), content=b.getvalue())
    assert r.status_code == 200, r.text
    assert r.json()['restart_required'] is True
    assert app.state.registry.find('pv-u1')[2] is old_client           # client not rebuilt
    command = client.post('/api/devices/pv-u1/commands/power_limit', json={'value': 60})
    assert command.status_code == 403 and not old_wire.writes          # refused, old wire untouched
    assert 'retarget' in command.json()['reason'].lower()


@needs_tc
def test_f20_default_lock_refuses_the_write_before_the_retarget_guard(tmp_path):
    """The F20 safe default (ADR-0041 L2) and the ADR-0042 retarget guard layer: an
    import that retargets a device WITHOUT opting out of locking refuses a write as
    LOCKED (the first, broader gate) — so the retargeted old wire is never written
    either way. Documents the interaction as a decision, not an accident."""
    import io
    import zipfile

    import yaml
    old_wire = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': old_wire})
    cfg.save_yaml_config()
    doc = yaml.safe_load(cfg.config_path.read_text())
    for src in doc['endpoints'][0]['groups'][0]['sources']:
        if src.get('protocol') == 'tcp':
            src['host'] = '192.0.2.99'
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('config.yaml', yaml.safe_dump(doc))
    # default import → F20 locks every path
    r = client.post('/api/config/import', content=b.getvalue())
    assert r.status_code == 200 and r.json().get('write_locked_forced') is True
    command = client.post('/api/devices/pv-u1/commands/power_limit', json={'value': 60})
    assert command.status_code == 403 and not old_wire.writes          # refused, old wire untouched
    assert 'lock' in command.json()['reason'].lower()                  # LOCKED is the first gate, not retarget


@needs_tc
def test_a_revert_timer_arms_a_read_back_after_it_fires(tmp_path, monkeypatch):
    """The inverter reverts on its own when revert_s elapses — no write from the
    gateway, so nothing would re-read the hourly controls block; the retained
    limit said 95 for up to an hour (seen live). A timer sweeps the
    read-back group just after the device-side timer, through the unit's
    Modbus part."""
    import multibus.api as apimod
    armed = []

    class _Timer:
        def __init__(self, interval, fn, args=()):
            armed.append((interval, fn, args))
        def start(self): pass
        def cancel(self): pass
    monkeypatch.setattr(apimod.threading, 'Timer', _Timer)
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    drv = app.state.registry.find('pv-u1')[2].parts[1][1]    # this app's fake Modbus driver
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 95, "revert_s": 120})
    assert r.status_code == 200 and r.json()['status'] == 'success'
    mine = [a for a in armed if getattr(a[1], '__name__', '') == '_reread_after_revert']
    assert [a[0] for a in mine] == [125.0]                  # revert_s + the first offset
    assert drv.swept == ['controls']                       # the write's own read-back
    interval, fn, args = mine[0]
    assert args[:3] == ('pv-u1', 'power_limit', 'controls')
    # the series chains: each sweep arms the next at the remaining offsets
    seen = [interval]
    while True:
        fn(*args)
        nxt = [a for a in armed if getattr(a[1], '__name__', '') == '_reread_after_revert'][len(seen):]
        if not nxt:
            break
        interval, fn, args = nxt[0]; seen.append(interval)
    assert seen == [125.0, 15.0, 40.0, 120.0]               # 5, 20, 60, 180 s past the mark
    assert drv.swept == ['controls'] * 5                   # the write's, then four more
    # a command without a revert timer arms nothing
    armed.clear()
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 100, "revert_s": 0})
    assert r.status_code == 200
    assert not [a for a in armed if getattr(a[1], '__name__', '') == '_reread_after_revert']


def test_a_new_command_replaces_the_pending_read_back_series(tmp_path, monkeypatch):
    """Node-RED's OV re-sends the limit every 30–60 s while a step holds; each
    command used to arm its own four-sweep series on top of the previous ones
    (three sweeps and more for each command). A new command restarts the
    inverter's revert timer, so only the latest series is worth running: the
    pending one is cancelled and a callback of a superseded series is a no-op."""
    import multibus.api as apimod
    armed, cancelled = [], []

    class _Timer:
        def __init__(self, interval, fn, args=()):
            self.fn, self.args = fn, args
            armed.append(self)
        def start(self): pass
        def cancel(self): cancelled.append(self)
    monkeypatch.setattr(apimod.threading, 'Timer', _Timer)
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    drv = app.state.registry.find('pv-u1')[2].parts[1][1]    # this app's fake Modbus driver
    for value in (80, 70, 80):
        r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": value, "revert_s": 600})
        assert r.status_code == 200 and r.json()['status'] == 'success'
    def series_timers():          # the lease arms timers of its own; only the read-back series count
        return [t for t in armed if getattr(t.fn, '__name__', '') == '_reread_after_revert']
    series = series_timers()
    # each command cancelled the previous series (the dead-man lease cancels its own timers too)
    assert len(series) == 3 and [t for t in cancelled if t in series] == series[:2]
    assert [t.args[4] for t in series] == [1, 2, 3]              # generations
    assert drv.swept == ['controls'] * 3                        # only the writes' own read-backs so far
    # a callback of the superseded series does nothing and arms nothing
    series[0].fn(*series[0].args)
    assert drv.swept == ['controls'] * 3 and len(series_timers()) == 3
    # the current series runs and chains at the same generation
    series[2].fn(*series[2].args)
    assert drv.swept == ['controls'] * 4
    assert series_timers()[-1].args[4] == 3 and len(series_timers()) == 4


@needs_tc
def test_an_anonymous_broker_gets_no_writes_over_mqtt(tmp_path):
    """With allow_write_entities on, a broker publish IS a hardware write —
    so the gateway refuses to act on it while its own broker session is
    anonymous (3.80.0): broker ACLs are the only authentication a publish
    carries."""
    mq = _Mqtt()
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv}, mqtt=mq)
    cfg.mqtt.username = ""
    before = len(inv.writes)
    mq.topics['pv/inverters/1/cmd/power_limit']('{"limit_pct": 55, "source": "ov"}'); app.state.command_dispatch.drain()
    assert len(inv.writes) == before                    # ignored, nothing written
    cfg.mqtt.username = "gw"
    mq.topics['pv/inverters/1/cmd/power_limit']('{"limit_pct": 55, "source": "ov"}'); app.state.command_dispatch.drain()
    assert len(inv.writes) > before                     # authenticated broker: acted on


@needs_tc
def test_crash_recovery_of_a_command_lease_runs_the_safe_recipe(tmp_path):
    """F-01 (3.83.0): a lease taken by a command and left on disk by a crash
    must revert through the command's safe recipe — a raw write of the safe
    value would land the bare word 100 in WMaxLimPct, which a scale factor of
    -2 turns into a 1 % limit with the enable bit still set."""
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40, "lease_s": 600})
    assert r.status_code == 200 and inv.writes[-1][1][0] == 4000
    rec = json.loads((tmp_path / "write_leases.json").read_text())
    assert rec and rec[0]['command'] == 'power_limit' and rec[0]['device'] == 'pv-u1'
    # "crash": a fresh process boots on the same config dir with the record still there
    inv2 = _Inverter(sf=-2, limit_raw=4000, ena=1)
    cfg2, app2, client2 = _app(tmp_path, {'pv-u1': inv2})
    mgr = app2.state.lease_manager
    lease = next(l for l in mgr.snapshot() if l['device'] == 'pv-u1')
    mgr._leases[('pv-u1', 'command', 40232)]['revert'](lambda: True)
    # the recipe: 100 % encoded through the SF (10000), revert 0, enable cleared
    assert inv2.writes[-1] == (40232, [10000, 0, 0, 0, 0]), inv2.writes
    assert not any(w == (40232, [100]) for w in inv2.writes)
    vias = [x['detail']['via'] for x in _audit(tmp_path) if x.get('action') == 'command']
    assert vias[-1] == 'lease-revert'


@needs_tc
def test_an_unverified_command_still_arms_the_lease(tmp_path):
    """F-03 (3.83.0): frames that went out are on the device whatever the
    read-back said; a dead controller must not leave that limit in place."""
    inv = _Inverter(sf=-2, answer_after=False)  # writes land, the read-back does not answer
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40, "lease_s": 300})
    assert r.status_code == 200 and r.json()['status'] == 'unverified', r.text
    assert inv.writes[-1][1][0] == 4000
    leases = [l for l in app.state.lease_manager.snapshot() if l['device'] == 'pv-u1']
    assert leases and 0 < leases[0]['remaining_s'] <= 300


@needs_tc
def test_the_ha_register_write_honours_the_device_write_lock(tmp_path, caplog):
    """F-13 (3.83.0): the HA number/select `set` path checked writability
    and bounds but not the device's write lock, which the HTTP and command
    faces honour."""
    import logging
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    dev = app.state.registry.find('pv-u1')[1]
    reg = next(r for r in app.state.template_registry.get('fronius_sunspec_inverter').registers
               if r.name == 'power_limit_pct')
    _select(cfg, reg)
    dev.write_locked = True
    with caplog.at_level(logging.WARNING):
        app.state.mqtt_write_command('pv-u1', reg, '60'); app.state.command_dispatch.drain()
    assert inv.writes == []
    assert any("write-locked" in r.getMessage() for r in caplog.records)
    caplog.clear()
    dev.write_locked = False
    with caplog.at_level(logging.WARNING):
        app.state.mqtt_write_command('pv-u1', reg, '60'); app.state.command_dispatch.drain()
    # unlocked: the same request goes on to the command (WMaxLimPct travels with its enable)
    assert not any("write-locked" in r.getMessage() for r in caplog.records)
    assert inv.writes and inv.writes[-1][1][0] == 6000


@needs_tc
def test_command_history_is_admin_only(tmp_path):
    """F-33 (3.83.0): the history is the audit log filtered — API.md says admin."""
    from multibus import auth as _authmod
    from multibus.api import create_api
    inv = _Inverter(sf=-2)
    cfg = write_config(tmp_path, extra_yaml=PLANT_YAML)
    cfg.ui.auth_enabled = True
    cfg.ui.auth_username, cfg.ui.auth_password = "admin", _authmod.hash_password("pw")
    cfg.ui.viewer_username, cfg.ui.viewer_password = "guest", _authmod.hash_password("vw")
    cfg.ui.operator_username, cfg.ui.operator_password = "ops", _authmod.hash_password("op")
    devices = [(d, _Facade(inv) if d.id == 'pv-u1' else None) for d in cfg.devices]
    app, _ = create_api(cfg, None, None, None, devices=devices)
    for user, pw, code in (("admin", "pw", 200), ("guest", "vw", 403), ("ops", "op", 403)):
        c = TestClient(app, raise_server_exceptions=False)
        assert c.post("/api/auth/login", json={"username": user, "password": pw}).status_code == 200
        assert c.get("/api/commands/history").status_code == code, user


@needs_tc
def test_a_lease_revert_runs_even_after_writes_were_disabled(tmp_path):
    """F-11 (3.83.0): the dead-man restores the template's safe value even
    if writes were switched off or the device locked after the limit was
    placed — otherwise the limit would stay forever."""
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40, "lease_s": 60})
    assert r.status_code == 200 and inv.writes[-1][1][0] == 4000
    cfg.security.allow_writes = False
    app.state.registry.find('pv-u1')[1].write_locked = True
    app.state.lease_manager._leases[('pv-u1', 'command', 40232)]['revert'](lambda: True)
    assert inv.writes[-1][1] == [10000, 0, 0, 0, 0]
    vias = [x['detail']['via'] for x in _audit(tmp_path) if x.get('action') == 'command']
    assert vias[-1] == 'lease-revert'
    # a normal command still meets the gates
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40})
    assert r.status_code == 403


@needs_tc
def test_a_setting_the_device_forgets_is_written_again_until_the_safe_value(tmp_path, monkeypatch):
    """refresh_s (a Samsung FR limit lasts one hour on the unit): after a run
    the gateway writes the same parameters again every refresh_s; the safe
    parameters end it. Declared in the template, nothing per vendor here."""
    import threading as _th
    timers = []

    class _T:
        def __init__(self, every, fn):
            self.every, self.fn, self.cancelled, self.daemon = every, fn, False, True
            timers.append(self)

        def start(self):
            pass

        def cancel(self):
            self.cancelled = True
    monkeypatch.setattr(_th, "Timer", _T)
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    tpl = app.state.template_registry.get('fronius_sunspec_inverter')
    monkeypatch.setitem(tpl.commands['power_limit'], 'refresh_s', 1800)
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 60, "revert_s": 300})
    assert r.status_code == 200 and len(inv.writes) == 1
    cmd = next(c for c in client.get("/api/devices/pv-u1/commands").json()['commands'] if c['name'] == 'power_limit')
    assert cmd['refreshing'] is True and cmd['refresh_s'] == 1800
    refresh = [t for t in timers if t.every == 1800]
    assert len(refresh) == 1
    refresh[0].fn()                                        # the half hour has passed
    assert len(inv.writes) == 2 and inv.writes[1] == inv.writes[0]
    a = [x for x in _audit(tmp_path) if x.get('action') == 'command'][-1]
    assert a['detail']['via'] == 'refresh'
    # the safe value (100 %) ends it
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 100})
    assert r.status_code == 200
    cmd = next(c for c in client.get("/api/devices/pv-u1/commands").json()['commands'] if c['name'] == 'power_limit')
    rearmed = [t for t in timers if t.every == 1800]
    assert cmd['refreshing'] is False and len(rearmed) == 2 and rearmed[-1].cancelled


class _Timer:
    made = []

    def __init__(self, every, fn):
        self.every, self.fn, self.cancelled, self.daemon = every, fn, False, True
        _Timer.made.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


def _refreshing(tmp_path, monkeypatch):
    """A plant whose power_limit is told again every 1800 s, limited to 60 %."""
    import threading as _th
    monkeypatch.setattr(_Timer, 'made', [])
    monkeypatch.setattr(_th, "Timer", _Timer)
    inv = _Inverter(sf=-2)
    _cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    monkeypatch.setitem(app.state.template_registry.get('fronius_sunspec_inverter').commands['power_limit'],
                        'refresh_s', 1800)
    assert client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 60, "revert_s": 300}).status_code == 200
    (timer,) = [t for t in _Timer.made if t.every == 1800]

    def on():
        return next(c for c in client.get("/api/devices/pv-u1/commands").json()['commands']
                    if c['name'] == 'power_limit')['refreshing']
    assert on() is True and len(inv.writes) == 1
    return app, inv, timer, on


@needs_tc
@pytest.mark.parametrize('force', [False, True])
def test_a_device_that_moves_is_told_no_old_setting_again(tmp_path, monkeypatch, force):
    """ADR-0062 review S2a: the refresh went on after the move, to whatever
    answers on the new wire, with no lease behind it."""
    app, inv, timer, on = _refreshing(tmp_path, monkeypatch)
    n = len(inv.writes)
    with app.state.ctx.safe_return.leaving(['pv-u1'], 'moving', force=force):
        pass
    assert on() is False and timer.cancelled
    timer.fn()
    assert len(inv.writes) == n


@needs_tc
def test_a_refresh_cancelled_while_it_waited_does_not_come_back(tmp_path, monkeypatch):
    """Review S2b: refused at the closing gate it took the 409 for a busy bus
    and armed itself again, after the return to safe had ended it."""
    import contextlib
    app, inv, timer, on = _refreshing(tmp_path, monkeypatch)
    n = len(inv.writes)

    @contextlib.contextmanager
    def closing(dev):
        app.state.ctx.safe_return.stop_refreshes(dev)
        yield False
    monkeypatch.setattr(app.state.ctx.registry, 'writing', closing)
    timer.fn()
    assert on() is False and len(inv.writes) == n


@needs_tc
def test_a_write_overtaken_by_a_forced_move_starts_no_refresh(tmp_path, monkeypatch):
    """Second review 1: the refresh was armed after the move, for the new wire."""
    app, inv, timer, on = _refreshing(tmp_path, monkeypatch)
    ctx = app.state.ctx
    ctx.safe_return.stop_refreshes('pv-u1')
    monkeypatch.setattr(ctx.registry, 'still_as', lambda _d: False)
    dev, client_ = next((d, c) for d, c in list(ctx.registry) if d.id == 'pv-u1')
    code, _res = app.state.run_command(dev, client_, 'power_limit', {'value': 55, 'revert_s': 300}, who='x', ip='-', via='api')
    assert code == 200 and on() is False


@needs_tc
def test_a_refresh_armed_while_a_forced_change_was_made_is_stopped_at_its_end(tmp_path, monkeypatch):
    app, inv, timer, on = _refreshing(tmp_path, monkeypatch)
    ctx = app.state.ctx
    dev, client_ = next((d, c) for d, c in list(ctx.registry) if d.id == 'pv-u1')
    with ctx.safe_return.leaving(['pv-u1'], 'moving', force=True):
        ctx.registry.closing.clear()                      # a write that was let in before
        app.state.run_command(dev, client_, 'power_limit', {'value': 55, 'revert_s': 300}, who='x', ip='-', via='api')
        assert on() is True
    assert on() is False


@needs_tc
def test_a_rule_that_waited_for_the_bus_writes_nothing_after_the_return_to_safe(tmp_path, monkeypatch):
    """Second review 2: asked again with the bus in hand."""
    inv = _Inverter(sf=-2)
    _cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    reg = app.state.ctx.registry
    answers = iter([False])                               # at the gate: open; from then on: closing
    monkeypatch.setattr(reg, 'is_closing', lambda _d: next(answers, True))
    dev, client_ = next((d, c) for d, c in list(reg) if d.id == 'pv-u1')
    code, res = app.state.run_command(dev, client_, 'power_limit', {'value': 60}, who='rule', ip='-', via='rule:ov')
    assert code == 409 and res['dropped'] == 'closing' and inv.writes == []


@needs_tc
def test_the_heads_refuse_a_device_that_is_closing_and_a_rule_gets_its_send_back(tmp_path, monkeypatch):
    inv = _Inverter(sf=-2)
    _cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    app.state.ctx.registry.closing.add('pv-u1')
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 60})
    assert r.status_code == 409 and 'removed or changed' in r.text and inv.writes == []
    dev = next(d for d, _c in list(app.state.ctx.registry) if d.id == 'pv-u1')
    client_ = next(c for d, c in list(app.state.ctx.registry) if d.id == 'pv-u1')
    code, res = app.state.run_command(dev, client_, 'power_limit', {'value': 60}, who='rule', ip='-', via='rule:ov')
    assert code == 409 and res['dropped'] == 'closing' and inv.writes == []
    app.state.ctx.registry.closing.clear()


def test_a_device_that_needs_a_breath_between_writes_gets_it(monkeypatch):
    """protocol.min_write_gap_s: two writes to one device are spaced."""
    from multibus import modbus_client as mc
    from multibus.config import ModbusConfig
    slept = []
    clock = [100.0]
    monkeypatch.setattr(mc, "_sleep", lambda s: slept.append(round(s, 2)))
    monkeypatch.setattr(mc.time, "monotonic", lambda: clock[0])
    conn = mc.ModbusConnection(ModbusConfig(host="192.0.2.77", port=502, unit_id=1))

    class _C:
        def is_socket_open(self): return True
        def connect(self): return True
        def close(self): pass
        def write_registers(self, address, values, device_id): return type('R', (), {'isError': lambda s: False})()
    conn._new_client = _C
    conn.min_write_gap_s = 2
    conn.write(10, values=[1, 2])
    clock[0] += 0.5
    conn.write(12, values=[3])
    assert slept and slept[-1] == 1.5                     # waited out the rest of the gap
    mc._TRANSPORTS.clear()


@needs_tc
def test_a_device_of_its_own_enables_its_template_commands(tmp_path):
    """Outside an installation there was no way to enable a command; now the
    device's Commands tab does it (audited), an edit of the device keeps it,
    and a dry run previews a command that is not enabled yet."""
    from tests.devices.test_devices_api import make_app
    cfg, client = make_app(tmp_path)
    cfg.security.allow_writes = True
    assert client.post("/api/devices", json={"id": "inv9", "template": "fronius_sunspec_inverter", "enabled": False,
                                             "connection": {"protocol": "tcp", "host": "192.0.2.9", "port": 502,
                                                            "unit_id": 1}}).status_code == 200
    en = lambda: {c['name']: c['enabled'] for c in client.get("/api/devices/inv9/commands").json()['commands']}  # noqa: E731
    assert en() == {'power_limit': False, 'restore': False}
    # not enabled: Run is refused, a dry run only reads (here: no driver → 409, not 403)
    assert client.post("/api/devices/inv9/commands/power_limit", json={"value": 50}).status_code == 403
    assert client.post("/api/devices/inv9/commands/power_limit/dry-run", json={"value": 50}).status_code == 409
    r = client.put("/api/devices/inv9/commands/power_limit/enabled", json={"enabled": True})
    assert r.status_code == 200 and en()['power_limit'] is True
    # an edit from the wizard (no `commands` in it) keeps the binding
    assert client.put("/api/devices/inv9", json={"id": "inv9", "template": "fronius_sunspec_inverter", "enabled": False,
                                                 "connection": {"protocol": "tcp", "host": "192.0.2.10", "port": 502,
                                                                "unit_id": 1}}).status_code == 200
    assert en()['power_limit'] is True
    assert client.put("/api/devices/inv9/commands/power_limit/enabled", json={"enabled": False}).status_code == 200
    assert en()['power_limit'] is False
    assert client.put("/api/devices/inv9/commands/nope/enabled", json={"enabled": True}).status_code == 404


@needs_tc
def test_a_lease_revert_runs_after_the_command_was_turned_off(tmp_path):
    """API-A5: turning a command off while its lease runs used to refuse the
    revert (403, retried for ever) — the device kept the commanded value."""
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40, "lease_s": 60})
    assert r.status_code == 200 and inv.writes[-1][1][0] == 4000
    # turned off (as the device page or the installation's group does): the
    # binding stays, with enabled false
    dev = app.state.registry.find('pv-u1')[1]
    dev.commands = [dict(x, enabled=False) if x.get('name') == 'power_limit' else x for x in dev.commands]
    app.state.lease_manager._leases[('pv-u1', 'command', 40232)]['revert'](lambda: True)
    assert inv.writes[-1][1] == [10000, 0, 0, 0, 0]
    # anything else still meets the gate
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 40})
    assert r.status_code == 403
