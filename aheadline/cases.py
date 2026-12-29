"""Has something like this happened before, and what followed?

A list of well-documented events since 2014 is the memory. For a story of today we look for cases of the same kind, in the same
place or with the same goods, and then ask the price history what oil, gas, stocks or cotton did in the days after each of them.

Three things keep this honest: every move is compared with what the same price does in ordinary weeks, at least four cases are
needed, and of many comparisons only those count that would rarely come out by chance (Benjamini and Hochberg). What remains:
famous cases became famous because they had consequences. The page says so.
"""
import bisect
import logging
import math
import re
import statistics
import time
from datetime import date
from functools import lru_cache
from pathlib import Path

from . import analyse
from .impact import MARKETS

AFTER = {"d1": (1, "after a day"), "w1": (5, "after a week"), "m1": (20, "after a month")}       # trading days
LEAST, CHANCE = 4, 0.1          # cases needed, share of wrong patterns we accept
log = logging.getLogger("cases")
w = lambda text: re.compile(rf"\b(?:{text})\b", re.I)
# kind: (name, the headline must have this, and this)
KIND = {
    "strait": ("Sea route blocked or attacked", w(r"straits?|canal|hormuz|hormus|suez|red sea|black sea|bab[ -]el[ -]mandeb|gulf of aden|shipping (?:lane|route)s?|meerenge|suezkanal|panamakanal"),
               w(r"clos\w+|block\w*|attack\w*|seiz\w+|halt\w*|suspend\w*|avoid\w*|mines?|mined|drought|divert\w*|reroute\w*|shut\w*|cut\w*|gesperrt|sperr\w*|blockier\w*|angriff\w*")),
    "sabotage": ("Pipeline, cable or power line damaged", w(r"pipelines?|(?:undersea|subsea|submarine|sea|data|power|telecom\w*) cables?|cables? in the \w+ sea|interconnector|seekabel|datenkabel"),
                 w(r"cuts?|damag\w*|sever\w*|explo\w+|sabotag\w*|leak\w*|ruptur\w*|break\w*|broken|attack\w*|beschädigt|durchtrennt")),
    "hack": ("Cyberattack", w(r"cyber[ -]?attacks?|hack(?:ed|ers?|ing|s)?|ransomware|malware|data breach|cyberangriff\w*|hackerangriff\w*"), None),
    "outage": ("Digital service down", w(r"outages?|(?:is|are|goes|go|went|was|were|back) down|unreachable|offline|störung\w*|ausfall"), w(r"cloud\w*|aws|amazon|microsoft|azure|google|internet|websites?|apps?|online|servers?|software|computers?|systems?|heathrow|it")),
    "quake": ("Earthquake", w(r"earthquakes?|quakes?|tsunami|erdbeben"), None),
    "storm": ("Hurricane or typhoon", w(r"hurricanes?|typhoons?|cyclones?|taifun|hurrikan"), None),
    "weather": ("Flood, drought or extreme cold", w(r"droughts?|flood\w*|heat ?waves?|freeze|extreme cold|frost|dürre|überschwemmung\w*|hochwasser|niedrigwasser"), None),
    "port": ("Port closed or on strike", w(r"ports?|dock ?workers?|terminals?|harbou?rs?|hafen\w*|hafenarbeiter\w*"), w(r"strikes?|clos\w+|shut\w*|collaps\w+|halt\w*|congest\w+|walk ?outs?|streik\w*|geschlossen")),
    "export": ("Export ban or restriction", w(r"exports?|exportkontrollen|ausfuhr\w*|entity list|blacklist"), w(r"bans?|banned|restrict\w*|curbs?|controls?|halt\w*|limit\w*|licen[cs]\w+|blacklist\w*|verbot\w*|entity list|beschränk\w*")),
    "sanction": ("Sanctions", w(r"sanctions?|sanctioned|embargo\w*|sanktionen"), None),
    "tariff": ("Tariffs", w(r"tariffs?|import duties|trade war|zölle|strafzölle|handelskrieg|de minimis"), None),
    "opec": ("Decision of the oil producers", w(r"opec\+?"), None),
    "bank": ("Bank in trouble", w(r"banks?|lenders?"), w(r"fail\w*|collaps\w+|rescue\w*|bail\w*|bank run|insolven\w+|takeover")),
    "epidemic": ("Epidemic", w(r"outbreaks?|epidemics?|pandemic|new variant|lockdowns?|quarantine|ebola|mpox|bird flu|ausbruch|epidemie"), None),
    "unrest": ("Unrest or overthrow", w(r"coup|uprising|overthrow\w*|martial law|curfew|riots?|mass protests?|topple\w*|toppled|putsch|ausgangssperre|unruhen|kriegsrecht"), None),
    "power": ("Blackout", w(r"blackouts?|power cuts?|power outages?|grid (?:failure|collapse)|stromausfall"), None),
    "gas": ("Gas deliveries cut", w(r"gazprom|gas (?:deliver\w+|suppl\w+|flows?|transit)|gaslieferung\w*"), w(r"cuts?|halt\w*|stops?|stopped|suspend\w*|reduc\w+|end(?:s|ed)?|gestoppt")),
    "boycott": ("Boycott", w(r"boycott\w*|boykott\w*"), None),
    "plant": ("Accident in a plant, mine or dam", w(r"plants?|factor(?:y|ies)|mines?|refiner(?:y|ies)|dams?|smelters?|fabs?|warehouses?|fabrik\w*|raffinerie|bergwerk"), w(r"fires?|explo\w+|blasts?|accident\w*|collaps\w+|flood\w*|burst\w*|brand|explosion")),
    "war": ("Military strike or invasion", w(r"air ?strikes?|missile (?:attack|strike|barrage)s?|(?:fires?|fired|firing|launch\w*) (?:\w+ ){0,3}(?:missiles?|rockets?|drones?|strikes?|attacks?)|invad\w+|invasion|bombs|bombed|bombing raids?|"
             r"military (?:operation|drills?|exercises?|strikes?|action)|offensive|warplanes|(?:israel|israeli|us|u\.s\.|american|russian?|iran|iranian|india|indian|pakistani?|chin(?:a|ese)|turk(?:ey|ish)|ukrain(?:e|ian)|saudi) (?:strikes?|attacks?)|"
             r"raketenangriff\w*|luftangriff\w*|militärschlag\w*|us-angriff\w*|invasion|greift \w+ an"), None)}
# Terror and street fighting are terrible, but no case like an attack by one state on another. And a look back is no event.
NO_WAR = w(r"car bombs?|suicide|roadside|gunm[ae]n|militants?|insurgents?|court|trial|abuse|anniversary|years? (?:ago|after|on)|history|dock ?workers?|unions?|walk ?outs?|wages?|pay|teachers|pilots|streik\w*|talks")
ACTORS = {"US", "RU", "CN"}     # named in half of all such headlines. That they take part again says little about how alike two cases are
NEAR = {("strait", "war"): 0.55, ("port", "strait"): 0.4, ("hack", "outage"): 0.45, ("outage", "power"): 0.4, ("storm", "weather"): 0.55, ("export", "sanction"): 0.5, ("export", "tariff"): 0.45, ("gas", "sanction"): 0.5,
        ("gas", "sabotage"): 0.5, ("sabotage", "war"): 0.4, ("sanction", "tariff"): 0.35, ("plant", "power"): 0.3, ("opec", "strait"): 0.3, ("epidemic", "port"): 0.3, ("boycott", "tariff"): 0.35, ("boycott", "export"): 0.35}
NAMES = {k: v[0] for k, v in KIND.items()} | {"vote": "Vote or budget", "market": "Shock on the markets"}


def _read(path, own=False):
    out = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        try:
            day, kind, places, goods, title = (x.strip() for x in line.split("|", 4))
            out.append({"day": date.fromisoformat(day).toordinal() - 719163, "date": day, "kind": kind.split("+")[0], "kinds": kind.split("+"), "places": [c for c in places.split() if c in analyse.countries()],
                        "goods": [g for g in goods.split() if g != "-"], "title": title, "own": own})
        except ValueError:
            log.warning("line %s of %s is not readable: %s", number, path, line[:80])
    return out


@lru_cache(1)
def known(folder=""):
    """All cases, those you added included."""
    out = _read(Path(__file__).parent / "data" / "cases.txt")
    if folder and (mine := Path(folder) / "cases.txt").exists():
        out += _read(mine, True)
    return out


def kinds(s):
    """What kind of event a story reports: ['strait', 'war']. The headline decides."""
    text = s["title"]
    if s["group"] in ("culture", "other") or s.get("topic") == "sport":
        return []
    found = [k for k, (_, must, also) in KIND.items() if must.search(text) and (not also or also.search(text))]
    if "war" in found and (s["group"] != "conflict" or NO_WAR.search(text)):
        found.remove("war")                         # a strike of train drivers
    if "port" in found and ("strait" in found or "war" in found):      # a strike on a port is no strike in a port
        found.remove("port")
    return found


def similar(s, meaning=None, folder="", most=8):
    """Cases that resemble this story, the closest first. meaning: {number of the case: how close in meaning, 0 to 1}, if there is a model for that."""
    mine, places, goods = kinds(s), set(s["countries"][:3]), {h["id"] for h in s.get("supply", ())}
    regions, out = {analyse.countries()[c]["r"] for c in places}, []
    today = time.time() // 86400
    for n, c in enumerate(known(folder)):
        same = max((1.0 if k == x else NEAR.get(tuple(sorted((k, x))), 0) for k in mine for x in c["kinds"]), default=0)
        close = (meaning or {}).get(n, 0)
        if today - c["day"] < 3 or not same and close < 0.6:
            continue
        far = 0.35 if set(c["kinds"]) & {"hack", "outage", "bank", "market"} else 0     # these do not stop at a border
        both = places & set(c["places"])
        there = (0.45 if both <= ACTORS and "war" in c["kinds"] else 1.0) if both else 0.35 if far or regions & {analyse.countries()[p]["r"] for p in c["places"]} else 0
        what = min(1.0, len(goods & set(c["goods"])) / 1.5) if goods and c["goods"] else 0
        score = 0.42 * same + 0.24 * there + 0.24 * what + 0.35 * max(0, close - 0.3)
        if score >= 0.5 and (there or what or close >= 0.5):
            why = [NAMES[x] for x in c["kinds"] if x in mine][:1] or [NAMES[c["kind"]]]
            out.append({**{k: c[k] for k in ("date", "day", "title", "kind", "places", "goods", "own")}, "score": round(score, 2), "why": why, "shared": sorted(goods & set(c["goods"]))})
    out.sort(key=lambda c: (-c["score"], -c["day"]))
    kept = []
    for c in out:                                   # two events of the same week are one case for the markets
        if all(abs(c["day"] - k["day"]) > 4 for k in kept):
            kept.append(c)
    return kept[:most]


# --- what followed --------------------------------------------------------------------------------------

KEPT = {"at": 0.0, "from": None, "prices": {}, "moves": {}}         # 40,000 prices that change once a month


def history(db, tickers=MARKETS):
    """{ticker: [(day, close), ...]} from the long price history. Kept for an hour."""
    source = db.execute("PRAGMA database_list").fetchone()[2]
    if KEPT["prices"] and KEPT["from"] == source and time.time() - KEPT["at"] < 3600 and len(KEPT["prices"]) == len(tickers):
        return KEPT["prices"]
    out = {}
    for t in tickers:
        rows = db.execute("SELECT ts, value FROM prices WHERE series=? ORDER BY ts", (f"day:{t}",)).fetchall()
        if len(rows) > 300:
            out[t] = [(int(ts // 86400), v) for ts, v in rows if v and v > 0]
    KEPT.update(at=time.time(), prices=out, moves={}, **{"from": source})
    return out


def _ordinary(t, rows, steps):
    """What this price does in any time of that length: (number, average, spread, share that rises, middle size of a move)."""
    keep = KEPT["moves"] if KEPT["prices"].get(t) is rows else {}
    if (t, steps) not in keep:
        every = _moves(rows, steps)
        keep[t, steps] = (len(every), statistics.fmean(every), statistics.pstdev(every), sum(x > 0 for x in every) / len(every), statistics.median(abs(x) for x in every)) if every else (0, 0, 0, 0, 0)
    return keep[t, steps]


def _moves(rows, steps):
    """Every move over so many trading days, in percent."""
    return [(b[1] / a[1] - 1) * 100 for a, b in zip(rows, rows[steps:]) if b[0] - a[0] < steps * 1.4 + 12]


def followed(past, found):
    """What each price did after the cases: [{ticker, name, when, n, median, up, usual_up, usual, clear}], the clearest first."""
    out = []
    for t, rows in past.items():
        days = [d for d, _ in rows]
        for key, (steps, text) in AFTER.items():
            many, middle, wide, usual_up, usual_size = _ordinary(t, rows, steps)
            if many < 250:
                continue
            got = []
            for c in found:
                i = bisect.bisect_left(days, c["day"]) - 1        # the last price before it happened
                if i >= 0 and i + steps < len(rows) and c["day"] - days[i] < 6:
                    got.append((rows[i + steps][1] / rows[i][1] - 1) * 100)
            n = len(got)
            if n < LEAST or not wide:
                continue
            cut = [max(-4, min(4, (x - middle) / wide)) for x in got]           # one wild case must not decide alone
            z = sum(cut) / math.sqrt(n)
            up = sum(x > 0 for x in got) / n
            out.append({"ticker": t, "name": MARKETS[t][0] if t in MARKETS else t, "when": key, "text": text, "n": n, "median": round(statistics.median(got), 1), "up": round(up, 2), "usual_up": round(usual_up, 2),
                        "usual": round(usual_size, 1), "p": math.erfc(abs(z) / math.sqrt(2)), "all": [round(x, 1) for x in got]})
    out.sort(key=lambda x: x["p"])
    clear = max((n for n, x in enumerate(out, 1) if x["p"] <= CHANCE * n / len(out)), default=0)
    for n, x in enumerate(out):
        same = max(x["up"], 1 - x["up"])
        x["clear"] = n < clear and same >= 0.7 and abs(x["median"]) >= 0.6 * x["usual"]
        x["p"] = round(x["p"], 4)
    return out


def summary(result, most=4):
    """For the page: the clear patterns, one line per price, or an honest 'nothing clear'."""
    best = {}
    for x in result:
        if x["clear"] and x["ticker"] not in best:
            best[x["ticker"]] = x
    return list(best.values())[:most]


def look(db, s, meaning=None, folder=""):
    """Everything for one story, or None if we know nothing like it."""
    if (s.get("impact") or {}).get("score", 100) < 30:             # a small story has no large precedents
        return None
    found = similar(s, meaning, folder)
    if not found:
        return None
    past = history(db)
    result = followed(past, found) if len(found) >= LEAST else []
    return {"cases": found, "kinds": [NAMES[k] for k in kinds(s)], "followed": summary(result), "tested": len({x["ticker"] for x in result}), "history": bool(past), "least": LEAST}
