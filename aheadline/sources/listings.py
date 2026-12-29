"""Large companies that were listed only recently, such as SpaceX in 2026. Looks once a week, so that the company list stays complete."""
import json

from .. import analyse, listings
from ..core import PollSource
from ..hands import turn


def digest(body, least):
    """The large companies that our list does not have. body: the lists of all exchanges, one JSON array per line."""
    return listings.unknown([r for line in body.split(b"\n") if line.strip() for r in json.loads(line)], analyse.companies(), least)


class Listings(PollSource):
    kind = "data"
    # least: smallest market value in billions of dollars
    defaults = {"interval": 604800, "least": 15, "url": "https://raw.githubusercontent.com/rreichel3/US-Stock-Symbols/main/{0}/{0}_full_tickers.json"}

    async def poll(self):
        rows = [(await self.get(self.opt["url"].format(exchange), timeout=120)).replace(b"\n", b" ") for exchange in ("nasdaq", "nyse")]
        found = await turn("listings", b"\n".join(rows), least=self.opt["least"] * 1e9)
        for ticker, c in list(found.items())[:40]:
            self.note(ticker, c)
            self.log.info("new in the company list: %s (%s), %s billion dollars", c["n"], ticker, c["worth"])
