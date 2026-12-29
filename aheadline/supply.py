"""From raw material to product: what is made from what, which countries make it, and which companies need or sell it.

data/supply.json holds the map: about 70 things from cotton, oil and gallium to clothes, chips and cars. The shares of the
countries come from the US Geological Survey, Our World in Data, the USDA, FAO and the WTO, each with its year. The links say what
is typical ("chips need silicon wafers"), never how much of it one company buys.
"""
import functools
import json
import re
from collections import defaultdict
from pathlib import Path

from . import analyse

KINDS = {"raw": "Raw materials", "material": "Materials", "component": "Components", "product": "Products"}
# Something that stops a mine, a harvest, a factory or an export. A visit or a football match in Congo does not touch cobalt.
STOP = re.compile(
    r"\b(?:min(?:e|es|ing)|smelter\w*|refiner(?:y|ies)|plants?|factor(?:y|ies)|exports?|export (?:ban|curb|control)s?|embargo|sanction\w*|tariff\w*|strikes?|walkout|quake|earthquake|flood\w*|drought|cyclone|hurricane|typhoon|"
    r"coup|war|fighting|offensive|blockade\w*|blackout|power (?:cut|outage)s?|port|ports|explosion|fire|collapse\w*|shut\w*|halt\w*|suspend\w*|shortage\w*|unrest|curfew|rebels?|invasion|outbreak|harvest|crop|"
    r"mine[ns]?|bergwerk|fabrik\w*|raffinerie\w*|export\w*|streik\w*|erdbeben|dürre|überschwemmung\w*|putsch|krieg|brand|einsturz|ausfuhr\w*|engpass\w*|ernte\w*)\b", re.I)
WIDE = {"US", "CN", "RU", "IN", "BR", "AU", "CA", "ID", "EU"}       # these make a lot of everything, so the headline must name the thing
STEPS = 4


@functools.cache
def things():
    data = json.loads((Path(__file__).parent / "data/supply.json").read_text(encoding="utf-8"))
    for i, t in data.items():
        t["id"] = i
        t["to"] = {}
        words = "|".join(re.escape(w).replace(r"\ ", r"[ -]") for w in sorted(t["w"], key=len, reverse=True))
        t["find"] = re.compile(rf"(?<![\w-])(?:{words})(?:s|es|n|en)?(?![\w])", re.I)
    for i, t in data.items():
        for need, weight in t["from"].items():
            data[need]["to"][i] = weight
    return data


@functools.cache
def _makers():
    out = defaultdict(list)
    for i, t in things().items():
        for cc, share in t["made"].items():
            out[cc].append((share, i))
    return {cc: sorted(v, reverse=True) for cc, v in out.items()}


@functools.cache
def _any():
    """One pattern for all things: most headlines name none, and that is quickly said."""
    return re.compile("|".join(t["find"].pattern for t in things().values()), re.I)


@functools.lru_cache(12000)
def named(text):
    """The things a headline names."""
    return () if not _any().search(text) else tuple(i for i, t in things().items() if t["find"].search(text))


@functools.cache
def reach(i, way="to"):
    """{thing: (how strongly 0 to 1, the steps on the way)}, down to the products ("to") or up to the raw materials ("from")."""
    all_, best, queue = things(), {}, [(i, 1.0, (i,))]
    while queue:
        at, strong, path = queue.pop(0)
        for j, weight in all_[at][way].items():
            s = strong * weight / 3 * 0.88              # every step on the way takes some of the effect
            if j not in path and len(path) <= STEPS and s >= 0.12 and s > best.get(j, (0,))[0]:
                best[j] = (round(s, 2), path + (j,))
                queue.append((j, s, path + (j,)))
    return best


@functools.cache
def _firms(i):
    all_, out = things(), {}
    for t, way in all_[i]["firms"].items():
        out[t] = (1.0, way, i)
    for j, (strong, _) in reach(i).items():
        for t, way in all_[j]["firms"].items():
            # What a maker of parts pays more for its material is a cost; only at the source does scarcity pay.
            if strong > out.get(t, (0,))[0]:
                out[t] = (strong, -1 if all_[j]["k"] in ("product", "component", "material") else way, j)
    return [(t, strong, way, all_[j]["n"]) for t, (strong, way, j) in sorted(out.items(), key=lambda x: -x[1][0])]


def firms(i, names, most=6):
    """Who usually earns more when this gets scarce, and who pays more. [{ticker, name, way, by}]"""
    return [{"ticker": t, "name": names.get(t, t), "way": way, "by": by, "strong": strong} for t, strong, way, by in _firms(i)[:most]]


def chain(i, prefer=()):
    """The strongest way from a thing to a product, as names. prefer: products that matter to the person."""
    all_ = things()
    ends = [(strong + 0.5 * (j in prefer), path) for j, (strong, path) in reach(i).items() if all_[j]["k"] == "product"]
    path = max(ends)[1] if ends else (i,)
    return [{"id": j, "name": all_[j]["n"]} for j in path]


def products(i, most=5):
    all_ = things()
    return [{"id": j, "name": all_[j]["n"], "strong": s} for j, (s, _) in sorted(reach(i).items(), key=lambda x: -x[1][0]) if all_[j]["k"] == "product"][:most]


def about(i):
    """In one sentence, who makes it. '' if we have no numbers."""
    t = things()[i]
    top = [(share, analyse.countries()[cc]["n"] if cc in analyse.countries() else "the European Union") for cc, share in t["made"].items()][:3]
    return "" if not top else ", ".join(f"{name} {share}%" for share, name in top) + f" ({t['src']})"


# Sea routes in headlines, and who lies beside them. 22 is the way out of the Gulf of Mexico past Cuba.
w = lambda text: re.compile(rf"\b(?:{text})\b", re.I)
SEA = {6: w(r"hormu[zs]|persian gulf|gulf of oman|persischer? golf"), 4: w(r"bab[ -]el[ -]mandeb|red sea|gulf of aden|rote[ns]? meer"), 1: w(r"suez|suezkanal"), 2: w(r"panama canal|panamakanal"),
       3: w(r"bosph?orus|black sea|dardanelles|schwarze[ns]? meer|turkish straits"), 28: w(r"kerch|azov"), 5: w(r"malacca|malakka"), 11: w(r"taiwan strait|taiwanstraße|blockade of taiwan|taiwan blockade"), 12: w(r"korea strait"),
       22: w(r"florida straits?|yucatan channel|blockade of cuba|cuban? (?:naval )?blockade|kubablockade|gulf of mexico|gulf coast"), 9: w(r"dover strait|english channel|ärmelkanal"), 8: w(r"gibraltar"), 10: w(r"danish straits|oresund|öresund")}
ALSO = {4: (1,), 1: (4,), 28: (3,)}                 # who avoids the Red Sea does not use the canal either
BESIDE = {6: {"IR", "AE", "KW", "QA", "BH", "IQ", "OM"}, 4: {"YE", "DJ", "ER"}, 1: {"EG"}, 11: {"TW"}, 22: {"CU"}, 2: {"PA"}, 3: {"UA"}}
SEAS = {1: "the Suez Canal", 2: "the Panama Canal", 3: "the Bosporus", 4: "the Red Sea", 5: "the Strait of Malacca", 6: "the Strait of Hormuz", 8: "the Strait of Gibraltar", 9: "the Strait of Dover", 10: "the Danish straits", 11: "the Taiwan Strait", 12: "the Korea Strait",
        22: "the way out of the Gulf of Mexico past Cuba", 28: "the Kerch Strait"}
WORLD = w(r"prices?|shortages?|suppl(?:y|ies)|exports?|imports?|opec\+?|world|global|stocks?|inventor\w+|harvest|output|production|market|demand|tariffs?|sanctions?|preise?|engpass\w*|ernte|weltweit|lieferketten?|zölle")
THEME = {"Oil supply": ("oil", 0.45), "Gas and LNG": ("gas", 0.45), "Shipping routes": ("freight", 0.4), "Grain and fertiliser": ("wheat", 0.35), "Chips and export controls": ("chips", 0.4), "Electricity": ("power", 0.35)}
CABLE = w(r"cables?|kabel|seekabel|internet")
SHIPS = w(r"ships?|shipping|tankers?|vessels?|freight(?:ers?)?|cargo|containers?|navy|blockad\w+|mines?|schiffe?|frachter|marine|route|passage|transit|traffic")
DOCKS = w(r"dock ?workers?|port strike|ports? of \w+|container (?:terminal|port)s?|containers|hafenarbeiter\w*|hafenstreik|hafen \w+")
SHARES = w(r"stocks?|shares?|etf|investors?|wall street|aktien?|börse|rally|index")
FIGHT = re.compile(r"(?i:\b(?:air ?strikes?|missiles?|invasion|invad\w+|blockad\w+|warships?|drones?|bomb(?:s|ed|ing)|shelling|troops|offensive|attacks? (?:kill|on|hit)\w*|military (?:action|strikes?|operation|conflict)|luftangriff\w*|raketen|us-angriff|militärschlag)\b)|\b[Ss]trikes? [A-Z]")
FUELS = {"oil", "gas", "coal", "fuel", "fertiliser", "wheat", "uranium"}       # what a war with Russia is about, wherever the headline is


def sources(s):
    """Where a story touches the supply chains at first hand: {thing: {how, sure (0 to 1), share, why}}.

    Four ways, from strong to weak: the headline names the thing and it happens where much of it is made or it is about the world
    market, a sea route it needs is hit, a large maker is hit, or the subject usually moves it. A shoe factory somewhere is no news
    for the world's shoes. What only an earlier headline said does not count unless the current one goes the same way.
    """
    if s["group"] == "other" or s["topic"] in ("culture", "health") and s["impact"]["score"] < 40:
        return {}
    d, all_, out = s["raw"], things(), {}
    head, known, here = d["title"], analyse.countries(), [cc for cc in s["countries"][:3]]
    before = " . ".join(p[1] for p in d.get("past", [])[-3:])
    stops, world, land = bool(STOP.search(head)), bool(WORLD.search(head)), known.get(s["country"], {}).get("n", "")

    def add(i, sure, how, why, share=0):
        if sure > out.get(i, {"sure": 0})["sure"]:
            out[i] = {"how": how, "sure": min(1.0, sure), "why": why, "share": share}

    for i in named(head):
        t = all_[i]
        if i == "water":                                # a drought hits what grows there, not everything that needs water
            for share, j in _makers().get(s["country"], ()):
                if share >= 8 and "water" in all_[j]["from"] and all_[j]["k"] == "raw":
                    add(j, 0.3 + 0.5 * min(1, share / 45), "place", f"{land} grows {share}% of the world's {all_[j]['n'].lower()}", share)
            continue
        if not stops and not world and s["topic"] not in (("economy", "politics", "tech") if t["k"] in ("component", "product") else ("economy", "politics")):
            continue                                    # "drowned in a steel pool"
        share, maker = max(((t["made"].get(cc, 0), cc) for cc in here[:2]), default=(0, ""))
        sure = 0.5 + 0.5 * min(1, share / 30) if share >= 3 else 0.65 if world and stops and t["k"] in ("raw", "material") else 0.5 if world and t["k"] in ("raw", "material") else 0.32 if world else 0.12
        add(i, sure, "named", f"{known.get(maker, {}).get('n', land)} makes {share}% of the world's supply" if share >= 3 else f"The headline names it. Largest makers: {about(i)}" if t["made"] else "The headline names it", share)
    at_sea = not CABLE.search(head) or bool(SHIPS.search(head))      # a data cable that is cut in the Red Sea stops no ship
    routes = {n: 0.95 for n, find in SEA.items() if at_sea and find.search(head)}
    if (docks := DOCKS.search(head)) and stops:
        add("freight", 0.4, "named", "A port stands still, and with it the containers")
    for n, find in SEA.items():
        if n not in routes and at_sea and find.search(before):     # the story is about the strait, even if the newest headline does not say it
            routes[n] = 0.6
    fight = s["group"] == "conflict" or bool(FIGHT.search(head))
    if fight and s["impact"]["score"] >= 35:
        for n, shore in BESIDE.items():
            if shore & set(here[:2]):
                routes[n] = max(routes.get(n, 0), 0.4)
    for n in [m for n in list(routes) for m in ALSO.get(n, ())]:
        routes[n] = max(routes.get(n, 0), 0.8 * max(routes.values()))
    for n, strong in routes.items():
        for i, t in all_.items():
            share = t["via"].get(str(n), 0)
            if share >= 3:
                add(i, strong * min(1, 0.25 + share / 30) * (0.75 if strong < 0.5 else 1), "route", f"About {share}% of the world's trade goes through {SEAS[n]}", share)
    calm = docks or SHARES.search(head)             # a strike in a port stops no factory, and an article about shares no mine
    if (stops or world) and not calm and s["group"] in ("conflict", "nature", "power") and s["impact"]["score"] >= 30 and s["country"]:
        wide = s["country"] in WIDE
        for share, i in _makers().get(s["country"], ())[:6]:
            if wide and not (s["country"] == "RU" and i in FUELS and s["group"] != "nature" and s["impact"]["score"] >= 40):
                continue
            if share >= (8 if wide else 12):
                add(i, 0.16 + 0.45 * min(1, share / 55), "place", f"{land} makes {share}% of the world's supply", share)
    if not calm and (s["country"] == "UA" or "RU" in here) and fight and s["impact"]["score"] >= 40:
        for i, share in ((i, all_[i]["made"].get("RU", 0)) for i in ("oil", "gas")):
            add(i, 0.14 + 0.2 * min(1, share / 20), "place", f"Russia makes {share}% of the world's supply, and the war is also one about energy", share)
    theme = s["impact"].get("theme")
    if theme in THEME and s["impact"].get("way", 1) >= 0:
        i, sure = THEME[theme]
        add(i, sure * (0.6 if s["impact"].get("because") else 1), "theme", f"Because {s['impact']['because']}" if s["impact"].get("because") else f"The headlines are about {theme.lower()}")
    return out


def weight(s):
    """How much a story weighs: its impact, and how certain it is."""
    return min(1.0, s["impact"]["score"] / 65) * (0.45 + 0.55 * s["certainty"]["score"] / 100)


def hits(s, names, prefer=()):
    """What a story may mean for materials and products: [{id, name, how, why, share, chain, products, firms, price}], the strongest first."""
    all_ = things()
    found = sources(s)
    top = sorted(((i, x) for i, x in found.items() if x["sure"] >= 0.25), key=lambda x: (-x[1]["sure"], -len(products(x[0]))))[:4]
    s["roots"] = {i: [round(x["sure"], 2), x["why"]] for i, x in found.items()}
    return [{"id": i, "name": all_[i]["n"], "kind": all_[i]["k"], "how": x["how"], "why": x["why"], "share": x["share"], "sure": round(x["sure"], 2), "chain": chain(i, prefer), "products": products(i), "firms": firms(i, names), "price": all_[i]["price"]} for i, x in top]


@functools.cache
def _way(i, j):
    """(how strongly j feels i, the steps between them), or None."""
    return (1.0, (i,)) if i == j else reach(i).get(j)


def touched_by(thing, found, most=12):
    """Which stories matter for a thing now, also from far up the chain, one per development: [{id, title, strong, path, why, eases, outlets, last}]."""
    all_, rows = things(), {}
    for s in found:
        best = None
        for i, (sure, why) in (s.get("roots") or {}).items():
            if (way := _way(i, thing)) and (best is None or sure * way[0] > best[0]):
                best = sure * way[0], way[1], why
        if not best:
            continue
        strong = best[0] * weight(s)
        if strong >= 0.07 and strong > rows.get(s.get("about", s["id"]), {"strong": 0})["strong"]:
            rows[s.get("about", s["id"])] = {"id": s["id"], "title": s["title"], "strong": round(strong, 3), "path": [{"id": k, "name": all_[k]["n"]} for k in best[1]], "why": best[2], "eases": s["impact"].get("way", 0) < 0,
                                             "outlets": s["outlets"], "last": s["last"], "country": s["country"], "more": 0}
    out, seen = [], {}
    for r in sorted(rows.values(), key=lambda r: -r["strong"]):
        key = r["country"], r["path"][0]["id"], r["why"]        # the third story about the same war says nothing new here
        if key in seen:
            seen[key]["more"] += 1
        else:
            seen[key] = r
            out.append(r)
    return out[:most]


def strain(found, gauges, signs, prefer=()):
    """{thing: {level, why: [...]}}: which parts of the supply chains are under strain now, from stories, ship counts and prices."""
    all_, out = things(), defaultdict(lambda: {"score": 0.0, "why": []})

    def add(i, score, kind, text, ref):
        out[i]["score"] = 1 - (1 - out[i]["score"]) * (1 - score)
        out[i]["why"].append({"kind": kind, "text": text, "strong": round(score, 2), **ref})

    for s in found:
        if s.get("quiet"):
            continue
        way = s["impact"]["way"]
        for i, (sure, _) in (s.get("roots") or {}).items():
            if way >= 0 and s["impact"]["score"] >= 25 and sure >= 0.2:
                add(i, sure * 0.55 * weight(s), "story", s["title"], {"story": s["id"]})
    for g in gauges:
        number = (g.get("extra") or {}).get("strait")
        if number and g["level"] and g["way"] < 0:
            for i, t in all_.items():
                if share := t["via"].get(str(number), 0):
                    add(i, 0.2 * g["level"] * min(1, 0.3 + share / 25), "reading", g["title"], {"gauge": g["id"]})
    for i, t in all_.items():
        q = signs.quotes.get(t["price"]) if t["price"] else None
        if q and q.get("w1") is not None and q["usual"] and not q.get("odd"):
            times = q["w1"] / (q["usual"] * 5 ** 0.5)
            if times >= 1.5:
                add(i, min(0.6, 0.16 * times), "price", f"{signs.name(t['price'])} {q['w1']:+.1f}% in a week", {"ticker": t["price"]})
    for i, x in out.items():
        x["why"].sort(key=lambda w: -w["strong"])
        x["level"] = sum(x["score"] >= step for step in (0.15, 0.35, 0.6))
        x["score"], x["why"] = round(x["score"], 2), x["why"][:6]
    return {i: x for i, x in out.items() if x["level"]}, later({i: x for i, x in out.items() if x["level"]})


def later(strained):
    """What lies further down the chain feels it later and weaker: {thing: {score, path}}."""
    all_, best = things(), {}
    for i, x in strained.items():
        if x["level"] >= 2:
            for j, (strong, path) in reach(i).items():
                if strong * x["score"] >= 0.2 and strong * x["score"] > best.get(j, (0,))[0]:
                    best[j] = (round(strong * x["score"], 2), [all_[k]["n"] for k in path])
    return {j: {"score": s, "path": path} for j, (s, path) in best.items() if j not in strained}


def way_name(n):
    name = SEAS.get(int(n), f"passage {n}")
    return name[4:] if name.startswith("the ") else name


def chart(names, strained=None, after=None):
    """Everything for the page Supply chains."""
    all_ = things()
    known = analyse.countries()
    return {"kinds": KINDS, "things": [{
        "id": i, "name": t["n"], "kind": t["k"], "from": t["from"], "made": [[cc, known.get(cc, {}).get("n", "European Union"), share] for cc, share in t["made"].items()], "src": t["src"], "price": t["price"], "straits": t["straits"],
        "firms": firms(i, names, 8), "routes": [[way_name(n), share] for n, share in sorted(t["via"].items(), key=lambda x: -x[1])], "routes_src": t.get("via_src", ""), **({"strain": strained[i]} if strained and i in strained else {}), **({"later": after[i]} if after and i in after else {})} for i, t in all_.items()]}
