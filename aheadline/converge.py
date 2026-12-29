"""Where several independent signs point to the same place at the same time.

One empty sky may be a storm, one busy day of refuelling planes an exercise. When planes avoid a country, GPS is jammed,
ships stay away and people there search for shelters, something is going on, often before many outlets write about it.
Only signs of different kinds count together: ten headlines are one kind.
"""
import re
from collections import defaultdict

from . import analyse, vitals
from .planes import km

KIND = {"news": "News", "attention": "Attention", "sea": "Ships", "port": "Ports", "air": "Air traffic", "gps": "GPS", "military": "Military flights", "airport": "Airports", "internet": "Internet", "water": "Water", "weather": "Weather", "search": "Searches", "talk": "Social media", "market": "Prices", "odds": "Betting odds", "rail": "Railways", "road": "Roads"}
# Signs only count together if one cause could explain them. An outage of a cloud and a thunderstorm in Miami have nothing in common.
FAMILY = {
    "conflict": ("Security", {"news", "attention", "sea", "port", "air", "gps", "military", "internet", "search", "talk", "market", "odds"}, {"conflict"}),
    "nature": ("Storm, disaster or health", {"news", "attention", "weather", "water", "air", "airport", "port", "rail", "road", "internet", "search", "talk", "sea"}, {"nature"}),
    "cyber": ("Cyber and outages", {"news", "attention", "internet", "search", "talk", "market", "airport"}, {"cyber"}),
    "power": ("Trade, supply and politics", {"news", "attention", "sea", "port", "rail", "water", "market", "search", "talk", "odds"}, {"power"})}
BIG = {"US", "CN", "RU", "CA", "BR", "IN", "AU", "KZ", "AR", "MX", "ID"}      # here two signs may be thousands of kilometres apart
MEASURED = {"sea", "port", "air", "gps", "military", "airport", "internet", "market", "water", "rail"}
FEAR = re.compile(r"\b(?:evacuat\w*|shelter\w*|bunker\w*|siren\w*|air ?raid|missile\w*|explosion\w*|blackout|power (?:cut|outage)|curfew|martial law|coup|border closed|fuel shortage|bank run|boil water|tsunami|earthquake)\b", re.I)


def build(found, gauges, sensors, interest, signals, names, now):
    """[{country, score, early, signs: [{kind, text, weight, ts, ref}]}], the strongest first."""
    by, known = defaultdict(lambda: defaultdict(list)), analyse.countries()

    def add(cc, kind, weight, text, ts, ref, group="", at=None):
        """group: the subject of news and searches, if known. at: where the sign was seen."""
        if cc in known and weight > 0:
            by[cc][kind].append({"kind": kind, "weight": round(weight, 2), "text": text, "ts": ts, "ref": ref, "group": group, "at": at if at and at[0] is not None else None})

    for s in found:
        if s["group"] == "other" or s.get("quiet") or s["impact"]["score"] < 35 or not s["country"]:
            continue
        add(s["country"], "news", min(0.5, s["impact"]["score"] / 180) * (0.6 + s["certainty"]["score"] / 250) * min(1, s.get("live", 1)), s["title"], s["last"], {"story": s["id"], "outlets": s["outlets"]}, s["group"], (s["lat"], s["lon"]))
    for g in gauges:
        if not g["level"] or g["group"] in ("rain", "weather", "storm", "road") and g["level"] < 3:
            continue
        # An area with six countries says less about each of them.
        there, kind = vitals.countries(g), {"river": "water", "rain": "water", "storm": "weather"}.get(g["group"], g["group"])
        for n, cc in enumerate(there):
            add(cc, kind, (0.2, 0.35, 0.5)[g["level"] - 1] * (1 if n == 0 or len(there) <= 3 else 0.6), g["title"], g["ts"], {"gauge": g["id"]}, "", (g.get("lat"), g.get("lon")))
    for x in sensors:
        d = x["data"]
        if not x["severity"] or not x["country"] or "gauge" in d or "strait" in d:
            continue
        kind = "attention" if x["source"] == "attention" else "internet" if "sensors" in d else None
        if kind:
            add(x["country"], kind, (0.2, 0.35, 0.5)[x["severity"] - 1] * (0.8 if kind == "attention" else 1.1), x["title"], x["ts"], {"sensor": x["id"]}, x["data"].get("group", ""))
    for x in interest:
        n, fear = x["from"].get("google", 0), bool(FEAR.search(" ".join([*(t["english"] or t["term"] for t in x["terms"]), *x["heads"]])))
        if x["quiet"] and not fear:
            continue
        for cc in dict.fromkeys([*x["about"][:1], *(x["places"][:1] if fear else [])]):
            term = x["terms"][0]["english"] or x["terms"][0]["term"]
            add(cc, "search" if n else "talk", (0.15 if n < 20000 and len(x["places"]) < 2 else 0.25) + (0.15 if fear else 0), f"{n:,}+ searches for “{term}”" if n else f"Many people talk about “{term}”", x["ts"], {"search": x["id"], "story": x["story"]}, "" if fear else x["group"])
    for a in signals:
        spots = analyse.locate(a["topic"])
        if spots and a["status"] != "watch":
            kind = "odds" if "odds" in a["kinds"] else "talk"
            add(spots[0][0], kind, 0.3, a["topic"], a["ts"], {"signal": a["id"], "story": a["story"]}, analyse.GROUPS[analyse.topic_of(a["topic"], "")])
    for s in found:                                 # prices that move the way the news would make them move
        if s["impact"]["verdict"] == "fits" and s["impact"]["score"] >= 40 and s["country"]:
            x = next((e for e in s["impact"]["expected"] if e["fits"]), None)
            if x:
                add(s["country"], "market", 0.25, f"{x['name']} {x['move']:+.1f}% since the first report".replace("-", "−"), now, {"story": s["id"]}, s["group"])

    seen = defaultdict(set)                         # what is measured there at all, unusual or not
    for g in gauges:
        for cc in vitals.countries(g):
            seen[cc].add({"river": "water", "rain": "weather", "storm": "weather"}.get(g["group"], g["group"]))
    best = {}
    for cc, kinds in by.items():
        for family, (label, allowed, groups) in FAMILY.items():
            mine = {k: fit for k, rows in kinds.items() if k in allowed and (fit := [r for r in rows if not r["group"] or r["group"] in groups])}
            if x := _weigh(cc, _together(cc, mine)):
                x["about"] = label
                x["blind"] = [KIND[k] for k in ("air", "sea", "port", "water") if k in allowed and k not in seen[cc] and not (k == "sea" and "port" in seen[cc])]
                if cc not in best or x["score"] > best[cc]["score"]:
                    best[cc] = x
    return sorted((x for x in best.values() if x["score"] >= 45), key=lambda x: -(x["score"] + 8 * x["early"]))[:12]


def _together(cc, kinds):
    """In a large country, signs from the other end of it do not count together."""
    if cc not in BIG:
        return kinds
    spots = [r for rows in kinds.values() for r in rows if r["at"]]
    if not spots:
        return kinds
    middle = max(spots, key=lambda r: (r["kind"] in MEASURED, r["weight"]))["at"]
    out = {}
    for k, rows in kinds.items():
        near = [r if r["at"] else {**r, "weight": round(r["weight"] * 0.5, 2)} for r in rows if not r["at"] or km(*middle, *r["at"]) < 900]
        if near:
            out[k] = near
    return out


def _weigh(cc, kinds):
    """One kind counts once, by its strongest sign. None if there is too little."""
    best = [max(rows, key=lambda r: r["weight"]) for rows in kinds.values()]
    measured = [r for r in best if r["kind"] in MEASURED]
    if len(best) == 2 and "water" in kinds and not {"news", "sea", "port"} & set(kinds):
        return None                                 # a river stays low for months, so by itself it fits everything that happens there
    if len(best) < 2 or not measured or len(best) < 3 and max(r["weight"] for r in measured) < 0.35:
        return None
    doubt = 1.0
    for r in best:
        doubt *= 1 - r["weight"]
    # Several measured signs of the same kind, such as three empty ports, add a little.
    for kind, rows in kinds.items():
        if kind in MEASURED and len(rows) > 1:
            doubt *= 0.93 ** min(3, len(rows) - 1)
    news = kinds.get("news", [])
    outlets = max((r["ref"]["outlets"] for r in news), default=0)
    best.sort(key=lambda r: (r["kind"] == "news", -r["weight"]))
    return {"country": cc, "score": round(100 * (1 - doubt)), "kinds": len(best), "early": outlets < 12, "outlets": outlets, "signs": best[:7], "more": sum(len(r) for r in kinds.values()) - len(best), "story": max(news, key=lambda r: r["weight"])["ref"]["story"] if news else None,
                "ts": max(r["ts"] for r in best), "names": [KIND[r["kind"]] for r in best]}
