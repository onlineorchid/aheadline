"""Any RSS or Atom feed: news outlets, regulators, courts, CERTs, company filings."""
import asyncio
import calendar
import html
import re
import time

import aiohttp
import feedparser

from ..core import Item, PollSource
from ..discover import find
from ..hands import turn
from ..keep import read
from ..translate import LANGUAGES, guess

TAGS = re.compile(r"<[^>]+>")


class Rss(PollSource):
    kind = "news"
    # feeds: {outlet: url} or {outlet: {url: ..., country: US}}. The country is where a headline
    # that names no place most likely happens. weight: how much one outlet counts in a story.
    # topic: what an outlet writes about, e.g. cyber; used when a headline alone does not tell.
    # lang: language of the feed, e.g. zh. It is translated into English, and waits until that language is installed.
    # The address may also be a web page: then the best feed that this page names is used.
    defaults = {"interval": 300, "feeds": {}, "weight": 3}

    def __init__(self, *args):
        super().__init__(*args)
        self._cache_headers: dict[str, dict] = {}
        self._limit = asyncio.Semaphore(4)      # parsing is the expensive part on a Pi
        self._found: dict[str, str] = {}        # feeds that we found on a web page
        self._due: dict[str, float] = {}        # when it makes sense to ask a feed again

    async def poll(self):
        feeds = {name: f if isinstance(f, dict) else {"url": f} for name, f in self.opt["feeds"].items()}
        now = time.time()
        await asyncio.gather(*(self._feed(name, self._found.get(name, f["url"]), f.get("country"), f.get("lang"), f.get("topic")) for name, f in feeds.items() if now >= self._due.get(name, 0)))
        if feeds and len(self.problems) == len(feeds):
            raise RuntimeError(f"all {len(feeds)} feeds failed, e.g. {next(iter(self.problems.items()))}")

    async def _feed(self, outlet, url, home, lang, topic=None):
        again = False
        async with self._limit:
            try:
                async with self.session.get(url, headers=self._cache_headers.get(outlet, {}),
                                            timeout=aiohttp.ClientTimeout(total=30)) as r:
                    if r.status == 304:         # unchanged since last time
                        self.problems.pop(outlet, None)
                        self.parts.ok(outlet)
                        return
                    r.raise_for_status()
                    body = await read(r, 20_000_000)
                    headers = {"If-None-Match": r.headers.get("ETag"),
                               "If-Modified-Since": r.headers.get("Last-Modified")}
                feed = await turn("feed", body, home=home, lang=lang, topic=topic, weight=self.opt["weight"])
                if not feed["items"] and not feed["version"]:
                    if b"<html" in body[:2000].lower() and outlet not in self._found and (found := await find(self.session, url)):
                        self._found[outlet] = found[0]["url"]
                        self.log.info("%s: the address is a web page, using its feed %s", outlet, found[0]["url"])
                        again = True
                    else:
                        raise ValueError(f"not a readable feed: {feed['trouble']}")
            except (aiohttp.ClientError, TimeoutError, ValueError) as e:
                self._found.pop(outlet, None)
                self.problems[outlet] = f"{type(e).__name__}: {e}"
                return
        if again:
            return await self._feed(outlet, self._found[outlet], home, lang, topic)
        dict.pop(self.problems, outlet, None)
        self.parts.ok(outlet, feed["newest"], feed["gap"])
        self._due[outlet] = time.time() + self._pause(feed["gap"], feed["ttl"]) - self.opt["interval"] / 2
        self._cache_headers[outlet] = {k: v for k, v in headers.items() if v}
        self.emit_new((Item(**x, outlet=outlet) for x in feed["items"]), group=outlet)

    def _pause(self, gap, ttl):
        """Seconds until it makes sense to ask again. A feed with one article a day need not be asked every five minutes, but nothing
        waits longer than an hour. ttl: minutes that the feed itself wishes; many never update that number, so the real rhythm counts more."""
        wish = 60 * int(ttl) if ttl.isdigit() else 0
        return max(self.opt["interval"], min(3600, gap / 4), min(3600, wish, gap / 2 if gap else 3600))


def digest(body, home=None, lang=None, topic=None, weight=3):
    """What we need from a feed, as plain data. Runs in the process that reads the sources."""
    feed = feedparser.parse(body)
    dates = sorted(calendar.timegm(d) for e in feed.entries if (d := e.get("published_parsed") or e.get("updated_parsed")))
    gaps = sorted(b - a for a, b in zip(dates, dates[1:]))
    sure = bool(lang)
    if not lang:
        lang, sure = guess(" ".join(e.get("title", "") for e in feed.entries[:10])) or (feed.feed.get("language") or "")[:2].lower(), False
        lang = lang if lang in LANGUAGES else None
    meta = {"home": home, "weight": weight, **({"lean": topic} if topic else {}), **({"lang": lang, "hold": sure} if lang else {})}
    return {"version": feed.version, "trouble": str(feed.get("bozo_exception", "a web page?"))[:200], "ttl": str(feed.feed.get("ttl") or ""), "newest": dates[-1] if dates else 0, "gap": gaps[len(gaps) // 2] if gaps else 0,
            "items": [{**_item(e), "meta": meta} for e in feed.entries]}


def _item(e):
    title = " ".join(html.unescape(TAGS.sub("", e.get("title", ""))).split())
    summary = html.unescape(TAGS.sub(" ", e.get("summary", "")))
    when = e.get("published_parsed") or e.get("updated_parsed")
    return {"key": e.get("id") or e.get("link") or e.get("title", ""), "text": " ".join(f"{title}. {summary}".split())[:600], "title": title, "ts": calendar.timegm(when) if when else 0.0, "url": e.get("link", "")}
