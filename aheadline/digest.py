"""The situation in a few lines, and the briefing: which topics matter now, sorted by area, and what changed since last time.

All of this is chosen by fixed rules, with or without a language model. A model only words it, see llm.py.
"""
import json
import re
import time
from collections import Counter

from . import analyse, supply, views
from .impact import MARKETS

AREAS = {"world": "World", "cyber": "Cyber & Tech", "markets": "Markets", "supply": "Supply and transport"}
SUPPLY = {"Oil supply", "Gas and LNG", "Shipping routes", "Grain and fertiliser", "Rare earths and metals", "Air safety and disruption", "Undersea cables and internet", "Nuclear and uranium", "Power grids and storage"}
ALWAYS = ("BZ=F", "^GSPC", "^GDAXI", "EURUSD=X", "TTF=F", "GC=F")
CHANGE = {"new": "New", "grew": "Growing", "confirmed": "Now well confirmed", "eased": "Easing", "same": "Continues"}


def topics(keep, names, asked=None):
    """One entry per development, the most important first. keep: what web._overview() collects."""
    by_id, out = {s["id"]: s for s in keep["stories"]}, []
    wanted = {x["story"]: x for x in keep.get("interest", ()) if x["story"]}
    engine = {i: t for t in keep.get("big", ()) for i in t["ids"]}
    for ids in keep["events"]:
        members = [by_id[i] for i in ids if i in by_id]
        if not members or all(s["quiet"] for s in members):
            continue
        lead = next(s for s in members if not s["quiet"])
        best = max(members, key=lambda s: s["impact"]["score"])
        sure = max(s["certainty"]["score"] for s in members)
        search = next((wanted[s["id"]] for s in members if s["id"] in wanted), None)
        t = {"id": lead["id"], "ids": [s["id"] for s in members], "title": lead["title"], "country": lead["country"], "countries": lead["countries"], "lat": lead["lat"], "lon": lead["lon"], "group": lead["group"], "topic": lead["topic"],
             "impact": best["impact"]["score"], "certainty": sure, "means": best["impact"]["means"], "theme": best["impact"]["theme"], "way": best["impact"]["way"], "verdict": best["impact"]["verdict"],
             "expected": [x for x in best["impact"]["expected"] if x["move"] is not None][:3], "outlets": sum(s["outlets"] for s in members), "stories": len(members), "first": min(s["first"] for s in members), "last": max(s["last"] for s in members),
             "match": any(s.get("match") for s in members), "named": [t for s in members for t, why in s["stocks"].items() if not why][:5], "searched": search["from"].get("google", 0) if search else 0, "geos": search["places"] if search else [], "stories_": members}
        t["worth"] = t["impact"] * (0.4 + sure / 160) * (1.35 if t["match"] else 1) + min(8, t["searched"] / 25000)
        t["live"] = max(s.get("live", 1) for s in members)
        t["chain"] = next((f"{h['why']}. It goes into: {', then '.join(c['name'] for c in h['chain'])}" for s in members for h in s.get("supply", ()) if len(h["chain"]) > 1), "")
        if e := next((engine[i] for i in t["ids"] if i in engine), None):       # how widely it is reported, and whether it still gains
            t["worth"] *= (0.75 + 0.5 * e["wide"] / 100) * {"new": 1.15, "rising": 1.2, "steady": 1, "fading": 0.7}[e["stage"]]
            t |= {"stage": e["stage"], "rank": e["rank"], "wide": e["wide"], "gained": e["new"]}
        t["worth"] *= t["live"]                     # what happens now comes before what has been going on for days
        out.append(t)
    return sorted(out, key=lambda t: -t["worth"])


def spread(found, most, least=0):
    """The first ones, but not five times the same country or subject."""
    rest, out, country, group = [t for t in found if t["impact"] >= least], [], Counter(), Counter()
    while rest and len(out) < most:
        t = max(rest, key=lambda t: t["worth"] * 0.55 ** country[t["country"]] * 0.8 ** group[t["group"]])
        rest.remove(t)
        out.append(t)
        country[t["country"]] += 1
        group[t["group"]] += 1
    return out


def sure_enough(found, least):
    """Only what is well reported, unless that leaves too little."""
    for limit in (least, 40, 25):
        good = [t for t in found if t["certainty"] >= limit]
        if limit <= least and len(good) >= 3:
            return good
    return found


def area(t):
    if t["topic"] in ("cyber", "tech"):
        return "cyber"
    if t["theme"] in SUPPLY:
        return "supply"
    return "markets" if t["topic"] == "economy" or t["theme"] in ("Interest rates", "Trade conflict") else "world"


def line(t, text=""):
    return {"story": t["id"], "title": t["title"], "text": text or t["title"], "why": t["means"], "lat": t["lat"], "lon": t["lon"], "country": t["country"], "group": t["group"], "impact": t["impact"], "certainty": t["certainty"], "outlets": t["outlets"], "last": t["last"]}


def situation(keep, names, note=None, now=0):
    """The three lines above the map. note: what the language model wrote, used as long as its topics are still there."""
    found = topics(keep, names)
    if keep.get("view") and sum(t["match"] for t in found) >= 3:        # a view shows what matters for this view
        found = [t for t in found if t["match"]]
    top = spread(sure_enough(found, 55), 3, 15 if keep.get("view") else 20)
    if note and now - note["ts"] < 5 * 3600:
        home = {i: t for t in found for i in t["ids"]}
        lines = [{**line(home[x["story"]], x["text"]), "why": x["why"] or home[x["story"]]["means"]} for x in note["lines"] if x["story"] in home]
        if len(lines) >= min(2, len(top)):
            return {"by": note["model"], "ts": note["ts"], "lines": lines[:4]}
    return {"by": "", "ts": now, "lines": [line(t) for t in top]}


def compare(t, before):
    """How a topic changed since the last briefing. before: {story id: [outlets, impact, certainty, way]}."""
    old = next((before[str(i)] for i in t["ids"] if str(i) in before), None)
    if not old:
        return "new"
    if t["way"] < 0 <= old[3]:
        return "eased"
    if old[2] < 65 <= t["certainty"]:
        return "confirmed"
    return "grew" if t["outlets"] >= 1.6 * old[0] + 3 else "same"


def figures(keep):
    """Measured values for the head of the briefing: the unusual ones first, then the usual suspects."""
    m = keep["signs"].markets()
    loud = sorted((x for x in m if x["state"]), key=lambda x: -abs(x["d1"] or 0) / (x["usual"] or 1))
    rows = [*loud, *(x for t in ALWAYS for x in m if x["ticker"] == t and x not in loud)][:6]
    return [{k: x[k] for k in ("ticker", "name", "unit", "digits", "price", "ts", "d1", "w1", "state", "means")} for x in rows]


def alarms(keep):
    """What instruments and status pages report, in one line each."""
    out = [{"kind": "sensor", "title": x["title"] + (f", usual are {round(x['normal'])}" if x["source"] == "sea_passages" and x["normal"] else ""), "severity": x["severity"], "source": x["source"], "certainty": x["certainty"]} for x in keep["signs"].sensors if x["severity"] >= 2 and x["source"] not in ("attention", "markets")]
    out += [{"kind": "cable", "title": f"Undersea cable {c['name']}: damage reported" if c["how"] == "named" else f"Damaged undersea cable reported, {c['sea'] or 'sea area not named'}", "severity": c["level"], "source": "cables", "certainty": c["certainty"], "story": c["stories"][0]["id"]}
            for c in keep.get("cables", ()) if c["level"] >= 2 and not c["fixed"]]
    seen, rows = set(), []
    for x in sorted(out, key=lambda x: -x["severity"]):
        if x["title"] not in seen:
            seen.add(x["title"])
            rows.append(x)
    return rows[:8]


def digest(keep, cfg, names, before=None):
    """The briefing by rules. before: the snapshot of the last one."""
    found, before = topics(keep, names), before or {}
    for t in found:
        t["change"] = compare(t, before) if before else ""
    rows, used = [], set()
    for key, name in AREAS.items():
        mine = spread([t for t in found if area(t) == key], 6, 15 if key != "world" else 25)
        rows.append({"key": key, "name": name, "topics": mine})
        used.update(t["id"] for t in mine[:4])
    for name, v in cfg["views"].items():            # your own fields, such as fashion retail
        if name in ("Investing", "Cyber & Tech", "Tech"):
            continue
        look, mine = views.View(name, v), []
        for t in found:
            why = next((w for s in t["stories_"] if (w := [x for x in look.why(s, names) if not x.endswith("matters here")])), None)       # that it happens in China alone is no reason
            if why and t["impact"] >= 25 and t["id"] not in used:
                mine.append({**t, "because": why})
        for r in rows:                              # one topic, one place
            r["topics"] = [t for t in r["topics"] if t["id"] not in {x["id"] for x in mine[:5]}]
        rows.insert(0, {"key": "view:" + name, "name": name, "topics": mine[:5], "own": True})
    here = {str(i) for t in found for i in t["ids"]}
    gone = [{"story": int(i), "title": old[4]} for i, old in before.items() if len(old) > 4 and i not in here][:4]
    fresh = [t for t in found if t["change"] == "new" and t["impact"] >= 40][:12]
    return {"areas": [r for r in rows if r["topics"]], "figures": figures(keep), "alarms": alarms(keep), "gone": gone,
            "count": {"topics": len(found), "new": sum(t["change"] == "new" for t in found) if before else None, "strong": sum(t["impact"] >= 50 for t in found), "stories": len(keep["stories"]), "minor": sum(bool(s["quiet"]) for s in keep["stories"])},
            "fresh": [t["id"] for t in fresh], "found": found, "soon": soon(keep)}


def soon(keep):
    """The next 24 hours in a few lines: dates that matter, then what will probably grow."""
    a = keep.get("ahead") or {"plan": [], "dates": [], "topics": []}
    out = [{"text": p["title"], "at": p["at"], "story": None, "p": None} for p in a["plan"] if p["weight"] >= 3 and p["what"] == "economy"][:4]
    out += [{"text": d["title"], "at": None, "story": d["story"], "p": None} for d in a["dates"][:3]]
    return out + [{"text": t["title"], "at": None, "story": t["id"], "p": t["shown"], "say": t["say"]} for t in a["topics"] if t["kind"] == "grow" and t["p"] >= 0.5][:3]


def snapshot(d):
    out = {}
    for t in d["found"][:60]:
        out[str(t["id"])] = [t["outlets"], t["impact"], t["certainty"], t["way"], t["title"][:140]]
        for i in t["ids"][1:4]:                     # the most important story may be another one tomorrow
            out.setdefault(str(i), [t["outlets"], t["impact"], t["certainty"], t["way"]])
    return out


def public(d):
    """What the page needs of a digest."""
    pick = lambda t: {k: t[k] for k in ("id", "title", "country", "group", "impact", "certainty", "means", "theme", "outlets", "stories", "last", "change", "searched", "geos", "expected")} | ({"because": t["because"]} if t.get("because") else {})
    return {**{k: d[k] for k in ("figures", "alarms", "gone", "count", "soon")}, "top": d["found"][0]["title"] if d["found"] else "", "areas": [{**{k: r[k] for k in ("key", "name")}, "own": r.get("own", False), "certainty": sure(r["topics"]), "topics": [pick(t) for t in r["topics"]]} for r in d["areas"]]}


def sure(rows):
    """How well an area is confirmed: its topics by weight."""
    total = sum(t["impact"] + 5 for t in rows)
    return round(sum(t["certainty"] * (t["impact"] + 5) for t in rows) / total) if total else None


# --- for the language model -------------------------------------------------------------------------

def material(t, headlines, now):
    """One topic as the model sees it."""
    known = analyse.countries()
    out = {"id": t["id"], "headlines": list(dict.fromkeys([t["title"], *headlines]))[:6], "country": known[t["country"]]["n"] if t["country"] else None, "certainty": t["certainty"], "impact": t["impact"], "outlets": t["outlets"],
           "hours_old": round((now - t["last"]) / 3600, 1), "what_usually_follows": t["means"]}
    if t["expected"]:
        out["prices_since"] = ", ".join(f"{x['name']} {x['move']:+.1f}%" for x in t["expected"])
    if t["searched"]:
        out["people_search_for_it"] = f"{t['searched']} searches in {', '.join(known[c]['n'] for c in t['geos'][:3] if c in known)}"
    if t.get("chain"):
        out["supply_chain"] = t["chain"]
    if t.get("stage") in ("new", "rising") and t.get("gained", 0) >= 5:
        out["gaining"] = f"{t['gained']} more outlets in three hours"
    if CHANGE.get(t.get("change")):
        out["since_last_briefing"] = CHANGE[t["change"]]
    if t.get("because"):
        out["matters_for_the_reader_because"] = t["because"]
    return out


def words(t):
    """Everything a sentence about this topic may be built from. Without ids and scores, because '98' must not pass as a number of victims."""
    return "\n".join([*t["headlines"], *(str(t[k]) for k in ("country", "what_usually_follows", "prices_since", "people_search_for_it", "supply_chain", "gaining", "matters_for_the_reader_because") if t.get(k))])


def readings(rows):
    return "\n".join(f"{r['what']} {r.get('day', '')} {r.get('week', '')} {round(abs(r.get('day') or 0), 1)} {round(abs(r.get('week') or 0), 1)} {round(abs(r.get('day') or 0))} {round(abs(r.get('week') or 0))}" for r in rows)


def measured(keep):
    return [{"what": f"{m['name']} {m['price']:.4g} {m['unit']}".strip(), "day": m["d1"], "week": m["w1"], "state": {"today": "unusual today", "week": "unusual this week"}.get(m["state"], "normal")} for m in keep["signs"].markets()] + [
        {"what": x["title"], "certainty": x["certainty"]} for x in alarms(keep)]


def page_facts(keep, page, focus, names):
    """What the page that somebody looks at shows, for a question about it."""
    out = {}
    if page in ("rising", "world"):
        out["rising_topics"] = [{"title": t["title"], "stage": t["stage"], "more_outlets_in_3_hours": t["new"], "other_hints": [f"{c['name']}: {c['text']}" for c in t["channels"] if c["kind"] != "news"]} for t in keep.get("rising", ())[:14]]
    if page == "ahead" and keep.get("ahead"):
        a = keep["ahead"]
        out["planned"] = [{"what": p["title"], "at": time.strftime("%a %H:%M", time.localtime(p["at"]))} for p in a["plan"]][:20] + [{"what": d["title"], "announced": True} for d in a["dates"]]
        out["expected_topics"] = [{"title": t["title"], "expectation": t["say"], "percent": round(100 * t["shown"]), "because": t["why"]} for t in a["topics"]]
        out["not_seen_by_exchanges"] = [{"title": m["title"], "usually": [("up " if x["way"] > 0 else "down ") + x["name"] for x in m["moves"]]} for m in a["markets"]]
        out["may_follow"] = [{"because": k["why"][0]["text"] if k["why"] else "", "steps": [f"{s['name']}, {s['when']}" for s in k["steps"]]} for k in a["knock"]]
        out["readings_tomorrow"] = [r["title"] for r in a["readings"]]
    if page in ("web", "stocks", "ahead"):
        out["materials_under_strain"] = [{"what": supply.things()[i]["n"], "because": [w["text"] for w in x["why"][:3]], "largest_makers": supply.about(i)} for i, x in sorted(keep.get("strained", {}).items(), key=lambda x: -x[1]["score"])[:10]]
    if page == "stocks":
        out["deals_in_headlines"] = [d["title"] for d in keep.get("deals", ())[:12]]
    if page == "rising":
        out["people_look_for"] = [{"terms": [t["english"] or t["term"] for t in x["terms"][:3]], **x["from"], "where": x["places"][:4], "story": x["title"]} for x in keep["interest"] if not x["quiet"]][:25]
    if page in ("rising", "world"):
        out["instruments"] = [{"what": x["title"], "severity": x["severity"], "certainty": x["certainty"]} for x in keep["signs"].sensors if x["severity"] and x["source"] != "attention"][:25]
    if page in ("vitals", "world", "rising"):
        out["readings_far_from_usual"] = [{"what": g["title"], "means": g.get("text", ""), "certainty": g["certainty"]} for g in keep.get("gauges", ()) if g["level"]][:40 if page == "vitals" else 14]
        out["places_with_several_signs"] = [{"place": analyse.countries()[x["country"]]["n"], "signs": [r["text"] for r in x["signs"]]} for x in keep.get("converging", ())[:6]]
    if page == "vitals":
        f = keep.get("forces") or {"fleet": [], "planes": []}
        out["us_navy_last_report"] = {x["place"]: [s["name"] for s in x["ships"]] for x in f["fleet"]}
        out["military_planes_visible"] = Counter(f"{p['role']} over {p['area']}" for p in f["planes"]).most_common(20)
        out["usual_readings"] = [g["title"] for g in keep.get("gauges", ()) if not g["level"] and g["group"] in ("sea", "port", "water", "river", "air")][:70]
    if page in ("stocks", "briefing"):
        q = keep["signs"].quotes
        out["stocks"] = [{"ticker": t, "name": names.get(t, t), "price": round(q[t]["price"], 2), "currency": q[t]["currency"], "day": q[t]["d1"], "week": q[t]["w1"], "month": q[t]["m1"]} for t in list(dict.fromkeys([*(focus.get("tickers") or []), *q]))[:45] if t in q and t not in MARKETS]
    if keep.get("board") and (page in ("rising",) or focus.get("view") == "Cyber & Tech"):
        b = keep["board"]
        out["cloud_services_with_problems"] = [{"name": s["name"], "problems": [o["title"] for o in s["open"] if o["level"]][:3]} for s in b["services"] if s["level"]]
        out["companies_with_signs_of_an_outage"] = [{"name": x["name"], "country": x["country"], "network_out_of_reach_percent": (x["measured"] or {}).get("depth"), "headlines": [s["title"] for s in x["stories"]], "searched": (x["searches"] or {}).get("term")} for x in b.get("loud", ()) if x["level"]][:8]
        out["security_holes_in_use"] = [f"{h['maker']} {h['product']}" for h in b["holes"][:12]]
        if b["ransom"]:
            out["claims_by_ransomware_gangs"] = {"this_week": b["ransom"]["week"], "usual_week": b["ransom"]["usual"], "victims": [f"{v['name']} ({v['sector'] or 'sector unknown'}, {v['country']})" for v in b["ransom"]["victims"][:8]]}
    return out


def clean(text, source, english, limit, log=None):
    """Drops every sentence that contains a number, a country or a name that the material does not."""
    text, kept = " ".join(str(text).split())[:limit * 2] if isinstance(text, (str, int, float)) else "", []
    for part in re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ“\"'(0-9])", text):
        if part and not (wrong := analyse.invented(part, source, english)):
            kept.append(part)
        elif part and log:
            log.info("sentence not used, the headlines do not say it: %s", ", ".join(wrong[:4]))
    out = " ".join(kept)
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + "…"


def load_note(db, kind, key):
    r = db.execute("SELECT ts, data FROM notes WHERE source=? AND key=?", (kind, key)).fetchone()
    return {**json.loads(r["data"]), "ts": r["ts"]} if r else None
