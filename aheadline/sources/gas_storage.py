"""How full the gas storages of Europe are, daily, from AGSI (Gas Infrastructure Europe). Needs a free key."""
import asyncio
import time

import aiohttp

from ..core import PollSource, parse_time

COUNTRIES = "AT BE BG HR CZ DK FR DE HU IT LV NL PL PT RO SK ES SE".split()


class GasStorage(PollSource):
    kind = "data"
    defaults = {"interval": 43200, "pause": 1.2, "url": "https://agsi.gie.eu/api"}

    first = True

    async def run(self):
        while not self.secret("agsi"):
            self.parts.fail("", "Needs a free key from agsi.gie.eu/account. Enter it under Settings, Other sources")
            self.ready.set()
            await asyncio.sleep(20)
        await super().run()

    async def poll(self):
        since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - (400 if self.first else 10) * 86400))
        for country in COUNTRIES:
            rows = []
            try:
                for page in (1, 2) if self.first else (1,):
                    data = await self.get_json(self.opt["url"], params={"country": country, "from": since, "size": 300, "page": page}, headers={"x-key": self.secret("agsi")})
                    if data.get("error"):
                        raise ValueError(f"{data['error']}: {data.get('message', '')}")
                    rows += data.get("data") or []
                    await asyncio.sleep(self.opt["pause"])
                    if page >= int(data.get("last_page") or 1):
                        break
                self.prices(("gas_storage", country, parse_time(r["gasDayStart"]), float(r["full"]), None, None) for r in rows if str(r.get("full", "-")) not in ("-", ""))
                self.problems.pop(country, None)
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as e:
                self.problems[country] = f"{type(e).__name__}: {e}"
        if all(c in self.problems for c in COUNTRIES):
            raise RuntimeError(self.problems[COUNTRIES[0]])
        self.first = False
