"""Heat that satellites see at your own places: fires, but also burning fields, waste and flares (NASA FIRMS, no key).

The files hold every hot spot of the last 24 hours, some hours after a satellite of the NOAA passed over. They are read region by
region, and only what lies within a few hundred metres of one of your places is kept. It is a hint, not a report of a fire: the
label says "estimated", and a place where it is hot every few days, such as a furnace, is left out.
"""
import calendar
import csv
import io
import math
import time
from collections import defaultdict

from ..core import PollSource
from ..hands import turn
from ..planes import km

# The files cover rectangles. A country is looked up in every file that may contain it.
FILES = {"South_Asia": "BD IN LK PK NP MM TH LA VN KH CN BT AF UZ TJ KG", "SouthEast_Asia": "TH LA VN KH MM MY ID PH SG CN TW HK MO BN TL KR JP", "Russia_Asia": "CN KR JP RU KZ KG UZ TM MN GE AM AZ TR KP", "Europe": "PT ES IT FR DE GB IE NL BE LU CH AT CZ SK PL HU RO BG RS HR SI BA MK AL GR MD UA LT LV EE SE NO FI DK MT CY TR ME XK BY",
         "Northern_and_Central_Africa": "TN MA EG DZ LY ET KE GH NG SN CI CM UG RW SD TR JO IL LB SY IQ SA AE QA KW BH OM YE CY", "Southern_Africa": "MG MU ZA LS SZ MZ TZ ZM ZW BW NA AO MW", "South_America": "BR PE CO EC BO PY UY AR CL VE GY SR",
         "Central_America": "GT HN SV NI CR PA MX HT DO CU JM PR", "USA_contiguous_and_Hawaii": "US MX CA", "Canada": "CA", "Australia_NewZealand": "AU NZ"}
NEAR = 0.6              # km. A pixel is 375 m wide
OFTEN = 3               # seen on so many earlier days of a month: it belongs to the place


def digest(body, places):
    """The hot spots at these places: [[number of the place, metres, megawatts, unix time, confidence], ...]."""
    cells = defaultdict(list)
    for n, (lat, lon) in enumerate(places):
        cells[math.floor(lat * 50), math.floor(lon * 50)].append((n, lat, lon))
    out = []
    table = csv.reader(io.StringIO(body.decode("utf-8", "replace")))
    head = [c.strip() for c in next(table, [])]
    if "latitude" not in head or "frp" not in head:
        raise ValueError("this is not a list of hot spots")
    y, x, frp, day, hour, sure = (head.index(k) for k in ("latitude", "longitude", "frp", "acq_date", "acq_time", "confidence"))
    for r in table:
        try:
            lat, lon = float(r[y]), float(r[x])
        except (ValueError, IndexError):
            continue
        a, b = math.floor(lat * 50), math.floor(lon * 50)
        for i in (a - 1, a, a + 1):
            for j in (b - 1, b, b + 1):
                for n, p, q in cells.get((i, j), ()):
                    if (d := km(lat, lon, p, q)) <= NEAR and r[sure] not in ("l", "low"):
                        t = r[hour].zfill(4)
                        out.append([n, round(d * 1000), float(r[frp] or 0), _time(r[day], t), r[sure]])
    return out


def _time(day, hour):
    return calendar.timegm(time.strptime(f"{day} {hour}", "%Y-%m-%d %H%M"))


def judge(rows):
    """1 to 3 from the heat of all pixels at one place. Burning fields give a few megawatts, a burning hall tens."""
    total = sum(r[2] for r in rows)
    return 3 if total >= 60 else 2 if total >= 20 or len(rows) >= 3 and total >= 12 else 1


class HeatSpots(PollSource):
    kind = "data"
    defaults = {"interval": 300, "refresh": 14400, "url": "https://firms.modaps.eosdis.nasa.gov/data/active_fire", "satellites": {"noaa-20-viirs-c2": "J1_VIIRS_C2", "noaa-21-viirs-c2": "J2_VIIRS_C2"}}

    def __init__(self, *args):
        super().__init__(*args)
        self.asked = 0, 0                           # when, and for how many places

    async def poll(self):
        places = await self.places()
        if not places or self.asked[1] == len(places) and time.time() - self.asked[0] < self.opt["refresh"]:
            return
        self.asked = time.time(), len(places)
        lands, now, found, good = {p[2] for p in places}, time.time(), defaultdict(list), 0
        files = [f for f, ccs in FILES.items() if lands & set(ccs.split())]
        for f in files:
            for folder, name in self.opt["satellites"].items():
                part = f"{f.replace('_', ' ')}, {folder[:7].upper()}"
                try:
                    text = await self.get(f"{self.opt['url']}/{folder}/csv/{name}_{f}_24h.csv", timeout=180)
                    for n, m, mw, ts, sure in await turn("spots", text, places=[[p[3], p[4]] for p in places]):
                        if (m, mw, ts, sure) not in found[n]:          # neighbouring files overlap
                            found[n].append((m, mw, ts, sure))
                    self.problems.pop(part, None)
                    good += 1
                    self.ready.set()
                except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError) as e:
                    self.problems[part] = f"{type(e).__name__}: {e}"[:200]
        if not good:
            raise RuntimeError("none of the files could be read")
        kept = {k: v for k, (_, v) in (await self.recall()).items()}
        seen, regions, today = kept.get("seen", {"name": "days with heat", "days": {}}), defaultdict(list), int(now // 86400)
        for n, rows in found.items():
            i, name, *_, region = places[n]
            before = [d for d in seen["days"].get(i, []) if today - 31 <= d < today - 1]
            seen["days"][i] = sorted({*before, *(int(r[2] // 86400) for r in rows)})[-31:]
            if len(before) < OFTEN:
                regions[region].append({"id": i[6:], "name": name, "m": min(r[0] for r in rows), "mw": round(sum(r[1] for r in rows), 1), "ts": max(r[2] for r in rows), "level": judge([(0, *r) for r in rows])})
        seen["days"] = {i: d for i, d in seen["days"].items() if d and d[-1] >= today - 31}
        self.note("seen", seen, now)
        for region in {*regions, *(k for k, v in kept.items() if v.get("spots"))}:
            self.note(region, {"at": now, "spots": regions.get(region, [])}, now)
