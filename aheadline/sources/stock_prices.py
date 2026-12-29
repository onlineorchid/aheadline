"""Prices of stocks, oil, gas, gold, currencies and indices, through the data behind Yahoo Finance's charts (no key)."""
import asyncio
import time

import aiohttp

from ..core import PollSource
from ..impact import MARKETS

PENCE = {"GBp": ("GBP", 100), "GBX": ("GBP", 100), "ZAc": ("ZAR", 100), "ILA": ("ILS", 100)}


class StockPrices(PollSource):
    kind = "data"
    # There is no official free service. Yahoo allows personal use, publishes no limits and may stop this at any time,
    # so we ask little: only what is on the page, every half hour, one request after the other.
    defaults = {"interval": 60, "refresh": 1800, "most": 80, "pause": 1.5, "url": "https://query1.finance.yahoo.com/v8/finance/chart"}

    def __init__(self, *args):
        super().__init__(*args)
        self.asked, self.full, self.rest = {}, {}, 0.0      # when we asked last, day of the last full history, pause until

    async def poll(self):
        now = time.time()
        if now < self.rest:
            return
        wait = self.opt["refresh"] * (6 if time.gmtime(now).tm_wday >= 5 else 1)        # exchanges are closed at the weekend
        for ticker in [t for t in self.wanted("stock")[:self.opt["most"]] if now - self.asked.get(t, 0) >= wait]:
            self.asked[ticker] = time.time()
            try:
                await self._one(ticker)
                self.problems.pop(ticker, None)
                self.problems.pop("Yahoo", None)
                self.ready.set()
            except aiohttp.ClientResponseError as e:
                if e.status in (401, 403, 429):             # they want less, or nothing at all
                    self.rest = time.time() + 3600
                    self.problems["Yahoo"] = f"refuses requests at the moment (error {e.status}), next try in an hour"
                    self.log.warning("Yahoo refuses requests (error %s), next try in an hour", e.status)
                    if not self.ready.is_set():
                        raise
                    return
                self.problems[ticker] = "not found" if e.status == 404 else f"error {e.status}"
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as e:
                self.problems[ticker] = f"{type(e).__name__}: {e}"[:200]
            await asyncio.sleep(self.opt["pause"])
        if self.ready.is_set():
            try:
                await self._long()
                self.problems.pop("Price history", None)
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as e:
                self.problems["Price history"] = f"{type(e).__name__}: {e}"[:200]

    async def _long(self):
        """Once a month the whole history of the big markets since 2014, one per round: from it we learn what followed similar events."""
        kept = await self.recall()
        ticker = next((t for t in MARKETS if time.time() - kept.get(f"long {t}", (0, {}))[0] > 30 * 86400), None)
        if not ticker:
            return
        data = await self.get_json(f"{self.opt['url']}/{ticker}", params={"period1": 1388534400, "period2": int(time.time()), "interval": "1d"})
        r = data["chart"]["result"][0]
        zone, closes = r["meta"].get("gmtoffset") or 0, r["indicators"]["quote"][0].get("close") or []
        rows = {int((ts + zone) // 86400): c for ts, c in zip(r.get("timestamp") or [], closes) if c}
        self.prices([(f"day:{ticker}", "", day * 86400.0, round(c, 5), None, None) for day, c in rows.items()])
        self.note(f"long {ticker}", {"name": f"Price history {ticker}", "days": len(rows)})
        await asyncio.sleep(self.opt["pause"])

    async def _one(self, ticker):
        now, today = time.time(), time.strftime("%Y-%m-%d", time.gmtime())
        days = 10 if self.full.get(ticker) == today else 380
        data = await self.get_json(f"{self.opt['url']}/{ticker}", params={
            "period1": int(now - days * 86400), "period2": int(now), "interval": "1d"})
        r = data["chart"]["result"][0]
        meta, stamps, closes = r["meta"], r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or []
        currency, per = PENCE.get(meta.get("currency"), (meta.get("currency") or "", 1))
        zone = meta.get("gmtoffset") or 0                   # so that a trading day in Sydney stays one day
        self.quote(ticker, meta["regularMarketPrice"] / per, meta.get("regularMarketTime") or now, currency, zone,
                   [[int((ts + zone) // 86400), round(c / per, 4)] for ts, c in zip(stamps, closes) if c])
        self.full[ticker] = today
