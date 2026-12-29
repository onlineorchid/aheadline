"""The engine behind Big stories and Rising: how large a topic is, and how fast it gains.

Two different questions, answered from counts and never from the wording:
  Big      How many different outlets, from how many parts of the world, report it, and what does it affect?
  Rising   Does it gain more than it did before, in several independent ways at once?

What counts for Rising is the increment. An outlet counts when it reports a topic for the first time; its fifth article
does not. The gain is measured as a share of everything that was written in the same hours, so that a night, a weekend or
a feed that fails does not look like a trend. Then come the other channels: searches, Wikipedia, social networks, betting odds,
prices and readings. One channel alone is noise until proven otherwise.
"""
import json
import math
import sqlite3
from collections import Counter, defaultdict



NEW = 3                 # hours that count as "now"
BACK = 24               # hours before that to compare with
CHANNEL = {             # name, how much one channel can say on its own, and in words what it is
    "news": ("News", 0.85), "search": ("Google searches", 0.45), "wiki": ("Wikipedia", 0.45), "talk": ("Social networks", 0.4),
    "odds": ("Betting odds", 0.45), "price": ("Prices", 0.4), "reading": ("Readings", 0.45)}
REGION = {"europe": "Europe", "north_america": "North America", "latin_america": "Latin America", "asia_pacific": "Asia-Pacific", "china": "China", "middle_east": "Middle East", "africa": "Africa"}
STAGE = {"new": "New", "rising": "Rising", "steady": "At its height", "fading": "Fading"}


def flow(db, now):
    """{hour: articles from all news sources}, the yardstick for every topic."""
    first = int(now // 3600) - 60
    try:
        return {h: n for h, n in db.execute("SELECT hour, SUM(n) FROM volume WHERE hour>=? AND source IN (SELECT source FROM health WHERE kind='news') GROUP BY hour", (first,))}
    except sqlite3.OperationalError:
        return {}


def past(db, now, hours=72):
    """What we wrote down about the topics in the last days: {topic: {hour: data}}."""
    out = defaultdict(dict)
    try:
        for r in db.execute("SELECT hour, topic, data FROM pulse WHERE hour>=?", (int(now // 3600) - hours,)):
            out[r[1]][r[0]] = json.loads(r[2])
    except sqlite3.OperationalError:
        pass
    return out


def gain(counts, flows, now, new=NEW, back=BACK):
    """Compares the last hours with the ones before. counts: {hour: outlets that joined in}.
    Returns (in the last hours, expected at the old pace, how many times that, how sure in standard deviations)."""
    hour = int(now // 3600)
    a = sum(n for h, n in counts.items() if hour - new < h <= hour)
    b = sum(n for h, n in counts.items() if hour - new - back < h <= hour - new)
    f_new = sum(n for h, n in flows.items() if hour - new < h <= hour)
    f_old = sum(n for h, n in flows.items() if hour - new - back < h <= hour - new)
    part = (now % 3600) / 3600                          # the current hour has only just begun
    share = f_new / f_old if f_old >= 50 and f_new else (new - 1 + part) / back
    expected = b * min(1.0, share)
    return a, expected, (a + 1.5) / (expected + 1.5), (a - expected) / math.sqrt(bursts(counts, flows, hour - new, new) * (expected + 1))


def bursts(counts, flows, until, width=NEW, back=48, prior=6, typical=1.6):
    """How unevenly outlets join in: 1 = like raindrops, 3 = in gusts. Three outlets in one hour mean little for a topic that
    always comes in gusts. Measured in blocks of three hours; as long as there are few, a typical value counts too."""
    blocks = [(sum(counts.get(h, 0) for h in range(end - width + 1, end + 1)), sum(flows.get(h, 0) for h in range(end - width + 1, end + 1)))
              for end in range(until, until - back, -width)]
    while blocks and not blocks[-1][0]:             # before the topic existed
        blocks.pop()
    n, flow_all = sum(x for x, _ in blocks), sum(f for _, f in blocks)
    if len(blocks) < 3 or n < 3:
        return typical
    odd = 0.0
    for x, f in blocks:
        mean = n * f / flow_all if flow_all else n / len(blocks)
        odd += (x - mean) ** 2 / max(mean, 0.5)
    return max(1.0, (odd + prior * typical) / (len(blocks) - 1 + prior))


def _news(members, flows, now):
    fresh, reached = Counter(), {}
    for s in members:
        d = s["raw"]
        for h, n in (d.get("fresh") or {}).items():
            fresh[int(h)] += n
        for region, (ts, n) in (d.get("reached") or {}).items():
            seen = reached.get(region, [ts, 0])
            reached[region] = [min(seen[0], ts), seen[1] + n]
    a, expected, times, z = gain(fresh, flows, now)
    first = min(s["first"] for s in members)
    # More than three times the old pace says it all; a handful of outlets says little even then.
    strong = min(1.0, max(0.0, math.log2(times)) / 2.6) * (1 - math.exp(-a / 5)) * min(1.0, max(0.0, z) / 2.5)
    stage = "new" if now - first < 5 * 3600 and a >= 3 else "rising" if times >= 1.5 and z >= 1.6 else "steady" if times >= 0.75 else "fading"
    hour = int(now // 3600)
    return {"strong": strong, "stage": stage, "sure": round(z, 2), "new": round(a), "expected": round(expected, 1), "times": round(times, 1),
            "bars": [round(fresh.get(h, 0), 1) for h in range(hour - 23, hour + 1)], "reached": reached,
            "wider": sorted((REGION[r] for r, (ts, n) in reached.items() if now - ts < 8 * 3600 and now - first > 9 * 3600 and r in REGION))}


def _others(members, looked, signals, now):
    """The channels besides the news: [(kind, strength 0 to 1, text)]."""
    ids, out = {s["id"] for s in members}, []
    x = next((x for x in looked if x["story"] in ids and not x["quiet"]), None)
    if x:
        n, places = x["from"].get("google", 0), len(x["places"])
        if n and now - x["first"] < 30 * 3600:
            new = 1.0 if now - x["first"] < 10 * 3600 else 0.6
            out.append(("search", new * min(1.0, max(0.0, math.log10(n) - 2.7) / 2.3 + 0.12 * (places - 1)), f"{n:,}+ searches in {places} {'country' if places == 1 else 'countries'}"))
        if w := x.get("wiki"):
            out.append(("wiki", min(1.0, math.log2(max(1, w["times"])) / 4), f"“{w['title']}” read {w['n']:,} times in a day" + (f", {w['times']:.0f} times as often as usual" if w["times"] >= 2 else "")))
        talk = x["from"].get("bluesky", 0) + 3 * x["from"].get("mastodon", 0)
        if talk:
            out.append(("talk", min(1.0, math.log10(1 + talk) / 4), "Among the most shared on " + " and ".join(n for k, n in (("bluesky", "Bluesky"), ("mastodon", "Mastodon")) if x["from"].get(k))))
    for a in signals:
        if a["story"] not in ids or now - a["ts"] > 20 * 3600:
            continue
        fresh = 1.0 if now - a["ts"] < 8 * 3600 else 0.6
        for kind, channel, text in (("social", "talk", "Suddenly many people on Bluesky write about it"), ("attention", "wiki", "Many editors work on the Wikipedia article"),
                                    ("odds", "odds", "Betting odds moved"), ("trends", "talk", "On a list of trends")):
            if kind in a["kinds"]:
                out.append((channel, fresh * min(1.0, 0.45 + a["score"] / 60), text))
    lead = max(members, key=lambda s: s["impact"]["score"])
    if lead["impact"]["verdict"] == "fits" and (m := next((e for e in lead["impact"]["expected"] if e["fits"]), None)):
        out.append(("price", min(1.0, abs(m["times"] or 1) / 4), f"{m['name']} {m['move']:+.1f}% since the first report".replace("-", "−")))
    link = max((x for s in members for x in s["impact"]["links"] if x["severity"]), key=lambda x: x["severity"], default=None)
    if link:
        out.append(("reading", link["severity"] / 3, link["title"]))
    best = {}
    for kind, strong, text in out:                      # each channel counts once
        if strong > best.get(kind, (0,))[0]:
            best[kind] = (strong, text)
    return [(k, s, t) for k, (s, t) in best.items() if s >= 0.12]


def breadth(outlets, reached, busy):
    """0 to 100: how widely something is reported. busy: how many outlets reported anything at all."""
    regions = sum(n >= 1 for r, (_, n) in reached.items() if r in REGION)
    share = outlets / max(60, busy)
    return round(100 * (0.65 * min(1.0, math.sqrt(share / 0.35)) + 0.35 * min(1.0, regions / 5))), regions


def build(shown, groups, looked, signals, flows, now, before=None, names=None):
    """(big, rising): both lists of topics with the evidence, strongest first. groups: stories that belong to one development."""
    before = before or {}
    busy = len({o for s in shown for o in s["raw"]["outlets"]})
    topics = []
    for members in groups:
        if all(s["quiet"] for s in members) or all(s["group"] == "other" for s in members):
            continue
        lead = next(s for s in members if not s["quiet"])
        best = max(members, key=lambda s: s["impact"]["score"])
        outlets = {o for s in members for o in s["raw"]["outlets"]}
        n = len(outlets) + sum(s["raw"]["hidden"] for s in members)
        news = _news(members, flows, now)
        wide, regions = breadth(n, news["reached"], busy)
        others = _others(members, looked, signals, now)
        doubt = 1 - CHANNEL["news"][1] * news["strong"]
        for kind, strong, _ in others:
            doubt *= 1 - CHANNEL[kind][1] * strong * (1 if news["stage"] != "fading" else 0.4)
        rise = 100 * (1 - doubt)
        channels = [{"kind": "news", "name": "News", "strong": round(news["strong"], 2), "text": f"{news['new']} more outlets in {NEW} hours" + (f", {news['times']:.1f} times the pace of the day before" if news["times"] >= 1.5 and news["expected"] >= 1 else "")}] if news["new"] else []
        channels += [{"kind": k, "name": CHANNEL[k][0], "strong": round(s, 2), "text": t} for k, s, t in sorted(others, key=lambda x: -x[1])]
        live = max(s.get("live", 1) for s in members)
        rows = next((before[s["id"]] for s in members if s["id"] in before), {})
        topics.append({
            "id": lead["id"], "ids": [s["id"] for s in members], "title": lead["title"], "country": lead["country"], "lat": lead["lat"], "lon": lead["lon"], "group": lead["group"], "topic": lead["topic"], "outlets": n, "of": busy,
            "regions": regions, "stories": len(members), "articles": sum(s["articles"] for s in members), "first": min(s["first"] for s in members), "last": max(s["last"] for s in members), "impact": best["impact"]["score"],
            "certainty": max(s["certainty"]["score"] for s in members), "means": best["impact"]["means"], "theme": best["impact"]["theme"], "way": best["impact"]["way"], "stage": news["stage"], "sure": news["sure"], "new": news["new"], "expected": news["expected"], "times": news["times"], "bars": news["bars"],
            "wider": news["wider"], "channels": channels, "wide": wide, "live": live, "match": any(s.get("match") for s in members), "stocks": [t for s in members for t, why in s["stocks"].items() if not why][:4],
            "rise": round(rise), "big": round((0.6 * wide + 0.4 * best["impact"]["score"]) * min(1.1, max(0.55, live)), 1), "was": _was(rows, now)})
    big = sorted(topics, key=lambda t: -t["big"])
    for n, t in enumerate(big):
        t["rank"] = n + 1
    rising = [t for t in topics if signal(t, now)]
    for t in rising:                                    # what gains and matters comes before what only gains
        t["heat"] = round(t["rise"] * (0.55 + 0.45 * t["impact"] / 100) * (0.75 + 0.25 * min(1, t["certainty"] / 65)) * (1.25 if t["match"] else 1), 1)
    return big, _mix(sorted(rising, key=lambda t: -t["heat"]))


def signal(t, now):
    """Is this gain more than noise? Several channels, or one that is clear and comes from several places."""
    if t["rise"] < 22 or t["stage"] == "fading" and len(t["channels"]) < 4:
        return False
    if t["impact"] < 18 and len(t["channels"]) < 3:
        return False
    others = [c for c in t["channels"] if c["kind"] != "news"]
    gains = t["stage"] in ("new", "rising")
    alone = t["new"] >= 6 and (t["regions"] >= 2 or t["outlets"] >= 12) and (t["stage"] == "new" or t.get("sure", 9) >= 2.3)       # the news alone must be clear
    return (gains and (alone or t["new"] >= 3 and others)) or (len(others) >= 2 and t["new"] >= 1)


def _was(rows, now):
    """Where the topic stood a day ago and at its best, from our own notes."""
    hour = int(now // 3600)
    old = next((rows[h] for h in range(hour - 24, hour - 18) if h in rows), None)
    return {"rank": old["k"], "outlets": old["o"]} if old else None


def _mix(found, most=24):
    """Not five times the same country."""
    out, count = [], Counter()
    rest = list(found)
    while rest and len(out) < most:
        t = max(rest, key=lambda t: t["heat"] * 0.7 ** count[t["country"]])
        rest.remove(t)
        count[t["country"]] += 1
        out.append(t)
    return out


def note(db, big, now, most=80):
    """Once an hour: write down where the topics stand. From this we learn how topics usually go on."""
    hour = int(now // 3600)
    top = big[:most] + [t for t in big[most:] if t["rise"] >= 40][:20]
    with db:
        db.executemany("INSERT OR REPLACE INTO pulse VALUES(?,?,?)", [(hour, t["id"], json.dumps(
            {"k": t["rank"], "o": t["outlets"], "n": t["new"], "r": t["rise"], "b": t["big"], "i": t["impact"], "s": t["stage"], "c": len(t["channels"])})) for t in top])


def public(t):
    return {k: v for k, v in t.items() if k not in ("ids",)} | {"ids": t["ids"][:12]}
