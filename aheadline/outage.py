"""Who is down? Telecom operators, payment, security and consumer services, from three independent sides.

Measured: how much of a network can be reached (IODA). Reported: headlines that name the company and an outage. And people who
search for it. Most of these companies have no status page that a program can read, or admit a problem late.
"""
import functools
import json
import re
import time
from collections import Counter
from pathlib import Path

GROUPS = {"cloud": "Cloud", "security": "Security", "work": "Work", "pay": "Shops and payments", "dev": "Developers", "ai": "AI", "consumer": "Social, media, games", "telecom": "Telecom", "page": ""}
DOWN = (r"(?:(?:major|massive|nationwide|widespread|global|big|network|mobile|internet|service|phone|broadband|wireless|system|payment|card|it|worldwide|regional)\s+){0,3}(?:outages?|blackout)|(?:is|are|goes?|went|going|still|completely|currently|was|were)\s+down(?!\s+(?:\d|by|to|on|from|slightly|sharply))|"
        r"down\s+(?:for|worldwide|nationwide|across|as\s+(?:users|thousands|customers))|(?:not|stops?|stopped)\s+working|no\s+(?:signal|service)|without\s+(?:signal|service|internet|phone|network)|"
        r"(?:network|service|system|internet|mobile)\s+(?:failure|problems?|issues?|disruptions?|crash)|knocked\s+offline|goes?\s+offline|went\s+offline|suffers?\s+(?:outage|disruption)|(?:hit|affected|plagued)\s+by\s+(?:an?\s+)?(?:major\s+|massive\s+)?(?:outage|disruption)|"
        r"(?:groß|netz|internet)?störung(?:en)?|(?:netz|internet|total)?ausf[aä]ll\w*|ausgefallen|lahmgelegt|kein\s+(?:netz|internet|empfang)|gestört|"
        r"caíd[ao]s?|caido|apagón|sin\s+servicio|panne|en\s+panne|disservizi?|guasto|in\s+down|storing(?:en)?|fora\s+do\s+ar|instabilidade|awaria|driftstörning|problemes?\s+de\s+réseau")
OUT = re.compile(rf"(?<!\w)(?:{DOWN})(?!\w)", re.I)
# What only mentions an outage: money, courts, looking back, and shares that are down.
NOT = re.compile(r"\d\s?%|\b(?:shares?|stocks?|aktien?|fine[ds]?|lawsuits?|sue[sd]?|settle\w*|compensation|refunds?|credits?|years? ago|last (?:week|month|year)|anniversary|inquiry|hearing|testif\w*|lessons|penalty|earnings|revenue|sales|subscribers|"
                 r"price|quarter|report finds|drill|prepar\w+|avoid|prevent\w*|deny|denies|planned|geplante?\w*|bußgeld|entschädigung|klage|slow(?:s|ing)? down|shut(?:s|ting)? down|crack\w* down|cuts? down|down payment|how to|explained)\b", re.I)
ASK = re.compile(r"\b(?:down|störung(?:en)?|ausfall|caída|caido|panne|outage|status|guasto|storing|problem[ie]?s?)\b", re.I)
OVER = re.compile(r"\b(?:restored|resolved|fixed|back (?:online|up|on)|recovers?|recovered|over|ended|behoben|wieder (?:da|verfügbar|erreichbar|online|normal)|rétabli|restablecid[oa]|risolto)\b", re.I)
WIDE = re.compile(r"\b(?:nationwide|worldwide|global(?:ly)?|massive|major|millions|bundesweit\w*|weltweit\w*|deutschlandweit\w*|großstörung|across (?:the )?(?:country|us|uk|germany|europe)|masiva|mondiale)\b", re.I)
PHONE = re.compile(r"\b(?:networks?|mobile|phones?|internet|broadband|wi-?fi|calls?|customers?|users?|signal|telecom\w*|5g|4g|cellular|wireless|payments?|cards?|service|emergency calls|netz\w*|handy\w*|mobilfunk\w*|festnetz|telefon\w*|kunden|réseau|clients|red|móvil|rete|clienti|telefonia|rede|klant\w*|bereik|games?|players?|servers?)\b", re.I)


@functools.cache
def watched():
    out = []
    for line in (Path(__file__).parent / "data" / "telecom.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and line[0] != "#":
            name, cc, nets, ticker, names, group = (x.strip() for x in line.split("|"))
            words = [w.strip() for w in names.split(";") if w.strip()]
            clear, vague = [w for w in words if w[0] != "~"], [w[1:] for w in words if w[0] == "~"]
            out.append({"name": name, "country": cc or None, "nets": nets.split(), "ticker": ticker, "group": group, "words": words,
                        "clear": re.compile(rf"(?<![\w&])(?:{'|'.join(map(re.escape, clear))})(?![\w&])", re.I) if clear else None,
                        "vague": re.compile(rf"(?<![\w&])(?:{'|'.join(map(re.escape, vague))})(?![\w&])") if vague else None})
    return out


@functools.cache
def _quick():
    """One pattern for all names: most headlines name nobody, and are done after one look."""
    return re.compile("(?<![\\w&])(?:" + "|".join(sorted({re.escape(w.strip("~")) for f in watched() for w in f["words"]}, key=len, reverse=True)) + ")(?![\\w&])", re.I)


def named(text, country=None):
    """The watched companies that this headline names. Several operators share a name, such as Vodafone: then the country decides."""
    if not _quick().search(text):
        return []
    by = {}                                         # the name as it stands there -> who may be meant
    for f in watched():
        if m := (f["clear"] and f["clear"].search(text)) or (f["vague"] and PHONE.search(text) and f["vague"].search(text)):
            by.setdefault(m[0].lower(), []).append(f)
    out = []
    for word, same in by.items():
        here = [f for f in same if f["country"] and f["country"] == country]
        alone = _bearers()[word] == 1 and (not same[0]["country"] or not country or bool(same[0]["clear"] and same[0]["clear"].search(text)))
        out += here or (same if alone else [])
    return out


@functools.cache
def _bearers():
    """How many companies share a name."""
    return Counter(w.strip("~").lower() for f in watched() for w in f["words"])


def says(title, country=None):
    """[(company, over?, wide?)] if the headline reports an outage now, else []."""
    if not (m := OUT.search(title)) or NOT.search(title):
        return []
    return [(f, bool(OVER.search(title)), bool(WIDE.search(title))) for f in named(title, country)]


def board(notes, found, interest=(), now=None):
    """Every watched company with what speaks for an outage: [{name, group, country, ticker, level, measured, stories, searches, since}], the worst first.
    notes: from the source telecom, found: stories, interest: what people search for."""
    now, nets, out = now or time.time(), {n["name"]: n for n in notes}, {}
    for f in watched():
        n = nets.get(f["name"])
        out[f["name"]] = {"name": f["name"], "group": f["group"], "country": f["country"], "ticker": f["ticker"], "level": 0, "since": 0, "measured": None, "stories": [], "searches": None, "net": bool(f["nets"]),
                          "seen": bool(n and now - n["ts"] < 5400)}
        if n and now - n["ts"] < 5400 and (n["level"] or n["until"] > now - 6 * 3600):
            out[f["name"]]["measured"] = {k: n[k] for k in ("level", "depth", "since", "until", "sensors")}
    for s in found:
        if now - s["last"] > 18 * 3600 or now - s["first"] > 48 * 3600:
            continue
        for f, over, wide in says(s["title"], s.get("country")):
            level = 0 if over else 1 if s["outlets"] < 2 else 3 if s["outlets"] >= 6 and wide or s["outlets"] >= 12 else 2 if s["outlets"] >= 3 or wide else 1
            out[f["name"]]["stories"].append({"id": s["id"], "title": s["title"], "outlets": s["outlets"], "first": s["first"], "over": over, "level": level})
    for x in interest:
        places = {p["cc"] if isinstance(p, dict) else p for p in x.get("places") or ()}
        for t in x["terms"]:
            if ASK.search(t["term"]) or OUT.search(t["term"]):
                for f in watched():
                    if (f["clear"] and f["clear"].search(t["term"]) or f["vague"] and re.search(f["vague"].pattern, t["term"], re.I)) and (not f["country"] or f["country"] in places):
                        n, old = (x.get("from") or {}).get("google") or 0, out[f["name"]]["searches"]
                        if not old or n > old["n"]:
                            out[f["name"]]["searches"] = {"term": t["term"], "n": n, "level": 2 if n >= 20000 else 1}
    for x in out.values():
        parts = [p["level"] for p in (x["measured"], x["searches"], max(x["stories"], key=lambda s: s["level"], default=None)) if p and p["level"]]
        x["stories"] = sorted(x["stories"], key=lambda s: (-s["level"], -s["outlets"]))[:3]
        if parts:                                   # two independent sides that agree are worth one step
            x["level"], x["since"] = min(3, max(parts) + (1 if len(parts) > 1 and max(parts) < 3 else 0)), min([t for t in ((x["measured"] or {}).get("since"), *(s["first"] for s in x["stories"] if s["level"])) if t], default=0)
    return sorted(out.values(), key=lambda x: (-x["level"], x["group"], x["name"]))


def attach(board_, watch):
    """Puts the watched companies on the board of Cyber & Tech: those with a sign of an outage in full, the others only by name.
    What headlines say about a service with a status page goes to that service."""
    by, loud, calm = {x["name"]: x for x in watch}, [], {}
    for s in board_["services"]:
        x = by.pop(s["name"], None)
        if x and (x["stories"] or x["searches"]):
            s["news"] = {k: x[k] for k in ("level", "stories", "searches", "since")}
    for x in by.values():
        if x["group"] == "page":
            continue
        if x["level"] or x["measured"] or x["stories"]:
            loud.append({**x, "group": GROUPS[x["group"]]})
        else:
            calm.setdefault(GROUPS[x["group"]], []).append([x["name"], x["country"] or "", x["net"] and x["seen"]])
    board_["loud"], board_["calm"] = sorted(loud, key=lambda x: (-x["level"], x["name"])), calm
    return board_


def load(db, now):
    return [{**json.loads(r["data"]), "ts": r["ts"]} for r in db.execute("SELECT ts, data FROM notes WHERE source='telecom' AND ts>=?", (now - 86400,))]
