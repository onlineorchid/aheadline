"""Current disruptions of the railways in Switzerland (SBB) and Belgium (iRail). Germany and most others publish none without a key,
so there the map relies on the news."""
import re
import time

from .. import analyse, usual
from ..core import PollSource, parse_time

PLANNED = re.compile(r"\b(?:construction|works?|bauarbeiten|travaux|lavori|planned|maintenance|engineering|werken)\b", re.I)
OVER = re.compile(r"\b(?:resolved|ended|behoben|beendet|termin[ée]e?|terminat[oa]|restored|back to normal|resumed)\b", re.I)
HOME = {"CH": (46.9, 8.2, "Swiss railways", "https://www.sbb.ch/en/timetable/railway-traffic-information.html"), "BE": (50.7, 4.6, "Belgian railways", "https://www.belgiantrain.be/en/travel-info/current")}


def swiss(data, now):
    for r in data.get("results", []):
        r = r.get("fields") or (r.get("record") or {}).get("fields") or r
        title, end = " ".join(str(r.get("title") or "").split()), parse_time(r.get("validityend")) if r.get("validityend") else 0
        if title and (not end or end > now):
            yield {"cc": "CH", "title": title, "text": " ".join(re.sub(r"<[^>]+>", " ", str(r.get("description") or "")).split())[:300], "ts": parse_time(r.get("published")) or now, "url": r.get("link") or HOME["CH"][3]}


def belgian(data, now):
    for r in data.get("disturbance", []):
        title = " ".join(str(r.get("title") or "").split())
        if title and r.get("type") != "planned":
            yield {"cc": "BE", "title": title, "text": " ".join(str(r.get("description") or "").split())[:300], "ts": parse_time(r.get("timestamp")) or now, "url": r.get("link") or HOME["BE"][3]}


class Rail(PollSource):
    kind = "data"
    defaults = {"interval": 600, "swiss": "https://data.sbb.ch/api/explore/v2.1/catalog/datasets/rail-traffic-information/records", "belgian": "https://api.irail.be/disturbances/"}

    async def poll(self):
        now, bad = time.time(), 0
        for cc, url, params, read in (("CH", self.opt["swiss"], {"order_by": "published desc", "limit": 100}, swiss), ("BE", self.opt["belgian"], {"format": "json", "lang": "en"}, belgian)):
            lat, lon, name, page = HOME[cc]
            try:
                found = [x for x in read(await self.get_json(url, params=params), now) if now - x["ts"] < 3 * 86400 and not OVER.search(x["title"]) and not PLANNED.search(x["title"])]
            except Exception as e:
                self.problems[name] = f"{type(e).__name__}: {e}"[:200]
                bad += 1
                continue
            self.problems.pop(name, None)
            for x in found:                         # the first station that the text names
                spot = next((xy for c, _, xy in analyse.locate(f"{x['title']} {x['text']}") if c == cc and xy), None)
                x["lat"], x["lon"] = spot or (None, None)
            past = await self.history("own:rail", cc)
            u = usual.usual(past, now)
            self.prices([("own:rail", cc, now // 3600 * 3600, len(found), None, None)])
            level, way = usual.level(len(found), u["usual"], u["spread"], floor=3)
            level = 0 if way < 0 else level
            normal = None if u["usual"] is None else round(u["usual"], 1)
            self.gauge(cc, "rail", name, len(found), level, way, normal, unit="disruptions", title=f"{name}: {len(found)} disruptions" + (f", usual are {normal:g}" if normal is not None else ""), certainty=95, country=cc, lat=lat, lon=lon, days=u["days"], need=u["need"], trend=[v for _, v in past[-47:]] + [len(found)],
                       text="Trains are cancelled or late. " + (f"Newest: {found[0]['title']}" if found else ""), kind="reported", url=page, valid=3600, items=[{k: x[k] for k in ("title", "ts", "url", "lat", "lon")} for x in found[:25]])
            self.ready.set()
        if bad == 2:
            raise RuntimeError("; ".join(self.problems.values()))
