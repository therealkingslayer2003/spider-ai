"""Check table labels against the period tags inside SEC filings.

``python -m evals.sec_questions.table_labels`` reads every stored filing. Many numbers
in a 10-K or 10-Q carry a hidden tag with their exact period, so a label's year and
length can be compared with the filing's own data. No model and no network.
"""

import asyncio
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from app.agents.asset_thesis.rag.html_parser import SecHtmlFilingParser
from app.agents.asset_thesis.rag.table_labels import label_table
from app.core.config import get_settings
from app.domain.schemas.thesis_rag import FilingDocument, ParsedFilingBlock

_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_LENGTHS = (
    (re.compile(r"first nine months|nine months", re.I), 255, 290),
    (re.compile(r"first half|six months", re.I), 170, 195),
    (re.compile(r"three months|quarter", re.I), 80, 100),
    (re.compile(r"years? ended|twelve months", re.I), 350, 380),
)
# Headings whose year is not the reporting period, and rows dated a period earlier.
_OTHER_YEAR = re.compile(
    r"originat|vintage|matur|notes|due|expir|program|plan|opeb", re.IGNORECASE
)
_OPENING = re.compile(r"beginning|beg\.|balance|fair value of plan assets at", re.I)


def tagged_periods(raw: bytes) -> dict[str, tuple[date | None, date]]:
    """Cell locator to the period its number is tagged with."""
    soup = BeautifulSoup(raw, "html.parser")
    contexts = {}
    for context in soup.find_all("xbrli:context"):
        dates = {
            name: date.fromisoformat(found.get_text().strip()[:10])
            for name in ("startdate", "enddate", "instant")
            if (found := context.find(f"xbrli:{name}")) is not None
        }
        if end := dates.get("enddate") or dates.get("instant"):
            contexts[context["id"]] = (dates.get("startdate"), end)
    periods = {}

    def walk(parent: Tag | BeautifulSoup, prefix: str = "") -> None:
        # The same paths SecHtmlFilingParser gives its cells.
        counts: Counter[str] = Counter()
        for child in parent.children:
            if not isinstance(child, Tag):
                continue
            counts[child.name] += 1
            step = f"{child.name}:nth-of-type({counts[child.name]})"
            path = prefix if child.name == "html" else f"{prefix} > {step}".lstrip(" >")
            if child.name in ("td", "th"):
                tag = child.find("ix:nonfraction")
                if tag is not None and tag.get("contextref") in contexts:
                    key = f"#{child['id']}" if child.get("id") else path
                    periods[key] = contexts[tag["contextref"]]
            walk(child, path)

    walk(soup)
    return periods


def _several_years(block: ParsedFilingBlock) -> bool:
    top = "\n".join(block.text.split("\n")[:6])
    return len(set(_YEAR.findall(top))) > 1


def check(path: Path) -> tuple[Counter[str], list[str]]:
    raw = path.read_bytes()
    document = FilingDocument(
        document_id=path.stem,
        content_sha256=path.stem,
        issuer_cik="0000000001",
        accession_number="0000000001-26-000001",
        filename="filing.htm",
        form="10-Q",
        source_url="https://www.sec.gov/Archives/edgar/data/1/1/filing.htm",
        published_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    parsed = asyncio.run(SecHtmlFilingParser().parse(document, raw))
    periods = tagged_periods(raw)
    last_year = max((end.year for _, end in periods.values()), default=0)
    counts: Counter[str] = Counter()
    wrong = []
    for block in parsed.blocks:
        if not block.table_rows or not _several_years(block):
            continue
        rows = label_table(block.table_rows)
        counts["tables with several years"] += 1
        counts["tables labelled"] += bool(rows)
        for row in rows:
            for cell in row.cells:
                if cell.locator not in periods:
                    counts["numbers without a tag"] += 1
                    continue
                start, end = periods[cell.locator]
                years = _YEAR.findall(cell.label)
                if not years:
                    counts["labels without a year"] += 1
                elif str(end.year) not in years:
                    if _OTHER_YEAR.search(cell.label) or int(min(years)) > last_year:
                        kind = "year is not a period"
                    elif _OPENING.search(row.name):
                        kind = "year of an opening balance"
                    else:
                        kind = "year wrong"
                    counts[kind] += 1
                    if kind == "year wrong":
                        wrong.append(
                            f"{path.stem[:8]} {row.name[:50]}: {cell.label} = "
                            f"{cell.text}, tagged {end}"
                        )
                else:
                    counts["year right"] += 1
                    length = next((x for x in _LENGTHS if x[0].search(cell.label)), 0)
                    if start and length:
                        right = length[1] <= (end - start).days <= length[2]
                        counts[f"length {'right' if right else 'wrong'}"] += 1
                        if not right:
                            wrong.append(
                                f"{path.stem[:8]} {row.name[:50]}: {cell.label} = "
                                f"{cell.text}, tagged {start} to {end}"
                            )
    return counts, wrong


def main() -> None:
    root = get_settings().spider_ai_sec_filings_path / "sha256"
    total: Counter[str] = Counter()
    wrong: list[str] = []
    paths = sorted(root.rglob("*.html"))
    with ProcessPoolExecutor() as pool:
        for counts, found in pool.map(check, paths):
            total += counts
            wrong += found
    print(f"{len(paths)} filings")
    for name, count in sorted(total.items()):
        print(f"{name:28} {count:>7,}")
    for line in wrong:
        print("-", line)


if __name__ == "__main__":
    main()
