"""Puts stories about the same development together: the strike, the reactions to it, the flights cancelled because of it.

A story is one report in different words. An event is what those stories are about. Without this layer,
one big event fills every list and every picture.
"""
import math
from collections import Counter

LINK = 0.25         # how alike a story must be to join an event
SPAN = 72 * 3600    # stories further apart than this are not the same development


def _vector(s):
    """What a story is about, as weighted words: its headline words, places, names, ships."""
    d, out = s["raw"], {}
    n = max(1, d["count"])
    for w, x in d["words"].items():
        share = min(1.0, x / n)
        if share >= 0.15:
            out[w] = share
    for k, (_, x) in d.get("names", {}).items():
        if x / n >= 0.2:
            out["n:" + k] = 0.8
    if s["country"]:
        out["@" + s["country"]] = max(out.get("@" + s["country"], 0), 1.0)
    return out


def group(stories):
    """[[story, ...], ...]: events, the most important story of each first. stories: summarised, most important first."""
    vectors = [_vector(s) for s in stories]
    df = Counter(w for v in vectors for w in v)
    total = len(stories) + 20
    # A country that is in the news far more than usual is a sign of one big development there. One that always has many stories is not.
    idf = {w: math.log(total / (0.6 + n)) * (1.25 if w[0] in "~" else 1.0) for w, n in df.items()}
    events = []         # {"members", "sum": words added up, "size", "first", "last", "groups"}
    index = {}          # word -> {event: how much of the word it has}
    for s, v in zip(stories, vectors):
        v = {w: x * idf[w] for w, x in v.items()}
        size = math.sqrt(sum(x * x for x in v.values())) or 1
        best, top, alike = None, LINK, {}
        solids = [(w, x, index[w]) for w, x in v.items() if w[0] != "@" and w in index]
        for _, x, holds in solids:                  # only events that share more than the country can match
            for n, y in holds.items():
                alike[n] = alike.get(n, 0.0) + x * y
        at = [w for w in v if w[0] == "@"]
        most = sum(v[w] for w in at)                # what the country can add at most, times what the event has of it
        for n, sim in alike.items():
            e = events[n]
            if sim + most * e["at"] <= top * size * e["size"]:
                continue
            if s["last"] < e["first"] - SPAN or s["first"] > e["last"] + SPAN:
                continue
            here = s["country"] and s["country"] == e["country"]
            sim = (sim + sum(v[w] * e["sum"][w] for w in at if w in e["sum"])) / size / e["size"]
            if sim <= top:
                continue
            solid = [w for w, _, holds in solids if n in holds]
            if not here and s["country"] and e["country"]:          # a flight from here to there: many shared words outweigh the place
                sim *= 0.9 if e["country"] in s["countries"] or len(solid) >= 4 else 0.55
            if s["group"] != e["group"] and "other" in (s["group"], e["group"]):
                sim *= 0.8
            if len(solid) < 2 and not any(w[:2] == "n:" or w[0] == "~" for w in solid):
                sim *= 0.8
            if sim > top:
                best, top = e, sim
        if best is None:
            best = {"n": len(events), "members": [], "sum": Counter(), "square": 0.0, "size": 1, "at": 0.0, "first": s["first"], "last": s["last"], "country": s["country"], "group": s["group"]}
            events.append(best)
        best["members"].append(s)
        best["first"], best["last"] = min(best["first"], s["first"]), max(best["last"], s["last"])
        weight = 1 / len(best["members"]) ** 0.5    # the first, most important stories say what the event is about
        words, square, number = best["sum"], best["square"], best["n"]
        for w, x in v.items():
            old = words[w]
            words[w] = new = old + x * weight
            square += new * new - old * old
            index.setdefault(w, {})[number] = new
        if len(words) > 120:                        # the rare words of single stories say nothing about the event
            best["sum"] = Counter(dict(words.most_common(90)))
            for w in words.keys() - best["sum"].keys():
                index[w][number] = 0.0
            square = sum(x * x for x in best["sum"].values())
        best["at"] = max((x for w, x in best["sum"].items() if w[0] == "@"), default=0.0)
        best["square"], best["size"] = square, math.sqrt(max(square, 1e-9))
    return _gather(events, vectors, stories)


def _gather(events, vectors, stories):
    """When one thing dominates the news from a country, the small stories from there belong to it:
    'FAA bars flights from Cuban airspace' never says 'strike'. Countries with many separate topics, such as the US, stay as they are."""
    words = {s["id"]: {w for w in v if w[0] not in "@~" and w[:2] != "n:"} for s, v in zip(stories, vectors)}
    for cc in {s["country"] for s in stories if s["country"]}:
        here = [e for e in events if e["members"] and e["country"] == cc]
        found = [s for e in here for s in e["members"] if s["country"] == cc and s["group"] != "other"]
        if len(found) < 4:
            continue
        w, n = Counter(w for s in found for w in words[s["id"]]).most_common(1)[0] if any(words[s["id"]] for s in found) else ("", 0)
        if n < 0.35 * len(found) or n < 3:
            continue
        main = max(here, key=lambda e: (sum(w in words[s["id"]] for s in e["members"]), len(e["members"])))
        for e in here:
            with_word = sum(w in words[s["id"]] for s in e["members"])
            if e is not main and (with_word or len(e["members"]) <= 2) and e["group"] != "other" and e["last"] >= main["first"] - 86400:
                main["members"] += e["members"]
                e["members"] = []
    order = {s["id"]: n for n, s in enumerate(stories)}
    found = [sorted(e["members"], key=lambda s: order[s["id"]]) for e in events if e["members"]]
    return sorted(found, key=lambda m: order[m[0]["id"]])
