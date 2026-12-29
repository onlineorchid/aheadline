"""Rain, storms, heat and smog where your own places are, for the coming days (Open-Meteo, no key).

Asks only if you have added places in the page, see plants.py. Free for private use up to 10,000 requests a day; one region is one
request, so 270 regions take about 2,200 a day. What is dangerous is decided in plants.py, from the limits of weather services.
"""
import asyncio
import math
import statistics
import time

from ..core import PollSource

BATCH, MOST = 50, 400
DAILY = {"rain": "precipitation_sum", "hot": "temperature_2m_max", "gust": "wind_gusts_10m_max"}


def wet_bulb(t, rh):
    """How warm a wet cloth stays in the wind, which is how well sweat can cool. From temperature and humidity (Stull 2011)."""
    rh = min(99, max(5, rh))
    return t * math.atan(0.151977 * math.sqrt(rh + 8.313659)) + math.atan(t + rh) - math.atan(rh - 1.676331) + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh) - 4.686035


def days(data):
    """The answer for one region as [{d, rain, hot, wet, gust}, ...]. wet: the highest wet-bulb temperature of the day."""
    d, h, wet = data["daily"], data.get("hourly") or {}, {}
    for at, t, rh in zip(h.get("time") or (), h.get("temperature_2m") or (), h.get("relative_humidity_2m") or ()):
        if t is not None and rh is not None and t > 15:
            wet[at[:10]] = max(wet.get(at[:10], -99), wet_bulb(t, rh))
    return [{"d": day, "wet": round(wet[day], 1) if day in wet else None, **{k: round(v, 1) if (v := (d.get(name) or [None] * 99)[n]) is not None else None for k, name in DAILY.items()}} for n, day in enumerate(d["time"])]


def air(data, now):
    """Mean fine dust of the last 24 hours, of the 24 hours after that, and the usual value of the month if the answer goes back that far."""
    h = data["hourly"]
    rows = [(n - round((now - data["_start"]) / 3600), v) for n, v in enumerate(h["pm2_5"]) if v is not None]
    mean = lambda a, b: round(statistics.mean(v), 1) if len(v := [x for n, x in rows if a <= n < b]) >= 12 else None
    past = [m for d in range(2, 31) if (m := mean(-24 * d, -24 * (d - 1))) is not None]
    return {"now": mean(-24, 0), "next": mean(0, 24), **({"usual": round(statistics.median(past), 1)} if len(past) >= 14 else {})}


class OwnRegions(PollSource):
    kind = "data"
    defaults = {"interval": 60, "refresh": 21600, "pause": 20, "url": "https://api.open-meteo.com/v1/forecast", "air_url": "https://air-quality-api.open-meteo.com/v1/air-quality"}

    def __init__(self, *args):
        super().__init__(*args)
        self.asked, self.known, self.kept = {}, None, None

    async def poll(self):
        regions = (await self.regions())[:MOST]
        if self.kept is None:
            self.kept = {k: v for k, (_, v) in (await self.recall()).items()}
            self.asked = {k: v["at"] for k, v in self.kept.items() if "at" in v}         # after a restart, what is fresh stays
        now = time.time()
        due = [r for r in regions if now - self.asked.get(r["id"], 0) >= self.opt["refresh"]]
        for n in range(0, len(due), BATCH):
            if n:
                await asyncio.sleep(self.opt["pause"])
            await self._batch(due[n:n + BATCH])
            self.ready.set()

    async def _ask(self, url, batch, **params):
        data = await self.get_json(url, params={"latitude": ",".join(f"{r['lat']:.2f}" for r in batch), "longitude": ",".join(f"{r['lon']:.2f}" for r in batch), "timezone": "UTC", **params}, timeout=120)
        data = data if isinstance(data, list) else [data]
        if len(data) != len(batch):
            raise ValueError(str(data[0].get("reason") if isinstance(data[0], dict) else "unexpected answer")[:200])
        return data

    async def _batch(self, batch):
        now = time.time()
        new = [r for r in batch if now - self.kept.get(r["id"], {}).get("month_at", 0) > 7 * 86400]     # once a week the last month too, to know what is usual
        back = 30 if len(new) > len(batch) / 2 else 1
        found = await self._ask(self.opt["url"], batch, daily=",".join(DAILY.values()), hourly="temperature_2m,relative_humidity_2m", past_days=back, forecast_days=5)
        dust = []
        try:
            dust = await self._ask(self.opt["air_url"], batch, hourly="pm2_5", past_days=back, forecast_days=2)
            self.problems.pop("Air", None)
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError) as e:
            self.problems["Air"] = f"{type(e).__name__}: {e}"[:200]
        start = (int(now // 86400) - back) * 86400
        for n, r in enumerate(batch):
            old, rows = self.kept.get(r["id"], {}), days(found[n])
            note = {"at": now, "name": r["name"], "days": rows[-6:], "today": max(0, len(rows[-6:]) - 5), "wet_days": old.get("wet_days"), "month_at": old.get("month_at", 0), "air": old.get("air", {})}
            if back == 30:
                past = sorted(d["rain"] or 0 for d in rows[:-5])
                note |= {"wet_days": past[int(len(past) * 0.9)] if len(past) >= 14 else None, "month_at": now}
            if dust:
                note["air"] = {"usual": old.get("air", {}).get("usual"), **air({**dust[n], "_start": start}, now)}
            self.kept[r["id"]], self.asked[r["id"]] = note, now
            self.note(r["id"], note, now)
