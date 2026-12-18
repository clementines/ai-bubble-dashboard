"""Public attention around two debates.

The AI-bubble debate is Ed Zitron, Michael Burry, and the phrase “AI bubble.”
The treasury debate is James Chanos, Peter Schiff, and the phrases headlines use for
these coin treasuries. Sources are Google News RSS, English Wikipedia pageviews, and Hacker News.
Counts are coverage and curiosity, not a view on whether prices are wrong.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

import httpx

try:
    from curl_cffi import requests as curl_requests
except ImportError:  # pragma: no cover - installed with yfinance
    curl_requests = None

log = logging.getLogger("dashboard.sentiment")

UA = {"User-Agent": "ai-bubble-dashboard/0.1 (personal local research dashboard)"}

TOPICS = [
    {
        "id": "zitron",
        "section": "ai",
        "name": "Ed Zitron",
        "why": "Writer of Where's Your Ed At and host of Better Offline. Widely read critic of AI capital spending.",
        "newsQuery": '"Ed Zitron"',
        "hnQuery": '"Ed Zitron"',
        "wikiSearch": "Ed Zitron",
    },
    {
        "id": "burry",
        "section": "ai",
        "name": "Michael Burry",
        "why": "Investor whose filings and posts are watched when he argues AI-linked valuations are too high.",
        "newsQuery": '"Michael Burry"',
        "hnQuery": '"Michael Burry"',
        "wikiSearch": "Michael Burry",
    },
    {
        "id": "bubble",
        "section": "ai",
        "name": "AI bubble",
        "why": "How often that phrase shows up in headlines. A busy week means the debate is public, and it does not settle the debate.",
        "newsQuery": '"AI bubble"',
        "hnQuery": '"AI bubble"',
        "wikiSearch": "AI bubble",
    },
    {
        "id": "chanos",
        "section": "dat",
        "name": "James Chanos",
        "why": "Short seller who has argued that a bitcoin treasury adds leverage, and that paying a premium over the coins is the thing to watch. The count is every headline with his name.",
        "newsQuery": '"James Chanos" OR "Jim Chanos"',
        "hnQuery": '"James Chanos"',
        "wikiSearch": "James Chanos",
    },
    {
        "id": "schiff",
        "section": "dat",
        "name": "Peter Schiff",
        "why": "Economist who has argued that the preferred-stock yield on these treasuries depends on selling more securities. The count includes his other commentary, not only treasury financing.",
        "newsQuery": '"Peter Schiff"',
        "hnQuery": '"Peter Schiff"',
        "wikiSearch": "Peter Schiff",
    },
    {
        "id": "treasury",
        "section": "dat",
        "name": "Crypto treasury",
        "why": "Headlines that say bitcoin, crypto, ether, or solana treasury. That is the wording around MSTR, BMNR, FWDI, and the other coin treasuries, on a purchase or a sale. A busy week means the debate is public, and it does not settle the debate.",
        "newsQuery": '"bitcoin treasury" OR "crypto treasury" OR "solana treasury" OR "ether treasury"',
        "hnQuery": '"crypto treasury"',
        "wikiSearch": "Crypto treasury",
    },
]


def _client() -> httpx.Client:
    return httpx.Client(headers=UA, timeout=20, follow_redirects=True)


def _parse_rfc822(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def fetch_news(query: str, client: httpx.Client, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    response = client.get(
        "https://news.google.com/rss/search",
        params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"},
    )
    response.raise_for_status()
    text = response.text
    if "<rss" not in text[:800].lower() and "<?xml" not in text[:300].lower():
        raise RuntimeError("Google News did not return an RSS feed.")
    root = ET.fromstring(text)
    channel = root.find("channel")
    items = channel.findall("item") if channel is not None else root.findall(".//item")
    headlines = []
    news_7 = 0
    news_prior = 0
    for item in items:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        published = _parse_rfc822(item.findtext("pubDate"))
        source_node = item.find("source")
        source = (source_node.text or "").strip() if source_node is not None and source_node.text else ""
        if not source and " - " in title:
            title, source = title.rsplit(" - ", 1)
            title = title.strip()
            source = source.strip()
        if published is not None:
            age = now - published
            if age <= timedelta(days=7):
                news_7 += 1
            elif age <= timedelta(days=14):
                news_prior += 1
        headlines.append(
            {
                "title": title,
                "source": source,
                "url": link,
                "published": None if published is None else published.isoformat(),
            }
        )
    headlines.sort(key=lambda row: row["published"] or "", reverse=True)
    return {
        "news7d": news_7,
        "newsPrior7d": news_prior,
        "newsSample": len(items),
        "headlines": headlines[:5],
    }


def _wiki_get(url: str, params: dict | None = None):
    """Wikimedia rejects the default HTTP client. A browser impersonation gets through."""
    if curl_requests is None:
        raise RuntimeError("Wikipedia pageviews are not available in this install.")
    response = curl_requests.get(url, params=params or {}, impersonate="chrome", timeout=20)
    if response.status_code == 403:
        raise RuntimeError("Wikipedia declined the pageview request.")
    if response.status_code != 404:
        response.raise_for_status()
    return response


def _wiki_title(search: str, client: httpx.Client) -> str | None:
    del client
    response = _wiki_get(
        "https://en.wikipedia.org/w/api.php",
        {
            "action": "opensearch",
            "search": search,
            "limit": 1,
            "namespace": 0,
            "format": "json",
        },
    )
    payload = response.json()
    if not isinstance(payload, list) or len(payload) < 2 or not payload[1]:
        return None
    title = str(payload[1][0])
    needle = search.lower().split()[0]
    if needle not in title.lower():
        return None
    return title.replace(" ", "_")


def fetch_wiki(search: str, client: httpx.Client, today: datetime | None = None) -> dict:
    today = (today or datetime.now(timezone.utc)).date()
    title = _wiki_title(search, client)
    if title is None:
        return {
            "wikiTitle": None,
            "wiki7d": None,
            "wikiPrior7d": None,
            "wikiChangePct": None,
            "wikiDaily": [],
            "wikiError": f"No English Wikipedia article matched “{search}.”",
        }
    end = today - timedelta(days=1)
    start = end - timedelta(days=89)
    response = _wiki_get(
        "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
        f"en.wikipedia/all-access/user/{title}/daily/{start.strftime('%Y%m%d')}/{end.strftime('%Y%m%d')}"
    )
    if response.status_code == 404:
        return {
            "wikiTitle": title.replace("_", " "),
            "wiki7d": None,
            "wikiPrior7d": None,
            "wikiChangePct": None,
            "wikiDaily": [],
            "wikiError": "Wikipedia has no pageview series for this article.",
        }
    response.raise_for_status()
    items = response.json().get("items") or []
    daily = []
    for item in items:
        stamp = str(item.get("timestamp", ""))[:8]
        if len(stamp) != 8:
            continue
        daily.append(
            {
                "date": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}",
                "views": int(item.get("views") or 0),
            }
        )
    daily.sort(key=lambda row: row["date"])
    last_7 = daily[-7:]
    prior_7 = daily[-14:-7]
    views_7 = sum(row["views"] for row in last_7) if len(last_7) == 7 else None
    views_prior = sum(row["views"] for row in prior_7) if len(prior_7) == 7 else None
    change = None
    if views_7 is not None and views_prior:
        change = (views_7 / views_prior - 1) * 100
    return {
        "wikiTitle": title.replace("_", " "),
        "wiki7d": views_7,
        "wikiPrior7d": views_prior,
        "wikiChangePct": None if change is None else round(change, 1),
        "wikiDaily": daily,
        "wikiError": None,
    }


def fetch_hn(query: str, client: httpx.Client, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    cutoff = int((now - timedelta(days=30)).timestamp())
    response = client.get(
        "https://hn.algolia.com/api/v1/search_by_date",
        params={
            "query": query,
            "tags": "story",
            "hitsPerPage": 5,
            "numericFilters": f"created_at_i>{cutoff}",
        },
    )
    response.raise_for_status()
    payload = response.json()
    stories = []
    for hit in payload.get("hits") or []:
        object_id = hit.get("objectID")
        url = hit.get("url") or (f"https://news.ycombinator.com/item?id={object_id}" if object_id else "")
        stories.append(
            {
                "title": hit.get("title") or "",
                "url": url,
                "points": hit.get("points") or 0,
                "created": hit.get("created_at"),
            }
        )
    return {"hn30d": int(payload.get("nbHits") or 0), "hnStories": stories}


def _safe(fn, label: str) -> tuple[dict, str | None]:
    try:
        return fn(), None
    except Exception as exc:
        log.warning("%s failed: %s", label, exc)
        return {}, str(exc)


def load_topic(topic: dict, client: httpx.Client) -> dict:
    news, news_error = _safe(lambda: fetch_news(topic["newsQuery"], client), f"news {topic['id']}")
    wiki, wiki_error = _safe(lambda: fetch_wiki(topic["wikiSearch"], client), f"wiki {topic['id']}")
    hn, hn_error = _safe(lambda: fetch_hn(topic["hnQuery"], client), f"hn {topic['id']}")
    errors = [message for message in (news_error, wiki.get("wikiError"), wiki_error, hn_error) if message]
    # A missing Wikipedia article is expected for some names. Keep it on the card, not as a hard failure.
    hard_errors = [message for message in (news_error, wiki_error, hn_error) if message]
    return {
        "id": topic["id"],
        "section": topic.get("section") or "ai",
        "name": topic["name"],
        "why": topic["why"],
        "news7d": news.get("news7d"),
        "newsPrior7d": news.get("newsPrior7d"),
        "newsSample": news.get("newsSample"),
        "headlines": news.get("headlines") or [],
        "wikiTitle": wiki.get("wikiTitle"),
        "wiki7d": wiki.get("wiki7d"),
        "wikiPrior7d": wiki.get("wikiPrior7d"),
        "wikiChangePct": wiki.get("wikiChangePct"),
        "wikiDaily": wiki.get("wikiDaily") or [],
        "wikiNote": wiki.get("wikiError"),
        "hn30d": hn.get("hn30d"),
        "hnStories": hn.get("hnStories") or [],
        "sourceErrors": hard_errors,
        "notes": errors,
    }


def load_sentiment() -> list[dict]:
    with _client() as client:
        with ThreadPoolExecutor(max_workers=len(TOPICS)) as pool:
            return list(pool.map(lambda topic: load_topic(topic, client), TOPICS))
