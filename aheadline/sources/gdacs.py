"""Disasters worldwide with exact coordinates, from GDACS (United Nations and European Commission)."""
import calendar
import re

import feedparser

from ..core import Item, PollSource
from ..hands import turn

LEVELS = {"green": 0, "orange": 1, "red": 2}
QUAKE = re.compile(r"\w+ earthquake \(Magnitude ([\d.]+)M.*?\) in (.+?) \d+/\d+/\d+ [\d:]+ UTC,? ?(.*?)\.?$", re.I)


class Gdacs(PollSource):
    kind = "records"
    defaults = {"interval": 600, "min_level": "orange", "url": "https://www.gdacs.org/xml/rss.xml"}

    async def poll(self):
        found = await turn("gdacs", await self.get(self.opt["url"]), least=LEVELS[self.opt["min_level"]])
        self.emit_new(Item(**x) for x in found)


def digest(body, least):
    feed = feedparser.parse(body)
    if not feed.entries:
        raise ValueError("the feed is empty")
    return [_item(e) for e in feed.entries if LEVELS.get(e.get("gdacs_alertlevel", "green").lower(), 0) >= least]


def _item(e):
    where = e.get("where") or {}
    lon, lat = where.get("coordinates") or (e.get("geo_long"), e.get("geo_lat"))
    point = [round(float(lat), 2), round(float(lon), 2)] if lat is not None and lon is not None else None
    when, title = e.get("published_parsed"), re.sub(r"^(?:Green|Orange|Red) (?:alert for )?", "", e.title)
    if m := QUAKE.match(e.title):
        title = f"Earthquake, magnitude {m[1]}, {m[2]}" + (f" ({m[3]})" if m[3] else "")
    title = title[:1].upper() + title[1:]
    return {"key": e.get("id") or e.link, "text": f"{e.title}. {e.get('summary', '')}"[:600], "title": title, "ts": calendar.timegm(when) if when else 0.0, "url": e.get("link", ""),
            "meta": {"point": point, "topic": "disaster", "weight": 3, "source": "GDACS"}}
