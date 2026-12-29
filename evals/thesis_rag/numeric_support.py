"""Conservative source-table checks for directly reported monetary claims."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

_AMOUNT = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)")
_YEAR = re.compile(r"(?<![A-Za-z0-9])20\d{2}\b")
_PERIOD = re.compile(r"\b(three|six|twelve) months ended\b", re.I)
_DIRECT_CLAIM = re.compile(r"\b(?:was|were|reported|amounted to)\b", re.I)
_DERIVED = re.compile(r"\b(?:calculated|derived|difference|sum of)\b", re.I)
_FISCAL_QUARTER = re.compile(
    r"\b(?:Q([1-4])\s*FY(20\d{2})|FY(20\d{2})\s*Q([1-4]))\b", re.I
)
_MONETARY_CLAIM = re.compile(
    r"\$\s*\d|\b\d[\d,]*(?:\.\d+)?\s+(?:million|billion)\b", re.I
)
_QUARTER_NAMES = ("first", "second", "third", "fourth")


@dataclass(frozen=True)
class _Cell:
    amount: str
    period: str
    year: str
    category: str | None = None


def _period_kind(text: str) -> str | None:
    explicit = _PERIOD.search(text)
    if explicit:
        return explicit.group(1).casefold()
    if re.search(r"\bQ[1-4]\b", text, re.I):
        return "three"
    if re.search(r"\bH[12]\b", text, re.I):
        return "six"
    return None


def _table_cells(text: str) -> list[_Cell]:
    lines = [line.strip() for line in text.splitlines()]
    cells: list[_Cell] = []
    columns: list[tuple[str, str]] = []
    for position, line in enumerate(lines):
        if "|" not in line:
            continue
        groups = [part.strip() for part in line.split("|")]
        if all(_PERIOD.search(group) for group in groups):
            if position + 1 >= len(lines):
                continue
            years = [part.strip() for part in lines[position + 1].split("|")]
            if not years or any(not _YEAR.search(year) for year in years):
                continue
            if len(years) % len(groups):
                continue
            columns = []
            width = len(years) // len(groups)
            for group_index, group in enumerate(groups):
                for year in years[group_index * width : (group_index + 1) * width]:
                    year_match = _YEAR.search(year)
                    assert year_match is not None
                    columns.append((_period_kind(group) or "", year_match.group()))
            continue
        if not columns:
            continue
        parts = [part.strip() for part in groups[1:]]
        values = [
            part.replace(",", "")
            for part in parts
            if re.fullmatch(r"\(?-?\d[\d,]*(?:\.\d+)?\)?", part)
        ]
        if len(values) == len(columns):
            cells.extend(
                _Cell(value, period, year)
                for value, (period, year) in zip(values, columns, strict=True)
            )
    return cells


def _categorical_cells(text: str) -> list[_Cell]:
    """Read tables whose categories are columns and periods are row groups."""
    categories: list[str] = []
    period: str | None = None
    year: str | None = None
    cells: list[_Cell] = []
    for line in text.splitlines():
        line = line.strip()
        if "|" in line:
            parts = [part.strip() for part in line.split("|")]
            if any(_PERIOD.search(part) for part in parts):
                categories = []
                period = year = None
                continue
            if len(parts) >= 2 and all(re.search(r"[A-Za-z]", part) for part in parts):
                categories = parts
                period = year = None
                continue
            if period and year and categories:
                values = [
                    part.replace(",", "")
                    for part in parts[1:]
                    if re.fullmatch(r"\(?-?\d[\d,]*(?:\.\d+)?\)?", part)
                ]
                if len(values) == len(categories):
                    cells.extend(
                        _Cell(value, period, year, category)
                        for value, category in zip(values, categories, strict=True)
                    )
            continue
        period_match = _PERIOD.search(line)
        year_match = _YEAR.search(line)
        if period_match and year_match:
            period = period_match.group(1).casefold()
            year = year_match.group()
    return cells


def _claim_year(claim: str, amount_start: int, amount_end: int) -> str | None:
    # Fiscal-year labels cannot be compared with calendar years in table columns.
    # The semantic judge checks the filing's explicit fiscal-period bridge.
    if re.search(r"\b(?:FY\s*|fiscal\s+year\s*)20\d{2}\b", claim, re.I):
        return None
    years = list(_YEAR.finditer(claim))
    if not years:
        return None
    if len({match.group() for match in years}) == 1:
        return years[0].group()
    following = [match for match in years if match.start() >= amount_end]
    preceding = [match for match in years if match.end() <= amount_start]
    nearest_after = following[0] if following else None
    nearest_before = preceding[-1] if preceding else None
    if nearest_after and nearest_after.start() - amount_end <= 35:
        after = claim[amount_end : nearest_after.start()]
        if re.search(r"\b(?:in|for|during)\s+(?:Q[1-4]\s+)?$", after, re.I):
            return nearest_after.group()
    if nearest_after and (
        nearest_before is None
        or nearest_after.start() - amount_end < amount_start - nearest_before.end()
    ):
        return nearest_after.group()
    return nearest_before.group() if nearest_before else None


def _claim_category(claim: str, amount_start: int, categories: set[str]) -> str | None:
    before = claim[:amount_start].casefold()
    matches = [
        (match.start(), category)
        for category in categories
        for match in re.finditer(re.escape(category.casefold()), before)
    ]
    return max(matches)[1] if matches else None


def numeric_table_mismatch(claim: str, cited_excerpts: Mapping[str, str]) -> str | None:
    """Return a contradiction only when a reported amount has clear table scope."""
    period = _period_kind(claim)
    if not period or not _DIRECT_CLAIM.search(claim) or _DERIVED.search(claim):
        return None
    amounts = list(_AMOUNT.finditer(claim))
    if not amounts:
        return None
    all_text = "\n".join(cited_excerpts.values())
    cells = [
        cell
        for text in cited_excerpts.values()
        for cell in [*_table_cells(text), *_categorical_cells(text)]
    ]
    if not cells:
        return None
    for match in amounts:
        amount = match.group(1).replace(",", "")
        year = _claim_year(claim, match.start(), match.end())
        matching = [cell for cell in cells if cell.amount == amount]
        if not matching:
            if not re.search(rf"(?<!\d){re.escape(match.group(1))}(?!\d)", all_text):
                return f"${match.group(1)} is absent from the cited table evidence"
            continue
        if not any(
            cell.period == period and (year is None or cell.year == year)
            for cell in matching
        ):
            scope = f"{period}-month period" + (f" in {year}" if year else "")
            return f"${match.group(1)} appears in a different table column than {scope}"
        categories = {cell.category for cell in cells if cell.category is not None}
        category = _claim_category(claim, match.start(), categories)
        if category and not any(
            cell.category == category
            and cell.period == period
            and (year is None or cell.year == year)
            for cell in matching
        ):
            return (
                f"${match.group(1)} belongs to a different table category "
                f"than {category}"
            )
    return None


def missing_fiscal_period_citation(
    claim: str, cited_excerpts: Mapping[str, str]
) -> str | None:
    """Reject a direct monetary fiscal claim with no cited fiscal-period label."""
    match = _FISCAL_QUARTER.search(claim)
    if (
        match is None
        or not _MONETARY_CLAIM.search(claim)
        or not _DIRECT_CLAIM.search(claim)
    ):
        return None
    quarter = int(match.group(1) or match.group(4))
    year = match.group(2) or match.group(3)
    assert year is not None
    label = re.compile(
        rf"\b(?:Q{quarter}\s*FY\s*{year}|FY\s*{year}\s*Q{quarter}|"
        rf"{_QUARTER_NAMES[quarter - 1]}\s+quarter\s+of\s+fiscal\s+year\s+{year})\b",
        re.I,
    )
    if any(label.search(text) for text in cited_excerpts.values()):
        return None
    return f"The cited excerpts do not establish Q{quarter} FY{year} for this amount"
