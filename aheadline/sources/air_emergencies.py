"""Airliners that send the emergency code 7700 or 7500: followed until they land, with route, path and diversion (adsb.fi, no key).

This is usually minutes to hours ahead of any report. The path is kept for 30 days, so that a story that comes later
can show it.
"""
import time

import aiohttp

from .. import planes
from ..core import PollSource

CODES = {"7700": "emergency code 7700", "7500": "code 7500 (unlawful interference)"}


class AirEmergencies(PollSource):
    kind = "data"
    defaults = {"interval": 120, "most": 25, "base": "", "routes_url": "https://vrs-standing-data.adsb.lol/routes"}

    def __init__(self, *args):
        super().__init__(*args)
        self.follow, self.turn = {}, 0              # {address: what we know}

    async def poll(self):
        now, self.turn = time.time(), self.turn + 1
        seen = {}
        for code in ("7700", "7500") if self.turn % 5 == 1 else ("7700",):
            for a in await planes.ask(self, f"v2/sqk/{code}"):
                if a.get("lat") is not None and a.get("hex"):
                    seen[a["hex"]] = (code, a)
        for address, (code, a) in seen.items():
            if address not in self.follow and not planes.grounded(a):       # on the ground it is mostly a test
                await self._begin(address, code, a, now)
        lost = [h for h, f in self.follow.items() if h not in seen]
        if lost:                                    # the code is switched off, but the flight goes on
            for a in await planes.ask(self, "v2/hex/" + ",".join(lost[:self.opt["most"]])):
                if a.get("lat") is not None:
                    seen[a.get("hex")] = ("", a)
        for address, f in list(self.follow.items()):
            code, a = seen.get(address, ("", None))
            self._step(address, f, code, a, now)

    async def _begin(self, address, code, a, now):
        call = planes.call(a)
        airline = bool(planes.AIRLINE.fullmatch(call))
        if len(self.follow) >= self.opt["most"] and not airline:
            return
        self.follow[address] = {"call": call, "code": code, "airline": airline, "began": now, "last": now, "route": await self.route(call) if airline else [], "times": 0, "at": None, "done": False}

    async def route(self, call):
        try:
            data = await self.get_json(f"{self.opt['routes_url']}/{call[:2]}/{call}.json")
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return []                               # unknown flight number
        stops = data.get("_airports") or data.get("airports") or []
        return [{"code": s.get("iata") or s.get("icao"), "name": s.get("location") or s.get("name"), "lat": round(float(s["lat"]), 2), "lon": round(float(s["lon"]), 2)} for s in stops if isinstance(s, dict) and s.get("lat") is not None]

    def _step(self, address, f, code, a, now):
        landed = None
        if a:
            f["last"], f["at"] = now, (a["lat"], a["lon"], planes.height(a))
            f["times"] += bool(code)
            if planes.grounded(a):
                landed = planes.nearest(a["lat"], a["lon"], 12)
        elif f["at"] and now - f["last"] > 480:     # out of sight: low and close to an airport means it has landed
            h = f["at"][2]
            landed = planes.nearest(f["at"][0], f["at"][1], 45) if h == "ground" or isinstance(h, (int, float)) and h < 9000 else None
            if not landed:
                self.follow.pop(address)
                return
        if now - f["began"] > 8 * 3600:
            self.follow.pop(address)
            return
        name, title, severity = planes.flight_name(f["call"]), "", 1 if f["airline"] else 0
        way = f"{f['route'][0]['name']} to {f['route'][-1]['name']}" if len(f["route"]) > 1 else ""
        info = {"route": f["route"], "emergency": {"code": f["code"], "since": f["began"]}, "airline": planes.carriers().get(f["call"][:3], "") if f["airline"] else ""}
        if a:
            info |= planes.spot(a)
        if landed:
            code_, port = landed[0], planes.airports()[landed[0]]
            plan = [s["code"] for s in f["route"]]
            how = "" if not plan else "planned" if code_ == plan[-1] or len(plan) > 2 and code_ in plan[1:] else "returned" if code_ == plan[0] else "diverted"
            info["landed"] = {"code": code_, "name": port[1], "country": port[2], "lat": port[3], "lon": port[4], "ts": f["last"], "how": how}
            title = f"{name}{f', {way},' if way else ''} sent the {CODES[f['code'] or '7700']} and " + {"diverted": f"landed in {port[1]} instead", "returned": f"returned to {port[1]}", "planned": f"landed in {port[1]} as planned", "": f"landed in {port[1]}"}[how]
            severity = 2 if f["airline"] and how in ("diverted", "returned") else severity
            self.follow.pop(address)
        title = title or f"{name}{f', {way},' if way else ''} sends the {CODES[f['code'] or '7700']}"
        if f["code"] == "7500":
            severity = 3 if f["airline"] else 1
        if a or landed:
            key = f"plane|{f['call']}"
            lat, lon = (a["lat"], a["lon"]) if a else (None, None)
            self.track(key, info, lat, lon, now - float(a.get("seen_pos") or 0) if a else now)
            at = f["at"] or (None, None, None)
            self.sense(f"7700 {f['call']} {time.strftime('%Y-%m-%d', time.gmtime(f['began']))}", title, severity, (85 if landed else 75) if f["airline"] else 45, lat=at[0], lon=at[1], begin=f["began"],
                       country=info["landed"]["country"] if landed else None, url=f"https://globe.adsb.fi/?icao={address}", data={"plane": key, "type": info.get("type") or "", "height": at[2], "landed": info.get("landed")})
