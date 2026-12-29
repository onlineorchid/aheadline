"""Outages in the networks of more than a hundred telecom operators, measured by IODA (Georgia Tech): AT&T, Vodafone, Movistar and others.

Operators have no common status page. IODA sees from outside how much of a network answers and is announced. One request
covers fifty networks, so this asks three times every quarter of an hour. Headlines and searches are added in outage.py.
"""
import time
from collections import defaultdict

from .. import outage
from ..core import PollSource


class Telecom(PollSource):
    kind = "data"
    # skip: names of operators that do not interest you
    defaults = {"interval": 900, "skip": [], "url": "https://api.ioda.inetintel.cc.gatech.edu/v2/outages/events"}

    async def poll(self):
        now, skip = time.time(), {str(s).lower() for s in self.opt["skip"]}
        firms = [f for f in outage.watched() if f["nets"] and f["name"].lower() not in skip]
        nets, found = {n: f for f in firms for n in f["nets"]}, defaultdict(lambda: defaultdict(dict))
        codes = list(nets)
        for i in range(0, len(codes), 50):
            data = await self.get_json(self.opt["url"], params={"entityType": "asn", "entityCode": ",".join(codes[i:i + 50]), "from": int(now - 86400), "until": int(now), "limit": 1000})
            for e in data.get("data") or []:
                net, minutes, end = str(e["location"]).rpartition("/")[2], e["duration"] / 60, e["start"] + e["duration"]
                # Longer than three days is a broken sensor. A network of that size is repaired by then.
                if net not in nets or minutes < 20 or minutes > 3 * 1440 or end < now - 6 * 3600:
                    continue
                depth = min(100, e["score"] / minutes)              # their score adds up the missing percent of every minute
                old = found[nets[net]["name"]][net].get(e["datasource"])
                if depth >= 5 and (not old or depth > old[0]):
                    found[nets[net]["name"]][net][e["datasource"]] = depth, e["start"], end
        for f in firms:
            level, depth, start, end, sensors = 0, 0, 0, 0, []
            for by in found.get(f["name"], {}).values():
                part = 1 / len(f["nets"])                           # one of three networks of an operator is not the whole operator
                d, s, t = max(by.values())
                here = 1 if len(by) < 2 else 3 if d >= 50 and part >= 0.5 else 2 if d >= 15 else 1      # a single sensor is only a hint
                if (here, d) > (level, depth):
                    level, depth, start, end, sensors = here, d, s, t, sorted(by)
            running = level and end > now - 2700
            self.note(f["name"], {"name": f["name"], "country": f["country"], "level": level if running else 0, "depth": round(depth), "since": start, "until": 0 if running else end, "sensors": sensors}, now)
            if level:
                self.sense(f"net {f['name']} {int(start // 21600)}", f"{f['name']}: about {round(depth)}% of the network out of reach{'' if running else ', now back'}", level if running else 0,
                           {1: 45, 2: 80}.get(len(sensors), 90), country=f["country"], value=round(depth), begin=start, ts=max(end, now - 3600), url=f"https://ioda.inetintel.cc.gatech.edu/asn/{f['nets'][0]}",
                           data={"service": f["name"], "ticker_of": f["ticker"], "sensors": sensors})
