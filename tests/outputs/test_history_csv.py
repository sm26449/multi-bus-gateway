# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0091: history and energy as CSV files."""
import csv
import io
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from multibus.core.csv_cells import MARK, STYLES, text
from multibus.outputs import history_csv as hc

TZ = ZoneInfo('Europe/Bucharest')
CSV, XL, XLC = STYLES['csv'], STYLES['excel'], STYLES['excel_comma']
NOW = datetime(2026, 12, 31, 12, 0, tzinfo=TZ).timestamp()


def at(*a, fold=0):
    return datetime(*a, tzinfo=TZ, fold=fold).timestamp()


def rows(txt, delimiter=','):
    return list(csv.reader(io.StringIO(txt.lstrip(MARK)), delimiter=delimiter))


# ── the range ────────────────────────────────────────────────────────────
def test_a_plain_date_is_that_whole_day_of_the_installation():
    r = hc.ask('2026-12-01', '2026-12-02', '5m', TZ, NOW)
    assert (r.start, r.stop) == (at(2026, 12, 1), at(2026, 12, 3)) and r.rows == 576
    # the day the clocks go back has 25 hours
    r = hc.ask('2026-10-25', '2026-10-25', '1h', TZ, NOW)
    assert r.stop - r.start == 25 * 3600


def test_the_range_never_runs_past_now():
    assert hc.ask('2026-12-31', '2026-12-31', '1m', TZ, NOW).stop == NOW
    assert hc.ask('-6h', 'now()', '1m', TZ, NOW).start == NOW - 6 * 3600


@pytest.mark.parametrize('start,stop,every,code', [
    ('2026-12-05', '2026-12-04', '5m', 'empty'), ('2027-01-05', '2027-01-06', '5m', 'empty'),
    ('6h', 'now()', '5m', 'time'), ('2026-13-40', 'now()', '5m', 'time'), ('-6h) |> yield()', 'now()', '5m', 'time'),
    ('2026-12-01T00:00:00', 'now()', '5m', 'time'), ('now()', 'now()', '5m', 'time'), ('-6h', 'now()', '0m', 'every'),
    ('-6h', 'now()', '5x', 'every'), ('-1095d', 'now()', '1m', 'too_many'), ('-999999w', 'now()', '999d', 'empty'),
])
def test_a_wrong_question_is_said(start, stop, every, code):
    with pytest.raises(hc.BadQuestion) as e:
        hc.ask(start, stop, every, TZ, NOW)
    assert e.value.code == code


@pytest.mark.parametrize('every', ['30s', '1m', '2m', '5m', '10m', '1h'])
def test_the_stretches_cover_the_range_once_and_split_no_window(every):
    r = hc.ask('2026-12-01T00:07:13Z', '2026-12-31T09:00:11Z', every, TZ, NOW)
    cut = list(hc.stretches(r))
    assert cut[0][0] == r.start and cut[-1][1] == r.stop
    assert all(a[1] == b[0] for a, b in zip(cut, cut[1:]))
    assert all(b % r.every == 0 and b % 300 == 0 for _a, b in cut[:-1])
    assert all((b - a) / r.every <= hc.STRETCH + 1 for a, b in cut)


# ── the cells ────────────────────────────────────────────────────────────
def test_what_a_spreadsheet_would_run_is_quoted_and_a_number_is_not():
    assert text('=1+1') == "'=1+1" and text('+x') == "'+x" and text('ok') == 'ok'
    assert CSV.number(-12.5) == '-12.5' and XLC.number(-12.5) == '-12,5'
    assert CSV.number(0.0000001) == '0' and CSV.number(-0.0000001) == '0' and CSV.number(1e15) == '1000000000000000'
    assert CSV.number(None) == '' and CSV.number(100.0) == '100'


def test_a_label_from_a_person_cannot_run_as_a_formula():
    head = hc.header(XL, [hc.Column('p', '=HYPERLINK("http://x")', 'W')], 'mean')
    assert rows(head)[0][3].startswith("'=")


def test_the_hour_the_clocks_go_back_over_is_told_apart():
    a, b = at(2026, 10, 25, 3, 0), at(2026, 10, 25, 3, 0, fold=1)
    assert b - a == 3600
    assert CSV.times(TZ, a) != CSV.times(TZ, b)
    assert XL.times(TZ, a) == ['2026-10-25 03:00:00', 'UTC+03:00'] and XL.times(TZ, b)[1] == 'UTC+02:00'
    assert XL.times(TZ, a + 1800, b)[2] == 'UTC+03:00 to +02:00'            # the row the clocks change in ends before it begins


def test_the_names_for_programs_and_for_people():
    c = [hc.Column('p1', 'Power', 'W'), hc.Column('p2', 'Power', 'W'), hc.Column('u', 'Voltage', 'V')]
    assert rows(hc.header(CSV, c, 'mean'))[0] == ['interval_start', 'interval_end', 'p1 [W]', 'p2 [W]', 'u [V]', 'source']
    assert rows(hc.header(XLC, c, 'mean'), ';')[0] == ['interval_start', 'interval_end', 'utc_offset', 'Power (p1) [W]', 'Power (p2) [W]', 'Voltage [V]', 'source']
    assert hc.header(XLC, c, 'mean').startswith(MARK) and not hc.header(CSV, c, 'mean').startswith(MARK)
    assert rows(hc.header(CSV, c[2:], 'all'))[0][2:5] == ['u mean [V]', 'u min [V]', 'u max [V]']


# ── the rows ─────────────────────────────────────────────────────────────
def test_measurements_side_by_side_with_what_is_missing_left_empty():
    r = hc.ask('2026-12-30', '2026-12-30', '1m', TZ, NOW)
    t = r.start
    got = {'a': [(t + 300, 1.5, 1, 2, 2), (t + 360, 3, 3, 3, 3)], 'b': [(t + 360, -4, -5, -3, -3), (t + 420, 6, 6, 6, 6)]}
    tab = hc.table(lambda n, a, b: got[n], ['a', 'b'], r.start, r.stop, t + 300)
    out = rows(hc.lines(CSV, TZ, r, 'mean', tab))
    assert out == [
        ['2026-12-30T00:00:00+02:00', '2026-12-30T00:05:00+02:00', '1.5', '', 'archive_5m'],
        ['2026-12-30T00:05:00+02:00', '2026-12-30T00:06:00+02:00', '3', '-4', 'points'],
        ['2026-12-30T00:06:00+02:00', '2026-12-30T00:07:00+02:00', '', '6', 'points']]
    assert rows(hc.lines(CSV, TZ, r, 'all', tab))[1][2:8] == ['3', '3', '3', '-4', '-5', '-3']
    assert rows(hc.lines(CSV, TZ, r, 'last', tab))[1][2:4] == ['3', '-3']


def test_the_first_and_the_last_interval_are_as_long_as_they_were():
    r = hc.ask('2026-12-30T10:07:00Z', '2026-12-30T11:20:00Z', '1h', TZ, NOW)
    tab = [(at(2026, 12, 30, 13), 'points', [(0, 1, 1, 1, 1)]), (r.stop, 'points', [(0, 2, 2, 2, 2)])]
    out = rows(hc.lines(CSV, TZ, r, 'mean', tab))
    assert [x[0][11:16] + '-' + x[1][11:16] for x in out] == ['12:07-13:00', '13:00-13:20']


# ── energy ───────────────────────────────────────────────────────────────
MONTH = {'year': 2026, 'month': 12,
         'totals': [{'name': 'imp', 'label': 'Import', 'unit': 'kWh', 'delta': 10.5, 'since': '2026-12-02T10:00+02:00', 'resets': ['2026-12-03T09:00+02:00'], 'unassigned': 2.0},
                    {'name': 'exp', 'label': 'Export', 'unit': 'kWh', 'delta': None}],
         'daily': [{'name': 'imp', 'days': [{'date': '2026-12-02', 'delta': 8.5, 'partial': True}, {'date': '2026-12-03', 'delta': None}]},
                   {'name': 'exp', 'days': [{'date': '2026-12-02', 'delta': 0.0}, {'date': '2026-12-03', 'delta': 1.25}]}]}


def test_the_days_of_a_month():
    out = rows(hc.energy(XLC, 'day', [MONTH]), ';')
    assert out == [['day', 'Import [kWh]', 'Export [kWh]', 'note'], 
        ['2026-12-02', '8,5', '0', 'imp: incomplete; imp: recorded from 2026-12-02T10:00+02:00; imp: 2 kWh counted while nothing was recorded, in the total and in no day'],
        ['2026-12-03', '', '1,25', 'imp: not known; imp: counter restarted 2026-12-03T09:00+02:00']]


def test_a_note_cannot_run_as_a_formula_and_keeps_the_decimal_comma():
    m = {**MONTH, 'totals': [{**MONTH['totals'][0], 'name': '=imp', 'unassigned': 2.5}, MONTH['totals'][1]]}
    for by in ('day', 'month'):
        note = rows(hc.energy(XLC, by, [m]), ';')[1][3]
        assert note.startswith("'=imp") and '2,5 kWh counted' in note


def test_the_months_of_a_year_say_what_is_known_in_part():
    out = rows(hc.energy(CSV, 'month', [MONTH]))
    assert out[0] == ['month', 'imp [kWh]', 'exp [kWh]', 'note'] and out[1][:3] == ['2026-12', '10.5', '']
    for part in ('recorded from', 'counter restarted', '2 kWh counted while nothing was recorded'):
        assert part in out[1][3]
