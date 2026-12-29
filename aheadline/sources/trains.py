"""How punctual the trains are right now, in countries whose railways publish it freely in the common format GTFS-RT. No keys.

What counts is the share of trains at least ten minutes late or cancelled, compared with the same hour of the past weeks.
Germany's railway publishes nothing of the kind without a key.
"""
import time

from .. import usual
from ..core import PollSource

FEEDS = {       # country: (name, address, page, latitude, longitude)
    "NL": ("Dutch railways", "https://gtfs.openov.nl/gtfs-rt/trainUpdates.pb", "https://www.ns.nl/en/travel-information/current-situation-on-the-tracks", 52.09, 5.11),
    "FR": ("French railways", "https://proxy.transport.data.gouv.fr/resource/sncf-gtfs-rt-trip-updates", "https://www.sncf-voyageurs.com/en/", 48.88, 2.36),
    "ES": ("Spanish long-distance trains", "https://gtfsrt.renfe.com/trip_updates_LD.pb", "https://www.renfe.com/es/en", 40.41, -3.69),
    "FI": ("Finnish railways", "https://rata.digitraffic.fi/api/v1/trains/gtfs-rt-updates", "https://www.vr.fi/en", 60.17, 24.94),
    "PL": ("Polish railways", "https://gtfs.kasznia.net/rt/polish-trains.pb", "https://portalpasazera.pl/en", 52.23, 21.0),
    "BG": ("Bulgarian railways", "https://gtfs.livetransport.eu/gtfs-rt/bdz.pb", "https://www.bdz.bg/en", 42.71, 23.32)}
LATE = 600


def varint(b, i):
    n = shift = 0
    while True:
        x = b[i]
        i += 1
        n |= (x & 127) << shift
        if x < 128:
            return n, i
        shift += 7
        if shift > 70:
            raise ValueError("not a GTFS-RT file")


def fields(b, i, end):
    """The fields of one protobuf message as (number, value); value is an int or the (start, end) of a nested part."""
    while i < end:
        tag, i = varint(b, i)
        kind = tag & 7
        if kind == 0:
            v, i = varint(b, i)
        elif kind == 2:
            n, i = varint(b, i)
            v, i = (i, i + n), i + n
        elif kind == 5:
            v, i = None, i + 4
        elif kind == 1:
            v, i = None, i + 8
        else:
            raise ValueError("not a GTFS-RT file")
        if i > end:
            raise ValueError("the file is cut off")
        yield tag >> 3, v


def signed(n):
    return n - (1 << 64) if n >> 63 else n


def trips(b, now):
    """(delay in seconds or None, cancelled?) for each train in the file."""
    for number, v in fields(b, 0, len(b)):
        if number != 2 or not isinstance(v, tuple):
            continue
        for n, part in fields(b, *v):
            if n != 3 or not isinstance(part, tuple):
                continue
            delay, cancelled, ahead, last = None, False, None, None
            for k, x in fields(b, *part):
                if k == 1 and isinstance(x, tuple):
                    cancelled = any(f == 4 and y in (3, 7) for f, y in fields(b, *x))
                elif k == 5 and isinstance(x, int):
                    delay = signed(x)
                elif k == 2 and isinstance(x, tuple):
                    for f, y in fields(b, *x):
                        if f in (2, 3) and isinstance(y, tuple):
                            event = {g: signed(z) for g, z in fields(b, *y) if isinstance(z, int)}
                            if 1 in event:
                                last = event[1]
                                if ahead is None and event.get(2, 0) >= now:
                                    ahead = event[1]            # the next stop says how late the train is now
            yield (delay if delay is not None else ahead if ahead is not None else last), cancelled


class Trains(PollSource):
    kind = "data"
    defaults = {"interval": 900, "countries": list(FEEDS), "urls": {}}

    async def poll(self):
        now, bad = time.time(), 0
        for cc in self.opt["countries"]:
            name, url, page, lat, lon = FEEDS[cc]
            try:
                found = list(trips(await self.get(self.opt["urls"].get(cc, url), timeout=90), now))
                known = [(d, c) for d, c in found if d is not None or c]
                if len(known) < 15:
                    raise ValueError(f"only {len(known)} trains in the answer")
            except Exception as e:
                self.problems[name] = f"{type(e).__name__}: {e}"[:200]
                bad += 1
                continue
            self.problems.pop(name, None)
            self.parts.ok(name)
            late, gone = sum(d is not None and d >= LATE and not c for d, c in known), sum(c for _, c in known)
            value = 100 * (late + gone) / len(known)
            u = usual.usual(await self.history("own:trains", cc), now)
            self.prices([("own:trains", cc, now // 3600 * 3600, round(value, 2), None, None)])
            level, way = usual.level(value, u["usual"], u["spread"], floor=6)
            level = 0 if way < 0 else level
            normal = None if u["usual"] is None else round(u["usual"], 1)
            self.gauge(cc, "rail", name, round(value, 1), level, way, normal, unit="% late or cancelled", title=f"{name}: {value:.0f}% of trains late or cancelled" + (f", usual are {normal:.0f}%" if normal is not None else ""), certainty=85, country=cc, lat=lat, lon=lon,
                       text=f"{late} of {len(known)} trains are at least ten minutes late, {gone} are cancelled.", kind="measured", url=page, valid=5400, days=u["days"], need=u["need"], theme=None)
            self.ready.set()
        if bad == len(self.opt["countries"]):
            raise RuntimeError("; ".join(self.problems.values())[:300])
