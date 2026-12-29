"""Wholesale electricity prices per country for today and tomorrow, from Energy-Charts (Fraunhofer ISE)."""
import asyncio
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import aiohttp

from ..core import PollSource, parse_time

ZONES = {"DE": ["DE-LU"], "AT": ["AT"], "BE": ["BE"], "BG": ["BG"], "CH": ["CH"], "CZ": ["CZ"], "DK": ["DK1", "DK2"], "EE": ["EE"],
         "ES": ["ES"], "FI": ["FI"], "FR": ["FR"], "GR": ["GR"], "HR": ["HR"], "HU": ["HU"], "IE": ["IE(SEM)"],
         "IT": ["IT-North", "IT-Centre-South", "IT-South"], "LT": ["LT"], "LV": ["LV"], "ME": ["ME"], "NL": ["NL"],
         "NO": ["NO1", "NO2", "NO3", "NO4", "NO5"], "PL": ["PL"], "PT": ["PT"], "RO": ["RO"], "RS": ["RS"],
         "SE": ["SE1", "SE2", "SE3", "SE4"], "SI": ["SI"], "SK": ["SK"], "UA": ["UA-IPS"]}


class PowerPrices(PollSource):
    kind = "data"
    # The service allows 2 requests a minute, so one round through all countries takes about 20 minutes.
    defaults = {"interval": 21600, "pause": 31, "history_days": 30, "url": "https://api.energy-charts.info/v2/price"}

    first = True

    async def poll(self):
        today = (datetime.now(timezone.utc) + timedelta(hours=1)).date()        # the day of the exchange
        since = today - timedelta(days=self.opt["history_days"] if self.first else 1)
        for country, zones in ZONES.items():
            days = defaultdict(list)
            for zone in zones:
                try:
                    data = await self._zone(zone, since, today + timedelta(days=1))
                    self.problems.pop(zone, None)
                except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as e:
                    self.problems[zone] = f"{type(e).__name__}: {e}"
                    data = {}
                for day, values in data.items():
                    days[day] += values
                await asyncio.sleep(self.opt["pause"])
            self.prices(("power_spot", country, parse_time(day), sum(v) / len(v), min(v), max(v)) for day, v in days.items() if len(v) >= 20)
            if days:
                self.ready.set()
        if len(self.problems) >= 35:
            raise RuntimeError(f"no zone answers, e.g. {next(iter(self.problems.items()))}")
        self.first = False

    async def _zone(self, zone, start, end):
        data = await self.get_json(self.opt["url"], params={"bzn": zone, "start": str(start), "end": str(end)})
        days = defaultdict(list)
        if "price" in data:                         # the older version of the interface
            data["data"] = [{"timestamp": t, "values": {"": p}} for t, p in zip(data["unix_seconds"], data["price"])]
        for row in data["data"]:
            value = next(iter(row["values"].values()), None)
            if value is not None:
                stamp = row["timestamp"]
                if not isinstance(stamp, str):          # unix seconds: the day in central Europe
                    stamp = time.strftime("%Y-%m-%d", time.gmtime(stamp + 3600))
                days[stamp[:10]].append(float(value))
        return days
