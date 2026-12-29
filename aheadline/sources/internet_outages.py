"""Countries that lose their internet connection, from IODA (Georgia Tech). Often a sign of unrest, storms or power cuts."""
import time
from collections import defaultdict

from ..core import PollSource


# A handful of networks makes up the whole internet here, so readings jump all the time.
SMALL = set("""AD AG AI AS AW BB BL BM BQ BS BZ CC CK CV CW CX DM FJ FK FM FO GD GG GI GL GP GQ GU GW GY IM JE KI KM KN KY LC LI MC MF MH MP MQ MS MV NC NF NR NU PF PM PN
    PW RE SB SC SH SM SR ST SX TC TK TL TO TV VA VC VG VI VU WF WS YT""".split())


class InternetOutages(PollSource):
    kind = "data"
    # least: average share of the network that must be missing, in percent
    defaults = {"interval": 900, "least": 8, "url": "https://api.ioda.inetintel.cc.gatech.edu/v2/outages/events"}

    async def poll(self):
        now, found = time.time(), defaultdict(dict)
        data = await self.get_json(self.opt["url"], params={
            "from": int(now - 86400), "until": int(now), "entityType": "country", "limit": 400})
        for e in data["data"] or []:
            minutes, end = e["duration"] / 60, e["start"] + e["duration"]
            # Longer than a week is a broken sensor or a lasting state, not news.
            if minutes < 10 or minutes > 7 * 1440 or end < now - 6 * 3600 or not str(e["location"]).startswith("country/"):
                continue
            depth = min(100, e["score"] / minutes)          # their score adds up the missing percent of every minute
            old = found[e["location"].split("/")[1], e["location_name"]].get(e["datasource"], (0, 0, 0))
            if depth > old[0]:
                found[e["location"].split("/")[1], e["location_name"]][e["datasource"]] = depth, e["start"], end
        for (cc, name), sensors in found.items():
            solid = {s: v for s, v in sensors.items() if s != "merit-nt"}       # that one is noisy and only counts as second witness
            agree = [v for v in sensors.values() if v[0] >= 5]
            if not solid or max(v[0] for v in solid.values()) < self.opt["least"] and len(agree) < 2:
                continue
            depth, start, end = max(solid.values())
            if cc in SMALL and (len(agree) < 2 or depth < 30):
                continue
            self.sense(f"internet {cc} {int(start // 21600)}", f"Internet outage in {name}", 1 if cc in SMALL or len(agree) < 2 else 3 if depth >= 50 else 2 if depth >= 20 else 1,
                       {1: 50, 2: 78}.get(len(agree) or 1, 90), country=cc, value=round(depth), ts=end, begin=start,
                       data={"sensors": sorted(sensors)}, url=f"https://ioda.inetintel.cc.gatech.edu/country/{cc}")
