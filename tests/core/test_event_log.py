# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The event log: bounded on disk whatever the process's life, and never silently unwritten
(CX-CFG-07, CX-RES-02)."""
import errno
import logging
import os

import multibus.core.event_log as el


def _lines(path):
    return path.read_text(encoding='utf-8').splitlines()


def test_short_lives_do_not_grow_the_file(tmp_path):
    path = tmp_path / 'events.jsonl'
    for boot in range(20):
        log = el.EventLog(str(path), maxlen=3)
        for i in range(10):
            log.add('info', 's', f'{boot}.{i}')
        assert len(_lines(path)) <= 3 + el._COMPACT_EVERY + 10
    assert [e['message'] for e in el.EventLog(str(path), maxlen=3)._events] == ['19.7', '19.8', '19.9']


def test_one_long_life_is_bounded_too(tmp_path):
    path = tmp_path / 'events.jsonl'
    log = el.EventLog(str(path), maxlen=3)
    for i in range(500):
        log.add('info', 's', str(i))
        assert len(_lines(path)) <= 3 + el._COMPACT_EVERY


def test_a_full_disk_is_said_and_made_good(tmp_path, monkeypatch, caplog):
    path, full = tmp_path / 'events.jsonl', [False]
    log = el.EventLog(str(path), maxlen=10)
    log.add('info', 's', 'before')
    real = os.open

    def opening(p, *a, **k):
        if full[0] and str(p).startswith(str(path)):
            raise OSError(errno.ENOSPC, 'No space left on device')
        return real(p, *a, **k)
    monkeypatch.setattr(el.os, 'open', opening)
    full[0] = True
    with caplog.at_level(logging.WARNING):
        for i in range(3):
            log.add('error', 's', f'during {i}')
    assert log.storage() == {'ok': False, 'error': 'No space left on device', 'not_stored': 3}
    assert len(caplog.records) == 1                       # said once, not at every event
    assert [e['message'] for e in log.recent()].count('during 1') == 1
    full[0] = False
    log.add('info', 's', 'after')
    assert log.storage() == {'ok': True, 'error': None, 'not_stored': 0}
    assert [e['message'] for e in el.EventLog(str(path))._events] == ['before', 'during 0', 'during 1', 'during 2', 'after']


def test_a_rewrite_that_failed_is_tried_again(tmp_path, monkeypatch):
    path = tmp_path / 'events.jsonl'
    log = el.EventLog(str(path), maxlen=3)
    real = os.replace
    monkeypatch.setattr(el.os, 'replace', lambda *a: (_ for _ in ()).throw(OSError(errno.EIO, 'I/O error')))
    for i in range(el._COMPACT_EVERY + 5):
        log.add('info', 's', str(i))
    assert log.storage()['ok'] is True and len(_lines(path)) == el._COMPACT_EVERY + 5    # nothing lost: only longer
    monkeypatch.setattr(el.os, 'replace', real)
    for i in range(el._COMPACT_EVERY):
        log.add('info', 's', str(i))
    assert len(_lines(path)) <= 3 + el._COMPACT_EVERY


def test_a_file_that_can_be_written_but_not_replaced(tmp_path, monkeypatch):
    """One file mounted by itself: it is rewritten in place, and nothing is reported as lost."""
    import errno
    path = tmp_path / 'events.jsonl'

    def busy(*_a):
        raise OSError(errno.EBUSY, 'busy')
    monkeypatch.setattr(el.os, 'replace', busy)
    log = el.EventLog(str(path), maxlen=3)
    for i in range(200):
        log.add('info', 's', f'e{i}')
    assert log.storage() == {'ok': True, 'error': None, 'not_stored': 0}
    assert len(path.read_text().splitlines()) <= 3 + 50
    # any other reason: the file is only longer, every event is in it
    monkeypatch.setattr(el.os, 'replace', lambda *_a: (_ for _ in ()).throw(OSError(errno.EIO, 'io')))
    for i in range(60):
        log.add('info', 's', f'f{i}')
    assert log.storage()['ok'] and '"f59"' in path.read_text()


def test_a_rewrite_in_place_that_fails_empties_nothing(tmp_path, monkeypatch):
    import errno
    path = tmp_path / 'events.jsonl'
    log = el.EventLog(str(path), maxlen=3)
    for i in range(10):
        log.add('info', 's', f'e{i}')
    before = path.read_bytes()
    monkeypatch.setattr(el.os, 'replace', lambda *_a: (_ for _ in ()).throw(OSError(errno.EBUSY, 'busy')))
    monkeypatch.setattr(el.os, 'fdopen', lambda fd, *a, **k: (el.os.close(fd), (_ for _ in ()).throw(OSError(errno.ENOSPC, 'full')))[1])
    log._compact_locked()
    assert path.read_bytes() == before                    # opened, and nothing cut before all of it was written
