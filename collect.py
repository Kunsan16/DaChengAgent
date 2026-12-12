"""Collect public RSS/Atom entries in a local SQLite database."""

import argparse
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

import feedparser
import trafilatura


DEFAULT_FEEDS = (
    "https://sspai.com/feed",
    "https://www.solidot.org/index.rss",
    "https://github.blog/feed/",
)
MAX_BYTES = 5 * 1024 * 1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY,
    feed_url TEXT NOT NULL,
    source TEXT NOT NULL,
    entry_id TEXT,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    published_at TEXT,
    collected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    body TEXT NOT NULL,
    body_source TEXT NOT NULL,
    UNIQUE(feed_url, entry_id)
)
"""


def download(url):
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError("expected an HTTP(S) URL")
    request = Request(url, headers={"User-Agent": "DaChengAgent/0.1 RSS reader"})
    with urlopen(request, timeout=15) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("response exceeds 5 MiB")
    return data


def article_url(feed_url, link):
    parts = urlsplit(urljoin(feed_url, link))
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise ValueError("invalid article URL")
    # Preserve the order and encoding of functional parameters such as article IDs.
    query = "&".join(
        item for item in parts.query.split("&")
        if not item.lower().startswith(("utm_", "fbclid=", "gclid="))
    )
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", query, ""))


class SummaryText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data.strip())


def get_body(url, entry):
    try:
        body = trafilatura.extract(download(url), url=url, include_comments=False)
        if body and body.strip():
            return body.strip(), "page"
    except (OSError, HTTPException, ValueError) as exc:
        print(f"{url}: {exc}", file=sys.stderr)
    parser = SummaryText()
    parser.feed(entry.get("summary", ""))
    parser.close()
    summary = " ".join(filter(None, parser.parts))
    return summary, "summary" if summary else "metadata"


def collect_feed(db, feed_url, limit):
    feed = feedparser.parse(download(feed_url))
    if not feed.version or (feed.bozo and not feed.entries):
        raise ValueError("unreadable RSS/Atom feed")
    source = feed.feed.get("title") or feed_url
    counts = dict(page=0, summary=0, metadata=0, duplicate=0, invalid=0)
    for entry in feed.entries[:limit]:
        if not entry.get("link"):
            counts["invalid"] += 1
            continue
        try:
            url = article_url(feed_url, entry.link)
        except ValueError:
            counts["invalid"] += 1
            continue
        entry_id = entry.get("id") or None
        known = db.execute(
            "SELECT 1 FROM articles WHERE url = ? OR (feed_url = ? AND entry_id = ?)",
            (url, feed_url, entry_id),
        ).fetchone()
        if known:
            counts["duplicate"] += 1
            continue

        published = entry.get("published_parsed") or entry.get("updated_parsed")
        timestamp = datetime(*published[:6], tzinfo=timezone.utc).isoformat() if published else None
        body, kind = get_body(url, entry)
        with db:
            inserted = db.execute(
                """INSERT INTO articles
                   (feed_url, source, entry_id, url, title, published_at, body, body_source)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                (feed_url, source, entry_id, url, entry.get("title") or url, timestamp, body, kind),
            ).rowcount
        counts[kind if inserted else "duplicate"] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feeds", nargs="*", default=DEFAULT_FEEDS, help="override the default feeds")
    parser.add_argument("--db", type=Path, default=Path(__file__).with_name("articles.sqlite3"))
    parser.add_argument("--limit", type=int, default=5, help="entries inspected per feed (default 5)")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")

    failures = 0
    with closing(sqlite3.connect(args.db)) as db:
        db.execute(SCHEMA)
        for url in args.feeds:
            try:
                counts = collect_feed(db, url, args.limit)
            except (OSError, HTTPException, ValueError) as exc:
                failures += 1
                print(f"{url}: {exc}", file=sys.stderr)
                continue
            print(url, *(f"{key}={value}" for key, value in counts.items()), flush=True)
        total = db.execute("SELECT count(*) FROM articles").fetchone()[0]
        print(f"rows={total} failed_feeds={failures} db={args.db}")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
