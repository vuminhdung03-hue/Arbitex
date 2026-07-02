import asyncio
import calendar
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import feedparser
import httpx
from dateutil.parser import parse as parse_date

from backend.config import settings
from backend.models.base import utcnow

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)

_HTML_TAG_RE = re.compile(r"<[^>]+>")

RSS_FEEDS: list[tuple[str, str]] = [
    ("politics", "https://thehill.com/news/feed/"),
    ("politics", "https://feeds.reuters.com/reuters/politicsNews"),
    ("elections", "https://rss.politico.com/politics-news.xml"),
    ("economics", "https://feeds.reuters.com/reuters/businessNews"),
    ("economics", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("fed", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("crypto", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("crypto", "https://decrypt.co/feed"),
    ("general", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("general", "https://feeds.npr.org/1001/rss.xml"),
    ("general", "https://www.cbsnews.com/latest/rss/main"),
]

GUARDIAN_SECTIONS = [
    "politics",
    "us-news",
    "world",
    "business",
    "technology",
]

REDDIT_SOURCES: list[tuple[str, str]] = [
    ("prediction markets", "Polymarket"),
    ("prediction markets", "Kalshi"),
    ("prediction markets", "predictions"),
    ("politics", "politics"),
    ("politics", "worldnews"),
    ("economics", "Economics"),
    ("crypto", "CryptoCurrency"),
]


@dataclass
class NormalizedArticle:
    url: str
    title: str
    summary: str
    source: str
    category: str
    published_at: datetime


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_stale(published_at: datetime) -> bool:
    return utcnow() - _as_utc(published_at) > timedelta(
        hours=settings.NEWS_ARTICLE_MAX_AGE_HOURS
    )


def _clean_summary(text: str) -> str:
    cleaned = _HTML_TAG_RE.sub("", text).strip()
    return cleaned[:500]


def _parse_published(value: str | None) -> datetime:
    if not value:
        return utcnow()
    try:
        return _as_utc(parse_date(value))
    except (ValueError, TypeError, OverflowError):
        return utcnow()


def _parse_rss_published(entry: feedparser.FeedParserDict) -> datetime:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
    return _parse_published(entry.get("published") or entry.get("updated"))


def _articles_from_feed(
    feed: feedparser.FeedParserDict,
    *,
    category: str,
    source: str,
    limit: int,
) -> list[NormalizedArticle]:
    articles: list[NormalizedArticle] = []
    for entry in feed.entries[:limit]:
        title = entry.get("title", "").strip()
        link = entry.get("link", "").strip()
        if not title or not link:
            continue

        published_at = _parse_rss_published(entry)
        if _is_stale(published_at):
            continue

        raw_summary = entry.get("summary") or entry.get("description") or ""
        articles.append(
            NormalizedArticle(
                url=link[:2048],
                title=title[:1024],
                summary=_clean_summary(raw_summary) or title[:500],
                source=source[:255],
                category=category,
                published_at=published_at,
            )
        )
    return articles


def _dedupe_articles(articles: list[NormalizedArticle]) -> list[NormalizedArticle]:
    seen: set[str] = set()
    unique: list[NormalizedArticle] = []
    for article in articles:
        if article.url in seen:
            continue
        seen.add(article.url)
        unique.append(article)
    return unique


async def fetch_rss_articles() -> list[NormalizedArticle]:
    articles: list[NormalizedArticle] = []
    loop = asyncio.get_running_loop()

    for category, url in RSS_FEEDS:
        try:
            feed = await loop.run_in_executor(None, feedparser.parse, url)
            source = (feed.feed.get("title") or url)[:255]
            articles.extend(
                _articles_from_feed(
                    feed, category=category, source=source, limit=settings.NEWS_RSS_LIMIT
                )
            )
        except Exception as exc:
            logger.warning("[rss] feed=%s error=%s", url, exc)
            continue

    return articles


async def fetch_guardian_articles() -> list[NormalizedArticle]:
    articles: list[NormalizedArticle] = []
    lookback = timedelta(hours=settings.NEWS_ARTICLE_MAX_AGE_HOURS)
    from_date = (utcnow() - lookback).strftime("%Y-%m-%d")

    async with httpx.AsyncClient(timeout=10.0) as client:
        for section in GUARDIAN_SECTIONS:
            try:
                response = await client.get(
                    "https://content.guardianapis.com/search",
                    params={
                        "section": section,
                        "api-key": settings.GUARDIAN_API_KEY,
                        "show-fields": "trailText",
                        "page-size": settings.NEWS_GUARDIAN_PAGE_SIZE,
                        "order-by": "newest",
                        "from-date": from_date,
                    },
                )
                response.raise_for_status()
                for result in response.json().get("response", {}).get("results", []):
                    published_at = _parse_published(result.get("webPublicationDate"))
                    if _is_stale(published_at):
                        continue
                    articles.append(
                        NormalizedArticle(
                            url=result["webUrl"][:2048],
                            title=result["webTitle"][:1024],
                            summary=_clean_summary(
                                result.get("fields", {}).get("trailText") or ""
                            ),
                            source="The Guardian",
                            category=section,
                            published_at=published_at,
                        )
                    )
            except Exception as exc:
                logger.warning("[guardian] section=%s error=%s", section, exc)
                continue

    return articles


async def fetch_reddit_posts() -> list[NormalizedArticle]:
    # ponytail: Reddit blocks unauthenticated .json in 2026; RSS still works
    articles: list[NormalizedArticle] = []
    loop = asyncio.get_running_loop()

    for category, subreddit in REDDIT_SOURCES:
        url = f"https://www.reddit.com/r/{subreddit}/new.rss"
        try:
            feed = await loop.run_in_executor(None, feedparser.parse, url)
            articles.extend(
                _articles_from_feed(
                    feed,
                    category=category,
                    source=f"r/{subreddit}",
                    limit=settings.NEWS_REDDIT_LIMIT,
                )
            )
        except Exception as exc:
            logger.warning("[reddit] subreddit=%s error=%s", subreddit, exc)
            continue

    return articles


async def fetch_all_news() -> list[NormalizedArticle]:
    results: list[NormalizedArticle] = []
    for fetcher, name in (
        (fetch_rss_articles, "rss"),
        (fetch_guardian_articles, "guardian"),
        (fetch_reddit_posts, "reddit"),
    ):
        try:
            articles = await fetcher()
            results.extend(articles)
            logger.info("[news] %s fetched %d articles", name, len(articles))
        except Exception as exc:
            logger.error("[news] %s failed: %s", name, exc)
    return _dedupe_articles(results)


if __name__ == "__main__":
    assert _clean_summary("<p>Hello <b>world</b></p>") == "Hello world"
    now = utcnow()
    max_h = settings.NEWS_ARTICLE_MAX_AGE_HOURS
    assert not _is_stale(now - timedelta(hours=max_h - 1))
    assert _is_stale(now - timedelta(hours=max_h + 1))
    dupes = _dedupe_articles(
        [
            NormalizedArticle("https://a", "t", "s", "src", "cat", now),
            NormalizedArticle("https://a", "t2", "s2", "src2", "cat", now),
        ]
    )
    assert len(dupes) == 1
    print("news_ingestion self-check ok")
