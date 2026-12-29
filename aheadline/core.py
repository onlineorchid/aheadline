"""The contract between sources and the rest of the program.

A source turns something on the web into `Item`s and calls `emit()`.
Nothing else in the program knows where an item came from.
"""
import asyncio
import json
import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import aiohttp

from .health import Parts, Problems
from .keep import read

# How each kind of source is used by the detector:
#   volume -> many small events; we look for unusual bursts of distinct people
#   event  -> every item is a signal in itself (a filing, a quake, a price jump)
#   news   -> what has already been reported
#   data   -> numbers and positions for their own pages, never part of the news
KINDS = {"social": "volume", "attention": "volume",
         "records": "event", "odds": "event", "trends": "event",
         "news": "news", "data": "data"}


@dataclass(slots=True)
class Item:
    key: str           # unique within the source, used to drop duplicates
    text: str
    ts: float = 0.0    # unix seconds; 0 means "now"
    url: str = ""
    outlet: str = ""   # publisher, for news
    author: str = ""   # only used in memory to count distinct people, never stored
    title: str = ""    # the headline, if the text has more than that
    meta: dict | None = None   # hints for the map, see stories.py: home, places, point, topic, weight. note: (key, data) to remember once the item is translated


class Source:
    """Base class for streams. Implement `run()`; raise on failure, the runner restarts you."""
    kind = "records"                 # default kind, can be overridden in config.yaml
    defaults: dict = {}              # every option the source accepts, with its default

    def __init__(self, name, options, session, sink):
        self.name = name
        self.opt = {**self.defaults, **options}
        self.session = session           # get() and ws_connect() as in aiohttp, but polite and through the right way, see net.py
        self.sink = sink
        self.log = logging.getLogger(name)
        self.ready = asyncio.Event()  # set once the source has proven it works
        self.parts = sink.parts_of(name) if hasattr(sink, "parts_of") else Parts(name)
        self.loud: set[str] = set()   # gauges that are a signal at the moment
        self.problems: dict[str, str] = Problems(self.parts)       # problems["part"] = "what went wrong", problems.pop("part") when it works

    async def run(self):
        raise NotImplementedError

    def emit(self, item: Item):
        if item.text and item.key:
            item.ts = item.ts or time.time()
            self.sink.add(self.name, item)

    def prices(self, rows):
        """Rows of (series, country, unix time, value, low, high) for the Energy page."""
        self.sink.prices(self.name, list(rows))

    def quote(self, ticker, price, ts, currency, zone, closes):
        """The latest price of a stock or raw material, and its closing prices as [[day number, price], ...]."""
        self.sink.quote(self.name, (ticker, price, ts, currency, zone, closes))

    def sense(self, key, title, severity, certainty, **more):
        """Something measured that may matter: severity 0 (normal) to 3 (severe), certainty 0 to 100.
        more: value, normal, country, lat, lon, ts (last seen), begin, url, data (anything else)."""
        self.sink.sense(self.name, {"key": key, "title": title, "severity": severity, "certainty": certainty, "ts": time.time(), **more})

    def note(self, key, data, ts=None):
        """Remember a small fact, such as the state of a service. The same key again replaces it."""
        self.sink.note(self.name, key, ts or time.time(), data)

    def gauge(self, key, group, name, value, level=0, way=0, usual=None, tell=2, title="", certainty=85, ts=None, **more):
        """A reading that is compared with its usual value, for the page Vital signs.
        level: 0 usual to 3 very unusual, way: -1 below and 1 above the usual. From the level `tell` on it is also a signal of its own.
        more: unit, country, lat, lon, url, text (what it means), theme, low, high, trend (up to 60 numbers), days and need
        (while the usual value is still being learned), kind (measured, derived, reported, forecast), valid (seconds), extra."""
        ts = ts or time.time()
        data = {"group": group, "name": name, "value": value, "usual": usual, "level": level, "way": way, "certainty": certainty, "title": title or name, **more}
        self.sink.gauge(self.name, key, ts, {k: v for k, v in data.items() if v is not None})
        loud = level >= tell
        if loud or key in self.loud:                # when it is normal again, the signal ends too
            self.loud.add(key) if loud else self.loud.discard(key)
            self.sense(key, data["title"], level if loud else 0, certainty, value=value, normal=usual, country=more.get("country"), lat=more.get("lat"), lon=more.get("lon"), url=more.get("url"),
                       ts=max(ts, time.time() - 3600), data={"gauge": group, "way": way, "text": more.get("text", ""), "theme": more.get("theme"), "unit": more.get("unit", ""), **(more.get("extra") or {})})

    def stake(self, owner, owned, share=None, kind="stake", since=None, url=None):
        """Somebody holds a part of a company. Companies of the built-in list go by their ticker, all others by their name. share: percent."""
        self.sink.stake(self.name, (owner, owned, share, kind, since, url))

    async def history(self, series, place="", days=29):
        """Our own earlier readings as [(unix time, value), ...], oldest first."""
        read = getattr(self.sink, "history", None)
        return await asyncio.to_thread(read, series, place, time.time() - days * 86400) if read else []

    async def regions(self):
        """The regions of the places that were added in the page, the largest first: [{id, name, country, lat, lon, n}, ...]. See plants.py."""
        read = getattr(self.sink, "regions", None)
        return await asyncio.to_thread(read) if read else []

    async def places(self):
        """The places that were added in the page: [(id, name, country, latitude, longitude, region), ...]."""
        read = getattr(self.sink, "places", None)
        return await asyncio.to_thread(read) if read else []

    async def recall(self):
        """What note() has kept, as {key: (unix time, data)}."""
        read = getattr(self.sink, "recall", None)
        return await asyncio.to_thread(read, self.name) if read else {}

    def wanted(self, kind):
        """Names of the ships ("ship"), flights ("plane") or stocks ("stock") that current stories mention, most important first."""
        return self.sink.wanted(kind)

    def track(self, vehicle: str, info: dict, lat=None, lon=None, ts=None):
        """What is known about a ship or flight, and where it is if that is known."""
        self.sink.track(self.name, (vehicle, info, lat, lon, ts or time.time()))

    def secret(self, name):
        """A key that was saved in the browser, or ''."""
        return self.sink.secret(name) if hasattr(self.sink, "secret") else ""

    def retract(self, key: str):
        """The author deleted it, so we delete it too."""
        self.sink.retract(self.name, key)


class PollSource(Source):
    """Base class for anything you fetch every `interval` seconds. Implement `poll()`."""
    defaults = {"interval": 300}

    def __init__(self, *args):
        super().__init__(*args)
        self._last: dict[str, set] = {}

    async def run(self):
        while True:
            await self.poll()
            self.parts.ok()
            self.ready.set()
            await asyncio.sleep(self.opt["interval"] * random.uniform(0.95, 1.05))      # not always in the same second as everybody else

    async def poll(self):
        raise NotImplementedError

    def emit_new(self, items, group=""):
        """Emit only the items that were not in this group's previous poll."""
        items = list(items)
        before = self._last.get(group, set())
        self._last[group] = {i.key for i in items}
        for item in items:
            if item.key not in before:
                self.emit(item)

    async def get(self, url, **kw):
        timeout = aiohttp.ClientTimeout(total=kw.pop("timeout", 60))
        async with self.session.get(url, patient=True, timeout=timeout, **kw) as r:
            r.raise_for_status()
            return await read(r)

    async def get_json(self, url, **kw):
        text = await self.get(url, **kw)
        return json.loads(text) if len(text) < 300_000 else await asyncio.to_thread(json.loads, text)       # a large answer must not hold up the page


def parse_time(value) -> float:
    """Accept unix seconds, milliseconds or ISO 8601. Returns 0 if unreadable."""
    try:
        if isinstance(value, (int, float)) or str(value).replace(".", "", 1).isdigit():
            v = float(value)
            return v / 1000 if v > 1e11 else v
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, OverflowError):
        return 0.0
