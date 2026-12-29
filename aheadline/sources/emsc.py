"""Earthquakes worldwide within minutes, from the EMSC (websocket). Free, no key."""
import json

import aiohttp

from ..core import Item, Source, parse_time


class Emsc(Source):
    kind = "records"
    defaults = {"min_magnitude": 5.0,
                "url": "wss://www.seismicportal.eu/standing_order/websocket"}

    async def run(self):
        async with self.session.ws_connect(self.opt["url"], heartbeat=30) as ws:
            self.ready.set()                    # quakes are rare, so a connection is proof enough
            async for msg in ws:
                if msg.type is aiohttp.WSMsgType.TEXT:
                    self._quake(json.loads(msg.data)["data"]["properties"])
        raise ConnectionError(f"server closed the stream (code {ws.close_code})")

    def _quake(self, p):
        if float(p.get("mag") or 0) >= self.opt["min_magnitude"]:
            where = p.get("flynn_region", "")
            point = [round(float(p["lat"]), 2), round(float(p["lon"]), 2)] if p.get("lat") is not None else None
            self.emit(Item(key=p["unid"], ts=parse_time(p.get("time")),
                           text=f"Earthquake (Erdbeben) magnitude {p['mag']}, {where}",
                           title=f"Earthquake, magnitude {p['mag']}, {where.title()}",
                           meta={"point": point, "topic": "disaster", "weight": 3, "source": "EMSC"},
                           url=f"https://www.seismicportal.eu/eventdetails.html?unid={p['unid']}"))
