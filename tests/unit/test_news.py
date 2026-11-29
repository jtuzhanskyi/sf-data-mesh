from datetime import datetime, timezone
from pathlib import Path

import pytest

from tools.market_intel.news import article_id, collect, latest, parse_feed, s3_key

XML = (Path(__file__).parents[1] / "fixtures" / "news_rss_sample.xml").read_text()
T0 = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
KEYS = {"article_id", "ticker", "company", "title", "summary", "source", "link", "published_at", "fetched_at"}


def test_parse_drops_items_without_link_or_title():
    recs = parse_feed(XML, "NVDA", T0)
    assert len(recs) == 2
    assert all(KEYS == set(r) for r in recs)
    assert recs[0]["ticker"] == "NVDA" and recs[0]["company"] == "NVIDIA"
    assert recs[0]["source"] == "Example Wire"
    assert recs[0]["published_at"] == "2026-11-28T14:30:00+00:00"
    empty_title = XML.replace("<title>New GPU line announced - Demo Times</title>", "<title> </title>")
    assert len(parse_feed(empty_title, "NVDA", T0)) == 1


def test_parse_strips_html_from_summary():
    s = parse_feed(XML, "NVDA", T0)[0]["summary"]
    assert "<" not in s and "&nbsp;" not in s and "&lt;" not in s
    assert "Chipmaker shares rise on data center outlook" in s


def test_parse_malformed_xml_raises_valueerror():
    with pytest.raises(ValueError):
        parse_feed("<rss><channel>", "NVDA", T0)


def test_article_id_is_deterministic_and_link_based():
    assert article_id("https://x/a") == article_id("https://x/a")
    assert article_id("https://x/a") != article_id("https://x/b")
    assert len(article_id("https://x/a")) == 32 and int(article_id("https://x/a"), 16) >= 0


def test_s3_key_is_stable_across_fetch_times():
    a = parse_feed(XML, "NVDA", T0)[0]
    b = parse_feed(XML, "NVDA", T1)[0]
    assert a["fetched_at"] != b["fetched_at"]
    assert s3_key(a) == s3_key(b) == f"market_intel/news/NVDA/{a['article_id']}.json"


def test_latest_orders_and_limits():
    recs = [{"published_at": f"2026-11-0{d}T00:00:00+00:00"} for d in (3, 1, 5, 2)]
    out = latest(recs, 2)
    assert [r["published_at"][:10] for r in out] == ["2026-11-05", "2026-11-03"]


def test_one_failing_feed_does_not_stop_others():
    def fetch(url):
        if "Apple" in url:
            raise OSError("boom")
        return XML

    recs, errors = collect(["NVDA", "AAPL", "NFLX"], fetch, 10, T0)
    assert set(errors) == {"AAPL"} and "boom" in errors["AAPL"]
    assert {r["ticker"] for r in recs} == {"NVDA", "NFLX"}


def test_all_feeds_failing_is_reported():
    def fetch(url):
        raise OSError("down")

    recs, errors = collect(["NVDA", "AAPL", "NFLX"], fetch, 10, T0)
    assert recs == [] and set(errors) == {"NVDA", "AAPL", "NFLX"}
