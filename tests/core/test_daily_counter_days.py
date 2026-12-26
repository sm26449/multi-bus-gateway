# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A day counter whose reset was never seen (AUD-ACQ-4), on the installation's own calendar."""
import calendar

import pytest

from multibus.codec.counter_filter import DailyCounterFilter
from multibus.core import clock


@pytest.fixture
def at():
    """Set the wall clock, UTC."""
    before = clock._tz
    clock.set_timezone('UTC')

    def go(*ymdhm):
        clock.set_now(lambda: float(calendar.timegm((*ymdhm, 0, 0, 0, 0)[:6])))
    yield go
    clock.set_now(None)
    clock._tz = before


def test_a_link_down_over_midnight_loses_two_reads_not_the_day(at):
    f = DailyCounterFilter()
    at(2026, 6, 1, 20, 0)
    assert f.feed(40) == 40
    at(2026, 6, 2, 9, 0)
    assert [f.feed(v) for v in (3, 3.2, 10, 39)] == [None, 3.2, 10, 39]


def test_the_total_still_served_after_midnight_is_yesterdays(at):
    """The inverter's clock is late, or a sleeping one repeats its last value: the day does not
    begin with it, and the counter does not stop until it passes yesterday's total."""
    f = DailyCounterFilter()
    at(2026, 6, 1, 20, 0)
    f.feed(40)
    at(2026, 6, 2, 0, 1)
    assert f.feed(40) == 40
    at(2026, 6, 2, 9, 0)
    assert [f.feed(v) for v in (3, 3.2, 10)] == [None, 3.2, 10]


def test_a_partial_sum_that_stands_still_after_midnight_is_held(at):
    f = DailyCounterFilter()
    at(2026, 6, 1, 20, 0)
    assert f.feed(40) == 40 and f.feed(25) is None
    at(2026, 6, 2, 0, 1)
    assert f.feed(25) is None and f.feed(25) is None and f.feed(10) is None
    assert f.feed(0) == 0 and f.just_reset


def test_within_a_day_a_smaller_sum_that_grows_is_held(at):
    f = DailyCounterFilter()
    at(2026, 6, 1, 19, 0)
    assert [f.feed(v) for v in (40, 25, 25.5, 26)] == [40, None, None, None]


def test_the_day_is_the_plants_not_the_containers(at):
    """Dusk in Los Angeles is midnight UTC: the sum that drops there is a sunset."""
    clock.set_timezone('America/Los_Angeles')
    f = DailyCounterFilter()
    at(2026, 6, 1, 23, 50)
    assert f.feed(40) == 40
    at(2026, 6, 2, 0, 30)
    assert [f.feed(v) for v in (25, 25.5, 26)] == [None, None, None]


def test_the_first_read_of_a_new_gateway_is_taken(at):
    at(2026, 6, 1, 12, 0)
    f = DailyCounterFilter()
    assert f.feed(17) == 17 and f.feed(17) == 17 and f.feed(18) == 18
