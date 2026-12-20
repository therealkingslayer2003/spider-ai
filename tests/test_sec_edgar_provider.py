from datetime import UTC, datetime

import httpx
import pytest

from app.market_data.sec_edgar_provider import (
    SecEdgarClient,
    filing_available,
    select_filings,
    strip_sec_edge_script,
)


def filing(form: str, filed: str, number: int) -> dict[str, str]:
    return {
        "form": form,
        "filingDate": filed,
        "acceptanceDateTime": f"{filed}T10:00:00",
        "accessionNumber": f"0000000123-26-{number:06d}",
        "primaryDocument": f"report{number}.htm",
    }


def test_selection_uses_acceptance_time_annual_anchor_and_90_day_window():
    as_of = datetime(2026, 10, 1, 13, tzinfo=UTC)
    rows = [
        filing("10-K", "2026-02-01", 1),
        filing("10-Q", "2026-01-01", 2),
        filing("10-Q", "2026-05-01", 3),
        filing("8-K", "2026-06-01", 4),
        filing("8-K", "2026-09-20", 5),
        filing("8-K", "2026-10-01", 6),
    ]

    assert not filing_available(rows[-1], as_of)
    selected = select_filings(rows, as_of)
    assert selected["latest_10k"] == rows[0]
    assert selected["subsequent_10q"] == rows[2]
    assert selected["recent_8k"] == [rows[4]]


@pytest.mark.asyncio
async def test_numeric_cik_needs_no_ticker_lookup():
    class OfflineSec(SecEdgarClient):
        async def _get(self, url: str):
            raise AssertionError("Ticker lookup was not expected")

    assert await OfflineSec("Research contact@example.com").resolve_cik("123") == (
        "0000000123"
    )


@pytest.mark.asyncio
async def test_exhibits_are_found_by_sec_document_type_not_file_name():
    def row(name: str, kind: str, label: str = "") -> str:
        return (
            f'<tr><td>1</td><td>{label}</td><td><a href="/Archives/x/{name}">{name}'
            f"</a></td><td>{kind}</td><td>10</td></tr>"
        )

    page = (
        "<table><tr><th>Seq</th></tr>"
        + row("abc-20261023.htm", "8-K")
        + row("q326shareholderletter.htm", "EX-99.1")
        + row("photo.jpg", "GRAPHIC")
        + row("abc.xsd", "EX-101.SCH")
        + row("0001-26-000003.txt", "&nbsp;")
        + "</table>"
    ).encode()

    class OfflineSec(SecEdgarClient):
        async def _get(self, url: str):
            assert url.endswith("/0000000123-26-000003-index.htm")
            return page

    exhibits = await OfflineSec("Research contact@example.com").html_exhibits(
        "0000000123", "0000000123-26-000003"
    )
    assert [(e.url.rsplit("/", 1)[-1], e.exhibit_type) for e in exhibits] == [
        ("q326shareholderletter.htm", "EX-99.1")
    ]


def test_latest_results_filing_is_kept_after_the_lookback():
    def row(form: str, filed: str, items: str = "") -> dict:
        return {
            "form": form,
            "filingDate": filed,
            "acceptanceDateTime": f"{filed}T12:00:00.000Z",
            "accessionNumber": filed,
            "items": items,
        }

    rows = [
        row("10-K", "2026-02-01"),
        row("8-K", "2026-04-30", "2.02,9.01"),
        row("8-K", "2026-07-30", "2.02,9.01"),
        row("8-K", "2026-11-20", "5.02"),
    ]
    as_of = datetime(2026, 12, 17, 21, tzinfo=UTC)
    recent = select_filings(rows, as_of)["recent_8k"]
    assert [r["filingDate"] for r in recent] == ["2026-11-20", "2026-07-30"]


@pytest.mark.asyncio
async def test_document_keeps_original_response_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = b"<html>non-UTF8 \xff</html>"

    class OfflineHttpClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, url: str):
            return httpx.Response(200, request=httpx.Request("GET", url), content=raw)

    monkeypatch.setattr(httpx, "AsyncClient", OfflineHttpClient)
    assert (
        await SecEdgarClient("Research contact@example.com").document(
            "https://www.sec.gov/test.htm"
        )
        == raw
    )


def _edge_script(path: str) -> bytes:
    return f'<script type="text/javascript"  src="/{path}"></script>'.encode()


@pytest.mark.asyncio
async def test_document_drops_rotating_edge_script_so_hashes_are_stable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = b"<html><body><div><p>Net revenue \xff</p><script>keep()</script></div>"
    responses = iter(
        [
            body + _edge_script("lmTB1nKlC/UtL/GGKtmw/NVoDV") + b"</body></html>\n",
            body + _edge_script("y-SOgK/nmZCA/QYVAB/exMUAS0") + b"</body></html>\n",
        ]
    )

    class OfflineHttpClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, url: str):
            return httpx.Response(
                200, request=httpx.Request("GET", url), content=next(responses)
            )

    monkeypatch.setattr(httpx, "AsyncClient", OfflineHttpClient)
    client = SecEdgarClient("Research contact@example.com")
    first = await client.document("https://www.sec.gov/test.htm")
    second = await client.document("https://www.sec.gov/test.htm")
    assert first == second == body + b"</body></html>\n"


def test_edge_script_strip_handles_edgar_trailer_and_leaves_other_scripts():
    trailer = b"</body></html>\n</TEXT>\n</DOCUMENT>\n"
    exhibit = b"<html><body><p>Ex 99.1</p>" + _edge_script("a/b-c_d") + trailer
    assert strip_sec_edge_script(exhibit) == b"<html><body><p>Ex 99.1</p>" + trailer
    # Only the tag directly before the last </body> is SEC's; others stay.
    inline = b"<html><body>" + _edge_script("x/y") + b"<p>Text</p></body></html>"
    assert strip_sec_edge_script(inline) == inline
    assert strip_sec_edge_script(b"plain bytes \xff") == b"plain bytes \xff"
