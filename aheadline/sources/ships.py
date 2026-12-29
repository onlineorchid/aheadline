"""Ships in the Baltic Sea, live: freighters and tankers on the map, warships, traffic against the usual, and ships that a story mentions.

From Digitraffic of the Finnish authorities (CC BY 4.0, no key). There is no free live tracking for the rest of the
world any more: the last open service, aisstream.io, closes at the end of 2026. Elsewhere the map shows sea lanes,
counted ships in straits and ports, and the places that reports name.
"""
import re
import time

from .. import usual
from ..core import PollSource

AREAS = {"gulf": ("Gulf of Finland", 59.2, 22.5, 60.8, 30.5, "FI EE RU"), "north": ("Gulf of Bothnia", 60.8, 17.0, 66.0, 26.0, "FI SE"), "central": ("Central Baltic", 56.5, 16.5, 59.2, 24.5, "SE EE LV"), "south": ("Southern Baltic", 53.5, 10.5, 56.5, 21.5, "DE PL DK SE LT RU")}
MILITARY = re.compile(r"\b(?:WARSHIP|NAVY|NATO|COALITION)\b")


def sort(kind):
    kind = int(kind or 0)
    return "tanker" if 80 <= kind < 90 else "cargo" if 70 <= kind < 80 else "passenger" if 60 <= kind < 70 else "navy" if kind == 35 else ""


class Ships(PollSource):
    kind = "data"
    defaults = {"interval": 900, "most": 15, "url": "https://meri.digitraffic.fi/api/ais/v1"}

    def __init__(self, *args):
        super().__init__(*args)
        self.known, self.loaded = {}, 0.0           # {mmsi: vessel}

    async def poll(self):
        now = time.time()
        if now - self.loaded > 3 * 3600:            # names, types and destinations change slowly
            self.known, self.loaded = {v["mmsi"]: v for v in await self.get_json(f"{self.opt['url']}/vessels", timeout=120) if v.get("mmsi")}, now
        spots = {}
        for f in (await self.get_json(f"{self.opt['url']}/locations", params={"from": int((now - 1800) * 1000)}, timeout=120)).get("features", []):
            p, (lon, lat) = f.get("properties", {}), f["geometry"]["coordinates"][:2]
            sog, cog = p.get("sog") or 0, p.get("cog") or 0
            spots[f.get("mmsi") or p.get("mmsi")] = (round(lat, 3), round(lon, 3), sog if sog < 102 else 0, cog if cog < 360 else None, (p.get("timestampExternal") or now * 1000) / 1000)     # 102.3 and 360 mean "unknown"
        if not spots:
            raise ValueError("no ships in the answer")
        self._story_ships(spots, now)
        await self._traffic(spots, now)

    def _story_ships(self, spots, now):
        by_name = {v["name"].strip().upper(): m for m, v in self.known.items() if v.get("name")}
        for vehicle in self.wanted("ship")[:self.opt["most"]]:
            m = by_name.get(vehicle.split("|")[1])
            if m is None:
                self.track(vehicle, {})
                continue
            v, spot = self.known[m], spots.get(m)
            info = {"destination": (v.get("destination") or "").strip(), "mmsi": m, "imo": v.get("imo")} | ({"speed": spot[2], "heading": spot[3]} if spot else {})
            self.track(vehicle, info, *((spot[0], spot[1], spot[4]) if spot else ()))

    async def _traffic(self, spots, now):
        rows, count = [], dict.fromkeys(AREAS, 0)
        for m, (lat, lon, sog, cog, ts) in spots.items():
            v = self.known.get(m) or {}
            kind, name = sort(v.get("shipType")), (v.get("name") or "").strip()
            if kind == "navy" or MILITARY.search(name.upper()):
                self.track(f"mil|NAVY{m}", {"call": name or str(m), "role": "warship", "speed": sog, "heading": cog, "destination": (v.get("destination") or "").strip(), "mmsi": m, "area": "baltic"}, lat, lon, ts)
                continue
            if kind not in ("tanker", "cargo") or sog < 1.5:
                continue
            for key, (_, s, w, n, e, _) in AREAS.items():
                if s <= lat <= n and w <= lon <= e:
                    count[key] += 1
                    break
            rows.append([lat, lon, None if cog is None else round(cog), "t" if kind == "tanker" else "c", name, (v.get("destination") or "").strip()[:24], round(sog, 1)])
        self.note("live", {"name": "ships in the Baltic Sea", "ships": rows[:2500]}, now)
        for key, (name, s, w, n, e, countries) in AREAS.items():
            past = await self.history("own:ais", key)
            u = usual.usual(past, now, hourly=False)
            self.prices([("own:ais", key, now // 1800 * 1800, count[key], None, None)])
            level, way = usual.level(count[key], u["usual"], u["spread"], floor=6)
            normal = None if u["usual"] is None else round(u["usual"])
            self.gauge(key, "sea", name, count[key], min(level, 1) if way > 0 else level, way, normal, unit="freighters and tankers moving", title=f"{name}: {count[key]} freighters and tankers under way" + (f", usual are {normal}" if normal is not None else ""), certainty=85, country=countries.split()[0], lat=(s + n) / 2, lon=(w + e) / 2,
                       days=u["days"], need=u["need"], low=u["low"], high=u["high"], trend=[v for _, v in past[-47:]] + [count[key]], live=True, text="Fewer ships than usual: storm, ice, a closure or an incident." if way < 0 else "More ships than usual.", kind="measured", url="https://www.marinetraffic.com/en/ais/home/centerx:22/centery:59/zoom:6", valid=2 * 3600, extra={"countries": countries.split()})
