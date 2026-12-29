"""Finds the feeds of a website: named on the page, linked from it, or at one of the usual addresses."""
import asyncio
import calendar
import re
import time
from html import unescape
from urllib.parse import urljoin, urlsplit

import aiohttp
import feedparser

LINK = re.compile(r"<link\b[^>]*>", re.I)
ANCHOR = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"']", re.I)
HREF = re.compile(r"href\s*=\s*[\"']([^\"']+)[\"']", re.I)
USUAL = ("/feed/", "/rss", "/rss.xml", "/feed.xml", "/feed", "/atom.xml", "/index.xml", "/rss/", "/feeds/posts/default")


def candidates(html, base):
    """Feed addresses on a page: declared ones first, then links that look like feeds."""
    declared = [HREF.search(t) for t in LINK.findall(html) if re.search(r"application/(?:rss|atom|rdf)\+xml", t, re.I)]
    linked = [u for u in ANCHOR.findall(html) if re.search(r"(?:rss|atom|feed|\.xml|\.rdf)", u, re.I) and not re.search(r"feedback|feedly|\.(?:png|svg|jpg)|mailto:", u, re.I)]
    found = [m[1] for m in declared if m] + linked
    return [u for u in dict.fromkeys(urljoin(base, unescape(u.strip())) for u in found) if u.startswith("http")]


def read(body):
    """(number of articles, date of the newest, first title), or None if this is no feed."""
    feed = feedparser.parse(body)
    if not feed.entries or not (feed.version or not feed.bozo):
        return None
    dates = [calendar.timegm(d) for e in feed.entries if (d := e.get("published_parsed") or e.get("updated_parsed"))]
    return len(feed.entries), max(dates, default=0), " ".join(re.sub(r"<[^>]+>", "", feed.entries[0].get("title", "")).split())[:120]


async def find(session, url, most=6):
    """Working feeds for this address, newest articles first: [{url, items, newest, title}]"""
    async def load(u, limit=3_000_000):
        async with session.get(u, timeout=aiohttp.ClientTimeout(total=20)) as r:
            r.raise_for_status()
            return str(r.url), await r.content.read(limit)

    home = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    tried, found = [], []
    for page in dict.fromkeys((url, home + "/")):
        try:
            base, body = await load(page)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            continue
        if info := await asyncio.to_thread(read, body):
            found.append((page, info))
        else:
            tried += candidates(body.decode("utf-8", "replace"), base)
    tried += [home + p for p in USUAL]
    limit = asyncio.Semaphore(4)

    async def check(u):
        async with limit:
            try:
                _, body = await load(u)
                return u, await asyncio.to_thread(read, body)
            except (aiohttp.ClientError, TimeoutError, ValueError):
                return u, None

    seen = {u for u, _ in found}
    found += [(u, i) for u, i in await asyncio.gather(*(check(u) for u in [u for u in dict.fromkeys(tried) if u not in seen][:24])) if i]
    unique = {}
    for u, (n, newest, title) in found:         # the same feed often has several addresses
        unique.setdefault((n, newest, title), {"url": u, "items": n, "newest": newest, "title": title})
    return sorted(unique.values(), key=lambda f: (f["newest"] < time.time() - 7 * 86400, -f["items"]))[:most]
