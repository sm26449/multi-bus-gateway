# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A month of one counter: resets, gaps, the first day, daily totals, net counters (ADR-0070)."""
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from multibus.outputs.energy_month import count
from multibus.outputs.influxdb_publisher import InfluxDBPublisher, get_tags

LOC = ZoneInfo('Europe/Bucharest')


def at(day, hour=0, minute=0, month=12):
    return datetime(2026, month, day, hour, minute, tzinfo=LOC).timestamp()


START, STOP = at(1), datetime(2027, 1, 1, tzinfo=LOC).timestamp()


def steady(first, last, value, per_hour):
    """One reading every quarter of an hour from day ``first`` 00:15 to the end of day ``last``."""
    out, t, i = [], at(first), 0
    while t + 900 * (i + 1) < at(last) + 86400:
        i += 1
        out.append((t + 900 * i, value + per_hour * i / 4))
    return out


def month(points, before=None, **kw):
    kw.setdefault('now', points[-1][0] + 60 if points else STOP)
    return count(points, before, START, STOP, LOC, **kw)


def test_the_days_add_up_to_the_month_and_the_first_one_is_there():
    pts = steady(1, 3, 1000, 1)
    got = month(pts, (START - 600, 1000))
    assert list(got['days']) == ['2026-12-01', '2026-12-02', '2026-12-03']
    assert got['total'] == pytest.approx(sum(got['days'].values())) == pytest.approx(71.75)
    assert got['days']['2026-12-01'] == pytest.approx(23.75)
    assert not got['short'] and not got['resets'] and got['since'] is None and got['until'] is None


def test_one_day_only():
    got = month(steady(1, 1, 100, 2), (START - 600, 100))
    assert got['days'] == {'2026-12-01': pytest.approx(47.5)}


@pytest.mark.parametrize('starts_at', [0, 88512])
def test_a_replaced_meter_counts_on_both_sides(starts_at):
    old, new = steady(1, 2, 1000, 1), steady(3, 4, starts_at, 1)
    got = month(old + new, (START - 600, 1000), marks=[at(3, 0, 5)] if starts_at else ())
    # with a marker the quarter of an hour it falls in is left out on both sides
    assert got['total'] == pytest.approx(47.75 + (47.25 if starts_at else 47.5))
    assert got['resets'] == [at(3, 0, 5) if starts_at else at(3, 0, 15)] and got['short'] == {'2026-12-02', '2026-12-03'}
    assert min(got['days'].values()) > 0


def test_a_step_back_of_a_resync_is_no_reset():
    got = month([(at(1, 1), 491475.4), (at(1, 2), 491473.1), (at(1, 3), 491480.4)], (START - 600, 491470.4))
    assert got['total'] == pytest.approx(10) and not got['resets']


@pytest.mark.parametrize('wrong', [0, 9_999_999])
def test_a_short_wrong_value_is_ignored(wrong):
    pts = steady(1, 1, 1000, 1)
    pts[20] = (pts[20][0], wrong)
    got = month(pts, (START - 600, 1000))
    assert got['total'] == pytest.approx(23.75) and not got['resets']


def test_what_was_counted_in_silence_is_in_no_day():
    got = month(steady(1, 1, 1000, 1) + steady(4, 4, 1100, 1), (START - 600, 1000))
    assert got['total'] == pytest.approx(123.75)
    assert got['unassigned'] == pytest.approx(100.25 - 23.75)
    assert got['days'] == {'2026-12-01': pytest.approx(23.75), '2026-12-02': None, '2026-12-03': None,
                           '2026-12-04': pytest.approx(23.5)}
    assert got['short'] == {'2026-12-01', '2026-12-04'}


def test_a_night_without_readings_is_not_a_gap():
    """An inverter: silent from dusk to dawn, a few Wh counted at the edges."""
    pts, v = [], 5000.0
    for d in range(1, 4):
        for q in range(32):
            v += 0.25
            pts.append((at(d, 8 + q // 4, 15 * (q % 4)), v))
        v += 0.02
    got = month(pts, (START - 7 * 3600, 4999.99))
    assert not got['short'] and got['unassigned'] == 0 and got['total'] == pytest.approx(24.05)


def test_a_month_known_only_from_a_later_day():
    got = month(steady(10, 11, 1000, 1))
    assert got['since'] == at(10, 0, 15) and got['short'] == set()
    long_ago = month(steady(10, 11, 1000, 1), (START - 86400, 700))
    assert long_ago['total'] == pytest.approx(47.5) and long_ago['since'] == at(10, 0, 15)
    assert long_ago['days']['2026-12-05'] is None and '2026-12-10' in long_ago['short']


def test_a_month_whose_readings_stopped():
    got = month(steady(1, 5, 1000, 1), (START - 600, 1000), now=STOP + 86400)
    assert got['until'] == at(5, 23, 45)


def test_a_days_total_is_added_day_by_day():
    pts = []
    for d, made in ((1, 10), (2, 20), (3, 5)):
        pts += [(at(d, 0, 10), pts[-1][1] if pts else 7)] + [(at(d, h), made * (h - 8) / 8) for h in range(8, 17)]
    got = month(pts, (START - 3600, 7), daily=True)
    assert got['total'] == pytest.approx(35) and not got['resets'] and not got['short']
    assert list(got['days'].values()) == [pytest.approx(10), pytest.approx(20), pytest.approx(5)]


def test_a_days_total_that_grew_over_a_silent_midnight_is_a_new_one():
    got = month([(at(1, 9), 1), (at(1, 16), 5), (at(2, 10), 7), (at(2, 16), 9)], (START - 3600, 0), daily=True)
    assert got['days'] == {'2026-12-01': pytest.approx(5), '2026-12-02': pytest.approx(9)}


def test_a_net_counter_may_go_down():
    pts = [(at(1, h), 100 - h) for h in range(1, 24)]
    got = month(pts, (START - 600, 100))
    assert got['total'] == pytest.approx(-23) and not got['resets']


def test_nothing_recorded():
    assert month([])['total'] is None and month([])['days'] == {}


def test_the_clock_change_keeps_a_day_a_day():
    a, b = datetime(2026, 10, 1, tzinfo=LOC).timestamp(), datetime(2026, 11, 1, tzinfo=LOC).timestamp()
    pts = [(a + 900 * i, i / 4) for i in range(1, int((b - a) / 900))]
    got = count(pts, (a - 60, 0), a, b, LOC, now=b)
    assert got['days']['2026-10-25'] == pytest.approx(25) and got['days']['2026-10-24'] == pytest.approx(24)


def test_the_report_says_it_in_the_devices_unit(monkeypatch):
    import influxdb_client
    asked = []

    class Api:
        def query(self, flux, org=None):
            asked.append(flux)
            rows = ([(at(1, 1), 1_000_500.0), (at(1, 2), 1_001_000.0), (at(1, 3), 200.0), (at(1, 4), 700.0)]
                    if 'aggregateWindow(' in flux else [(START - 60, 1_000_000.0)])
            return [SimpleNamespace(records=[SimpleNamespace(
                get_value=lambda v=v: v, get_time=lambda t=t: datetime.fromtimestamp(t, ZoneInfo('UTC'))) for t, v in rows])]
    monkeypatch.setattr(influxdb_client, 'InfluxDBClient', lambda **k: SimpleNamespace(query_api=Api, close=lambda: None))
    pub = object.__new__(InfluxDBPublisher)
    pub.config = SimpleNamespace(enabled=True, url='', token='', org='', bucket='b')
    got = pub.energy_report(2026, 12, [{'name': 'e', 'label': 'E', 'unit': 'kWh', 'div': 1000}], device_tag='m')
    assert got['totals'][0]['delta'] == 1.5 and got['totals'][0]['partial'] is True
    assert got['totals'][0]['resets'] == ['2026-12-01T02:59+02:00']
    assert got['daily'][0]['days'] == [{'date': '2026-12-01', 'delta': 1.5, 'partial': True}]
    assert all('r["device"]=="m"' in f for f in asked)


def test_a_registers_own_tags_never_say_whose_value_it_is():
    reg = SimpleNamespace(address=10, name='voltage_l1_n',
                          influxdb_tags={'device': 'other', 'address': '99', 'name': 'x', 'location': 'plant'})
    assert get_tags(reg, 'meter') == {'device': 'meter', 'address': '10', 'name': 'voltage_l1_n', 'location': 'plant'}


@pytest.mark.parametrize('off', [-10, 0, 10])                     # the inverter's clock beside ours, minutes
def test_a_daily_total_that_starts_an_hour_before_its_reset(off):
    """A night-tariff charge from 23:00: the zeros before it do not make it a wrong reading."""
    pts = []
    for day in (1, 2, 3):
        for i in range(1, 97):
            t = at(day) + 900 * i
            local = (t - at(1) + off * 60) % 86400 / 3600
            pts.append((t, max(0.0, local - 23) * 4))
    pts = [p for p in pts if p[0] < at(4)]
    got = month(pts, (START - 900, 3), daily=True)
    peaks = [a for (_t, a), (_u, b) in zip(pts, pts[1:]) if b < a] + [pts[-1][1]]
    assert got['total'] == pytest.approx(sum(peaks)) and sum(peaks) > 8 and not got['short']


def test_a_daily_total_that_reads_zero_once_at_noon():
    pts = [(at(1, 6) + 900 * i, 0.4 * i) for i in range(28)]
    whole = pts[-1][1]
    pts[20] = (pts[20][0], 0)
    got = month(pts, (START - 900, 9), daily=True)
    assert got['total'] == pytest.approx(whole) and not got['resets']
