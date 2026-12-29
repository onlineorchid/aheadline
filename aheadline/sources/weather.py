"""Weather in 165 places against the usual for the season, rain of the last months, and storms to come (Open-Meteo, no key).

Free for private use up to 10,000 requests a day; long periods count as several. We use about half of that.
The usual values come from the eight years before, for exactly these weeks. They arrive bit by bit in the first hours.
"""
import asyncio
import json
import statistics
import time
from datetime import date, timedelta

from .. import analyse
from ..core import PollSource

BATCH, YEARS, BACK, AHEAD = 33, 8, 92, 10
MARKETS = {"Germany": ("DE",), "Central Europe": ("DE", "AT", "CH", "PL", "CZ", "NL", "BE", "DK"), "Southern Europe": ("IT", "ES", "PT", "GR"), "France": ("FR",), "Britain and Ireland": ("GB", "IE"), "United States": ("US",)}
DAILY = "temperature_2m_mean,temperature_2m_max,precipitation_sum,wind_gusts_10m_max"


def places():
    return json.loads((analyse.DATA / "weather_places.json").read_text(encoding="utf-8"))


def parts(rows):
    return [rows[n:n + BATCH] for n in range(0, len(rows), BATCH)]


def temperature(years, at):
    """(usual mean temperature, usual spread of three days) for the day with this number in the window."""
    three = [statistics.mean(v) for t in years for d in range(max(1, at - 7), min(len(t) - 1, at + 8)) if len(v := [x / 10 for x in t[d - 1:d + 2] if x is not None]) == 3]
    return (statistics.mean(three), statistics.pstdev(three)) if len(three) >= 30 else (None, None)


def rain(years, at, days):
    """The usual rain in the `days` before the day `at`, as the middle of all years."""
    sums = [sum(x or 0 for x in r[at - days:at]) for r in years if at - days >= 0 and len(r) >= at]
    return statistics.median(sums) if len(sums) >= 4 else None


def rain_level(got, normal, days):
    """Dry or wet compared with the usual. Where it hardly ever rains at this time of year, nothing is unusual."""
    if normal is None or normal < (30 if days <= 30 else 80):
        return (2 if got >= 6 * normal + 60 else 1 if got >= 4 * normal + 40 else 0, 1) if normal is not None else (0, 0)
    x = got / normal
    return (3 if x <= .15 else 2 if x <= .3 else 1 if x <= .5 else 0, -1) if x < 1 else (3 if x >= 4 else 2 if x >= 2.8 else 1 if x >= 2 else 0, 1)


class Weather(PollSource):
    kind = "data"
    defaults = {"interval": 1800, "refresh": 21600, "pause": 35, "url": "https://api.open-meteo.com/v1/forecast", "past_url": "https://archive-api.open-meteo.com/v1/archive"}

    def __init__(self, *args):
        super().__init__(*args)
        self.normal, self.asked, self.places, self.week = None, 0.0, places(), {}

    def _coats(self):
        """The week ahead against the season, averaged over a market: warm autumns leave coats in the shops, cold springs leave the summer clothes."""
        for name, ccs in MARKETS.items():
            rows = [x for x in self.week.values() if x[0] in ccs]
            if len(rows) < max(2, len({p[0] for p in self.places} & set(ccs)) * 0.7):
                continue
            value, usual = (statistics.mean(x[k] for x in rows) for k in (1, 2))
            gap, cold = value - usual, time.gmtime().tm_mon in (9, 10, 11, 12, 1, 2)
            level, way = sum(abs(gap) >= x for x in (2.5, 4, 6)), (gap > 0) - (gap < 0)
            warm = "Coats, boots and knitwear sell slower in such weeks, and discounts start earlier." if cold else "Light clothes, sandals and swimwear sell sooner in such weeks."
            cool = "Coats, boots and knitwear sell faster in such weeks." if cold else "Light clothes sell later, and jackets stay in the shops for longer."
            self.gauge(f"season {name}", "demand", f"Weather for the season's clothes, {name}", round(value, 1), level, way, round(usual, 1), tell=3, unit="°C, mean of the next 7 days", certainty=65, valid=14 * 3600, kind="estimated", country=ccs[0] if len(ccs) == 1 else None,
                       title=f"{name}: the week ahead is {abs(gap):.1f} degrees {'warmer' if way > 0 else 'colder'} than usual for the season", text=(warm if way > 0 else cool) if level else "As usual for the season, so the weather neither helps nor hurts what is in the shops.")

    async def poll(self):
        if self.normal is None:
            self.normal = {k: v for k, (_, v) in (await self.recall()).items() if k.startswith("usual ")}
        now = time.time()
        if now - self.asked >= self.opt["refresh"] - 60:
            for n, batch in enumerate(parts(self.places)):
                if n:
                    await asyncio.sleep(self.opt["pause"])
                self._read(n, batch, await self._ask(self.opt["url"], batch, daily=DAILY, current="temperature_2m,weather_code", past_days=BACK, forecast_days=7))
                self.ready.set()
            self.asked = now
            self._coats()
        await self._learn(date.today())

    async def _ask(self, url, batch, **params):
        data = await self.get_json(url, params={"latitude": ",".join(str(p[2]) for p in batch), "longitude": ",".join(str(p[3]) for p in batch), "timezone": "UTC", **params}, timeout=120)
        data = data if isinstance(data, list) else [data]
        if len(data) != len(batch) or "daily" not in data[0]:
            raise ValueError(str(data[0].get("reason") if isinstance(data[0], dict) else "unexpected answer")[:200])
        return data

    async def _learn(self, today):
        """Load the same weeks of earlier years, a few per round."""
        done = 0
        for back in range(1, YEARS + 1):
            for n, batch in enumerate(parts(self.places)):
                key = f"usual {n} {back}"
                old = self.normal.get(key)
                if old and (today - date.fromisoformat(old["start"])).days <= BACK + AHEAD - 3 or done >= 4:
                    continue
                await asyncio.sleep(self.opt["pause"])
                start = today - timedelta(days=BACK)
                then = start - timedelta(days=round(365.25 * back))
                data = await self._ask(self.opt["past_url"], batch, daily="temperature_2m_mean,precipitation_sum", start_date=then.isoformat(), end_date=(then + timedelta(days=BACK + AHEAD)).isoformat())
                self.normal[key] = {"name": "usual weather", "start": start.isoformat(), "t": [[None if x is None else round(x * 10) for x in d["daily"]["temperature_2m_mean"]] for d in data], "r": [[None if x is None else round(x) for x in d["daily"]["precipitation_sum"]] for d in data]}
                self.note(key, self.normal[key])
                done += 1

    def _read(self, n, batch, data):
        past = [self.normal[k] for back in range(1, YEARS + 1) if (k := f"usual {n} {back}") in self.normal]
        for i, ((cc, name, lat, lon), d) in enumerate(zip(batch, data)):
            days, mean, top, wet, gust = (d["daily"][k] for k in ("time", "temperature_2m_mean", "temperature_2m_max", "precipitation_sum", "wind_gusts_10m_max"))
            today = date.today().isoformat()
            at = days.index(today) if today in days else BACK
            base = {"country": cc, "lat": lat, "lon": lon, "url": f"https://www.windy.com/{lat}/{lon}?{lat},{lon},6", "valid": 14 * 3600}
            offset = lambda p: (date.fromisoformat(days[at]) - date.fromisoformat(p["start"])).days
            here = [x for x in mean[max(0, at - 1):at + 2] if x is not None]
            if here:
                value = statistics.mean(here)
                fits = [p for p in past if 8 <= offset(p) < BACK + AHEAD]
                usual, spread = temperature([p["t"][i] for p in fits], offset(fits[0])) if len(fits) >= 4 else (None, None)
                gap = value - usual if usual is not None else 0
                times = abs(gap) / max(spread or 0, 1.2)
                level = 3 if times >= 3 and abs(gap) >= 11 else 2 if times >= 2.4 and abs(gap) >= 8 else 1 if times >= 1.8 and abs(gap) >= 5 else 0
                way = (gap > 0) - (gap < 0)
                self.gauge(f"temp {name}", "weather", name, round(value, 1), level, way, None if usual is None else round(usual, 1), tell=3, unit="°C", title=f"{name}: {abs(gap):.0f} degrees {'warmer' if way > 0 else 'colder'} than usual" if usual is not None else f"{name}: {value:.0f} °C",
                           certainty=85, now=(d.get("current") or {}).get("temperature_2m"), sky=(d.get("current") or {}).get("weather_code"), trend=mean[max(0, at - 30):at + 7], ahead=min(6, len(mean) - at - 1), days=len(fits), need=4,
                           text=("Unusual warmth: more electricity for cooling, stress for fields, less demand for warm clothes." if way > 0 else "Unusual cold: more gas and electricity for heating, risk for fields and traffic."), kind="derived", **base)
                ahead = [x for x in mean[at:at + 7] if x is not None]
                if usual is not None and len(ahead) >= 5 and (then := temperature([p["t"][i] for p in fits], offset(fits[0]) + 3)[0]) is not None:
                    self.week[name] = (cc, statistics.mean(ahead), then)
            got30, got90 = sum(x or 0 for x in wet[max(0, at - 30):at]), sum(x or 0 for x in wet[max(0, at - 90):at])
            fits = [p for p in past if offset(p) >= 90]
            n30, n90 = (rain([p["r"][i] for p in fits], offset(fits[0]), 30), rain([p["r"][i] for p in fits], offset(fits[0]), 90)) if len(fits) >= 4 else (None, None)
            (l30, w30), (l90, w90) = rain_level(got30, n30, 30), rain_level(got90, n90, 90)
            long = l90 >= l30
            level, way = (l90, w90) if long else (l30, w30)
            got, usual, span = (got90, n90, "90") if long else (got30, n30, "30")
            self.gauge(f"rain {name}", "rain", name, round(got), level, way, None if usual is None else round(usual), tell=3, unit=f"mm in {span} days", title=f"{name}: {got:.0f} mm of rain in {span} days" + (f", usual are {usual:.0f}" if usual is not None else ""),
                       certainty=75, short=[round(got30), None if n30 is None else round(n30)], trend=[round(sum(x or 0 for x in wet[k:k + 7])) for k in range(max(0, at - 84), at, 7)], days=len(fits), need=4,
                       text="Too little rain for months: less drinking water, water power and harvest, low rivers." if way < 0 else "Much more rain than usual: floods, landslides and damage to fields are possible.", kind="derived", **base)
            # What the forecast model expects for the next four days.
            storm, pour = max((g or 0 for g in gust[at:at + 4]), default=0), max((r or 0 for r in wet[at:at + 4]), default=0)
            level = max(3 if storm >= 130 else 2 if storm >= 105 else 1 if storm >= 88 else 0, 3 if pour >= 180 else 2 if pour >= 110 else 1 if pour >= 70 else 0)
            if level:
                what = f"gusts up to {storm:.0f} km/h" if storm >= 88 else f"{pour:.0f} mm of rain in one day"
                self.gauge(f"storm {name}", "storm", name, round(storm if storm >= 88 else pour), level, 1, None, unit="km/h" if storm >= 88 else "mm a day", title=f"{name}: {what} expected in the next days", certainty=65, text="Flights, ports, railways and power lines may be affected.", kind="forecast", theme=None, **base)
