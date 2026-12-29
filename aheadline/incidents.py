"""Finds the plane behind a story. 'Fire on board: flight lands in Newfoundland' names no flight number, but we may have
followed an airliner that sent an emergency code and landed there an hour before."""
import json
import re

from . import planes

AIR = re.compile(r"\b(?:planes?|flights?|jet(?:liner)?|airliners?|aircraft|boeing|airbus|a3[1-8]0|7[2-8]7|flugzeug\w*|flug|maschine|passagierjet|passenger jet)\b", re.I)
TROUBLE = re.compile(r"\b(?:emergenc\w*|divert\w*|mayday|smoke|fire|engine|turbulence|unruly|bomb|medical|cabin pressure|decompress\w*|returned?|turn(?:s|ed)? (?:back|around)|lands? safely|notland\w*|umgeleitet|rauch|feuer|brand|triebwerk\w*|umgekehrt|zwischenlandung|bird strike|lightning|7700|hijack\w*|entführ\w*)\b", re.I)


def load(db, now, hours=48):
    out = []
    for r in db.execute("SELECT * FROM vehicles WHERE id LIKE 'plane|%' AND info LIKE '%\"emergency\"%' AND checked>=? ORDER BY checked DESC LIMIT 60", (now - hours * 3600,)):
        i = json.loads(r["info"])
        out.append({"id": r["id"], "call": r["id"].split("|")[1], "since": i["emergency"]["since"], "info": i})
    return out


def fits(s, e):
    """How well a story and an emergency belong together. From 4 on they do."""
    raw, i = s["raw"], e["info"]
    text = " ".join([raw["title"], *(p[1] for p in raw.get("past", []))])
    if not (-1800 <= s["first"] - e["since"] <= 20 * 3600) or not AIR.search(text) or not TROUBLE.search(text):
        return 0
    points, low, land = 0, text.lower(), i.get("landed")
    if i.get("airline") and i["airline"].lower() in low:
        points += 3
    if land:
        points += 3 if land["name"].lower() in low else 1.5 if land["country"] in s["countries"] else 0
        if s["lat"] is not None and planes.km(s["lat"], s["lon"], land["lat"], land["lon"]) < 150:
            points += 1.5
    points += sum(1.5 for stop in i.get("route", []) if stop.get("name") and re.search(rf"\b{re.escape(stop['name'].lower())}\b", low))
    kind = {"A": "airbus", "B": "boeing"}.get((i.get("type") or " ")[0])
    return points + (0.5 if kind and kind in low else 0)


def connect(found, emergencies):
    """{story id: plane id} for stories without a flight number of their own."""
    out = {}
    for e in emergencies:
        best = max(((fits(s, e), -s["first"], s["id"]) for s in found if not any(v.startswith("plane|") for v in s["vehicles"])), default=(0, 0, None))
        if best[0] >= 4 and best[2] not in out:
            out[best[2]] = e["id"]
    return out


def words(e):
    """The name of the flight for the map."""
    return planes.flight_name(e["call"])
