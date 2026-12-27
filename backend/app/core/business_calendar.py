"""Business-hours arithmetic for the SLA. No database and no framework in here."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAY_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
MAX_SCAN_DAYS = 1000
UTC = timezone.utc


def _parse_time(value: str, label: str) -> time:
    try:
        hours, minutes = str(value).strip().split(":")
        return time(int(hours), int(minutes))
    except ValueError as exc:
        raise ValueError(f"{label} must look like 09:00, but it is '{value}'") from exc


class BusinessCalendar:
    """Working days and hours in one time zone, minus holidays. All datetimes must be aware."""

    def __init__(self, timezone_name: str, start: str, end: str, days: str, holidays=()):
        try:
            self.tz = ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown BUSINESS_TIMEZONE '{timezone_name}'") from exc
        self.timezone_name = timezone_name
        self.start = _parse_time(start, "BUSINESS_START")
        self.end = _parse_time(end, "BUSINESS_END")
        if self.start >= self.end:
            raise ValueError("BUSINESS_START must be earlier than BUSINESS_END")
        names = [d.strip().lower() for d in str(days).split(",") if d.strip()]
        unknown = [n for n in names if n not in DAY_NAMES]
        if not names or unknown:
            raise ValueError(
                f"BUSINESS_DAYS must list days like mon,tue,wed (problem: {unknown or 'empty'})"
            )
        self.workdays = {DAY_NAMES[n] for n in names}
        self.holidays = frozenset(holidays)

    @classmethod
    def from_settings(cls, settings, holidays=()) -> "BusinessCalendar":
        return cls(
            settings.business_timezone,
            settings.business_start,
            settings.business_end,
            settings.business_days,
            holidays,
        )

    @property
    def day_minutes(self) -> int:
        return (self.end.hour * 60 + self.end.minute) - (self.start.hour * 60 + self.start.minute)

    def is_business_day(self, day: date) -> bool:
        return day.weekday() in self.workdays and day not in self.holidays

    def _window(self, day: date):
        if not self.is_business_day(day):
            return None
        return (
            datetime.combine(day, self.start, tzinfo=self.tz),
            datetime.combine(day, self.end, tzinfo=self.tz),
        )

    def business_minutes_between(self, start: datetime, end: datetime) -> float:
        """Business minutes between two moments. Zero when end is not after start."""
        if end <= start:
            return 0.0
        local_start, local_end = start.astimezone(self.tz), end.astimezone(self.tz)
        total = timedelta()
        day = local_start.date()
        while day <= local_end.date():
            window = self._window(day)
            if window is not None:
                begin = max(window[0], local_start)
                finish = min(window[1], local_end)
                if finish > begin:
                    total += finish.astimezone(UTC) - begin.astimezone(UTC)
            day += timedelta(days=1)
        return total.total_seconds() / 60

    def add_business_minutes(self, start: datetime, minutes: float) -> datetime:
        """The moment that is `minutes` of business time after `start` (in UTC).
        Counting begins at the next opening if `start` is outside business hours."""
        if minutes < 0:
            raise ValueError("minutes must not be negative")
        cursor = start.astimezone(self.tz)
        remaining = timedelta(minutes=minutes)
        day = cursor.date()
        for _ in range(MAX_SCAN_DAYS):
            window = self._window(day)
            if window is not None:
                begin = max(window[0], cursor)
                if begin < window[1]:
                    available = window[1].astimezone(UTC) - begin.astimezone(UTC)
                    if remaining <= available:
                        return begin.astimezone(UTC) + remaining
                    remaining -= available
            day += timedelta(days=1)
        raise ValueError("No business time found. Check the calendar settings and holidays")


def validate_settings(settings) -> None:
    """Fail fast with a clear message when the calendar or SLA settings are wrong."""
    BusinessCalendar.from_settings(settings)
    if min(settings.sla_urgent_days, settings.sla_high_days, settings.sla_low_days) <= 0:
        raise ValueError("The SLA targets must be more than 0 days")
    if settings.sla_business_days < 1:
        raise ValueError("SLA_BUSINESS_DAYS must be at least 1")
    if not 0 < settings.sla_warn_fraction < 1:
        raise ValueError("SLA_WARN_FRACTION must be between 0 and 1")
    if settings.sla_check_seconds < 1:
        raise ValueError("SLA_CHECK_SECONDS must be at least 1")
