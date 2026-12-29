"""How evenly the world is covered: which channels deliver data for each region right now.

Where nothing is measured, silence means nothing. This page says so, instead of letting a quiet region look calm.
"""
import sqlite3
from collections import Counter, defaultdict

from . import analyse, vitals

CHANNELS = {"outlets": "News outlets", "places": "Countries with news", "search": "Search trends", "sea": "Straits and ports", "air": "Airspace", "rail": "Railways", "water": "Rivers and reservoirs", "weather": "Weather", "power": "Electricity"}
# What would be enough for a region of this size. Below a third of it, the region is thin in this channel.
ENOUGH = {"outlets": 60, "places": 0.5, "search": 4, "sea": 8, "air": 3, "rail": 3, "water": 4, "weather": 12, "power": 6}
GROUP = {"sea": "sea", "port": "sea", "air": "air", "gps": "air", "military": "air", "airport": "air", "rail": "rail", "road": "rail", "water": "water", "river": "water", "rain": "weather", "weather": "weather", "storm": "weather"}


def build(db, cfg, gauges, stories, now):
    """{"channels": {...}, "regions": [{id, name, channels: {channel: {n, level, text}}, score}]}; level 0 none, 1 thin, 2 some, 3 good."""
    known, count, lands = analyse.countries(), defaultdict(Counter), defaultdict(set)
    for s in stories:
        for region, (_, n) in (s["raw"].get("reached") or {}).items():
            count[region]["outlets"] += n
        for cc in s["countries"][:2]:
            lands[known[cc]["r"]].add(cc)
    seen = set()
    for g in gauges:
        channel, home = GROUP.get(g["group"]), vitals.countries(g)
        if not channel or not home or home[0] not in known:
            continue
        spot = (channel, g["group"] in ("gps", "military", "rain", "storm"), g["name"])       # one airspace is one place, whatever is measured there
        if spot[1] or spot in seen:
            continue
        seen.add(spot)
        count[known[home[0]]["r"]][channel] += 1
    try:
        for (cc,) in db.execute("SELECT DISTINCT place FROM searched WHERE day>=? AND place NOT LIKE 'wiki %'", (int(now // 86400) - 1,)):
            if cc in known:
                count[known[cc]["r"]]["search"] += 1
        for (cc,) in db.execute("SELECT DISTINCT country FROM prices WHERE series='power_spot' AND ts>=?", (now - 3 * 86400,)):
            if cc in known:
                count[known[cc]["r"]]["power"] += 1
    except sqlite3.OperationalError:
        pass
    size = Counter(c["r"] for c in known.values())
    out = []
    for region, name in analyse.REGIONS.items() if isinstance(analyse.REGIONS, dict) else ((r, r) for r in analyse.REGIONS):
        cells = {}
        for channel in CHANNELS:
            n = len(lands[region]) if channel == "places" else count[region][channel]
            enough = max(1, ENOUGH[channel] * size[region]) if channel == "places" else ENOUGH[channel] if region not in ("china", "north_america") else max(1, ENOUGH[channel] / 3)
            share = n / enough
            cells[channel] = {"n": n, "level": 0 if not n else 1 if share < 0.34 else 2 if share < 1 else 3}
        out.append({"id": region, "name": name, "channels": cells, "score": round(100 * sum(c["level"] for c in cells.values()) / 3 / len(cells))})
    return {"channels": CHANNELS, "regions": out}
