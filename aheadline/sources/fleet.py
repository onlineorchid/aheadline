"""Where the US Navy's ships are, from the weekly Fleet Tracker of USNI News. It names the sea area, never the exact place."""
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape

from .. import seas
from ..core import PollSource

BODY = "{http://purl.org/rss/1.0/modules/content/}encoded"
SHIP = re.compile(r"\b(?:USS\s+|USNS\s+)?((?:[A-Z][\w.'’\-]*)(?:\s+(?:[A-Z][\w.'’\-]*|of|the|la|de)){0,4})\s*\(((?:CVN|LHA|LHD|LPD|LSD|LCC|CG|DDG|FFG|LCS|SSN|SSGN|SSBN|ESB|AS|T-[A-Z]+)-?\s?\d+)\)")
KIND = {"CVN": "Aircraft carrier", "LHA": "Amphibious assault ship", "LHD": "Amphibious assault ship", "LPD": "Amphibious transport ship", "LSD": "Landing ship", "LCC": "Command ship", "CG": "Cruiser", "DDG": "Destroyer", "FFG": "Frigate", "LCS": "Littoral combat ship",
        "SSN": "Attack submarine", "SSGN": "Cruise missile submarine", "SSBN": "Ballistic missile submarine", "ESB": "Expeditionary sea base", "AS": "Submarine tender"}
BLOCK = re.compile(r"<(h[1-6]|p|li|figcaption|div|td)\b[^>]*>(.*?)(?=<(?:h[1-6]|p|li|figcaption|div|td|/ul|/ol)\b|$)", re.S | re.I)


def read(html):
    """[{name, hull, kind, place, lat, lon, port}]. A ship belongs to the heading it stands under first."""
    out, here = {}, None
    for tag, inner in BLOCK.findall(html):
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        if not text or tag.lower() == "figcaption":
            continue                                # captions show where a photo was taken, perhaps weeks ago
        strong = re.fullmatch(r"\s*<(?:strong|b)>.*</(?:strong|b)>\s*:?\s*(?:</p>)?\s*", inner, re.S | re.I)
        if len(text) < 70 and (tag.lower().startswith("h") or strong or re.match(r"In (?:the )?[A-Z]", text) and "(" not in text and not text.endswith(".")):
            found = seas.find(text)
            here = found if found else None if tag.lower().startswith("h") else here
            continue
        if not here:
            continue
        for m in SHIP.finditer(text):
            hull = m[2].replace(" ", "")
            name = re.sub(r"^(?:USS|USNS|The|And|Destroyers?|Cruisers?)\s+", "", m[1]).strip()
            out.setdefault(hull, {"name": f"{'USNS' if hull.startswith('T-') else 'USS'} {name}", "hull": hull, "kind": KIND.get(re.match(r"[A-Z]+", hull)[0], "Supply ship"), "place": here[0], "lat": here[1], "lon": here[2],
                                  "port": bool(re.search(r"\bin port\b|pulled into|moored", text[max(0, m.start() - 80):m.end() + 120], re.I))})
    return list(out.values())


class Fleet(PollSource):
    kind = "data"
    defaults = {"interval": 21600, "url": "https://news.usni.org/category/fleet-tracker/feed"}

    async def poll(self):
        for e in ET.fromstring(await self.get(self.opt["url"], timeout=120)).iter("item"):
            title, html = e.findtext("title") or "", e.findtext(BODY) or e.findtext("description") or ""
            if "tracker" not in title.lower():
                continue
            ships, ts = read(html), parsedate_to_datetime(e.findtext("pubDate")).timestamp()
            if len(ships) < 3:
                raise ValueError("no ships found in the report; its form may have changed")
            self.note("report", {"name": title, "url": e.findtext("link") or "", "at": ts, "ships": ships}, time.time())
            return
        raise ValueError("the feed holds no fleet report")
