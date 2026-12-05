"""The dates a recurring payment falls on: weekly, monthly or yearly, with a day past the end of
a month landing on its last day (an anchor of 31 gives 28 or 29 February, 30 April...).

Pure date arithmetic, no database: detection, matching and projections all build on it.
"""

from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from app.modules.cashflow.models.recurring import RecurringInterval

# How far a payment may land from its due date (weekends, bank holidays, a late debit).
TOLERANCE_DAYS = {
    RecurringInterval.WEEKLY: 2,
    RecurringInterval.MONTHLY: 7,
    RecurringInterval.YEARLY: 15,
}


def clamped(year: int, month: int, day: int) -> date:
    """`day` of that month, or its last day when the month is shorter."""
    return date(year, month, min(day, monthrange(year, month)[1]))


def month_end(day: date) -> date:
    return clamped(day.year, day.month, 31)


@dataclass(frozen=True)
class Schedule:
    interval: RecurringInterval
    anchor_day: int  # weekday (0 = Monday) when weekly, else day of the month (1-31)
    anchor_month: int | None = None  # yearly only (1-12)

    @property
    def tolerance(self) -> timedelta:
        return timedelta(days=TOLERANCE_DAYS[self.interval])

    def dates_from(self, start: date) -> Iterator[date]:
        """Every due date on or after `start`, in order, forever."""
        if self.interval is RecurringInterval.WEEKLY:
            day = start + timedelta(days=(self.anchor_day - start.weekday()) % 7)
            while True:
                yield day
                day += timedelta(days=7)
        elif self.interval is RecurringInterval.MONTHLY:
            year, month = start.year, start.month
            while True:
                day = clamped(year, month, self.anchor_day)
                if day >= start:
                    yield day
                year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        else:
            year = start.year
            while True:
                day = clamped(year, self.anchor_month or 1, self.anchor_day)
                if day >= start:
                    yield day
                year += 1

    def between(self, start: date, end: date) -> list[date]:
        """Due dates in [start, end]."""
        days = []
        for day in self.dates_from(start):
            if day > end:
                break
            days.append(day)
        return days

    def due_date_paid_by(self, paid_on: date) -> date | None:
        """The due date a payment on `paid_on` settles: the closest one within the tolerance (the
        earlier on a tie), or None when no due date is that close."""
        candidates = self.between(paid_on - self.tolerance, paid_on + self.tolerance)
        if not candidates:
            return None
        return min(candidates, key=lambda day: (abs((day - paid_on).days), day))

    def next_due_after(self, paid_on: date) -> date:
        """The first due date after the one a payment on `paid_on` settled. Paid a few days early
        or late, the next due date stays on schedule."""
        settled = self.due_date_paid_by(paid_on) or paid_on
        return next(self.dates_from(settled + timedelta(days=1)))
