# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The day's highest outlives the poller, an edit and a restart at dusk (EO-NIGHT-3, ADR-0085)."""
import calendar
import threading
import time
from types import SimpleNamespace as NS

import pytest

from multibus.codec.counter_filter import DailyCounterFilter, DayKnown, known_of
from multibus.core import clock
from multibus.devices import day_memory

DAY = '2026-03-10'


@pytest.fixture
def at():
    before = clock._tz
    clock.set_timezone('UTC')

    def go(*ymdhm):
        clock.set_now(lambda: float(calendar.timegm((*ymdhm, 0, 0, 0, 0)[:6])))
    go(2026, 3, 10, 20, 5)
    yield go
    clock.set_now(None)
    clock._tz = before


def reg(**kw):
    return NS(**{'name': 'energy_today', 'unit': 'Wh', 'scale': 1.0, 'offset': 0.0, 'scale_from': '', 'address': 7,
                 'json_path': 'E_Day', 'daily': True, **kw})


def src(url='http://10.0.0.1/a'):
    return NS(id='s', protocol='http', http={'url': url}, mqtt_in={}, connection=None)


MID = calendar.timegm((2026, 3, 10, 0, 0, 0))


class History:
    def __init__(self, *answers, enabled=True, slow=0.0):
        self.config, self.answers, self.asked, self.slow = NS(enabled=enabled), list(answers), [], slow

    def day_of_counter(self, bucket, device, name, midnight):
        self.asked.append((bucket, device, name, midnight))
        time.sleep(self.slow)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a


DEV = NS(id='site', influxdb_bucket='b', influxdb_device_tag='tag')
# an evening (invented figures): the partial sum is already in the history
TODAY = {'before': (11400.0, MID - 30), 'values': [(11400.0, MID + 30), (0.0, MID + 60), (900.0, MID + 30000),
                                                 (30240.0, MID + 61380), (15480.0, MID + 72300)]}


def ask(history, known, r=None):
    day_memory._ask(history, [(DEV, known, r or reg())])


def test_a_restart_at_dusk_goes_on_from_the_days_total(at):
    known, h = DayKnown(), History(TODAY)
    ask(h, known)
    assert h.asked == [('b', 'tag', 'energy_today', MID)]
    f = DailyCounterFilter(known=known)
    # the first one is said, for nothing else would; then it is held as ever
    assert [f.feed(v) for v in (15480, 15480, 30250)] == [30240.0, None, 30250]


def test_midnight_and_the_morning_after_are_as_before(at):
    known = DayKnown()
    ask(History(TODAY), known)
    f = DailyCounterFilter(known=known)
    f.feed(15480)
    at(2026, 3, 11, 0, 5)
    assert f.feed(0) == 0 and f.just_reset and known.held == (0, '2026-03-11')
    at(2026, 3, 11, 9, 0)
    assert f.feed(500) == 500
    assert DailyCounterFilter(known=known).feed(400) == 500


@pytest.mark.parametrize('before,values,want', (
    (40.0, [(40.0, 30)], None),                                    # yesterday's, repeated
    (29700.0, [(30240.0, 600)], None),                             # it was not seen how yesterday ended
    (29700.0, [(30240.0, 600), (900.0, 30000)], 900.0),            # and its reset was not either
    (29700.0, [(30240.0, 600), (0.0, 700), (5000.0, 40000)], 5000.0),
    (40.0, [(17.0, 60000)], 17.0),                                 # off all day, on in the evening
    (20.0, [(0.01, 30), (3.0, 20000)], 3.0),                       # a consumption counts from midnight on
    (None, [(3.0, 30)], 3.0), (None, [], None),
    (12.0, [(0.0, 60), (32.0, 50000), (16.0, 60000)], 32.0),       # a partial sum was recorded too
    (12.0, [(0.0, 60), (32.0, 50000), (655350.0, 50030)], 32.0),   # out of what its map allows
))
def test_todays_highest_is_todays(before, values, want):
    got = {'before': before and (before, MID - 30), 'values': [(v, MID + s) for v, s in values]}
    assert day_memory.highest(got, MID, 0, 100000) == want


def test_a_late_answer_is_published_and_never_undoes_a_new_day(at):
    known = DayKnown()
    f = DailyCounterFilter(known=known)
    assert f.feed(15480) == 15480
    known.recall(30240.0, DAY)
    assert [f.feed(v) for v in (15480, 15480, 30250)] == [30240.0, None, 30250]    # said once, for the partial one was
    known.recall(30240.0, DAY)
    assert known.held[0] == 30250                        # what was read since is higher
    f.feed(0)
    known.recall(30240.0, DAY)
    assert known.held[0] == 0                            # it began again
    known.note(5, DAY, known.held)
    known.recall(900.0, '2026-03-09')
    assert known.held == (5, DAY)


def test_an_answer_that_comes_while_a_value_is_judged_stands(at):
    known = DayKnown()
    saw = known.get()
    known.recall(30240.0, DAY)
    known.note(15480, DAY, saw)
    assert known.held == (30240.0, DAY)


def test_a_total_of_another_day_does_not_hide_todays(at):
    """Switched off one evening, on again the next: its 5000 stands still and is today's."""
    known = DayKnown()
    known.note(30240, '2026-03-09')
    assert DailyCounterFilter(known=known).feed(5000) == 5000
    of = day_memory.keeper('site', src())
    of(reg()).note(30240, '2026-03-09')
    assert day_memory.stale('site') and not day_memory.stale('never read')
    of(reg()).note(5000, DAY)
    assert not day_memory.stale('site')


def test_an_edit_at_dusk_keeps_the_total_and_a_corrected_scale_does_not(at):
    drv = NS(day_known=day_memory.keeper('site', src()))
    f = DailyCounterFilter(known=known_of(drv, reg()))
    f.feed(30240)
    again = NS(day_known=day_memory.keeper('site', src()))
    assert DailyCounterFilter(known=known_of(again, reg())).feed(15480) == 30240
    assert DailyCounterFilter(known=known_of(again, reg(scale=10.0))).feed(3024) == 3024
    other = NS(day_known=day_memory.keeper('site', src('http://10.0.0.2/a')))
    assert DailyCounterFilter(known=known_of(other, reg())).feed(100) == 100     # another inverter behind the name


def test_a_silent_history_stops_no_reading_and_is_asked_again(at, monkeypatch):
    monkeypatch.setattr(day_memory, 'AGAIN_S', 0.0)
    known, h = DayKnown(), History(OSError('down'), OSError('down'), TODAY)
    ask(h, known)
    assert len(h.asked) == 3 and known.held == (30240.0, DAY)
    # one that does not answer is not asked for the others in the same round
    a, b, h = DayKnown(), DayKnown(), History(OSError('down'), TODAY)
    day_memory._ask(h, [(DEV, a, reg()), (DEV, b, reg(name='x'))])
    assert [x[2] for x in h.asked] == ['energy_today', 'energy_today', 'x'] and b.held == (30240.0, DAY)


def test_the_wait_is_one_for_all_counters_and_never_on_a_shared_thread(at, monkeypatch):
    monkeypatch.setattr(day_memory, 'WAIT_S', 0.3)
    known = [DayKnown() for _ in range(7)]
    assert day_memory.recall(History(TODAY, slow=0.5), [(DEV, k, reg()) for k in known[1:]])
    t0 = time.monotonic()
    assert DailyCounterFilter(known=known[6]).feed(7) == 7
    assert time.monotonic() - t0 < 0.1
    for k in known[2:6]:
        DailyCounterFilter(known=k, wait=True).feed(7)
    assert time.monotonic() - t0 < 0.8


def test_only_day_counters_are_asked_and_only_with_a_history(at):
    drv = NS(day_known=day_memory.keeper('site', src()), registers=[reg(), reg(name='power', daily=False)])
    rows = day_memory.rows([(DEV, NS(parts=[(src(), drv)])), (DEV, None), (DEV, NS())])
    assert [(d.id, r.name) for d, _k, r in rows] == [('site', 'energy_today')]
    assert not day_memory.recall(None, rows) and not day_memory.recall(History(TODAY, enabled=False), rows)
    assert not day_memory.recall(History(TODAY), [])
    assert day_memory.recall(History(TODAY), rows)
    assert DailyCounterFilter(known=known_of(drv, reg()), wait=True).feed(15480) == 30240.0     # it waited for the answer


def test_an_unexpected_client_does_not_stop_the_start(at):
    assert day_memory.recall_all(History(TODAY), [(DEV, NS(parts=object()))]) is False
    assert day_memory.recall_all(History(TODAY), None) is False


@pytest.mark.parametrize('kind', ('http', 'modbus', 'mqtt', 'can'))
def test_every_transport_asks_its_driver(kind):
    import inspect

    from multibus.transports.can import can_client
    from multibus.transports.http import http_client
    from multibus.transports.modbus import modbus_client
    from multibus.transports.mqtt import mqtt_input
    text = inspect.getsource({'http': http_client, 'modbus': modbus_client, 'mqtt': mqtt_input, 'can': can_client}[kind])
    assert text.count('DailyCounterFilter(') == text.count('known=known_of(') == 1
    assert ('wait=True' in text) == (kind in ('http', 'modbus'))


def test_the_built_client_carries_the_memory(at, tmp_path):
    """The whole way: a device in the config, its poller, a partial sum read after the restart."""
    from multibus.transports.http.http_client import HttpClient
    r = NS(**vars(reg(json_path='day')), register_type='holding', poll_group='normal', data_type='float')
    c = HttpClient({'url': 'http://127.0.0.1/x'}, [r], {'normal': NS(interval=0.1)})
    c.day_known = day_memory.keeper('site', src())
    day_memory.recall(History(TODAY), day_memory.rows([(DEV, NS(parts=[(src(), c)]))]))
    got = threading.Event()
    seen = []
    c._fetch = lambda: {'day': 15480}
    c.publish_callback = lambda g, d: (seen.append(d[7]['value']), got.set())
    c.start_polling()
    try:
        assert got.wait(5) and seen[0] == 30240.0
    finally:
        c.disconnect()
