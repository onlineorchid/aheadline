"""Next 24 hours: what is planned, what models expect, which topics will probably grow, and what may follow from it.

Nothing here is a feeling. Every probability starts from how often something like this went on before, is corrected with what
this program has seen itself, is written down, and is checked a day later. The page shows how good the forecasts have been.
A language model may put the result into words, but it changes no number.
"""
import json
import math
import re
import sqlite3
import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import analyse, energy, supply

DAY, SPAN = 86400, 24 * 3600
TOP = 10
KINDS = {"stay": "Topics that stay among the ten biggest", "grow": "Topics that gain more than the day before", "reading": "Readings that are still unusual", "market": "Prices that move more than usual"}
# How often this happens in general, before we have seen anything ourselves. First guesses, on the careful side.
STAY = {"new": (0.55, 0.4, 0.16), "rising": (0.72, 0.5, 0.2), "steady": (0.62, 0.38, 0.1), "fading": (0.4, 0.17, 0.04)}      # by rank: 1 to 3, 4 to 10, further down
GROW = {"new": 0.55, "rising": 0.4, "steady": 0.2, "fading": 0.07}
LASTS = {"air": 0.55, "gps": 0.75, "military": 0.45, "airport": 0.2, "rail": 0.35, "storm": 0.7, "river": 0.92}                 # is it still unusual a day later?
CASES = 24              # so many own cases weigh as much as the first guess

EXCHANGES = [           # name, time zone, opens, closes, index
    ("Tokyo", "Asia/Tokyo", (9, 0), (15, 30), "JP"), ("Hong Kong", "Asia/Hong_Kong", (9, 30), (16, 0), "HK"), ("Frankfurt", "Europe/Berlin", (9, 0), (17, 30), "DE"),
    ("London", "Europe/London", (8, 0), (16, 30), "GB"), ("New York", "America/New_York", (9, 30), (16, 0), "US")]
SHUT = {(1, 1), (12, 25)}
SHUT_IN = {"JP": {(1, 2), (1, 3), (12, 31)}, "HK": {(12, 26)}, "GB": {(12, 26)}, "DE": {(12, 24), (12, 26), (12, 31), (5, 1)}, "US": {(7, 4)}}

DAYS = {n: i for i, names in enumerate(("monday montag", "tuesday dienstag", "wednesday mittwoch", "thursday donnerstag", "friday freitag", "saturday samstag sonnabend", "sunday sonntag")) for n in names.split()}
MONTHS = {n: i for i, names in enumerate(("january januar jan", "february februar feb", "march märz mar", "april apr", "may mai", "june juni jun", "july juli jul", "august aug", "september sept sep", "october oktober oct okt", "november nov",
                                           "december dezember dec dez"), 1) for n in names.split()}
WHEN = re.compile(rf"\b(?:(?P<soon>tomorrow|later today|tonight|morgen(?= (?:früh|vormittag|abend|soll|will|wird|tagt|beginnt|entscheidet))|heute abend)|(?:on|by|am|bis|until|from|ab|this|next|every) (?P<day>{'|'.join(DAYS)})|"
                  rf"(?P<m1>{'|'.join(MONTHS)})\.? (?P<d1>\d{{1,2}})(?!\d|:)|(?P<d2>\d{{1,2}})\.? (?P<m2>{'|'.join(MONTHS)}))\b", re.I)
WILL = re.compile(r"\b(?:to (?:meet|vote|decide|hold|visit|speak|testify|appear|launch|open|close|reopen|begin|start|resume|end|expire|announce|release|unveil|sign|host|address|rule|strike|walk out|publish|take effect|discuss|consider|shut|return|land|arrive|"
                  r"face|be)|will|set to|set for|due|scheduled|expected|planned|plans? (?:to|for)|ahead of|deadline|begins?|starts?|expires?|takes? effect|from|by|until|soll|will|wird|werden|plant|beginnt|ab|bis|vor|tagt|entscheidet|frist)\b", re.I)
WAS = re.compile(r"\b(?:killed|died|struck|hit|attacked|arrested|crashed|said|won|lost|was|were|happened|after|since|last|getötet|sagte|nach|seit|war|waren)\b", re.I)


# --- dates --------------------------------------------------------------------------------------------

def agenda(db, now, span=30 * 3600):
    """Planned dates from the agenda source: [{what, name, at, cc, weight, forecast, previous}], the earliest first."""
    out, seen = [], set()
    try:
        rows = db.execute("SELECT data FROM notes WHERE source='agenda' AND ts>=?", (now - 9 * DAY,)).fetchall()
    except sqlite3.OperationalError:
        return out
    for r in rows:
        d = json.loads(r[0])
        key = (d["name"], d.get("cc"), int(d["at"] // 1800))
        if now - 3 * 3600 <= d["at"] <= now + span and key not in seen:
            seen.add(key)
            out.append(d)
    return sorted(out, key=lambda d: d["at"])


def dated(title, ts, now, span=SPAN + 12 * 3600):
    """When something announced in a headline takes place: (from, to) in unix seconds, or None. ts: when the headline appeared."""
    m = WHEN.search(title)
    if not m or not WILL.search(title) or WAS.search(title) and not re.search(r"\b(?:will|to|deadline|due|soll|wird)\b", title, re.I):
        return None
    base = datetime.fromtimestamp(ts, timezone.utc)
    if m["soon"]:
        day = base + timedelta(days=1) if m["soon"].lower() in ("tomorrow", "morgen") else base
    elif m["day"]:
        day = base + timedelta(days=(DAYS[m["day"].lower()] - base.weekday()) % 7)
        if "next " in m[0].lower():
            return None                             # next Tuesday is not this Tuesday
    else:
        month, number = MONTHS[(m["m1"] or m["m2"]).lower()], int(m["d1"] or m["d2"])
        try:
            day = base.replace(month=month, day=number, year=base.year + (month < base.month - 6))
        except ValueError:
            return None
    begin = day.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return (begin, begin + DAY) if begin + DAY > now and begin < now + span else None


def sessions(now, planned=()):
    """The next opening and the last close of the large exchanges: [{name, cc, opens, closes, open now?, last}]."""
    out, away = [], {d["cc"] for d in planned if d["what"] == "holiday"}
    for name, zone, first, last, cc in EXCHANGES:
        try:
            here = datetime.fromtimestamp(now, ZoneInfo(zone))
        except Exception:                           # no time zone data on this computer
            continue
        rows = []
        for k in range(-6, 8):
            day = (here + timedelta(days=k)).date()
            if day.weekday() > 4 or (day.month, day.day) in SHUT | SHUT_IN.get(cc, set()) or cc in away and k == 0:
                continue
            rows.append(tuple(datetime(day.year, day.month, day.day, *t, tzinfo=ZoneInfo(zone)).timestamp() for t in (first, last)))
        coming, over = [r for r in rows if r[1] > now], [r for r in rows if r[1] <= now]
        if coming and over:
            out.append({"name": name, "cc": cc, "opens": coming[0][0], "closes": coming[0][1], "open": coming[0][0] <= now, "last": over[-1][1]})
    return out


# --- experience ---------------------------------------------------------------------------------------

def bucket(rank):
    return 0 if rank <= 3 else 1 if rank <= TOP else 2


def learn(db, now):
    """How topics went on so far, from our own hourly notes: {"stay": {"rising 0": [hits, cases]}, "grow": {...}}.
    Four notes a day count, because neighbouring hours say the same thing twice."""
    first, by_hour = int(now // 3600) - 28 * 24, defaultdict(dict)
    for h, topic, data in db.execute("SELECT hour, topic, data FROM pulse WHERE hour>=? AND hour%6=0", (first,)):
        by_hour[h][topic] = json.loads(data)
    stay, grow = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for h, topics in by_hour.items():
        later, before = by_hour.get(h + 24), by_hour.get(h - 24)
        if not later or len(later) < 15:
            continue
        for topic, d in topics.items():
            if d["k"] > 40:
                continue
            then = later.get(topic)
            c = stay[f"{d['s']} {bucket(d['k'])}"]
            c[0] += bool(then and then["k"] <= TOP)
            c[1] += 1
            if before:
                was = before.get(topic, {"o": 0})["o"]
                c = grow[d["s"]]
                c[0] += bool(then and then["o"] - d["o"] > d["o"] - was)
                c[1] += 1
    # Topics of one day are not independent, so three cases count as one.
    return {"stay": {k: [round(a / 3, 1), round(n / 3, 1)] for k, (a, n) in stay.items()}, "grow": {k: [round(a / 3, 1), round(n / 3, 1)] for k, (a, n) in grow.items()}, "at": now}


def blend(guess, seen):
    """The first guess, corrected by our own cases."""
    hits, n = seen or (0, 0)
    return (guess * CASES + hits) / (CASES + n)


def clamp(p):
    return round(min(0.95, max(0.03, p)), 2)


def _odds(p, shift):
    x = math.log(p / (1 - p)) + shift
    return 1 / (1 + math.exp(-x))


# --- the page -----------------------------------------------------------------------------------------

def topics(big, rising, planned, experience, now, most=14):
    """Which topics will probably still be big, and which will grow. [{id, title, p, say, kind, why}]"""
    out, seen = [], set()
    for t in [*big[:12], *rising[:12]]:
        if t["id"] in seen or now - t["last"] > 14 * 3600:
            continue
        seen.add(t["id"])
        date = next((p for p in planned if p.get("story") in t["ids"]), None)
        hot = 0.25 * (len(t["channels"]) >= 3) + 0.35 * bool(date) + 0.2 * bool(t["wider"]) + 0.15 * (t["impact"] >= 60)
        stay = blend(STAY[t["stage"]][bucket(t["rank"])], experience.get("stay", {}).get(f"{t['stage']} {bucket(t['rank'])}"))
        grow = blend(GROW[t["stage"]], experience.get("grow", {}).get(t["stage"]))
        young = now - t["first"] < 12 * 3600        # most of the day before, it did not exist
        stay, grow = clamp(_odds(stay, hot)), clamp(_odds(grow, hot + 0.5 * young))
        why = [{"new": "Only a few hours old", "rising": f"Gains outlets {t['times']:.1f} times as fast as the day before" if t["expected"] >= 1 else "Gains outlets quickly", "steady": "Reported at a steady pace", "fading": "Fewer outlets join in"}[t["stage"]]]
        why += [f"{c['name']}: {c['text']}" for c in t["channels"] if c["kind"] != "news"][:2]
        if t["wider"]:
            why.append(f"Has just reached {' and '.join(t['wider'][:2])}")
        if date:
            why.append(f"Announced for the next hours: {date['title']}")
        if grow >= 0.5:
            say, kind, p = "will probably grow further" if grow >= 0.6 else "is more likely to grow further than not", "grow", grow
        elif stay >= 0.5:
            say, kind, p = "will probably still be among the ten biggest topics tomorrow" if stay >= 0.6 else "may still be among the ten biggest topics tomorrow", "stay", stay
        elif t["rank"] <= TOP and stay < 0.4:
            say, kind, p = "will probably drop out of the ten biggest topics", "stay", stay
        elif grow >= 0.35:
            say, kind, p = "could grow further", "grow", grow
        else:
            continue
        out.append({"id": t["id"], "title": t["title"], "say": say, "kind": kind, "p": p, "shown": p if "drop" not in say else round(1 - p, 2), "stay": stay, "grow": grow, "why": why[:4], "stage": t["stage"], "country": t["country"], "impact": t["impact"], "rank": t["rank"],
                    "group": t["group"], "match": t["match"], "outlets": t["outlets"],
                    "gain": max(0, t["outlets"] - t["was"]["outlets"]) if t["was"] else t["outlets"] if now - t["first"] < SPAN else round(sum(t["bars"]))})
    return sorted((x for x in out if x["impact"] >= 25), key=lambda x: -(x["impact"] + 15 * x["match"]) * abs(x["shown"] - 0.2) * (0.45 if "drop" in x["say"] else 1))[:most]


def readings(gauges, seen, now, most=8):
    """Unusual readings that change within a day, and what models expect."""
    out = []
    for g in gauges:
        guess = LASTS.get(g["group"])
        if guess is None:
            continue
        ahead = g.get("next")
        if g["group"] == "storm" or ahead and ahead["level"] >= 2:
            text = g["title"] if g["group"] == "storm" else f"{g['name']}: {'high' if ahead['way'] > 0 else 'low'} water expected in {ahead['days']} {'day' if ahead['days'] == 1 else 'days'}, {ahead['value']:,.0f} {g['unit']}"
            out.append({"id": g["id"], "title": text, "kind": "model", "p": None, "level": ahead["level"] if ahead else g["level"], "country": g.get("country"), "group": g["group"], "text": g.get("text", ""), "by": "Weather model" if g["group"] == "storm" else "River model", "rank": g["rank"]})
        elif g["level"] >= 2:
            out.append({"id": g["id"], "title": g["title"], "kind": "reading", "p": clamp(blend(guess, seen.get(f"reading {g['group']}"))), "level": g["level"], "country": g.get("country"), "group": g["group"], "text": g.get("text", ""), "by": "Measured", "rank": g["rank"]})
    count, kept = defaultdict(int), []
    for x in sorted(out, key=lambda x: (-x["level"], -x["rank"])):
        if count[x["group"]] < 3:
            count[x["group"]] += 1
            kept.append(x)
    return kept[:most]


def power(db, now, most=3):
    """Electricity for tomorrow, as already sold at the exchange, where it is far from last week's average."""
    out, known = [], analyse.countries()
    for cc, c in energy.overview(db, now)["metrics"]["power_spot"]["countries"].items():
        new, before = c.get("next"), c["before"]
        if new is None or not before or cc not in known or abs(new - before) < 35 or before and 0.65 < new / before < 1.4:
            continue
        up = new > before
        out.append({"id": f"power {cc}", "title": f"{known[cc]['n']}: electricity costs {new:.0f} €/MWh tomorrow, last week's average was {before:.0f}", "kind": "fixed", "p": None, "level": 2 if abs(new - before) >= 80 else 1, "country": cc, "group": "power",
                    "text": energy.MEANS["power_spot"][not up], "by": "Already sold at the exchange", "rank": abs(new - before)})
    return sorted(out, key=lambda x: -x["rank"])[:most]


def markets(big, stories, signs, plan, seen, now):
    """What the exchanges have not seen yet: topics that arose or grew since they closed, and what usually moves with them."""
    out, by_id = [], {s["id"]: s for s in stories}
    last = min((s["last"] for s in plan if s["cc"] in ("DE", "US")), default=now - DAY)
    for t in big:
        if t["impact"] < 35 or t["certainty"] < 40 or not (t["first"] > last or t["stage"] in ("new", "rising")):
            continue
        s = max((by_id[i] for i in t["ids"] if i in by_id), key=lambda s: s["impact"]["score"])
        moves = [x for x in s["impact"]["expected"] if x["way"] and x["ticker"] in signs.quotes][:4]
        if not moves:
            continue
        out.append({"id": t["id"], "title": t["title"], "theme": t["theme"], "impact": t["impact"], "certainty": t["certainty"], "since_close": t["first"] > last, "country": t["country"], "stage": t["stage"],
                    "p": clamp(_odds(blend(0.33, seen.get("market")), 0.5 * (t["impact"] >= 60) + 0.3 * (t["stage"] in ("new", "rising")))),
                    "moves": [{"ticker": x["ticker"], "name": x["name"], "way": x["way"], "move": x["move"], "times": x["times"]} for x in moves]})
        if len(out) >= 6:
            break
    return out


def knock_on(strained, later, names, prefer=()):
    """If it goes on: which materials and products come next, and roughly when. Typical, not measured."""
    out, all_ = [], supply.things()
    for i, x in sorted(strained.items(), key=lambda x: -x[1]["score"]):
        if x["level"] < 2 and len(out) >= 2:
            continue
        path = supply.chain(i, prefer)
        if len(path) < 2:
            continue
        kinds = [all_[p["id"]]["k"] for p in path]
        when = ["now"]
        for before, p, k in zip(path, path[1:], kinds[1:]):
            grows = k == "raw" and before["id"] in ("water", "fertiliser")          # a field feels it at the next harvest
            when.append("within days" if p["id"] in ("fuel", "power") else "with the next harvest" if grows else "within weeks" if k in ("material", "raw") or before["id"] in ("fuel", "power") else "within one to three months" if k == "component" else "within three to six months")
        order = ["now", "within days", "within weeks", "within one to three months", "with the next harvest", "within three to six months"]
        for n in range(1, len(when)):               # nothing arrives before the step it needs
            when[n] = max(when[n - 1], when[n], key=order.index)
        out.append({"id": i, "name": all_[i]["n"], "level": x["level"], "why": x["why"][:2], "steps": [{**p, "when": w} for p, w in zip(path, when)], "firms": supply.firms(i, names, 6), "made": supply.about(i)})
        if len(out) >= 4:
            break
    return out


def known(db, now):
    """What the page needs from the database."""
    return {"planned": agenda(db, now), "seen": skill(db), "experience": _experience(db), "power": power(db, now)}


def build(have, keep, big, rising, strained, later, names, prefer, now):
    """Everything for the page. have: from known(). keep: gauges, stories and signs from web._overview()."""
    seen, experience, planned = have["seen"], have["experience"], have["planned"]
    plan = [{**p, "by": "Planned", "kind": p["what"]} for p in planned if p["what"] != "holiday" and now - 1800 <= p["at"] <= now + SPAN + 3600]
    dates = []
    for s in keep["stories"]:
        if s["group"] == "other" or s["quiet"] or s["impact"]["score"] < 30:
            continue
        d = s["raw"]
        when = dated(d["title"], d.get("titled") or s["first"], now)
        if when:
            dates.append({"what": "news", "kind": "news", "name": s["title"], "title": s["title"], "at": max(now, when[0]), "till": when[1], "cc": s["country"], "weight": 3 if s["impact"]["score"] >= 60 else 2, "by": f"{s['outlets']} outlets", "story": s["id"], "certainty": s["certainty"]["score"]})
    dates = sorted(dates, key=lambda d: -d["weight"] * d["certainty"])[:8]
    hours = sessions(now, planned)
    plan += [{"what": "exchange", "kind": "exchange", "name": f"{x['name']} opens", "title": f"The stock exchange in {x['name']} opens", "at": x["opens"], "cc": x["cc"], "weight": 1, "by": "Planned"} for x in hours if not x["open"] and x["opens"] <= now + SPAN]
    found = topics(big, rising, dates, experience, now)
    return {"now": now, "until": now + SPAN, "plan": sorted(plan, key=lambda p: p["at"]), "dates": dates, "topics": found, "readings": readings(keep["gauges"], seen["cases"], now) + have["power"], "exchanges": hours,
            "markets": markets(big, keep["stories"], keep["signs"], hours, seen["cases"], now), "knock": knock_on(strained, later, names, prefer), "skill": seen["kinds"], "since": seen["since"], "checked": seen["checked"], "bins": seen["bins"], "last": seen["last"],
            "learned": round(sum(n for _, n in experience.get("stay", {}).values()) * 3)}


def _experience(db):
    row = None
    try:
        row = db.execute("SELECT value FROM meta WHERE key='experience'").fetchone()
    except sqlite3.OperationalError:
        pass
    return json.loads(row[0]) if row else {}


# --- writing down and checking ---------------------------------------------------------------------------

def store(db, page, now):
    """Write the forecasts down, one per topic and day, so that nobody can say later it was meant differently."""
    day, rows = int(now // DAY), []
    for t in page["topics"]:
        data = {"story": t["id"], "rank": t["rank"], "stage": t["stage"], "outlets": t["outlets"], "gain": t["gain"]}
        rows.append((f"stay {t['id']} {day}", "stay", t["title"], t["stay"], STAY[t["stage"]][bucket(t["rank"])], data))
        rows.append((f"grow {t['id']} {day}", "grow", t["title"], t["grow"], GROW[t["stage"]], data))
    for r in page["readings"]:
        if r["kind"] == "reading":
            rows.append((f"reading {r['id']} {day}", "reading", r["title"], r["p"], LASTS[r["group"]], {"gauge": r["id"], "group": r["group"]}))
    for m in page["markets"]:
        rows.append((f"market {m['id']} {day}", "market", m["title"], m["p"], 0.33, {"story": m["id"], "tickers": [[x["ticker"], x["way"]] for x in m["moves"]]}))
    with db:
        db.executemany("INSERT OR IGNORE INTO forecasts(ref, made, due, kind, title, p, base, data) VALUES(?,?,?,?,?,?,?,?)",
                       [(ref, now, now + (2 * DAY if kind == "market" else SPAN), kind, title, p, base, json.dumps(data, ensure_ascii=False)) for ref, kind, title, p, base, data in rows])
        db.execute("INSERT OR REPLACE INTO meta VALUES('experience', ?)", (json.dumps(learn(db, now)),))


def check(db, signs, now):
    """What became of the forecasts that are due? {"right": None} if it cannot be told, for example because the computer was off."""
    done = []
    for f in db.execute("SELECT * FROM forecasts WHERE checked IS NULL AND due<=? ORDER BY due LIMIT 600", (now,)).fetchall():
        d, result, late = json.loads(f["data"]), None, now - f["due"]
        if f["kind"] in ("stay", "grow"):
            hour = int(f["due"] // 3600)
            rows = {h: json.loads(x) for h, x in db.execute("SELECT hour, data FROM pulse WHERE topic=? AND hour BETWEEN ? AND ?", (d["story"], hour - 1, hour + 3))}
            near = min(rows, key=lambda h: abs(h - hour), default=None)
            if near is not None:
                then = rows[near]
                result = {"right": then["k"] <= TOP, "rank": then["k"]} if f["kind"] == "stay" else {"right": then["o"] - d["outlets"] > max(1, d["gain"]), "gain": then["o"] - d["outlets"]}
            elif db.execute("SELECT COUNT(*) FROM pulse WHERE hour BETWEEN ? AND ?", (hour - 1, hour + 3)).fetchone()[0] >= 15:
                result = {"right": False}           # we were awake, and nobody wrote about it any more
        elif f["kind"] == "reading":
            source, _, key = d["gauge"].partition(":")
            g = db.execute("SELECT ts, data FROM gauges WHERE source=? AND key=?", (source, key)).fetchone()
            if g and abs(g["ts"] - f["due"]) < 4 * 3600:
                result = {"right": json.loads(g["data"]).get("level", 0) >= 1}
            elif late < 3 * 3600:
                continue
        elif f["kind"] == "market":
            moves = [m[1] for t, _ in d["tickers"] if (m := signs.move(t, f["made"])) and signs.quotes[t]["ts"] > f["made"] + 6 * 3600]
            if moves:
                result = {"right": max(abs(x) for x in moves) >= 1, "times": round(max(moves, key=abs), 1)}
            elif late < 3 * DAY:
                continue                            # a weekend or a holiday
        if result is None and late < 2 * 3600:
            continue
        done.append((now, json.dumps(result or {"right": None}), f["id"]))
    with db:
        db.executemany("UPDATE forecasts SET checked=?, result=? WHERE id=?", done)
    return len(done)


def skill(db):
    """How good the forecasts were: {"kinds": {kind: {n, came, said, score, plain}}, "cases": {...}, "bins": [...], "last": [...]}.
    score: 0 as good as always guessing the usual share, 1 perfect, below 0 worse than guessing."""
    try:
        rows = db.execute("SELECT kind, title, p, base, made, data, result FROM forecasts WHERE checked IS NOT NULL ORDER BY made DESC LIMIT 6000").fetchall()
        first = db.execute("SELECT MIN(made) FROM forecasts").fetchone()[0]
    except sqlite3.OperationalError:
        rows, first = [], None
    by, cases, bins, last = defaultdict(list), defaultdict(lambda: [0, 0]), [[0, 0, 0.0] for _ in range(5)], []
    for kind, title, p, base, made, data, result in rows:
        right = json.loads(result)["right"]
        if right is None:
            continue
        by[kind].append((p, bool(right)))
        b = bins[min(4, int(p * 5))]
        b[0], b[1], b[2] = b[0] + right, b[1] + 1, b[2] + p
        c = cases[f"reading {json.loads(data)['group']}" if kind == "reading" else kind]
        c[0], c[1] = c[0] + right / 2, c[1] + 0.5
        if len(last) < 12:
            last.append({"kind": kind, "title": title, "p": p, "right": bool(right), "made": made, "story": json.loads(data).get("story")})
    kinds = {}
    for kind, name in KINDS.items():
        x = by.get(kind, [])
        came = statistics.fmean(r for _, r in x) if x else None
        miss = statistics.fmean((p - r) ** 2 for p, r in x) if x else None
        plain = came * (1 - came) if x else None
        kinds[kind] = {"name": name, "n": len(x), "came": None if came is None else round(came, 2), "said": round(statistics.fmean(p for p, _ in x), 2) if x else None, "score": round(1 - miss / plain, 2) if plain else None}
    return {"kinds": kinds, "cases": {k: tuple(v) for k, v in cases.items()}, "bins": [{"from": n * 20, "to": n * 20 + 20, "n": b[1], "came": round(b[0] / b[1], 2), "said": round(b[2] / b[1], 2)} if b[1] else {"from": n * 20, "to": n * 20 + 20, "n": 0} for n, b in enumerate(bins)],
            "last": last, "since": first, "checked": sum(len(x) for x in by.values())}
