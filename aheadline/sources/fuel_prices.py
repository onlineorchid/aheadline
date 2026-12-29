"""Petrol and diesel at the pump in every EU country, weekly, from the European Commission's Oil Bulletin."""
import csv
import io
import time

from ..core import PollSource, parse_time


class FuelPrices(PollSource):
    kind = "data"
    defaults = {"interval": 43200, "url": "https://datahub.io/core/eu-fuel-prices/_r/-/data/fuel-prices.csv"}

    async def poll(self):
        text = (await self.get(self.opt["url"], timeout=120)).decode("utf-8-sig")
        rows, since = [], time.time() - 400 * 86400
        for r in csv.DictReader(io.StringIO(text)):
            ts, country = parse_time(r["date"]), r["country_code"].replace("UK", "GB")
            if ts < since or len(country) != 2 or country == "EU":
                continue
            for series in ("petrol", "diesel"):
                value = float(r[f"{series}_with_tax"] or 0)
                if value:
                    rows.append((series, country, ts, value / 1000 if value > 20 else value, None, None))
        if not rows:
            raise ValueError("no recent prices in the file")
        self.prices(rows)
