"""Your own places: factories, mills, warehouses or shops that matter to you, and what they are tied to.

You add them as a file in the page, for example a list from Open Supply Hub. The file is read here and then thrown away; what is kept
stays in your database. Contact details in the file are never read. Each place is tied to its region, its country, the brands
that name it, its owner, the listed companies and investors behind them, the nearest port that is counted, and the goods it makes.

Around each region, signs of different kinds are put side by side: heavy rain ahead, smog, heat, hot spots seen by satellites, a
quiet port, a dead network, a story. One sign alone is a hint. Two that have nothing to do with each other are a signal.
"""
import csv
import functools
import io
import json
import math
import re
import sqlite3
import statistics
import time
import unicodedata
from collections import Counter, defaultdict

from . import analyse
from .planes import km

MOST, REACH, NEAR = 25000, 80, 45       # places, how far a region reaches, and how close to a city a place lies to count as this city (km)
STEPS = {"sew": "Sewing and assembly", "shoes": "Shoes and leather goods", "dye": "Dyeing, printing, washing", "fabric": "Yarn and fabric", "trims": "Buttons, labels, packaging", "raw": "Material, not further stated", "store": "Warehouse or shop", "office": "Office", "": "Not stated"}
MAKES = {"sew": "clothes", "shoes": "clothes", "dye": "yarn", "fabric": "yarn", "trims": "packaging", "raw": "yarn", "store": "freight"}
WORDS = [(k, re.compile(p, re.I)) for k, p in (
    ("shoes", r"\b(?:shoe|footwear|sneaker|leather goods?|handbag|calzad|sapat)\w*"),
    ("dye", r"\b(?:dye|dyeing|dyed|print|laundr|washing|bleach|finishing mill|wet process|tinger|lavander|estampa)\w*"),
    ("fabric", r"\b(?:knitting|weav|spinn|yarn|fabric|textile or material|textile mill|vertically integrated|tecel|malha)\w*"),
    ("trims", r"\b(?:trim|label|zip|button|thread|packag|hanger|embroider|elastic|interlining|component)\w*"),
    ("raw", r"\b(?:raw material|tanner|gin|ginning|fibre production|fiber production|recycl)\w*"),
    ("sew", r"\b(?:final product|sewing|cut|cmt|assembl|garment|apparel manufactur|ready.?made|stitch|finished goods|confec|costura|tier ?1)\w*"),
    ("store", r"\b(?:warehous|distribution|logistic|store|shop|retail|filiale|lager)\w*"), ("office", r"\b(?:office|hq|headquarter)\w*"))]
# Who adds to a public list without buying there: audits, registers, trade unions, research.
NOBODY = re.compile(r"^(?:an?|one|\d+) |^(?:an )?other$|consorti|foundation\b|stiftung|\bassociation|regist(?:ry|ro)|\bprogram(?:me)?\b|clearing ?house|partnership for|institute|initiative|\baccords?\b|certif|accredit|ministry|bureau|department|"
                    r"\bagency|universit|fair ?trade|better (?:cotton|work)|amfori|\bsedex|slcp|zdhc|worldly|\bhigg\b|wikirate|heatwatch|climate trace|carbonfact|oeko-?tex|\bgots\b|fair wear|open supply hub|open apparel|\boar\b|\bidh\b|"
                    r"^rise$|bgmea|bkmea|btma|helpline|research|abvtex|material exchange|datacolor|ecocert|supima|cotton made|wageindicator|nirapon|mapped in|exporters|e\. ?v\.?$|cnpj|worker rights|transparen|labou?r ", re.I)
LEGAL = re.compile(r"\bs/a\b|\b(?:inc|incorporated|corp|corporation|co|company|plc|ltd|limited|llc|llp|lp|s\.?a\.?|s\.?p\.?a\.?|s\.?r\.?l\.?|gmbh|ag|se|nv|b\.?v\.?|ab|as|a\.?s\.?|oy|pvt|private|pte|sdn|bhd|holdings?|group|"
                   r"international|intl|sa de cv|ltda|kg|the|stores?|retail)\b\.?", re.I)
RISK = {"low": 0, "low - medium": 1, "medium": 2, "medium - high": 2, "high": 3, "extremely high": 4}
COLUMNS = {"id": ("os_id", "id"), "name": ("name", "facility", "facility_name", "title", "standort"), "cc": ("country_code", "country", "country_name", "land"), "lat": ("lat", "latitude", "breite"),
           "lon": ("lng", "lon", "long", "longitude", "länge"), "who": ("contributor (list)", "contributor", "brand", "brands", "customer"), "workers": ("number_of_workers", "workers", "employees"),
           "owner": ("parent_company", "owner", "parent"), "legal": ("gleif_lei.parent_1_legal_name",), "closed": ("is_closed", "closed")}
KINDS = ("facility_type", "processing_type_facility_type_raw", "processing_type", "type", "step", "product_type")


# --- reading a file -----------------------------------------------------------------------------------------

def plain(name):
    """'Coats Group PLC' -> 'coats', to see that two spellings mean the same company."""
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(name).lower().replace("’", "'"))
    text = LEGAL.sub(" ", re.sub(r"\s*&\s*", "&", text))
    return re.sub(r"[^\w&]+", " ", re.sub(r"(?<=\w)'(?=\w)", "", text)).strip(" &") or re.sub(r"\W+", " ", str(name).lower()).strip()


def _parts(text):
    return [p for x in str(text or "").split("|") if (p := x.strip())]


def _cut(name):
    """'Next Plc (Next supplier list 2026 (June))' -> 'Next Plc'."""
    while (short := re.sub(r"\s*(?:\([^()]*\)|\[[^\[\]]*\])\s*$", "", name)) != name:
        name = short
    return re.sub(r"\s*[(\[].*$", "", name).strip() or name.strip()


def _nice(name):
    name = re.sub(r"\s+", " ", name).strip(" .,;-")[:80]
    return name.title() if name.isupper() and len(name) > 14 else name


@functools.lru_cache(8192)
def _nobody(name):
    return bool(NOBODY.search(name)) and plain(name) not in listed()


def _names(text):
    """The brands and shops that name a place, each once."""
    out = {}
    for x in _parts(text):
        name = _cut(x)
        if 1 < len(name) < 90 and not _nobody(name):
            out.setdefault(plain(name), _nice(name))
    return list(out.values())


def _owner(*texts):
    count, spelled = Counter(), defaultdict(Counter)
    for text in texts:
        for x in _parts(text):
            key = plain(x)
            if len(key) > 1 and not re.match(r"(?:no|not|none|n a|na|nil|unknown|same|self|independent|own|\d+)\b", key):
                count[key] += 1
                spelled[key][x] += 1
        if count:
            break
    return _nice(spelled[count.most_common(1)[0][0]].most_common(1)[0][0]) if count else ""


def _workers(text):
    found = []
    for x in _parts(text):
        n = [int(v) for v in re.findall(r"\d+", x.replace(",", ""))[:2]]
        if n and (len(n) == 1 or n[0] and n[1] <= 5 * n[0]):        # '2-387' says nothing
            found.append(sum(n) / len(n))
    found = [f for f in found if 0 < f <= 200000]
    return round(statistics.median(found)) if found else None


def _risk(text):
    return RISK.get(re.sub(r"\s*\(.*", "", str(text or "")).strip().lower())


def _days(text):
    """'135 | 146 | 161 | 177': days a year now and when the world is 1.5, 2 and 3 degrees warmer."""
    n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(text or ""))]
    return [round(x) for x in n[:4]] if len(n) >= 3 else None


def _steps(texts):
    said = Counter()
    for weight, text in texts:
        for x in dict.fromkeys(_parts(text)):
            if k := next((k for k, find in WORDS if find.search(x)), None):
                said[k] += weight
    if not said:
        return []
    top = max(said.values())
    return [k for k, n in said.most_common(3) if n >= top * 0.5]


def digest(body):
    """The file as {"rows": [...], "skipped": {reason: how many}}. It never reads names, telephone numbers or addresses of people."""
    if body[:2] == b"PK":
        raise ValueError("This is an Excel file. Please choose CSV when you download it, or save it as CSV.")
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = body.decode("cp1252", "replace")
    first = text.partition("\n")[0]
    csv.field_size_limit(2**24)
    table = csv.reader(io.StringIO(text), delimiter=max(",;\t", key=first.count))
    head = [c.strip().lower() for c in next(table, [])]
    at = {k: next((head.index(n) for n in names if n in head), None) for k, names in COLUMNS.items()}
    if at["name"] is None or at["lat"] is None or at["lon"] is None:
        raise ValueError("The first line has to name the columns, at least name, lat and lng. A CSV file from Open Supply Hub has them.")
    kinds = [head.index(k) for k in KINDS if k in head]
    more = {k: head.index(c) if (c := name) in head else None for k, name in (("flood", "wri_aqueduct_water_risk.riverine_flood_risk"), ("stress", "wri_aqueduct_water_risk.water_stress_today"),
            ("drought", "wri_aqueduct_water_risk.drought_risk"), ("hot", "probable_futures_warming.days_above_35c"), ("wet", "probable_futures_warming.days_above_28c_wet_bulb"))}
    rows, skipped, lands = {}, Counter(), _lands()
    for line in table:
        get = lambda n: line[n].strip() if n is not None and n < len(line) else ""
        if not any(line):
            continue
        name = re.sub(r"\s+", " ", get(at["name"]))[:120]
        try:
            lat, lon = (float(get(at[k]).replace(",", ".")) for k in ("lat", "lon"))
        except ValueError:
            skipped["no position"] += 1
            continue
        if not name or not (-90 <= lat <= 90 and -180 <= lon <= 180) or not (lat or lon):
            skipped["no position"] += 1
        elif get(at["closed"]).lower() in ("true", "yes", "1"):
            skipped["closed"] += 1
        elif len(rows) >= MOST:
            skipped["too many"] += 1
        else:
            cc = lands.get(get(at["cc"]).lower()) or (town := _town(lat, lon, 250)) and town[1] or min(analyse.countries().items(), key=lambda c: km(lat, lon, c[1]["lat"], c[1]["lon"]))[0]
            i = re.sub(r"[^\w-]", "", get(at["id"]))[:40] or f"{plain(name).replace(' ', '-')[:40]}-{lat:.2f}-{lon:.2f}"
            row = {"id": i, "n": _nice(name), "cc": cc, "lat": round(lat, 5), "lon": round(lon, 5), "s": _steps([(3 if n == 0 else 1, get(c)) for n, c in enumerate(kinds)]),
                   "w": _workers(get(at["workers"])), "o": _owner(get(at["owner"]), get(at["legal"])), "b": _names(get(at["who"]))[:60],
                   "f": _risk(get(more["flood"])), "ws": _risk(get(more["stress"])), "d": _risk(get(more["drought"])), "h": _days(get(more["hot"])), "wb": _days(get(more["wet"]))}
            if i in rows:
                skipped["twice in the file"] += 1
            rows[i] = {k: v for k, v in row.items() if v not in (None, "", [])}
    return {"rows": list(rows.values()), "skipped": dict(skipped)}


@functools.cache
def _lands():
    known, names = analyse.countries(), analyse.places()["names"]
    return {**analyse.places()["adj"], **names, **{cc.lower(): cc for cc in known}, **{x["n"].lower(): cc for cc, x in known.items()}, **{x["i3"].lower(): cc for cc, x in known.items() if x.get("i3")}}


@functools.cache
def _towns():
    """Large cities by cells of one degree, the larger ones first."""
    cells, seen = defaultdict(list), set()
    for name, (cc, lat, lon, *_) in analyse.places()["cities"].items():
        if (lat, lon) not in seen:                  # each city once, by its first name
            seen.add((lat, lon))
            cells[math.floor(lat), math.floor(lon)].append((name, cc, lat, lon, len(seen)))
    return cells


def _town(lat, lon, reach, cc=None):
    """The nearest large city as (name, country, latitude, longitude, km), or None."""
    wide, best = min(4, int(reach / 100) + 1), None
    for a in range(-wide, wide + 1):
        for b in range(-wide, wide + 1):
            for t in _towns().get((math.floor(lat) + a, math.floor(lon) + b), ()):
                if (cc is None or t[1] == cc) and (d := km(lat, lon, t[2], t[3])) <= reach and (best is None or d < best[4]):
                    best = (*t[:4], d)
    return best


# --- regions ------------------------------------------------------------------------------------------------

def regions(rows):
    """Puts the places into regions of some 60 km, named after the city that most of them are close to: {region id: [row, ...]}."""
    near, cells = defaultdict(list), defaultdict(list)
    for r in rows:
        cells[math.floor(r["lat"]), math.floor(r["lon"]), r.get("cc", "")].append(r)
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                for t in _towns().get((math.floor(r["lat"]) + a, math.floor(r["lon"]) + b), ()):
                    if t[1] == r.get("cc") and km(r["lat"], r["lon"], t[2], t[3]) <= NEAR:
                        near[t].append(r["id"])
    free, centres = {r["id"]: r for r in rows}, []
    while near:                                     # the city with the most places that belong to nobody yet
        t = max(near, key=lambda t: (len(near[t]) * (1 if t[4] < 150 else 0.8 if t[4] < 500 else 0.6), -t[4]))        # people know Dhaka, not its suburbs
        centres.append((t[0].title(), t[1], t[2], t[3]))
        for i in near.pop(t):
            free.pop(i, None)
        near = defaultdict(list, {k: left for k, ids in near.items() if (left := [i for i in ids if i in free])})
    grid = defaultdict(list)
    for r in free.values():                         # far from every large city: around the places themselves
        grid[round(r["lat"] / 0.6), round(r["lon"] / 0.6), r.get("cc", "")].append(r)
    for (_, _, cc), group in sorted(grid.items(), key=lambda x: (-len(x[1]), x[0])):
        lat, lon = sum(r["lat"] for r in group) / len(group), sum(r["lon"] for r in group) / len(group)
        if any(c[1] == cc and km(lat, lon, c[2], c[3]) <= REACH for c in centres):
            continue
        t = _town(lat, lon, 400, cc) or _town(lat, lon, 400)
        centres.append((f"{_side(t, lat, lon)} {t[0].title()}" if t else analyse.countries().get(cc, {}).get("n", "Somewhere"), cc, lat, lon))
    out, by_land = defaultdict(list), defaultdict(list)
    for c in centres:
        by_land[c[1]].append(c)
    for r in rows:
        c = min(by_land[r.get("cc", "")], key=lambda c: km(r["lat"], r["lon"], c[2], c[3]))
        out[c].append(r)
    named, used = {}, Counter()
    for (name, cc, *_), group in sorted(out.items(), key=lambda x: (-len(x[1]), x[0])):
        slug = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", f"{cc}-{name}".lower().translate(str.maketrans("ıđøß", "idos"))).encode("ascii", "ignore").decode()).strip("-")
        used[slug] += 1
        named[f"region:{slug}" + (f"-{used[slug]}" if used[slug] > 1 else "")] = (name, cc, group)
    return named


def _side(t, lat, lon):
    dy, dx = lat - t[2], (lon - t[3]) * math.cos(math.radians(lat))
    return ("North" if dy > 0 else "South") + " of" if abs(dy) >= abs(dx) else ("East" if dx > 0 else "West") + " of"


def _port(lat, lon, cc):
    """The nearest port whose ships are counted: in the same country if it is not much further."""
    from .sources.ports import PORTS
    best = min(((km(lat, lon, float(p[4]), float(p[5])) * (1 if p[3] == cc else 1.6), n) for n, p in enumerate(PORTS)), default=None)
    n = best[1]
    d = km(lat, lon, float(PORTS[n][4]), float(PORTS[n][5]))
    return (n, round(d)) if d < (900 if PORTS[n][3] == cc else 600) else None


# --- things and links ---------------------------------------------------------------------------------------

def save(database, found, add=True):
    """Writes the places with everything they are tied to. add: keep what is there. Returns a summary."""
    now, db = time.time(), sqlite3.connect(database, timeout=60)
    try:
        rows = {r["id"]: r for r in _rows(db)} if add else {}
        before = len(rows)
        rows.update({r["id"]: r for r in found["rows"]})
        rows = dict(list(rows.items())[:MOST])
        things, links = [], []
        for i, (name, cc, group) in regions(list(rows.values())).items():
            lat, lon = sum(r["lat"] for r in group) / len(group), sum(r["lon"] for r in group) / len(group)
            wide = max(km(lat, lon, r["lat"], r["lon"]) for r in group)
            port = _port(lat, lon, cc)
            things.append((i, "region", name, cc, round(lat, 4), round(lon, 4), json.dumps({"km": round(wide), "port": port and [port[0], port[1]]}), "plants", now))
            if port:
                links.append((i, f"port:{port[0]}", "ships through", port[1], "plants", now))
            links.append((i, f"country:{cc}", "lies in", 1, "plants", now))
            for k in {MAKES[s] for r in group for s in r.get("s", ()) if s in MAKES}:
                links.append((i, f"resource:{k}", "makes", sum(MAKES.get(s) == k for r in group for s in r.get("s", ())), "plants", now))
            links += [(f"plant:{r['id']}", i, "lies in", 1, "plants", now) for r in group]
        for r in rows.values():
            things.append((f"plant:{r['id']}", "plant", r["n"], r.get("cc", ""), r["lat"], r["lon"], json.dumps({k: v for k, v in r.items() if k not in ("id", "n", "cc", "lat", "lon", "b", "o")}, ensure_ascii=False), "plants", now))
        for kind, key, why in (("brand", "b", "names"), ("owner", "o", "owns")):
            spelled = defaultdict(Counter)
            for r in rows.values():
                for name in (r.get(key) or []) if key == "b" else [r["o"]] if r.get("o") else []:
                    spelled[plain(name)][name] += 1
                    links.append((f"{kind}:{plain(name)}", f"plant:{r['id']}", why, 1, "plants", now))
            things += [(f"{kind}:{k}", kind, names.most_common(1)[0][0], "", None, None, "{}", "plants", now) for k, names in spelled.items()]
        with db:
            db.execute("DELETE FROM things WHERE source='plants'")
            db.execute("DELETE FROM links WHERE source='plants'")
            db.executemany("INSERT OR REPLACE INTO things VALUES(?,?,?,?,?,?,?,?,?)", things)
            db.executemany("INSERT OR REPLACE INTO links VALUES(?,?,?,?,?,?)", links)
            db.execute("INSERT OR REPLACE INTO meta VALUES('plants', ?)", (json.dumps({"at": now, "n": len(rows)}),))
    finally:
        db.close()
    return {"places": len(rows), "new": len(rows) - before, "read": len(found["rows"]), "regions": sum(t[1] == "region" for t in things), "links": len(links), "skipped": found["skipped"]}


def count(database):
    """How many places there are."""
    try:
        db = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=10)
        try:
            row = db.execute("SELECT value FROM meta WHERE key='plants'").fetchone()
        finally:
            db.close()
    except sqlite3.OperationalError:
        return 0
    return json.loads(row[0])["n"] if row else 0


def clear(database):
    db = sqlite3.connect(database, timeout=60)
    try:
        with db:
            db.execute("DELETE FROM things WHERE source='plants'")
            db.execute("DELETE FROM links WHERE source='plants'")
            db.execute("DELETE FROM notes WHERE source IN ('own_regions', 'heat_spots')")
            db.execute("INSERT OR REPLACE INTO meta VALUES('plants', ?)", (json.dumps({"at": time.time(), "n": 0}),))
    finally:
        db.close()


def _rows(db):
    tied = defaultdict(lambda: ([], []))
    for a, b, kind in db.execute("SELECT a, b, kind FROM links WHERE source='plants' AND kind IN ('names', 'owns')"):
        tied[b][kind == "owns"].append(a)
    names = dict(db.execute("SELECT id, name FROM things WHERE kind IN ('brand', 'owner')"))
    for i, name, cc, lat, lon, data in db.execute("SELECT id, name, country, lat, lon, data FROM things WHERE kind='plant'"):
        b, o = tied[i]
        yield {"id": i[6:], "n": name, "cc": cc, "lat": lat, "lon": lon, **json.loads(data), "b": [names[x] for x in b if x in names], **({"o": names[o[0]]} if o and o[0] in names else {})}


# --- who is behind it ---------------------------------------------------------------------------------------

@functools.cache
def listed():
    """{plain name of a brand: ticker of the listed company it belongs to}."""
    out = {}
    for line in (analyse.DATA / "brands.txt").read_text(encoding="utf-8").splitlines():
        if line and line[0] != "#":
            names, _, ticker = line.partition("|")
            for n in names.split(";"):
                if n.strip():
                    out[plain(n)] = ticker.strip()
    return out


def firms(names):
    """{plain name: ticker} for all listed companies, to recognise owners and brands that stand in no list of ours."""
    out = {}
    for t, n in names.items():
        key = plain(n)
        if len(key) > 4 and (key not in out or len(t) < len(out[key])):
            out[key] = t
    return {**out, **{k: t for k, t in listed().items() if t}}


_kept = {}


def load(db, names):
    """The places with all their ties, read again only after they or the list of companies were changed. None if there are none."""
    try:
        row = db.execute("SELECT value FROM meta WHERE key='plants'").fetchone()
    except sqlite3.OperationalError:                # right after an update
        return None
    where, mark = db.execute("PRAGMA database_list").fetchone()[2], (row and row[0], len(names))
    if where not in _kept or _kept[where][0] != mark:
        _kept.clear()
        _kept[where] = mark, Plants(db, names) if row and json.loads(row[0])["n"] else None
    return _kept[where][1]


class Plants:
    def __init__(self, db, names):
        self.rows, self.names = {r["id"]: r for r in _rows(db)}, names
        home = {a[6:]: b for a, b in db.execute("SELECT a, b FROM links WHERE source='plants' AND kind='lies in' AND a LIKE 'plant:%'")}
        inside = defaultdict(list)
        for i, region in home.items():
            if i in self.rows:
                inside[region].append(self.rows[i])
        known = firms(names)
        ticker = functools.cache(lambda name: t if (t := known.get(plain(name))) in names or t in listed().values() else None)
        self.firms, self.regions, self.lands = {}, {}, {}
        for r in self.rows.values():
            for name, how in [*((b, "names") for b in r["b"]), *([(r["o"], "owns")] if r.get("o") else [])]:
                if t := ticker(name):
                    f = self.firms.setdefault(t, {"names": Counter(), "owns": 0, "ids": set(), "regions": Counter()})
                    f["owns"] += how == "owns"
                    f["names"][name] += 1
                    if r["id"] not in f["ids"]:
                        f["ids"].add(r["id"])
                        f["regions"][home.get(r["id"])] += 1
        for i, name, cc, lat, lon, data in db.execute("SELECT id, name, country, lat, lon, data FROM things WHERE kind='region' AND source='plants'"):
            rows = inside[i]
            if rows:
                self.regions[i] = {"id": i, "name": name, "cc": cc, "lat": lat, "lon": lon, **json.loads(data), "n": len(rows), "rows": rows, **_sum(rows)}
        for cc in {r["cc"] for r in self.regions.values()}:
            rows = [x for r in self.regions.values() if r["cc"] == cc for x in r["rows"]]
            self.lands[cc] = {"cc": cc, "n": len(rows), "workers": sum(r.get("w", 0) for r in rows), "regions": sum(r["cc"] == cc for r in self.regions.values())}
        self.brands = Counter(b for r in self.rows.values() for b in r["b"])
        self.ticker = ticker

    def firm(self, t):
        """What a listed company has to do with your places, in words."""
        f = self.firms[t]
        return f"{'It owns' if f['owns'] >= len(f['ids']) else 'Its lists name'} {len(f['ids'])} of your places"


def _sum(rows):
    """What many places have in common."""
    risk = {k: (sum(r[k] >= 3 for r in rows if k in r), sum(k in r for r in rows)) for k in ("f", "ws", "d")}
    hot, wet = ([r[k] for r in rows if k in r] for k in ("h", "wb"))
    middle = lambda lists: [round(statistics.median(x[n] for x in lists if len(x) > n)) for n in range(min(4, max(map(len, lists))))] if lists else None
    return {"workers": sum(r.get("w", 0) for r in rows), "counted": sum("w" in r for r in rows), "steps": dict(Counter(s for r in rows for s in r.get("s", ()) or [""]).most_common()),
            "flood": risk["f"], "stress": risk["ws"], "drought": risk["d"], "hot": middle(hot), "wet": middle(wet)}


# --- what happens around them -------------------------------------------------------------------------------

KIND = {"news": "Story", "rain": "Heavy rain ahead", "wind": "Storm ahead", "heat": "Heat", "air": "Smog", "spot": "Hot spot", "river": "River", "port": "Port", "net": "Internet", "travel": "Travel warning", "currency": "Currency"}
MEASURED = {"spot", "river", "port", "net", "air"}
WORK = re.compile(r"\b(?:strik\w+|walk ?outs?|garment\w*|textil\w*|apparel|clothing|footwear|shoe|factor(?:y|ies)|plants?|mills?|industrial|workers?|unions?|wages?|streik\w*|fabrik\w*|bekleidung\w*|textil\w*|arbeiter\w*|gewerkschaft\w*|"
                  r"power cuts?|blackouts?|outages?|stromausf\w+|tariffs?|customs|duties|sanction\w*|export\w*|zoll|zölle|ports?|häfen|hafen|dockers?|containers?|logistics|truckers?|fuel shortage\w*|curfew\w*|martial law|shutdowns?|lockdown\w*|ausgangssperre)\b", re.I)
WIDE = re.compile(r"\b(?:floods?|flooding|storm|cyclone|typhoon|hurricane|earthquake|quake|tsunami|landslides?|hochwasser|überschwemm\w*|erdbeben|taifun|zyklon|riots?|unrest|clashes|curfew|martial law|coup|war|invasion|airstrikes?|unruhen|putsch|krieg)\b", re.I)
# What concerns a whole country and not one town. "Export" alone says too little: chips are exported too.
LAND = re.compile(r"\b(?:garment\w*|textil\w*|apparel|footwear|clothing|bekleidung\w*|minimum wages?|mindestlohn|(?:general|nationwide|port|dock|transport|truckers?.?) strikes?|generalstreik|power cuts?|blackouts?|stromausf\w+|tariffs?|customs|duties|zölle|fuel shortage\w*|"
                  r"(?:port|factory|factories|border) clos\w+|port congestion|curfew\w*|lockdown\w*|martial law|ausgangssperre\w*)\b", re.I)
REACHES = [(re.compile(r"\b(?:cyclone|typhoon|hurricane|taifun|zyklon|hurrikan)\b", re.I), 260), (re.compile(r"\b(?:earthquake|quake|erdbeben|magnitude|tsunami)\b", re.I), 160), (re.compile(r"\b(?:flood\w*|storm|hochwasser|überschwemm\w*|sturm|wildfire\w*)\b", re.I), 110)]
WEIGHT = (0, 0.2, 0.36, 0.52)


def readings(db, now):
    """What the sources measured for your regions, and the countries whose travel warning was changed: {source: {key: data}}."""
    out = {"own_regions": {}, "heat_spots": {}, "travel_advice": {}}
    try:
        for source, key, data in db.execute("SELECT source, key, data FROM notes WHERE source IN ('own_regions', 'heat_spots', 'travel_advice') AND ts>=?", (now - 5 * 86400,)):
            out[source][key] = json.loads(data)
    except sqlite3.OperationalError:
        pass
    return out


def _day(iso):
    return time.strftime("%a %-d %b", time.strptime(iso, "%Y-%m-%d"))


def weather(note, flood=None):
    """Hints from the forecast and the air of a region. The limits are those at which weather services warn and outdoor or hot work gets hard."""
    out, days = [], note.get("days") or []
    ahead = days[note.get("today", 0):][:4]
    if not ahead:
        return out
    wettest = max(ahead, key=lambda d: d["rain"] or 0)
    total, one = sum(d["rain"] or 0 for d in ahead[:3]), wettest["rain"] or 0
    level = max(sum(one >= x for x in (60, 110, 200)), sum(total >= x for x in (100, 180, 300)))
    if level and not (level == 1 and one < 1.4 * (note.get("wet_days") or 0)):          # in the monsoon that is an ordinary day
        prone = flood is not None and flood >= 0.5
        out.append({"kind": "rain", "level": min(3, level + prone), "basis": "derived", "text": f"{one:.0f} mm of rain expected on {_day(wettest['d'])}, {total:.0f} mm in three days" + (". Most of your places here lie where rivers often flood" if prone else "")})
    windy = max(ahead, key=lambda d: d["gust"] or 0)
    if level := sum((windy["gust"] or 0) >= x for x in (80, 105, 130)):
        out.append({"kind": "wind", "level": level, "basis": "derived", "text": f"Gusts up to {windy['gust']:.0f} km/h expected on {_day(windy['d'])}"})
    hot = max(ahead, key=lambda d: d["wet"] or -99)
    dry = max(ahead, key=lambda d: d["hot"] or -99)
    if level := max(sum((hot["wet"] or -99) >= x for x in (28, 30, 32)), sum((dry["hot"] or -99) >= x for x in (40, 43, 46))):
        out.append({"kind": "heat", "level": level, "basis": "derived", "text": f"Up to {dry['hot']:.0f} °C on {_day(dry['d'])}" + (f", with humidity as hard to bear as {hot['wet']:.0f} °C wet-bulb. Heavy work slows from 28" if (hot["wet"] or 0) >= 28 else "")})
    air = note.get("air") or {}
    worst = max(air.get("now") or 0, air.get("next") or 0)
    level = sum(worst >= x for x in (100, 180, 260))
    if level and air.get("usual") and worst < 1.35 * air["usual"]:
        level = 1 if worst >= 260 else 0            # bad, but like every day of this month
    if level:
        out.append({"kind": "air", "level": level, "basis": "derived", "text": f"Fine dust {air.get('now') or 0:.0f} µg/m³ over the last day" + (f", {air['next']:.0f} expected tomorrow" if air.get("next") else "") + (f", usual this month {air['usual']:.0f}" if air.get("usual") else "")
                    + (". Around Delhi, factories have been closed at such values" if worst >= 260 else "")})
    return out


def _weighs(s):
    """0 to 3: does this story matter for whoever works there? A robbery or a football match does not."""
    if s.get("quiet") or s["group"] in ("other", "cyber"):
        return 0
    text, score = s["raw"]["title"], s["impact"]["score"]
    if s["topic"] in ("crime", "politics", "economy", "tech", "health") and not (WORK.search(text) or WIDE.search(text)):
        return 0
    return sum(score >= x for x in (18, 40, 60)) if s["impact"].get("way", 1) >= 0 else 0


def picture(keep):
    """What happens around your places now. Made once for each picture of the news, then kept with it."""
    if "around" not in keep:
        keep["around"] = _picture(keep["plants"], keep["stories"], keep["gauges"], keep["signs"].sensors, keep["readings"]) if keep.get("plants") else None
    return keep["around"]


def _picture(own, stories, gauges, sensors, notes):
    known = analyse.countries()
    around, lands = {i: [] for i in own.regions}, defaultdict(list)
    near = defaultdict(list)                        # story: [(region, km), ...]
    least = min(5, max(1, len(own.rows) // 100))    # a tariff of the US is no news for the two warehouses you have there
    for s in stories:
        level = _weighs(s)
        if not level:
            continue
        ref = {"story": s["id"], "about": s.get("about", s["id"])}
        if s["lat"] is not None:
            text = s["raw"]["title"]
            reach = next((r for find, r in REACHES if find.search(text)), 60)
            for r in own.regions.values():
                if abs(r["lat"] - s["lat"]) < reach / 100 and (d := km(s["lat"], s["lon"], r["lat"], r["lon"])) <= reach + min(40, r["km"] / 2):
                    near[s["id"]].append((r["id"], round(d)))
                    around[r["id"]].append({"kind": "news", "level": level, "basis": "reported", "text": s["title"], "km": round(d), "ts": s["last"], **ref})
        elif s["country"] in own.lands and own.lands[s["country"]]["n"] >= least and (LAND.search(s["raw"]["title"]) or WIDE.search(s["raw"]["title"])):
            lands[s["country"]].append({"kind": "news", "level": level, "basis": "reported", "text": s["title"], "ts": s["last"], **ref})
    ports = {g["name"]: g for g in gauges if g["group"] == "port"}
    rivers = [g for g in gauges if g["group"] == "river" and g["level"] and g["way"] > 0 and g.get("lat") is not None]
    dry = [g for g in gauges if g["group"] in ("river", "water", "rain") and g["level"] >= 2 and g["way"] < 0 and g.get("lat") is not None]
    from .sources.ports import PORTS
    for r in own.regions.values():
        mine, share = around[r["id"]], r["flood"][0] / r["flood"][1] if r["flood"][1] else None
        mine += weather(notes["own_regions"].get(r["id"], {}), share)
        if spots := sorted(notes["heat_spots"].get(r["id"], {}).get("spots", ()), key=lambda x: (-x["level"], x["m"])):
            x, more = spots[0], len(spots) - 1
            mine.append({"kind": "spot", "level": x["level"], "basis": "estimated", "ts": x["ts"], "text": f"Satellites saw heat {x['m']} m from {x['name']} ({x['mw']:.0f} MW)" + (f" and near {more} more" if more else "") + ". It can be a fire, burning fields or waste"})
        if r.get("port") and (g := ports.get(PORTS[r["port"][0]][2])) and g["level"] and g["way"] < 0:
            mine.append({"kind": "port", "level": g["level"], "basis": "measured", "text": g["title"] + f", {r['port'][1]} km away", "ts": g["ts"], "gauge": g["id"]})
        for g in rivers:
            if abs(g["lat"] - r["lat"]) < 2 and (d := km(g["lat"], g["lon"], r["lat"], r["lon"])) < 150:
                mine.append({"kind": "river", "level": g["level"], "basis": "derived", "text": g["title"], "km": round(d), "ts": g["ts"], "gauge": g["id"]})
        if r["steps"].get("dye", 0) and r["stress"][1] and r["stress"][0] / r["stress"][1] >= 0.5:
            for g in dry:
                if abs(g["lat"] - r["lat"]) < 2.5 and (d := km(g["lat"], g["lon"], r["lat"], r["lon"])) < 200:
                    mine.append({"kind": "river", "level": g["level"] - 1, "basis": "derived", "text": g["title"] + ". Dyeing and washing need much water, and it is scarce here", "km": round(d), "ts": g["ts"], "gauge": g["id"]})
                    break
    for x in sensors:
        cc = x["country"]
        if cc in own.lands and x["severity"] and "sensors" in x["data"]:
            lands[cc].append({"kind": "net", "level": x["severity"], "basis": "measured", "text": x["title"] + ". Often a sign of a power cut", "ts": x["ts"], "sensor": x["id"]})
    for g in gauges:
        if g["group"] == "currency" and g["level"] >= 2 and g.get("country") in own.lands:
            lands[g["country"]].append({"kind": "currency", "level": g["level"] - 1, "basis": "reported", "text": g["title"], "ts": g["ts"], "gauge": g["id"]})
    for cc, x in notes["travel_advice"].items():
        if cc in own.lands and x.get("changed") and time.time() - x["changed"] < 14 * 86400 and x["level"] > x.get("before", 0):
            lands[cc].append({"kind": "travel", "level": min(3, x["level"]), "basis": "reported", "text": f"The German Foreign Office changed its travel advice for {known[cc]['n']}: {x['text']}", "ts": x["changed"], "url": x.get("url")})
    lands = {cc: _strongest(h) for cc, h in lands.items()}
    out = {}
    for i, hints in around.items():
        if hints:
            wide = lands.get(own.regions[i]["cc"], [])
            hints = _strongest(hints)
            score, level = _weigh(hints, wide)
            out[i] = {"level": level, "score": score, "hints": hints}
    return {"regions": out, "lands": {cc: {"hints": h, "level": max(x["level"] for x in h)} for cc, h in lands.items() if h}, "near": {i: sorted(v, key=lambda x: x[1]) for i, v in near.items()}}


def _strongest(hints):
    """The hints by weight. Of several stories about one development only the strongest stays."""
    out, told = [], set()
    for x in sorted(hints, key=lambda x: (-x["level"], x.get("km", 0), -(x.get("ts") or 0))):
        keys = {x.get("about", id(x)), x["text"]}
        if not keys & told:
            told |= keys
            out.append(x)
    return out[:12]


def _weigh(hints, wide=()):
    """(0 to 100, level). Kinds that have nothing to do with each other count together, the same kind counts once.
    1 is a hint, 2 a signal: two independent signs, or one that is severe by itself. 3 is a strong signal."""
    best = {}
    for x, f in [*((x, 1) for x in hints), *((x, 0.6) for x in wide)]:
        best[x["kind"]] = max(best.get(x["kind"], (0, 0)), (WEIGHT[x["level"]] * f, x["level"] if f == 1 else 0))
    doubt = 1.0
    for w, _ in best.values():
        doubt *= 1 - w
    score, top, kinds = round(100 * (1 - doubt)), max(level for _, level in best.values()), sum(w >= 0.12 for w, _ in best.values())
    return score, 3 if kinds >= 2 and score >= 62 and top >= 2 else 2 if kinds >= 2 and score >= 42 or top >= 3 else 1


# --- calendar -----------------------------------------------------------------------------------------------

@functools.cache
def _calendar():
    return json.loads((analyse.DATA / "closures.json").read_text(encoding="utf-8"))


def closed(lands, today, days=75):
    """When the factories of these countries stand still: longer closures by custom, and the official days until then."""
    end = time.strftime("%Y-%m-%d", time.gmtime(time.mktime(time.strptime(today, "%Y-%m-%d")) + (days + 0.5) * 86400))
    book, out = _calendar(), []
    for cc, start, stop, name, guess in book["long"]:
        if cc in lands and stop >= today and start <= end:
            out.append({"cc": cc, "from": start, "to": stop, "name": name, "long": True, "moon": bool(guess)})
    for cc in lands:
        for day, name, *guess in book["days"].get(cc, ()):
            if today <= day <= end and not any(x["cc"] == cc and x["from"] <= day <= x["to"] for x in out if x["long"]):
                out.append({"cc": cc, "from": day, "to": day, "name": name, "long": False, "moon": bool(guess)})
    return sorted(out, key=lambda x: (x["from"], -lands[x["cc"]]["n"]))


# --- pages --------------------------------------------------------------------------------------------------

def page(keep, money, names, now):
    """Everything for the page Your plants, the map and the stories."""
    own, seen = keep.get("plants"), picture(keep)
    if not own:
        return {"n": 0, "steps": STEPS, "kinds": KIND}
    from .sources.ports import PORTS
    base = _behind(own, money, names)
    trade = {g["country"]: g for g in keep["gauges"] if g["group"] == "trade" and (g.get("extra") or {}).get("good") == "clothes"}
    rates = {g["country"]: g for g in keep["gauges"] if g["group"] == "currency"}
    told = keep["readings"]["travel_advice"]
    def land(cc, x):
        t, c, w = trade.get(cc), rates.get(cc), told.get(cc)
        return {**x, **seen["lands"].get(cc, {}), **({"imports": {"value": t["value"], "was": t["usual"], **{k: t["extra"].get(k) for k in ("share", "kilo", "kilo_was", "month")}}} if t else {}),
                **({"money": {"name": c["name"], **{k: c["extra"].get(k) for k in ("month", "year")}}} if c else {}), **({"advice": {"level": w["level"], "text": w["text"]}} if w and w["level"] else {})}
    order = sorted(own.regions.values(), key=lambda r: (-seen["regions"].get(r["id"], {}).get("score", 0), -r["n"]))
    return {"n": len(own.rows), "steps": STEPS, "kinds": KIND, "workers": sum(r.get("w", 0) for r in own.rows.values()), "counted": sum("w" in r for r in own.rows.values()),
            "regions": [{**{k: r[k] for k in ("id", "name", "cc", "lat", "lon", "n", "workers", "steps", "flood", "stress", "hot")}, "port": r.get("port") and [PORTS[r["port"][0]][2], r["port"][1]],
                         **({"level": x["level"], "score": x["score"], "hints": x["hints"][:4]} if (x := seen["regions"].get(r["id"])) else {})} for r in order],
            "lands": [land(cc, x) for cc, x in sorted(own.lands.items(), key=lambda x: -x[1]["n"])],
            "near": {str(i): v[:3] for i, v in seen["near"].items()}, "closed": closed(own.lands, time.strftime("%Y-%m-%d", time.gmtime(now))),
            "brands": [{"name": b, "n": n, "ticker": own.ticker(b)} for b, n in own.brands.most_common(60)], **base}


def _behind(own, money, names):
    """The listed companies that name or own your places, and the investors behind those."""
    from . import investors
    rows, held = [], defaultdict(list)
    base = investors.known()
    for t, f in sorted(own.firms.items(), key=lambda x: -len(x[1]["ids"])):
        rows.append({"ticker": t, "name": names.get(t) or f["names"].most_common(1)[0][0], "n": len(f["ids"]), "owns": f["owns"], "regions": [i for i, _ in f["regions"].most_common(400)]})
        for r in money.up.get(t, ()) if money else ():
            if r["owner"] in base and (r["share"] is None or r["share"] >= 3):
                held[r["owner"]].append((t, r["share"]))
    people = [{"name": n, "kind": base[n]["kind"], "via": [{"ticker": t, "share": s} for t, s in sorted(ts, key=lambda x: -(x[1] or 0))[:12]], "n": len(set().union(*(own.firms[t]["ids"] for t, _ in ts)))} for n, ts in held.items()]
    return {"firms": rows, "investors": sorted(people, key=lambda p: (-p["n"], p["name"]))[:80]}


def region(keep, i, money, names, now):
    """One region with its places, the signs around it and who is behind it."""
    own, seen = keep.get("plants"), picture(keep)
    r = own.regions.get(i) if own else None
    if not r:
        return None
    from .sources.ports import PORTS
    x, note = seen["regions"].get(i, {"level": 0, "score": 0, "hints": []}), keep["readings"]["own_regions"].get(i, {})
    count = Counter(b for p in r["rows"] for b in p["b"])
    firms_ = {t: sum(1 for p in r["rows"] if p["id"] in own.firms[t]["ids"]) for t in own.firms if own.firms[t]["regions"].get(i)}
    base = _behind(own, money, names)
    tied = {f["ticker"] for f in base["firms"] if f["ticker"] in firms_}
    return {**{k: v for k, v in r.items() if k not in ("rows", "port")}, **x, "wide": seen["lands"].get(r["cc"], {}).get("hints", []), "port": r.get("port") and {"name": PORTS[r["port"][0]][2], "km": r["port"][1]},
            "steps_names": STEPS, "kinds": KIND, "weather": note, "closed": closed({r["cc"]: r}, time.strftime("%Y-%m-%d", time.gmtime(now)), 120)[:8],
            "brands": [{"name": b, "n": n, "ticker": own.ticker(b)} for b, n in count.most_common(40)], "firms": sorted((f | {"n": firms_[f["ticker"]]} for f in base["firms"] if f["ticker"] in tied), key=lambda f: -f["n"])[:15],
            "investors": [p for p in base["investors"] if any(v["ticker"] in tied for v in p["via"])][:10],
            "places": [{k: v for k, v in p.items() if k in ("id", "n", "lat", "lon", "s", "w", "o", "f", "ws", "h", "b")} | {"b": sorted(p["b"], key=lambda b: (-own.brands[b], b))[:8], "more": max(0, len(p["b"]) - 8)} for p in sorted(r["rows"], key=lambda p: -(p.get("w") or 0))[:400]]}


def facts(page, most=14):
    """What the language model gets when somebody asks about this page: regions and counts, never the names of single places."""
    known = analyse.countries()
    land = lambda cc: known.get(cc, {}).get("n", cc)
    said = lambda hints: [f"{page['kinds'][h['kind']]}: {h['text']}" for h in hints[:4] if h["kind"] != "spot"] + ["Satellites saw heat near one of the places" for h in hints if h["kind"] == "spot"][:1]
    return {"places": page["n"], "regions_with_signs": [{"region": f"{r['name']}, {land(r['cc'])}", "places": r["n"], "people": r["workers"], "level": ("", "hint", "signal", "strong signal")[r["level"]], "signs": said(r["hints"])} for r in page.get("regions", ()) if r.get("level")][:most],
            "countries": [{"country": land(x["cc"]), "places": x["n"], "people": x["workers"], **({"signs": said(x["hints"])} if x.get("hints") else {}), **({"eu_clothes_imports_million_euros": x["imports"]["value"], "a_year_before": x["imports"]["was"], "euros_per_kilo": x["imports"]["kilo"], "month": x["imports"]["month"]} if x.get("imports") else {}),
                           **({"currency_against_euro_in_a_month_percent": x["money"]["month"]} if x.get("money") else {})} for x in page.get("lands", ())[:most]],
            "factories_closed": [f"{land(c['cc'])}: {c['from']} to {c['to']}, {c['name']}" for c in page.get("closed", ()) if c["long"]][:10], "companies_that_name_them": [f"{f['name']}: {f['n']}" for f in page.get("firms", ())[:12]]}
