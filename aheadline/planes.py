"""Positions of aircraft from adsb.fi, a network of volunteers. Free for private use; the page names and links it.

Aircraft transmit these data themselves. Many military ones switch it off when it matters, so few planes prove nothing,
while many tankers or surveillance planes in one place are worth a look.
"""
import json
import math
import re
from functools import cache

from . import analyse

HOME = "https://opendata.adsb.fi/api"
AIRLINE = re.compile(r"[A-Z]{3}\d{1,4}[A-Z]{0,2}")

ROLES = {"tanker": "K35R K35E K35A KC10 KC46 K46A KC2 KC30 B762 A332", "watch": "E3TF E3CF E3 E737 E2 E7 E8", "spy": "R135 RC35 P8 P3 EP3 U2 Q4 Q9 HRON GLEX C135 E6", "bomber": "B52 B1 B2 B21 T95 T160 T22M",
         "lift": "C17 C5 C5M A400 C130 C30J A124 IL76 AN12 AN72 AN26 C27J C295 KC39 Y20 K7", "fighter": "F16 F15 F18 F18H F18S F35 F22 EUFI RFAL A10 F5 SB39 MIR2 M2000 TOR HAWK"}
ROLE = {t: role for role, types in ROLES.items() for t in types.split()}
WORDS = {"tanker": "Refuelling plane", "watch": "Airborne radar", "spy": "Reconnaissance plane", "bomber": "Bomber", "lift": "Transport plane", "fighter": "Fighter jet", "other": "Military aircraft"}
SPECIAL = {"tanker", "watch", "spy", "bomber"}

# Blocks of 24-bit addresses that ICAO gave to each country.
BLOCKS = [(int(a, 16), int(b, 16), cc) for a, b, cc in (x.split() for x in """A00000 AFFFFF US|100000 1FFFFF RU|780000 7BFFFF CN|380000 3BFFFF FR|3C0000 3FFFFF DE|400000 43FFFF GB|300000 33FFFF IT|340000 37FFFF ES|4B8000 4BFFFF TR|C00000 C3FFFF CA
7C0000 7FFFFF AU|840000 87FFFF JP|718000 71FFFF KR|800000 83FFFF IN|760000 767FFF PK|E40000 E7FFFF BR|480000 487FFF NL|448000 44FFFF BE|488000 48FFFF PL|4A8000 4AFFFF SE|478000 47FFFF NO|458000 45FFFF DK|460000 467FFF FI|468000 46FFFF GR
490000 497FFF PT|4A0000 4A7FFF RO|498000 49FFFF CZ|470000 477FFF HU|738000 73FFFF IL|710000 717FFF SA|896000 896FFF AE|06A000 06AFFF QA|768000 76FFFF SG|010000 017FFF EG|508000 50FFFF UA|440000 447FFF AT""".replace("\n", "|").split("|"))]


async def ask(source, path):
    """The aircraft in an answer. path: such as v2/mil."""
    data = await source.get_json(f"{source.opt.get('base') or HOME}/{path}", timeout=60)
    return data.get("ac") or data.get("aircraft") or []


def nation(address):
    try:
        n = int(str(address).lstrip("~"), 16)
    except ValueError:
        return None
    return next((cc for a, b, cc in BLOCKS if a <= n <= b), None)


def role(kind):
    return ROLE.get((kind or "").upper(), "other")


def grounded(a):
    return a.get("alt_baro") == "ground"


def call(a):
    return (a.get("flight") or "").strip() or (a.get("r") or "").strip() or str(a.get("hex", "?")).upper()


def height(a):
    h = a.get("alt_baro") if a.get("alt_baro") is not None else a.get("alt_geom")
    return h if isinstance(h, (int, float)) or h == "ground" else None


def spot(a):
    """What the map needs about an aircraft."""
    return {"heading": a.get("track"), "speed": a.get("gs"), "height": height(a), "type": a.get("t"), "registration": a.get("r"), "hex": a.get("hex")}


def km(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(min(1, math.sqrt(x)))


@cache
def airports():
    """{IATA code: [ICAO code, city, country, latitude, longitude, size 1 or 2]}"""
    return json.loads((analyse.DATA / "airports.json").read_text(encoding="utf-8"))


def nearest(lat, lon, most=25):
    """The closest airport with scheduled flights as (code, distance in km), or None."""
    close = [(km(lat, lon, a[3], a[4]) - (3 if a[5] == 2 else 0), code) for code, a in airports().items() if abs(a[3] - lat) < 1.2 and abs(a[4] - lon) < 2.5]
    d, code = min(close, default=(9e9, None))
    return (code, max(0, d)) if d <= most else None


@cache
def carriers():
    """{three letters of a callsign: name of the airline}"""
    out = {}
    for name, icao in analyse.airlines().items():
        if len(name) > 2:
            out.setdefault(icao, name.title() if name.isupper() and len(name) > 3 else name)
    return out


def flight_name(callsign):
    """'BAW123' as 'British Airways 123'."""
    name = carriers().get(callsign[:3])
    return f"{name} {callsign[3:].lstrip('0')}" if name and AIRLINE.fullmatch(callsign) else callsign
