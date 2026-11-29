"""Google News RSS fetcher/parser for the MARKET_INTEL domain. Stdlib only; S3 keys are link-based (idempotent only within
Snowpipe's 14-day load history: bodies differ via fetched_at, so a re-fetch >14 days after first load can add a second RAW row)."""
import hashlib
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import quote_plus

COMPANIES = {"NVDA": "NVIDIA", "AAPL": "Apple", "NFLX": "Netflix"}
_TAG = re.compile(r"<[^>]*>")
_WS = re.compile(r"\s+")


def feed_url(ticker: str) -> str:
    q = quote_plus(f"{COMPANIES[ticker]} stock when:30d")
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


def fetch_feed(url: str, timeout: float = 15.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "news-fetcher"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # raises HTTPError/URLError on failure
        return resp.read().decode("utf-8")


def article_id(link: str) -> str:
    return hashlib.sha256(link.encode()).hexdigest()[:32]


def _clean(text: str | None) -> str:
    text = html.unescape(_TAG.sub(" ", text or ""))  # description is escaped HTML: tags first, then entities
    return _WS.sub(" ", _TAG.sub(" ", text)).strip()


def _published(pub: str | None) -> str:
    try:
        dt = parsedate_to_datetime(pub or "")
    except (TypeError, ValueError):
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def parse_feed(xml_text: str, ticker: str, fetched_at: datetime) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ValueError(f"malformed RSS XML: {e}") from e
    records = []
    for item in root.iter("item"):
        title = _clean(item.findtext("title"))
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        records.append({
            "article_id": article_id(link),
            "ticker": ticker,
            "company": COMPANIES[ticker],
            "title": title,
            "summary": _clean(item.findtext("description")),
            "source": _clean(item.findtext("source")),
            "link": link,
            "published_at": _published(item.findtext("pubDate")),
            "fetched_at": fetched_at.astimezone(timezone.utc).isoformat(),
        })
    return records


def latest(records: list[dict], n: int) -> list[dict]:
    return sorted(records, key=lambda r: r["published_at"], reverse=True)[:n]


def s3_key(record: dict) -> str:
    return f"market_intel/news/{record['ticker']}/{record['article_id']}.json"


def collect(tickers: list[str], fetch: Callable[[str], str], per_company: int,
            fetched_at: datetime) -> tuple[list[dict], dict[str, str]]:
    """Fetch+parse+latest per ticker; a failing ticker is recorded in errors and skipped."""
    records, errors = [], {}
    for t in tickers:
        try:
            records += latest(parse_feed(fetch(feed_url(t)), t, fetched_at), per_company)
        except Exception as e:  # per-ticker isolation
            errors[t] = f"{type(e).__name__}: {e}"
    return records, errors
