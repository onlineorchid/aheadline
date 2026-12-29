"""Military aircraft that transmit their position, worldwide, and whether a region sees more of them than usual (adsb.fi, no key)."""
import time
from collections import defaultdict

from .. import planes, usual
from ..core import PollSource

# key: (name, south, west, north, east, countries). One aircraft counts in the first area that fits.
AREAS = {
    "baltic": ("Baltic Sea", 53.0, 9.5, 66.0, 30.5, "SE FI EE LV LT PL DE DK"), "blacksea": ("Black Sea and Ukraine's borders", 40.5, 19.5, 53.0, 42.0, "RO BG UA RU TR MD"), "north": ("Norwegian and Barents Sea", 66.0, -12.0, 82.0, 45.0, "NO RU IS"),
    "northsea": ("North Sea and British Isles", 49.0, -12.0, 62.0, 9.5, "GB NL BE FR DE IE"), "westmed": ("Western Mediterranean", 35.0, -7.0, 45.0, 11.0, "ES FR IT DZ MA"), "centralmed": ("Central Mediterranean", 30.0, 11.0, 42.0, 23.0, "IT GR LY MT TN AL"),
    "eastmed": ("Eastern Mediterranean and Levant", 29.0, 23.0, 40.5, 40.5, "CY IL LB SY JO EG GR TR"), "redsea": ("Red Sea and Gulf of Aden", 9.0, 32.0, 29.0, 47.5, "SA YE DJ ER SD EG"), "gulf": ("Persian Gulf and Iran's borders", 22.0, 40.5, 40.0, 62.0, "IR IQ KW SA BH QA AE OM"),
    "arabian": ("Arabian Sea", 5.0, 47.5, 25.0, 68.0, "OM PK YE SO"), "southasia": ("India and Pakistan", 5.0, 62.0, 37.0, 92.0, "IN PK BD LK"), "taiwan": ("Taiwan Strait", 20.5, 116.0, 27.5, 124.5, "TW CN"), "southchina": ("South China Sea", 1.0, 103.0, 20.5, 121.5, "CN PH VN MY"),
    "eastchina": ("Japan and Korea", 24.5, 121.5, 46.0, 148.0, "JP KR KP CN"), "philippine": ("Philippine Sea and Guam", 5.0, 121.5, 24.5, 152.0, "PH GU TW"), "caribbean": ("Caribbean and Cuba", 9.0, -88.0, 25.5, -59.0, "CU HT DO JM VE PR CO"),
    "alaska": ("Alaska and Bering Sea", 50.0, 160.0, 75.0, -130.0, "US RU"), "greenland": ("Greenland and Iceland", 58.0, -60.0, 84.0, -12.0, "GL IS CA"), "westafrica": ("West Africa and Sahel", 3.0, -18.0, 25.0, 25.0, "ML NE NG BF TD GH"), "eastafrica": ("Horn of Africa", -5.0, 32.0, 12.0, 52.0, "SO ET KE DJ")}


def area(lat, lon):
    for key, (_, s, w, n, e, _) in AREAS.items():
        if s <= lat <= n and (w <= lon <= e if w <= e else lon >= w or lon <= e):
            return key
    return None


class MilitaryFlights(PollSource):
    kind = "data"
    defaults = {"interval": 300, "base": ""}

    def __init__(self, *args):
        super().__init__(*args)
        self.seen, self.saved = defaultdict(dict), 0.0      # {area: {address: when seen last}}

    async def poll(self):
        now, found = time.time(), await planes.ask(self, "v2/mil")
        if not found:
            raise ValueError("no aircraft in the answer")
        for a in found:
            lat, lon = a.get("lat"), a.get("lon")
            if lat is None or planes.grounded(a) or float(a.get("seen_pos") or 0) > 300:
                continue
            where, role = area(lat, lon), planes.role(a.get("t"))
            if not where or role == "other":        # helicopters and trainers over their own bases say little
                continue
            if role in planes.SPECIAL:
                self.seen[where][a["hex"]] = now
            self.track(f"mil|{a['hex'].upper()}", {**planes.spot(a), "call": planes.call(a), "role": role, "from": planes.nation(a["hex"]), "area": where, "squawk": a.get("squawk")}, lat, lon, now - float(a.get("seen_pos") or 0))
        if now - self.saved >= 1700:
            self.saved = now
            await self._compare(now)

    async def _compare(self, now):
        """How many tankers, radar, reconnaissance and bomber planes were there in the last three hours, against the usual."""
        for key, (name, s, w, n, e, countries) in AREAS.items():
            self.seen[key] = {h: ts for h, ts in self.seen[key].items() if now - ts < 3 * 3600}
            value, series = len(self.seen[key]), "own:military"
            past = await self.history(series, key)
            u = usual.usual(past, now)
            self.prices([(series, key, now // 1800 * 1800, value, None, None)])
            level, way = usual.level(value, u["usual"], u["spread"], floor=1.5)
            level = 0 if way < 0 or value < 4 else level           # fewer than usual says nothing: they can switch it off
            normal = None if u["usual"] is None else round(u["usual"], 1)
            east = e if w <= e else e + 360
            self.gauge(key, "military", name, value, level, way, normal, unit="planes", title=f"{name}: {value} military tankers, radar and reconnaissance planes in 3 hours" + (f", usual are {normal:g}" if normal is not None else ""),
                       certainty=80, days=u["days"], need=u["need"], low=u["low"], high=u["high"], trend=[v for _, v in past[-47:]] + [value], country=countries.split()[0], lat=round((s + n) / 2, 1), lon=round((((w + east) / 2) + 540) % 360 - 180, 1),
                       text="Refuelling and reconnaissance planes gather before and during operations, and in exercises. Only those that transmit their position are counted.", theme="Defence", kind="measured", url="https://adsb.fi/", valid=2 * 3600, extra={"countries": countries.split()})
