"""Solar storms that can disturb power grids, satellites, GPS and radio, from NOAA's Space Weather Prediction Center."""
from ..core import PollSource

NAMES = {"G": "Geomagnetic storm", "S": "Solar radiation storm", "R": "Radio blackout"}


class SpaceWeather(PollSource):
    kind = "data"
    defaults = {"interval": 1800, "url": "https://services.swpc.noaa.gov/products/noaa-scales.json"}

    async def poll(self):
        data = await self.get_json(self.opt["url"])
        for letter, name in NAMES.items():
            now, soon = (int((data[day].get(letter) or {}).get("Scale") or 0) for day in ("0", "1"))
            level = max(now, soon if letter == "G" else 0)
            if level:
                self.sense(f"space {letter}", f"{name}, level {letter}{level}" + (" expected" if soon > now else ""), max(0, level - 2),
                           95 if now >= level else 65, value=level, url="https://www.swpc.noaa.gov/")
