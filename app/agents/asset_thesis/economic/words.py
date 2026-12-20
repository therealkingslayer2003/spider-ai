"""How code writes amounts, rates, and periods, the same way everywhere."""

from datetime import date, timedelta


def money(value: float) -> str:
    sign, size = ("-" if value < 0 else ""), abs(value)
    for scale, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if size >= scale:
            amount = size / scale
            return (
                f"{sign}${amount:,.2f} {word}"
                if amount < 10
                else (f"{sign}${amount:,.1f} {word}")
            )
    return f"{sign}${size:,.0f}"


def per_share(value: float) -> str:
    return f"{'-' if value < 0 else ''}${abs(value):,.2f}"


def rate(value: float) -> str:
    return f"{value * 100:+.1f}%"


def moved(growth: float) -> str:
    """In a sentence: "grew 11.0%" or "fell 5.1%"."""
    return f"{'fell' if growth < 0 else 'grew'} {abs(growth) * 100:.1f}%"


def pace(now: float, before: float) -> str:
    """The word for a change in growth; a slower rise is not a fall."""
    if abs(now - before) < 0.01:
        return "about the same pace"
    if now < 0:
        return (
            "a deeper fall"
            if now < before <= 0
            else ("a fall after growth" if before > 0 else "a smaller fall")
        )
    return "faster than before" if now > before else "slower than before"


def against(growth: float, other: float) -> str:
    """How a cost grew next to revenue, so nobody has to read it off two numbers."""
    if abs(growth - other) < 0.01:
        return "about as fast as"
    return "faster than" if growth > other else "slower than"


def share(value: float) -> str:
    return f"{round(value * 100, 1) + 0.0:.1f}%"


def points(value: float) -> str:
    return f"{value * 100:+.1f} points"


def fiscal_year(year_end: date) -> str:
    """Named by the year it ends in; a 52-week year may spill into January."""
    late = year_end.month == 1 and year_end.day <= 7
    return f"FY{year_end.year - 1 if late else year_end.year}"


def quarter_name(end: date, latest_year_end: date) -> str:
    """ "Q3 FY2026", counted from the last complete fiscal year."""
    quarters = round((end - latest_year_end).days / 91.3)
    years, number = divmod(quarters - 1, 4)
    year_end = latest_year_end + timedelta(days=round(365.25 * (years + 1)))
    return f"Q{number + 1} {fiscal_year(year_end)}"
