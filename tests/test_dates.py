from datetime import datetime

from freefood.dates import TZ, extract_when, parse_structured

REF = datetime(2026, 12, 4, 15, 0, tzinfo=TZ)  # Friday afternoon


def test_month_day_with_time():
    dt, all_day = extract_when("Join us December 10 at 3:00 p.m.", REF)
    assert dt == datetime(2026, 12, 10, 15, 0, tzinfo=TZ) and not all_day


def test_relative_tomorrow():
    dt, _ = extract_when("Free BBQ tomorrow at 1pm", REF)
    assert dt == datetime(2026, 12, 5, 13, 0, tzinfo=TZ)


def test_weekday_next_occurrence():
    dt, _ = extract_when("Study break Tuesday 5-7pm", REF)
    assert dt == datetime(2026, 12, 8, 17, 0, tzinfo=TZ)


def test_noon_and_day_month():
    dt, _ = extract_when("Lunch on 9 Dec at noon", REF)
    assert dt == datetime(2026, 12, 9, 12, 0, tzinfo=TZ)


def test_year_rollover():
    dt, all_day = extract_when("Back-to-school BBQ Jan 8", REF)
    assert dt.date().isoformat() == "2027-01-08" and all_day


def test_no_date():
    assert extract_when("free pizza come through", REF) == (None, False)


def test_structured_parse_is_local():
    dt = parse_structured("2026-12-08 12:00:00")
    assert dt.tzinfo is not None and dt.hour == 12
