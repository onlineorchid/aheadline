"""How the world runs right now compared with the usual: sea, ports, air, rail, roads, water and weather.

Everything here was measured, counted or officially reported by somebody. The usual value is always shown beside it, and
a reading without enough past is marked as still learning instead of being called unusual.
"""
import json

from . import analyse, seas
from .impact import SHORES

GROUPS = {"sea": "Straits and sea areas", "port": "Ports", "air": "Air traffic", "gps": "GPS interference", "military": "Military flights", "airport": "US airports", "rail": "Railways", "road": "Motorways",
          "water": "Reservoirs", "river": "Rivers", "rain": "Rain of the last months", "weather": "Temperature", "storm": "Storms and heavy rain ahead", "demand": "What people buy", "trade": "What the EU buys abroad", "currency": "Currencies of countries that make clothes"}
TABS = {"sea": ("Sea and ports", ("sea", "port")), "air": ("Air", ("air", "gps", "military", "airport")), "land": ("Rail and road", ("rail", "road")), "water": ("Water", ("water", "river", "rain")), "weather": ("Weather", ("weather", "storm")), "trade": ("Shops and trade", ("demand", "trade", "currency"))}
# How much a deviation usually matters far away. Half a year of drought in one city says less than an empty strait.
WEIGHT = {"sea": 1.5, "port": 1.15, "air": 1.25, "gps": 1.0, "military": 1.1, "airport": 0.7, "rail": 0.6, "road": 0.45, "water": 1.0, "river": 1.05, "rain": 0.55, "weather": 0.55, "storm": 0.75, "demand": 0.6, "trade": 0.5, "currency": 0.8}
STAY = 36 * 3600


def load(db, now):
    """All readings that are still valid."""
    out = []
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='gauges'").fetchone():
        return out                                  # right after an update
    for r in db.execute("SELECT * FROM gauges"):
        d = json.loads(r["data"])
        if now - r["ts"] <= d.get("valid", STAY) and d.get("group") in GROUPS:
            out.append({**d, "id": f"{r['source']}:{r['key']}", "source": r["source"], "key": r["key"], "ts": r["ts"], "learning": d.get("usual") is None and "need" in d,
                        "rank": round((d.get("level", 0) * 30 + 10 * (d.get("level", 0) > 0)) * WEIGHT[d["group"]] * d.get("certainty", 80) / 100, 1)})
    return sorted(out, key=lambda g: (-g["rank"], g["name"]))


def brief(g):
    """The part of a reading that lists and the map need."""
    keep = ("id", "group", "name", "value", "usual", "unit", "level", "way", "certainty", "title", "country", "lat", "lon", "ts", "text", "kind", "learning", "rank", "url", "now", "sky", "goods", "live")
    return {k: g[k] for k in keep if g.get(k) is not None} | {"field": GROUPS[g["group"]]}


def countries(g):
    if number := (g.get("extra") or {}).get("strait"):
        return sorted(SHORES.get(number, ()))
    return (g.get("extra") or {}).get("countries") or ([g["country"]] if g.get("country") else [])


def unusual(gauges, most=14, per_group=4):
    """What is furthest from normal, but not fourteen times the weather."""
    out, count = [], {}
    for g in gauges:
        if g["level"] and count.get(g["group"], 0) < per_group:
            count[g["group"]] = count.get(g["group"], 0) + 1
            out.append(g)
    return out[:most]


def forces(db, now):
    """Military planes and ships that are visible right now, and where the last report places the US Navy."""
    planes = []
    for r in db.execute("SELECT * FROM vehicles WHERE id LIKE 'mil|%' AND checked>=? ORDER BY checked DESC LIMIT 400", (now - 2700,)):
        i = json.loads(r["info"])
        path = db.execute("SELECT lat, lon, ts FROM tracks WHERE vehicle=? AND ts>=? ORDER BY ts DESC LIMIT 40", (r["id"], now - 4 * 3600)).fetchall()
        if not path:
            continue
        run = [tuple(p) for n, p in enumerate(path) if all(path[k][2] - path[k + 1][2] < 2400 for k in range(n))]     # a longer gap means another flight
        planes.append({"id": r["id"], "name": i.get("call") or r["id"].split("|")[1], "role": i.get("role", "other"), "type": i.get("type"), "from": i.get("from"), "area": i.get("area"), "speed": i.get("speed"), "height": i.get("height"), "heading": i.get("heading"),
                       "destination": i.get("destination"), "hex": i.get("hex"), "mmsi": i.get("mmsi"), "lat": run[0][0], "lon": run[0][1], "ts": run[0][2], "track": [[a, b] for a, b, _ in reversed([run[0], *run[1:-1:max(1, len(run) // 12)], run[-1]])] if len(run) > 1 else []})
    fleet, row = [], db.execute("SELECT data FROM notes WHERE source='fleet' AND key='report'").fetchone()
    report = json.loads(row["data"]) if row else None
    if report and now - report["at"] < 45 * 86400:
        by_place = {}
        for s in report["ships"]:
            by_place.setdefault(s["place"], []).append(s)
        for place, ships in by_place.items():
            order = ["Aircraft carrier", "Amphibious assault ship", "Cruiser", "Destroyer"]
            ships.sort(key=lambda s: (order.index(s["kind"]) if s["kind"] in order else 9, s["name"]))
            fleet.append({"place": place, "lat": ships[0]["lat"], "lon": ships[0]["lon"], "countries": seas.shores(place), "ships": [{k: s[k] for k in ("name", "hull", "kind", "port")} for s in ships], "at": report["at"], "url": report["url"], "old": now - report["at"] > 12 * 86400})
    return {"planes": planes, "fleet": sorted(fleet, key=lambda f: -len(f["ships"]))}


def near(place, gauges, power, km):
    """What was measured around a country, for the page of a story. place: (country, latitude or None, longitude or None)."""
    cc, lat, lon = place
    found = [g for g in gauges if cc in countries(g) and (g["level"] or g["group"] in ("air", "military", "sea", "gps"))]
    found = sorted(found, key=lambda g: (-g["level"], -WEIGHT[g["group"]]))
    fleet = [f for f in power["fleet"] if cc in f["countries"]]
    c = analyse.countries().get(cc)
    lat, lon = (lat, lon) if lat is not None else (c["lat"], c["lon"]) if c else (None, None)
    planes = [p for p in power["planes"] if lat is not None and km(lat, lon, p["lat"], p["lon"]) < 900]
    return found[:6], fleet[:3], planes[:12]


def ships_live(db, now):
    row = db.execute("SELECT ts, data FROM notes WHERE source='ships' AND key='live'").fetchone()
    return {"ts": row["ts"], "ships": json.loads(row["data"])["ships"]} if row and now - row["ts"] < 5400 else {"ts": None, "ships": []}
