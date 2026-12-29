"""Sudden price moves on Polymarket's most traded questions (public REST, read-only, no key)."""
import json
import time

from ..core import Item, PollSource


class Polymarket(PollSource):
    kind = "odds"
    defaults = {"interval": 300, "min_change": 0.10, "min_volume_24h": 10000, "markets": 200,
                "include_sports": False, "exclude_words": ["up or down", "price of"],
                "url": "https://gamma-api.polymarket.com/markets"}

    async def poll(self):
        rows = []
        for offset in range(0, self.opt["markets"], 100):
            rows += await self.get_json(self.opt["url"], params={
                "active": "true", "closed": "false", "order": "volume24hr", "ascending": "false",
                "limit": "100", "offset": str(offset)})
        if not rows:
            raise ValueError("empty response; the API may not be reachable from your country")
        self.emit_new(filter(None, map(self._move, rows)))

    def _move(self, m):
        change = float(m.get("oneHourPriceChange") or 0)
        question = m.get("question", "")
        if (abs(change) < self.opt["min_change"]
                or float(m.get("volume24hr") or 0) < self.opt["min_volume_24h"]
                or (m.get("sportsMarketType") and not self.opt["include_sports"])
                or any(w in question.lower() for w in self.opt["exclude_words"])):
            return None
        now = float(json.loads(m["outcomePrices"])[0])
        return Item(key=f"{m['id']}:{int(time.time() // 3600)}",    # at most once an hour
                    text=f"{question} Odds moved {now - change:.0%} to {now:.0%} within an hour",
                    url=f"https://polymarket.com/market/{m['slug']}")
