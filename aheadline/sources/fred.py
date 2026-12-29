"""World market prices for oil and gas, and US fuel and household energy, from FRED (St. Louis Fed)."""
import asyncio
import time

import aiohttp

from .. import facts
from ..core import PollSource, parse_time

MMBTU, THERM, GALLON = 0.293071, 29.3001, 3.785412      # in MWh, kWh and litres
SERIES = {                                              # id: (series, country, factor from the original unit, in dollars?)
    "DCOILBRENTEU": ("brent", "", 1, False), "DCOILWTICO": ("wti", "", 1, False),
    "DHHNGSP": ("gas_us", "", 1 / MMBTU, True), "PNGASEUUSDM": ("gas_eu", "", 1 / MMBTU, True),
    "PNGASJPUSDM": ("gas_asia", "", 1 / MMBTU, True),
    "GASREGW": ("petrol", "US", 1 / GALLON, True), "GASDESW": ("diesel", "US", 1 / GALLON, True),
    "APU000072610": ("power_home", "US", 1, True), "APU000072620": ("gas_home", "US", 1 / THERM, True)}


class Fred(PollSource):
    kind = "data"
    defaults = {"interval": 43200, "pause": 1, "url": "https://fred.stlouisfed.org/graph/fredgraph.csv"}

    async def poll(self):
        rate = await self._series("DEXUSEU")            # dollars per euro
        if not rate:
            raise ValueError("no exchange rate, so nothing can be converted")
        dollars = rate[-1][1]
        for code, (series, country, factor, convert) in SERIES.items():
            try:
                rows = await self._series(code)
                self.problems.pop(code, None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as e:
                self.problems[code] = f"{type(e).__name__}: {e}"
                continue
            self.prices((series, country, ts, value * factor / (dollars if convert else 1), None, None) for ts, value in rows)
            await asyncio.sleep(self.opt["pause"])

        for ticker, (code, _, _) in facts.CHECKS.items():       # official closing prices, to check the unofficial ones
            try:
                self.prices((f"check:{ticker}", "", ts, value, None, None) for ts, value in (await self._series(code))[-40:])
                self.problems.pop(code, None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as e:
                self.problems[code] = f"{type(e).__name__}: {e}"
            await asyncio.sleep(self.opt["pause"])

    async def _series(self, code):
        since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 400 * 86400))
        text = (await self.get(self.opt["url"], params={"id": code, "cosd": since})).decode("utf-8", "replace")
        rows = [line.split(",") for line in text.splitlines()[1:]]
        return [(parse_time(r[0]), float(r[1])) for r in rows if len(r) == 2 and r[1] not in ("", ".")]
