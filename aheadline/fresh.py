"""What came in during the last hours, newest first: a live picture instead of a ranking."""
KINDS = {"new": "New", "update": "Development", "measured": "Measured", "talk": "People talk", "price": "Price"}


def build(found, sensors, signals, now, hours=12, most=60):
    """[{ts, kind, text, story, sensor, country, group, certainty}]"""
    out, since, told = [], now - hours * 3600, set()
    for s in found:
        if s["group"] == "other" or s.get("quiet") or s.get("about", s["id"]) in told:
            continue
        enough = s["outlets"] >= 3 or s["event"] or s["certainty"]["score"] >= 60 or bool(s.get("match"))
        row = {"text": s["title"], "story": s["id"], "country": s["country"], "group": s["group"], "certainty": s["certainty"]["score"], "impact": s["impact"]["score"], "outlets": s["outlets"], "match": bool(s.get("match"))}
        if s["first"] >= since and enough:
            out.append({"ts": s["first"], "kind": "new", **row})
        elif (s.get("titled") or 0) >= since and s["impact"]["score"] >= 25:
            out.append({"ts": s["titled"], "kind": "update", "before": s["raw"]["past"][-1][1] if s["raw"].get("past") else "", **row})
        else:
            continue
        told.add(s.get("about", s["id"]))
    for x in sensors:
        if not x["severity"] or (x["begin"] or x["ts"]) < since or x["source"] == "attention" and x["severity"] < 2:
            continue
        out.append({"ts": x["begin"] or x["ts"], "kind": "price" if x["source"] == "markets" else "measured", "text": x["title"], "sensor": x["id"], "country": x["country"], "group": "", "certainty": x["certainty"], "impact": 20 * x["severity"]})
    for a in signals:
        if a["ts"] >= since and a["status"] != "watch" and not a["story"]:
            out.append({"ts": a["ts"], "kind": "talk", "text": a["topic"], "signal": a["id"], "country": None, "group": "", "certainty": a["certainty"]["score"], "impact": a["impact"]["score"]})
    return sorted(out, key=lambda x: -x["ts"])[:most]
