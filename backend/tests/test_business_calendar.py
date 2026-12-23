from datetime import date, datetime, timezone

import pytest

from app.core.business_calendar import BusinessCalendar, validate_settings
from app.core.config import settings

UTC = timezone.utc


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """December 2026 in UTC. The 21st is a Monday."""
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


@pytest.fixture()
def calendar():
    return BusinessCalendar("UTC", "09:00", "17:00", "mon,tue,wed,thu,fri")


def test_a_business_day_is_eight_hours(calendar):
    assert calendar.day_minutes == 480


def test_two_business_days_from_monday_morning(calendar):
    assert calendar.add_business_minutes(at(21, 9), 960) == at(22, 17)


def test_the_weekend_does_not_count(calendar):
    assert calendar.add_business_minutes(at(18, 15), 960) == at(22, 15)  # Friday 3pm


def test_counting_starts_at_the_next_opening(calendar):
    assert calendar.add_business_minutes(at(19, 12), 60) == at(21, 10)  # Saturday noon
    assert calendar.add_business_minutes(at(21, 7), 60) == at(21, 10)  # before opening
    assert calendar.add_business_minutes(at(21, 18), 60) == at(22, 10)  # after closing
    assert calendar.add_business_minutes(at(19, 12), 0) == at(21, 9)


def test_holidays_are_skipped():
    calendar = BusinessCalendar(
        "UTC", "09:00", "17:00", "mon,tue,wed,thu,fri", holidays=[date(2026, 12, 21)]
    )
    assert not calendar.is_business_day(date(2026, 12, 21))
    assert calendar.add_business_minutes(at(18, 15), 960) == at(23, 15)
    assert calendar.business_minutes_between(at(18, 16), at(22, 10)) == 120


def test_business_minutes_between(calendar):
    assert calendar.business_minutes_between(at(18, 16), at(21, 10)) == 120
    assert calendar.business_minutes_between(at(21, 0), at(22, 0)) == 480
    assert calendar.business_minutes_between(at(19, 10), at(20, 15)) == 0  # weekend only
    assert calendar.business_minutes_between(at(21, 12), at(21, 11)) == 0  # backwards


@pytest.mark.parametrize("start", [at(19, 12), at(21, 7), at(21, 12), at(18, 16, 30), at(22, 17)])
@pytest.mark.parametrize("minutes", [1, 480, 959, 960, 2000])
def test_adding_then_measuring_gives_the_same_minutes(calendar, start, minutes):
    end = calendar.add_business_minutes(start, minutes)
    assert calendar.business_minutes_between(start, end) == pytest.approx(minutes)


def test_other_time_zones():
    nz = BusinessCalendar("Pacific/Auckland", "09:00", "17:00", "mon,tue,wed,thu,fri")
    # 09:00 on Monday 21 December in Auckland (UTC+13 in summer) is 20:00 UTC the day before
    start = datetime(2026, 12, 20, 20, 0, tzinfo=UTC)
    assert nz.add_business_minutes(start, 60) == datetime(2026, 12, 20, 21, 0, tzinfo=UTC)


def test_negative_minutes_are_rejected(calendar):
    with pytest.raises(ValueError):
        calendar.add_business_minutes(at(21, 9), -1)


@pytest.mark.parametrize(
    "args",
    [
        ("Mars/Base", "09:00", "17:00", "mon"),
        ("UTC", "17:00", "09:00", "mon"),
        ("UTC", "nine", "17:00", "mon"),
        ("UTC", "09:00", "17:00", "mon,funday"),
        ("UTC", "09:00", "17:00", ""),
        ("UTC", "25:00", "26:00", "mon"),
    ],
)
def test_bad_calendar_settings_are_refused(args):
    with pytest.raises(ValueError):
        BusinessCalendar(*args)


def test_settings_are_validated(monkeypatch):
    validate_settings(settings)  # the defaults must be fine
    monkeypatch.setattr(settings, "sla_business_days", 0)
    with pytest.raises(ValueError):
        validate_settings(settings)
    monkeypatch.setattr(settings, "sla_business_days", 2)
    monkeypatch.setattr(settings, "sla_warn_fraction", 1.5)
    with pytest.raises(ValueError):
        validate_settings(settings)
