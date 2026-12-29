"""How much air traffic there is in 31 areas compared with the usual, and how many planes report poor GPS (adsb.fi, no key).

An empty sky over a busy area is often the first sign of a closed airspace. Many planes that lose their GPS
position at the same time show that somebody jams it.
"""
import asyncio
import time

import aiohttp

from .. import planes, usual
from ..core import PollSource

# key: (name, latitude, longitude, countries). Each area is a circle of 460 km, chosen where volunteers receive well.
AREAS = {
    "uk": ("British Isles", 53.0, -2.0, "GB IE"), "germany": ("Germany and neighbours", 50.5, 9.5, "DE BE NL LU CH"), "iberia": ("Spain and Portugal", 40.4, -3.7, "ES PT"), "italy": ("Italy", 42.3, 12.6, "IT"), "poland": ("Poland and Kaliningrad", 53.8, 20.5, "PL LT RU"),
    "finland": ("Gulf of Finland", 60.0, 25.0, "FI EE LV RU"), "romania": ("Romania and Bulgaria", 44.6, 25.5, "RO BG MD"), "turkey": ("Western Turkey", 40.2, 29.5, "TR"), "levant": ("Israel, Lebanon and Cyprus", 33.3, 34.3, "IL LB CY SY JO"), "iraq": ("Iraq", 33.0, 44.2, "IQ KW"),
    "gulf": ("Persian Gulf", 25.8, 52.5, "AE QA BH IR"), "saudi": ("Western Saudi Arabia", 23.5, 40.5, "SA"), "egypt": ("Egypt", 28.8, 31.8, "EG"), "delhi": ("Northern India and Pakistan", 29.8, 75.5, "IN PK"), "mumbai": ("Western India", 19.1, 73.5, "IN"),
    "bangkok": ("Thailand", 13.8, 100.6, "TH KH"), "singapore": ("Singapore and Malacca", 1.6, 103.6, "SG MY ID"), "hongkong": ("Hong Kong and Pearl River", 22.6, 113.9, "HK CN"), "taiwan": ("Taiwan", 24.2, 120.9, "TW"), "shanghai": ("Shanghai", 31.2, 121.0, "CN"),
    "korea": ("Korea", 37.0, 127.2, "KR KP"), "tokyo": ("Tokyo", 35.6, 139.6, "JP"), "moscow": ("Moscow", 55.7, 37.6, "RU"), "southafrica": ("Johannesburg", -26.2, 28.2, "ZA"), "cuba": ("Cuba and Florida Strait", 22.6, -81.5, "CU BS"), "venezuela": ("Venezuela and southern Caribbean", 10.8, -67.5, "VE CW TT"),
    "mexico": ("Mexico City", 19.4, -99.1, "MX"), "newyork": ("New York and US north-east", 40.8, -74.5, "US"), "california": ("Southern California", 34.0, -118.0, "US"), "saopaulo": ("São Paulo and Rio", -23.2, -45.4, "BR"), "sydney": ("Sydney", -33.9, 151.0, "AU")}
SHUT = "Airlines avoid the area, or it is closed. That happens before attacks, in heavy weather and when air traffic control fails."
JAM = "Many planes lose their GPS position there at the same time. That is typical of jamming. Ships, drones and phones are affected too."


def count(found):
    """(planes in the air, share of them without a usable GPS position)."""
    up = [a for a in found if a.get("lat") is not None and not planes.grounded(a) and float(a.get("seen_pos") or 0) < 120]
    known = [a for a in up if isinstance(a.get("nac_p"), (int, float)) and (planes.height(a) or 0) not in ("ground",) and (planes.height(a) or 0) > 5000]
    return len(up), round(sum(a["nac_p"] < 5 for a in known) / len(known), 3) if len(known) >= 20 else None


class Airspace(PollSource):
    kind = "data"
    defaults = {"interval": 1800, "pause": 4, "areas": [], "base": ""}

    async def poll(self):
        failed = 0
        for key, (name, lat, lon, countries) in AREAS.items():
            if self.opt["areas"] and key not in self.opt["areas"]:
                continue
            try:
                found = await planes.ask(self, f"v3/lat/{lat}/lon/{lon}/dist/250")
                await self._one(key, name, lat, lon, countries, *count(found))
                self.problems.pop(name, None)
                self.ready.set()
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError) as e:
                self.problems[name] = f"{type(e).__name__}: {e}"[:200]
                failed += 1
                if failed >= 4 and not self.ready.is_set() or failed >= 8:
                    raise
            await asyncio.sleep(self.opt["pause"])

    async def _one(self, key, name, lat, lon, countries, flying, blind):
        now = time.time()
        slot, base = now // 1800 * 1800, {"country": countries.split()[0], "lat": lat, "lon": lon, "kind": "measured", "url": f"https://globe.adsb.fi/?lat={lat}&lon={lon}&zoom=6", "valid": 2 * 3600, "extra": {"countries": countries.split()}}
        past = await self.history("own:air", key)
        u = usual.usual(past, now)
        self.prices([("own:air", key, slot, flying, None, None)])
        level, way = usual.level(flying, u["usual"], u["spread"], floor=6)
        if way > 0:
            level = min(level, 1)                   # more traffic than usual is rarely news; often another area is being avoided
        normal = None if u["usual"] is None else round(u["usual"])
        self.gauge(f"air {key}", "air", name, flying, level, way, normal, unit="planes", title=f"{name}: {flying} planes in the air" + (f", usual at this hour are {normal}" if normal is not None else ""), certainty=80,
                   days=u["days"], need=u["need"], low=u["low"], high=u["high"], trend=[v for _, v in past[-47:]] + [flying], text=SHUT if way < 0 else "More planes than usual, perhaps because they avoid another area.", theme="Air safety and disruption", **base)
        if blind is None:
            return
        percent, past = round(100 * blind), await self.history("own:gps", key)
        u = usual.usual(past, now, hourly=False)
        self.prices([("own:gps", key, slot, percent, None, None)])
        level, way = usual.level(percent, u["usual"], u["spread"], floor=6)
        level = 0 if way < 0 or percent < 10 else level
        normal = None if u["usual"] is None else round(u["usual"])
        self.gauge(f"gps {key}", "gps", name, percent, max(level, int(percent >= 25)), way, normal, unit="%", title=f"{name}: {percent}% of planes report poor GPS" + (f", usual are {normal}%" if normal is not None else ""), certainty=75,
                   days=u["days"], need=u["need"], low=u["low"], high=u["high"], trend=[v for _, v in past[-47:]] + [percent], text=JAM, theme=None, **base)
