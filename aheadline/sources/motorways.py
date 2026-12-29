"""Closures and long traffic jams on Germany's main motorways (Autobahn GmbH, no key)."""
import asyncio
import re
import time

import aiohttp

from .. import usual
from ..core import PollSource

ROADS = "A1 A2 A3 A4 A5 A6 A7 A8 A9 A10 A11 A12 A13 A14 A15 A19 A20 A23 A24 A30 A31 A33 A38 A40 A42 A43 A44 A45 A46 A52 A57 A59 A61 A66 A67 A71 A72 A81 A92 A93 A94 A95 A96 A99 A100".split()


def number(value):
    m = re.search(r"\d+", str(value or ""))
    return int(m[0]) if m else 0


def read(road, kind, item):
    """One closure or jam, or None if it is small, planned for later or only a slip road."""
    if str(item.get("future")).lower() == "true":
        return None
    at = item.get("coordinate") or {}
    try:
        lat, lon = float(at["lat"]), float(at.get("long") or at.get("lon"))
    except (KeyError, TypeError, ValueError):
        return None
    title, minutes = re.sub(r"\s*\|\s*", ", ", " ".join(str(item.get("title") or "").split())), number(item.get("delayTimeValue"))
    if kind == "closure":
        if str(item.get("isBlocked")).lower() != "true" or item.get("display_type") == "CLOSURE_ENTRY_EXIT":
            return None
    elif minutes < 15:
        return None
    return {"id": str(item.get("identifier") or title), "road": road, "kind": kind, "title": title or road, "text": " ".join(str(item.get("subtitle") or "").split()), "minutes": minutes, "lat": round(lat, 4), "lon": round(lon, 4)}


class Motorways(PollSource):
    kind = "data"
    defaults = {"interval": 1800, "roads": [], "url": "https://verkehr.autobahn.de/o/autobahn"}

    async def poll(self):
        now, found, failed, roads = time.time(), {}, 0, self.opt["roads"] or ROADS
        for road in roads:
            for kind in ("closure", "warning"):
                try:
                    data = await self.get_json(f"{self.opt['url']}/{road}/services/{kind}", timeout=30)
                    for item in data.get(kind) or []:
                        if x := read(road, kind, item):
                            found[x["id"]] = x
                except (aiohttp.ClientError, TimeoutError, ValueError, AttributeError) as e:
                    failed += 1
                    if failed > 8:
                        raise RuntimeError(f"most motorways gave no answer, the last one: {type(e).__name__}: {e}") from None
                await asyncio.sleep(0.2)
        closed, jams = [x for x in found.values() if x["kind"] == "closure"], sorted((x for x in found.values() if x["kind"] == "warning"), key=lambda x: -x["minutes"])
        base = {"country": "DE", "kind": "reported", "url": "https://www.autobahn.de/verkehr", "valid": 2 * 3600, "certainty": 95}
        for key, name, value, unit, items, lat, lon, floor, words in (("closed", "German motorways, closed sections", len(closed), "closures", closed, 51.4, 9.6, 4, "sections closed"), ("jams", "German motorways, delays", sum(x["minutes"] for x in jams), "minutes in all", jams, 50.4, 9.4, 90, "minutes of delay in all long jams")):
            past = await self.history("own:road", key)
            u = usual.usual(past, now, hourly=key == "jams")
            self.prices([("own:road", key, now // 1800 * 1800, value, None, None)])
            level, way = usual.level(value, u["usual"], u["spread"], floor=floor)
            level, normal = 0 if way < 0 else level, None if u["usual"] is None else round(u["usual"])
            self.gauge(key, "road", name, value, level, way, normal, unit=unit, title=f"German motorways: {value} {words}" + (f", usual are {normal}" if normal is not None else ""), lat=lat, lon=lon, days=u["days"], need=u["need"], trend=[v for _, v in past[-47:]] + [value], tell=3,
                       text="Trucks and travellers need longer." if way > 0 else "Traffic flows as usual.", items=[{k: x[k] for k in ("road", "title", "text", "minutes", "lat", "lon")} for x in items[:60]], **base)
