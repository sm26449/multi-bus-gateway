# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A restore that a full disk or a power cut stops: all of it or nothing, and no lock on an
installation it did not touch (AUD-CFG-6, 7, 8)."""
import io
import json
import zipfile
from unittest.mock import Mock

import pytest
import yaml

from multibus.core.config import Config
from multibus.lifecycle import snapshots as sn
from tests.devices.test_devices import write_config

OLD_RULES, NEW_RULES = 'rules: []\n', 'rules: [] # restored\n'


class PowerCut(BaseException):
    pass


@pytest.fixture
def plant(tmp_path):
    write_config(tmp_path, extra_yaml='security: {allow_writes: true, primary_write_locked: false}\n')
    (tmp_path / 'rules.yaml').write_text(OLD_RULES)
    return tmp_path


def bundle(plant, **files):
    doc = yaml.safe_load((plant / 'config.yaml').read_text())
    doc['modbus']['host'] = '192.0.2.77'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('config.yaml', yaml.safe_dump(doc))
        for n, text in (files or {'rules.yaml': NEW_RULES}).items():
            z.writestr(n.replace('__', '.'), text)
    return buf.getvalue()


def restore(plant, data, lock=True, reload=None, **kw):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return sn.apply_bundle(
            z, cfg_dir=plant, user_tpl_dir=plant / 'device_templates', replace_config=True, allow_nonlan=False,
            registers_path_for=lambda d: plant / 'selected_registers.json', snapshot_store=Mock(), pre_label='pre-restore',
            user='t', reload_from_disk=reload or Mock(return_value=False), apply=False, restore_identity=False,
            lock_writes=lock, lock_writes_fn=lambda: None, **kw)


def boot(plant):
    p = str(plant / 'config.yaml')
    return sn.boot_seatbelt(p, lambda: Config(p))


def leftovers(plant):
    return [p.name for p in plant.rglob('*') if p.name.endswith('.bundle-tmp') or p.name in (
        sn.RESTORE_JOURNAL, '.lock-writes-pending')]


def stop_at(monkeypatch, name, err):
    """Fail when the file ``name`` is swapped in (os.replace onto it)."""
    real = sn.os.replace

    def replace(src, dst):
        if str(dst).endswith(name):
            raise err
        return real(src, dst)
    monkeypatch.setattr(sn.os, 'replace', replace)


# ── a full disk ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize('nth', [1, 2, 3])
def test_a_full_disk_while_staging_locks_nothing(plant, monkeypatch, nth):
    """The first and the second file, then the lock's own marker."""
    real, calls = sn.os.fsync, []

    def fsync(fd):
        calls.append(fd)
        if len(calls) == nth:
            raise OSError(28, 'No space left on device')
        return real(fd)
    monkeypatch.setattr(sn.os, 'fsync', fsync)
    with pytest.raises(OSError):
        restore(plant, bundle(plant))
    monkeypatch.undo()
    assert leftovers(plant) == []
    cfg = boot(plant)
    assert cfg.modbus.host == '192.168.1.207' and cfg.security.primary_write_locked is False


def test_a_failed_swap_is_undone_and_locks_nothing(plant, monkeypatch):
    stop_at(monkeypatch, 'rules.yaml', OSError(5, 'I/O error'))
    with pytest.raises(OSError):
        restore(plant, bundle(plant))
    monkeypatch.undo()
    assert leftovers(plant) == [] and boot(plant).modbus.host == '192.168.1.207'
    assert (plant / 'rules.yaml').read_text() == OLD_RULES


def test_an_unlocked_restore_that_fails_keeps_the_lock_of_an_earlier_one(plant, monkeypatch):
    (plant / '.lock-writes-pending').write_text('pre-import\n')
    stop_at(monkeypatch, 'rules.yaml', OSError(5, 'I/O error'))
    with pytest.raises(OSError):
        restore(plant, bundle(plant), lock=False)
    monkeypatch.undo()
    assert boot(plant).security.primary_write_locked is True


# ── a power cut ──────────────────────────────────────────────────────────────

def cut(plant, monkeypatch, name, **kw):
    """The power goes when ``name`` is swapped in: no code of ours runs after that."""
    stop_at(monkeypatch, name, PowerCut())
    monkeypatch.setattr(sn.Path, 'unlink', lambda self, missing_ok=False: None)
    monkeypatch.setattr(sn.Path, 'write_bytes', lambda self, data: None)
    with pytest.raises(PowerCut):
        restore(plant, bundle(plant), **kw)
    monkeypatch.undo()


@pytest.mark.parametrize('name', ['config.yaml', 'rules.yaml'])
@pytest.mark.parametrize('lock', [True, False])
def test_a_restore_cut_between_two_files_is_completed_at_the_start(plant, monkeypatch, name, lock):
    cut(plant, monkeypatch, name, lock=lock)
    assert (plant / 'rules.yaml').read_text() == OLD_RULES                # one generation behind
    cfg = boot(plant)
    assert cfg.modbus.host == '192.0.2.77' and (plant / 'rules.yaml').read_text() == NEW_RULES
    assert cfg.security.primary_write_locked is lock                      # locked before anything ran
    assert leftovers(plant) == []
    assert boot(plant).modbus.host == '192.0.2.77'


def test_a_restore_cut_while_staging_is_nothing_at_all(plant, monkeypatch):
    stop_at(monkeypatch, '.lock-writes-pending', PowerCut())
    monkeypatch.setattr(sn.Path, 'unlink', lambda self, missing_ok=False: None)
    with pytest.raises(PowerCut):
        restore(plant, bundle(plant))
    monkeypatch.undo()
    assert [n for n in leftovers(plant) if n.endswith('.bundle-tmp')]     # with the passwords in them
    cfg = boot(plant)
    assert cfg.modbus.host == '192.168.1.207' and cfg.security.primary_write_locked is False
    assert leftovers(plant) == []


def test_a_marker_left_behind_locks_once(plant):
    (plant / '.lock-writes-pending').write_text('pre-restore\n')
    assert boot(plant).security.primary_write_locked is True
    assert leftovers(plant) == []


@pytest.mark.parametrize('text', ['', '[["a"', '7', '[1]', '{"a": 1}'])
def test_a_journal_that_says_nothing_does_not_stop_the_start(plant, text):
    (plant / sn.RESTORE_JOURNAL).write_text(text)
    assert boot(plant).modbus.host == '192.168.1.207'
    assert leftovers(plant) == []


def test_a_disk_that_takes_no_writes_does_not_stop_the_start(plant, monkeypatch):
    staged = plant / 'rules.yaml.bundle-tmp'
    staged.write_text(NEW_RULES)
    (plant / sn.RESTORE_JOURNAL).write_text(json.dumps([[str(staged), str(plant / 'rules.yaml')]]))
    stop_at(monkeypatch, 'rules.yaml', OSError(30, 'Read-only file system'))
    assert boot(plant).modbus.host == '192.168.1.207'
    monkeypatch.undo()
    boot(plant)                                                           # tried again
    assert (plant / 'rules.yaml').read_text() == NEW_RULES and leftovers(plant) == []


# ── what the restore point does not have ─────────────────────────────────────

def test_what_a_restore_point_does_not_have_stays_and_is_named(plant):
    (plant / 'sequences.yaml').write_text('sequences: []\n')
    summary, _ = restore(plant, bundle(plant))
    assert summary['kept'] == ['sequences.yaml'] and (plant / 'sequences.yaml').exists()


def test_rules_that_stay_are_counted_among_what_acts(plant):
    data = bundle(plant, manifest__json='{}')
    (plant / 'rules.yaml').write_text(yaml.safe_dump({'rules': [
        {'id': 'a', 'mode': 'armed'}, {'id': 'b', 'mode': 'observe'}, {'id': 'c', 'mode': 'armed', 'enabled': False}]}))
    assert sn.bundle_write_disclosure(data, is_restore=True, live_dir=plant)['rules'] == 1
    assert sn.bundle_write_disclosure(data, is_restore=False, live_dir=plant)['rules'] == 0
    with_rules = bundle(plant)
    assert sn.bundle_write_disclosure(with_rules, is_restore=True, live_dir=plant)['rules'] == 0
