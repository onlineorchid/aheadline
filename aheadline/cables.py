"""Undersea cables: which ones could a story be about?

The routes are schematic: real landing points, joined through the sea. Nobody publishes the exact current routes for free.
A cable lights up when headlines name it, or when they report damage in a sea or between countries where it runs.
"""
import json
import re
from functools import cache
from pathlib import Path

CABLE = re.compile(r"\b(?:(?:under-?sea|submarine|sub-?sea|underwater|sea ?bed|fib(?:re|er)(?:[ -]optic)?|data|internet|telecom\w*|communications?|power|electricity|interconnector)\s+(?:\w+\s+){0,2}cables?|"
                   r"(?:baltic|red|north|black|mediterranean) sea cables?|(?:unter)?see(?:daten|strom)?kabel\w*|(?:daten|strom|glasfaser)kabel\w*)\b", re.I)
AT_SEA = re.compile(r"\b(?:sea|undersea|subsea|sub-sea|submarine|underwater|seabed|strait|gulf|ocean|baltic|anchor|ship|vessel|tanker|island|\w*see\w*|\w*meer\w*|anker|schiff|ostsee|nordsee|insel)\b", re.I)
HURT = re.compile(r"\b(?:cuts?|cutting|sever(?:s|ed)?|damag\w*|broken?|breaks?|faults?|faulty|disrupt\w*|sabotag\w*|ruptur\w*|outages?|fail(?:s|ed|ure)?|offline|down|anchor\w*|attack\w*|tamper\w*|"
                  r"beschädig\w*|durchtrenn\w*|gekappt|gerissen|unterbrochen|ausfall|gestört|sabotage\w*)\b", re.I)
FIXED = re.compile(r"\b(?:repaired|restored|fixed|back (?:online|in service)|resum\w+|repariert|wiederhergestellt|wieder (?:in betrieb|online))\b", re.I)
NOT_NOW = re.compile(r"\b(?:to (?:build|lay|invest|land)|will (?:build|lay)|plans?|planned|contract|new (?:undersea|subsea|submarine) cable|investment|acquir\w+|funding|trial|court|years? (?:ago|after)|history of)\b", re.I)

# name as headlines write it: south, west, north, east
SEAS = {
    r"baltic(?: sea)?|ostsee": (53.4, 9.5, 66, 30.6), r"gulf of finland|finnischer meerbusen|finnischen meerbusen": (59.2, 22.3, 60.8, 30), r"red sea|rote[ns]? meer": (12.4, 32, 30, 43.6),
    r"bab (?:el|al)-?mandeb": (11, 42, 14.5, 45), r"gulf of aden": (10.5, 43, 15.5, 52), r"taiwan strait": (22, 117, 27, 122.4), r"south china sea": (2, 105, 23, 120.5), r"east china sea": (24, 119, 33, 130),
    r"north sea|nordsee": (51, -2.5, 61.5, 9), r"black sea|schwarze[ns]? meer": (41, 27.3, 47, 42), r"mediterranean|mittelmeer": (30.5, -5.5, 45.5, 36.3), r"persian gulf|arabian gulf|strait of hormuz": (23.5, 47.5, 30.5, 57.2),
    r"arabian sea": (8, 56, 25.5, 74), r"irish sea": (51.5, -6.8, 55, -3), r"english channel": (48.4, -5.5, 51.4, 1.8), r"luzon strait": (18.5, 119, 22, 123), r"malacca": (0.8, 98, 6.5, 104.2),
    r"barents|svalbard|spitsbergen": (69.5, 8, 80, 35), r"bay of bengal": (6, 80, 22.5, 95), r"gulf of guinea|west africa": (-5, -9, 8, 11), r"caribbean|karibik": (9, -88, 26, -60),
    r"tasman sea": (-45, 148, -28, 174), r"gulf of thailand": (6, 99, 13.6, 105)}


COMMON = {"London", "New York", "New Jersey", "Hong Kong", "Singapore", "Tokyo", "Shanghai", "Sydney", "Mumbai", "Istanbul", "Tripoli", "Los Angeles", "Seattle", "Helsinki", "Stockholm", "Dublin", "Tallinn", "Hawaii"}


@cache
def systems():
    return json.loads((Path(__file__).parent / "static" / "cables.json").read_text(encoding="utf-8"))


@cache
def _names():
    out = []
    for c in systems():
        for n in (c["n"], *c["a"]):
            loose = re.escape(n).replace(r"\ ", r"[ -]?").replace(r"\-", r"[ -]?")
            out.append((c["n"], re.compile(rf"(?<!\w){loose}(?!\w)", 0 if len(n) < 9 or " " not in n else re.I)))
    return out


@cache
def within(box):
    """Which cables run through this part of the sea?"""
    s, w, n, e = box
    out = set()
    for c in systems():
        for line in c["l"]:
            for (x0, y0), (x1, y1) in zip(line, line[1:]):
                steps = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / 0.5))
                if any(w <= ((x0 + (x1 - x0) * k / steps) + 180) % 360 - 180 <= e and s <= y0 + (y1 - y0) * k / steps <= n for k in range(steps + 1)):
                    out.add(c["n"])
                    break
    return frozenset(out)


def about(title, summary="", countries=()):
    """None if this is not about a damaged sea cable, else {"named": [...], "near": [...], "sea": str, "fixed": bool}."""
    plain = re.search(r"\bcables?\b|kabel", title, re.I)
    if not plain and not CABLE.search(title):       # nearly every headline ends here, before the names of 700 cables are compared
        return None
    text = f"{title}. {summary}"
    named = list(dict.fromkeys(n for n, p in _names() if p.search(text)))
    if not CABLE.search(title) and not (plain and (named or CABLE.search(summary))):
        return None
    fixed = bool(FIXED.search(title))
    if not (HURT.search(title) or fixed) or NOT_NOW.search(title) and not named:
        return None
    seas = [(p, box) for p, box in SEAS.items() if re.search(rf"\b(?:{p})\b", text, re.I)]
    if not named and not seas and not AT_SEA.search(text):
        return None                                 # copper thieves cut a data cable beside the railway
    near, sea, area = set(), "", None
    if not named:
        sizes = {p: len(within(box)) for p, box in seas}
        if seas:                                    # the smallest sea that is named says most
            p, box = min(seas, key=lambda s: sizes[s[0]])
            area, near, sea = box, set(within(box)), re.search(rf"\b(?:{p})\b", text, re.I)[0]
        lands = set(countries)
        both = {c["n"] for c in systems() if len(lands & set(c["cc"])) >= 2 and (near or len(c["cc"]) <= 12)}
        spots = {c["n"] for c in systems() if any(len(a[0]) > 3 and a[0] not in COMMON and re.search(rf"(?<!\w){re.escape(a[0])}(?!\w)", text) for a in c["at"])}
        if spots and (not near or spots & near):    # 'near Matsu', 'off Shetland'
            near = spots & near or (spots & both or spots)
        elif near and both & near:
            near &= both
        elif not near:
            near = both or {c["n"] for c in systems() if lands & set(c["cc"]) and len(c["cc"]) <= 3}
        if len(near) > (24 if sea else 14):                          # half the world would light up
            near = set()
        kind = "power" if re.search(r"\b(?:power|electricity) (?:\w+ )?cable|stromkabel|interconnector", text, re.I) else "data" if re.search(r"\b(?:data|internet|telecom\w*|fib(?:re|er)[\w -]*|communications?) cable|datenkabel|internet", text, re.I) else ""
        if kind:
            near = {n for n in near if next(c["t"] for c in systems() if c["n"] == n) == kind} or near
    return {"named": named, "near": sorted(near), "sea": sea, "box": area, "fixed": fixed}


def states(stories, sensors):
    """[{name, level, how, stories}], the most certain first. level: 1 possible or being repaired, 2 reported, 3 well confirmed."""
    dark = {x["country"] for x in sensors if x["source"] == "internet_outages" and x["severity"] >= 2 and x["country"]}
    by_name = {c["n"]: c for c in systems()}
    out = {}
    for s in stories:
        if s["group"] not in ("cyber", "conflict", "nature", "power") or not (hit := about(s["raw"]["title"], s.get("summary") or s["title"], s["countries"])):
            continue
        sure = s["certainty"]["score"]
        for how, names in (("named", hit["named"]), ("near", hit["near"])):
            for n in names:
                level = 1 if hit["fixed"] or sure < 40 else 2 if how == "near" or sure < 65 else 3
                if level == 2 and how == "near" and sure < 55:
                    level = 1
                if level >= 1 and how == "named" and dark & set(by_name[n]["cc"]):
                    level = 3
                e = out.setdefault(n, {"name": n, "level": 0, "how": how, "sea": hit["sea"], "box": hit["box"], "fixed": hit["fixed"], "certainty": 0, "stories": [], "lands": by_name[n]["cc"], "dark": sorted(dark & set(by_name[n]["cc"]))})
                if level > e["level"]:
                    e.update(level=level, how=how, sea=hit["sea"], box=hit["box"], fixed=hit["fixed"], certainty=sure)
                if len(e["stories"]) < 5:
                    e["stories"].append({"id": s["id"], "title": s["title"]})
    return sorted(out.values(), key=lambda e: (-e["level"], e["how"] != "named", -e["certainty"]))
