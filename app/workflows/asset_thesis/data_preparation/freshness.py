"""Reuse rules for stored source data, judged against the research as_of.

NYSE regular hours are approximated as weekdays 09:30–16:00 America/New_York.
A market holiday is treated as a session, which at worst causes one extra
fetch that returns the same data.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(16, 0)


def is_market_open(at: datetime) -> bool:
    local = at.astimezone(EASTERN)
    return local.weekday() < 5 and MARKET_OPEN <= local.time() < MARKET_CLOSE


def last_close(at: datetime) -> datetime:
    """The most recent weekday 16:00 ET at or before ``at``."""
    local = at.astimezone(EASTERN)
    day = local.date()
    if local.time() < MARKET_CLOSE:
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return session_close(day)


def session_close(day: date) -> datetime:
    return datetime.combine(day, MARKET_CLOSE, tzinfo=EASTERN)


def quote_is_fresh(
    observed_at: datetime, as_of: datetime, *, max_age: timedelta
) -> bool:
    """Open market: recent enough. Closed market: from the last close or later."""
    if observed_at > as_of:
        return False
    if is_market_open(as_of):
        return as_of - observed_at <= max_age
    return observed_at >= last_close(as_of)


def history_is_fresh(last_bar_day: date, as_of: datetime) -> bool:
    """Daily history must include the last completed session before as_of."""
    return last_bar_day >= last_close(as_of).astimezone(EASTERN).date()


def earnings_date_is_fresh(
    retrieved_at: datetime, next_earnings_date: date | None, as_of: datetime
) -> bool:
    """Calendar data has no historical as-of view: same ET day, not yet past."""
    as_of_day = as_of.astimezone(EASTERN).date()
    if retrieved_at.astimezone(EASTERN).date() != as_of_day:
        return False
    return next_earnings_date is None or next_earnings_date >= as_of_day


def company_facts_are_fresh(
    stored_accession: str | None, current_accession: str | None
) -> bool:
    """Facts change only with a new periodic filing (10-K/10-Q or amendment)."""
    return stored_accession == current_accession
