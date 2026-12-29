"""Flights that a story mentions: route, and position while in the air (adsb.fi, no key; routes from adsb.lol)."""
import time

import aiohttp

from .. import planes
from ..core import PollSource


class Flights(PollSource):
    kind = "data"
    defaults = {"interval": 600, "most": 8, "base": "", "routes_url": "https://vrs-standing-data.adsb.lol/routes"}

    def __init__(self, *args):
        super().__init__(*args)
        self.routes = {}

    async def poll(self):
        wanted = self.wanted("plane")[:self.opt["most"]]
        if not wanted and not self.ready.is_set():
            await planes.ask(self, "v2/callsign/DLH400")            # just to see that it answers
        for vehicle in wanted:
            callsign = vehicle.split("|")[1]
            info, spot = {"route": self.routes.get(callsign) or await self._route(callsign)}, {}
            self.routes[callsign] = info["route"]
            for plane in await planes.ask(self, f"v2/callsign/{callsign}"):
                if plane.get("lat") is not None:
                    spot = {"lat": plane["lat"], "lon": plane["lon"], "ts": time.time() - float(plane.get("seen_pos") or 0)}
                    info |= planes.spot(plane)
                    break
            self.track(vehicle, info, **spot)

    async def _route(self, callsign):
        try:
            data = await self.get_json(f"{self.opt['routes_url']}/{callsign[:2]}/{callsign}.json")
        except aiohttp.ClientResponseError as e:
            if e.status == 404:
                return []                               # unknown flight number, or one that no longer exists
            raise
        stops = data.get("_airports") or data.get("airports") or []
        return [{"code": a.get("iata") or a.get("icao"), "name": a.get("location") or a.get("name"), "lat": round(float(a["lat"]), 2),
                 "lon": round(float(a["lon"]), 2)} for a in stops if isinstance(a, dict) and a.get("lat") is not None]
