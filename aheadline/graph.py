"""The web of connections: how topics, countries, companies, themes, ships, people and measurements hang together.

Its knots are topics, not single stories: twelve reports about one strike are one knot. Its main job is to find links
between topics that do not look related: another country, another subject, but the same ship, person or company.

Two kinds of lines, never mixed up: said in headlines or measured (sure), and typical (a rule such as "airlines suffer
when oil rises"). A strong link needs facts of the first kind on both sides.
"""
import heapq
import math
from collections import Counter, defaultdict

from . import analyse, investors, supply
from .converge import BIG
from .impact import MARKETS, PLACES, SOURCING
from .planes import km

# How much a shared thing says. A measurement is not among them: one blocked strait would connect everything about oil.
WEIGHT = {"vehicle": 1.6, "cable": 1.4, "company": 1.0, "name": 0.9}
BOTH = {"vehicle": "Both involve {}", "cable": "Both concern the undersea cable {}", "name": "Both mention {}", "company": "Both name {}"}


class Web:
    def __init__(self, found, signs, events=None, interest=(), cables=(), gauges=(), forces=None, money=None, own=None, around=None):
        """found: stories after impact.Context.story(), signs: that context, events: [[id, ...], ...] from events.group().
        interest: what people look for, from interest.build(). cables: damaged sea cables, from cables.states()."""
        self.nodes, self.edges, self.near = {}, {}, defaultdict(dict)
        self.known, self.member, self.units, self.signs = analyse.countries(), {}, [], signs
        by_id = {s["id"]: s for s in found}
        groups = [[by_id[i] for i in e if i in by_id] for e in events or [[s["id"]] for s in found]]
        # Countries are knots of their own, and "Axios: ..." names who says it, not what it is about.
        skip = analyse.country_words() | analyse.NO_NAME | {o.lower() for s in found for o in s["raw"]["outlets"]}
        for members in groups:
            if members:
                self._topic(members, skip)
        self.words = {u: {w for s in m for w in s["words"] if w[0] != "~"} for u, m in self.units}
        self.unit = {s["id"]: u for u, m in self.units for s in m}
        for c in cables:                            # 'C-Lion1' is a cable, not a person or an organisation
            if f"name:{c['name'].lower()}" in self.nodes and c["level"] >= 2:
                self._forget(f"name:{c['name'].lower()}")
        self._cables(cables)
        self._interest(interest)
        self._gauges(gauges, forces or {})
        self._resources()
        self._places(own, around)
        self._investors(money)
        self._owners(money)
        self._structure(signs)
        # What everybody is connected with explains nothing: the US, a president, the biggest companies.
        n = max(20, len(self.units))
        for i, x in self.nodes.items():
            if x["type"] not in ("topic", "story"):
                topics = [j for j in self.near[i] if j in self.words]
                # A person who turns up in four topics from three countries is a head of state, not a trace.
                wide = x["type"] == "name" and len(topics) >= 4 and len({self.nodes[j]["country"] for j in topics}) >= 3
                x["used"], x["hub"] = len(topics), wide or len(topics) > max(6, n * 0.06)

    # --- building -------------------------------------------------------------------------------

    def _topic(self, members, skip):
        """One development with everything its headlines name. members: its stories, the most important first."""
        lead, many = members[0], len(members) > 1
        u = f"{'topic' if many else 'story'}:{lead['id']}"
        reach = sum(s["outlets"] for s in members)
        self.units.append((u, members))
        best = max(members, key=lambda s: s["impact"]["score"])
        self.node(u, "topic" if many else "story", lead["title"], group=lead["group"], impact=best["impact"]["score"], means=best["impact"]["means"],
                  certainty=max(s["certainty"]["score"] for s in members), country=lead["country"], last=max(s["last"] for s in members), first=min(s["first"] for s in members),
                  outlets=reach, stories=len(members), match=any(s.get("match") for s in members), quiet=all(s.get("quiet") for s in members))
        if many:
            for s in members:
                i = f"story:{s['id']}"
                self.member[i] = u
                if s is lead:                       # the topic carries its name already
                    continue
                self.node(i, "story", s["title"], group=s["group"], impact=s["impact"]["score"], certainty=s["certainty"]["score"], country=s["country"], last=s["last"],
                          first=s["first"], outlets=s["outlets"], means=s["impact"]["means"], match=bool(s.get("match")))
                self.link(u, i, 0.7, "Part of this topic")

        def shares(pairs, least=0.2):
            """What enough of the reports say: {thing: (share, number of stories)}."""
            weight, count = Counter(), Counter()
            for s, things in pairs:
                for t in things:
                    weight[t] += s["outlets"]
                    count[t] += 1
            return {t: (w / reach, count[t]) for t, w in weight.items() if w >= least * reach or t in dict.fromkeys(pairs[0][1])}

        said = lambda n: f" in {n} of {len(members)} stories" if many else ""
        places = shares([(s, s["countries"][:3]) for s in members])
        first = max((cc for cc in places if cc == lead["country"]), default=None)
        for cc, (share, n) in sorted(places.items(), key=lambda p: (p[0] != first, -p[1][0]))[:4]:
            self.link(u, self.country(cc), 0.8 if cc == first else 0.4, (f"Happens in {self.known[cc]['n']}" if cc == first else f"Also concerns {self.known[cc]['n']}") + said(n))
        for t, (share, n) in shares([(s, [t for t, why in s["stocks"].items() if not why]) for s in members]).items():
            self.link(u, self.company(t), 0.7 + 0.5 * share, f"Names {self.signs.name(t)}{said(n)}")
        for k, (share, n) in shares([(s, s["vehicles"]) for s in members], 0.1).items():
            name, ship = next(s["vehicles"][k] for s in members if k in s["vehicles"]), k.startswith("ship")
            self.link(u, self.node(f"vehicle:{k}", "vehicle", name, ship=ship), 1.2, f"Names the {'ship' if ship else 'flight'} {name}{said(n)}")
        named = lambda s: [k for k, (name, x) in s["raw"].get("names", {}).items() if k not in skip and x >= max(1 if s["articles"] < 5 else 2, 0.2 * s["articles"])]
        for k, (share, n) in shares([(s, named(s)) for s in members]).items():
            self.link(u, self.node(f"name:{k}", "name", next(s["raw"]["names"][k][0] for s in members if k in s["raw"].get("names", {}))), 0.5 + 0.5 * share, f"Mentions the name{said(n)}")
        theme = best["impact"]["theme"]
        for t in {x for s in members for x in s["stocks"].values() if x and x in self.signs.effects} | ({theme} if theme else set()):
            because = best["impact"]["because"] if t == theme else ""
            self.link(u, self.node(f"theme:{t}", "theme", t, means=self.signs.effects[t]["worse"]), 0.5 if because else 0.8, f"Because {because}" if because else f"The headlines touch {t}", not because)
        for x in {x["id"]: x for s in members for x in s["impact"]["links"] if not x["id"].startswith("attention:")}.values():       # "much news about Cuba" is no link
            self.link(u, self.sensor(x), 0.9, "A measurement fits the reports")

    def _gauges(self, gauges, forces):
        """Readings that are far from their usual value, and ships of war, tied to the places and topics they are near."""
        fits = {"sea": ("conflict", "power"), "port": ("conflict", "power", "nature"), "air": ("conflict", "nature", "power"), "gps": ("conflict",), "military": ("conflict", "power"), "airport": ("nature", "cyber", "power"), "water": ("nature",), "river": ("nature", "power"), "storm": ("nature",), "rain": ("nature",), "weather": ("nature",), "rail": ("power", "nature")}
        topics = defaultdict(list)
        for u, members in self.units:
            for cc in members[0]["countries"][:2]:
                topics[cc].append((u, members[0]["group"], (members[0]["lat"], members[0]["lon"])))
        for g in [g for g in gauges if g["level"] and "strait" not in (g.get("extra") or {}) and (g["level"] > 1 or g["group"] in ("sea", "port", "air", "gps", "military", "water", "river"))][:40]:
            i = self.sensor({"id": g["id"], "title": g["title"], "means": g.get("text", ""), "severity": g["level"], "certainty": g["certainty"]})
            there = (g.get("extra") or {}).get("countries") or ([g["country"]] if g.get("country") else [])
            for n, cc in enumerate(there[:5]):
                if f"country:{cc}" in self.nodes:
                    self.link(i, f"country:{cc}", 0.6 if n == 0 else 0.4, "Measured there")
                for u, group, spot in topics[cc][:4]:
                    far = cc in BIG and (spot[0] is None or g.get("lat") is None or km(*spot, g["lat"], g["lon"]) > 700)         # a storm in Miami has nothing to do with news from Seattle
                    if group in fits.get(g["group"], ()) and not far:
                        self.link(u, i, 0.65 if n == 0 else 0.45, "Measured in the same area at the same time")
            if (theme := g.get("theme")) and f"theme:{theme}" in self.nodes:
                self.link(i, f"theme:{theme}", 0.6, "Belongs to this theme", False)
            if g["group"] == "port" and g["country"] in SOURCING and "theme:Fashion and textiles" in self.nodes:
                self.link(i, "theme:Fashion and textiles", 0.7, SOURCING[g["country"]][1], False)
        for f in forces.get("fleet", ()):
            hot = [(u, cc) for cc in f["countries"] for u, group, _ in topics[cc] if group == "conflict"]
            if hot:
                names = ", ".join(s["name"] for s in f["ships"][:3])
                i = self.node(f"vehicle:fleet {f['place']}", "vehicle", f"US Navy, {f['place']}", ship=True, means=f"{len(f['ships'])} ships reported there: {names}{' and more' if len(f['ships']) > 3 else ''}.")
                for u, cc in hot[:4]:
                    self.link(u, i, 0.7, f"{self.known[cc]['n']} lies at this sea area")

    def _resources(self):
        """Materials and products that a topic may touch, from the supply chains: two topics can meet at the same raw material."""
        things = supply.things()
        for u, members in self.units:
            hits = {}
            for s in members:
                for h in s.get("supply", ()):
                    if h["sure"] >= 0.4 and (h["id"] not in hits or h["sure"] > hits[h["id"]][0]["sure"]):
                        hits[h["id"]] = h, s
            for h, s in list(hits.values())[:3]:
                i = self.node(f"resource:{h['id']}", "resource", h["name"], means=supply.about(h["id"]) and f"Largest makers: {supply.about(h['id'])}.")
                self.link(u, i, 0.95 if h["how"] == "named" else 0.6, "The headlines name it" if h["how"] == "named" else h["why"], h["how"] == "named")
                if s["country"] and h["how"] in ("named", "place") and h["share"] >= 15 and f"country:{s['country']}" in self.nodes:
                    self.link(i, f"country:{s['country']}", 0.5, f"Makes {h['share']}% of the world's supply", False)
        here = [i for i, n in self.nodes.items() if n["type"] == "resource"]
        for i in here:
            thing = i.split(":")[1]
            for t, way in list(things[thing]["firms"].items())[:4]:
                self.link(i, self.company(t), 0.4, f"{self.signs.name(t)} {'sells it' if way > 0 else 'needs it' if way < 0 else 'works with it'}", False)
            for j in here:                          # one is made from the other, directly or over some steps
                path = supply.reach(thing).get(j.split(":")[1]) if i != j else None
                if path:
                    self.link(i, j, 0.7 * path[0], "Supply chain: " + " → ".join(things[k]["n"] for k in path[1]), False)
            for number in things[thing]["straits"]:
                if number in self.signs.passage:
                    self.link(i, self.sensor(self.signs.passage[number]), 0.5, "Much of it goes through here by ship", False)

    def _places(self, own, around):
        """Regions with your own places: what happens near them, where their goods leave by ship, and which companies stand behind them."""
        if not own or not around:
            return
        def knot(i):
            r, x = own.regions[i], around["regions"].get(i, {})
            top = ", ".join(self.signs.name(t) for t in firms(i)[:3])
            signs = "; ".join(h["text"] for h in x.get("hints", ())[:2])
            return self.node(i, "region", f"{r['name']}: {r['n']} of your places", means=f"{r['workers']:,} people work there. " * bool(r["workers"]) + (f"Named by {top}. " if top else "") + (f"Now: {signs}." if signs else ""), level=x.get("level", 0), places=r["n"])
        ranked = {}
        def firms(i):
            if i not in ranked:
                ranked[i] = [t for t, n in sorted(((t, f["regions"].get(i, 0)) for t, f in own.firms.items() if f["regions"].get(i)), key=lambda x: (-x[1], x[0])) if n >= max(2, 0.12 * own.regions[i]["n"])]
            return ranked[i]
        for story, near in around["near"].items():
            if u := self.unit.get(int(story)):
                for i, km_ in near[:2]:
                    self.link(u, knot(i), 1.0 if km_ < 60 else 0.8, f"It happens {km_} km from there" if km_ > 5 else "It happens right there")
        for cc, x in around["lands"].items():
            for h in x["hints"]:
                if h["kind"] == "news" and (u := self.unit.get(h["story"])):
                    n = own.lands[cc]["n"]
                    self.link(u, self.node(f"land:{cc}", "region", f"Your {n} places in {self.known[cc]['n']}" if n > 1 else f"Your place in {self.known[cc]['n']}", means=f"In {own.lands[cc]['regions']} regions, with {own.lands[cc]['workers']:,} people.", level=x["level"], places=n), 0.65, "It can reach the whole country", False)
        for i, x in sorted(around["regions"].items(), key=lambda x: -x[1]["score"])[:10]:
            if x["level"] >= 2 and own.regions[i]["n"] >= 3:
                knot(i)
        for i in [i for i, n in self.nodes.items() if n["type"] == "region"]:
            r = own.regions.get(i)
            cc = r["cc"] if r else i[5:]
            if f"country:{cc}" in self.nodes:
                self.link(i, f"country:{cc}", 0.5, "Your places lie there")
            if r:
                for h in around["regions"].get(i, {}).get("hints", ()):
                    if h.get("gauge") and f"sensor:{h['gauge']}" in self.nodes:
                        self.link(i, f"sensor:{h['gauge']}", 0.9, "The nearest port that is counted" if h["kind"] == "port" else "Measured near your places")
            named = firms(i)[:3] if r else [t for t, f in sorted(own.firms.items(), key=lambda x: -sum(n for k, n in x[1]["regions"].items() if own.regions[k]["cc"] == cc)) if sum(n for k, n in f["regions"].items() if own.regions[k]["cc"] == cc) >= max(2, 0.1 * own.lands[cc]["n"])][:3]
            for t in named:
                n = own.firms[t]["regions"][i] if r else sum(n for k, n in own.firms[t]["regions"].items() if own.regions[k]["cc"] == cc)
                self.link(i, self.company(t), 0.5 + 0.2 * min(1, n / (r or own.lands[cc])["n"]), f"{'Owns' if own.firms[t]['owns'] else 'Its lists name'} {n} of these places", False)
            for k in ("clothes", "yarn"):
                if r and f"resource:{k}" in self.nodes and (k == "clothes") == bool(r["steps"].get("sew") or r["steps"].get("shoes")):
                    self.link(i, f"resource:{k}", 0.6, "Made there", False)

    def _investors(self, money):
        """Families, funds and capital firms: those that headlines name, and those that hold several companies of the picture."""
        base = investors.known()

        def knot(n):
            x = base[n]
            place = self.known.get(x["country"], {}).get("n", "")
            return self.node(f"investor:{n}", "investor", n, means=x["about"] + ". " + ", ".join(w for w in (investors.ONE[x["kind"]], place, x["behind"]) if w) + ".", link=x["link"])
        for u, members in self.units:
            for n in {n: 1 for s in members[:12] for n in investors.named(s["raw"]["title"])}:
                i = knot(n)
                self.link(u, i, 0.95, "The headlines name this investor")
                for j in [j for j in self.near[u] if self.nodes[j]["type"] == "name" and base[n]["clear"] and base[n]["clear"].search(self.nodes[j]["name"])]:
                    self._forget(j)                 # the same person or firm, as a plain name
        if not money:
            return
        firms, held = {n["ticker"]: i for i, n in self.nodes.items() if n["type"] == "company" and not n["gauge"]}, defaultdict(list)
        for t in firms:
            for r in money.up.get(t, ()):
                if r["owner"] in base and (r["share"] is None or r["share"] >= 4) and base[r["owner"]]["kind"] != "asset manager":
                    held[r["owner"]].append((t, r["share"]))
        # Whoever holds much of a company that the news or your places name belongs in the picture, even with this one company.
        said = {t for t, i in firms.items() if any(j in self.member or j in self.words or self.nodes[j]["type"] == "region" for j in self.near[i])}
        for n, rows in held.items():
            if len(rows) > 1 or f"investor:{n}" in self.nodes or any(t in said and (share or 0) >= 8 for t, share in rows):
                for t, share in rows[:12]:
                    self.link(knot(n), firms[t], 0.55 + (0.2 if (share or 0) >= 20 else 0), f"Holds about {share:.0f}% of {self.signs.name(t)}" if share else f"Holds a stake in {self.signs.name(t)}", False)

    def _owners(self, money):
        """Companies in the picture that belong together, or have the same large owner."""
        firms = [i for i, n in self.nodes.items() if n["type"] == "company" and not n["gauge"]]
        for n, a in enumerate(firms if money else ()):
            for b in firms[n + 1:]:
                why = money.between(self.nodes[a]["ticker"], self.nodes[b]["ticker"]) or money.between(self.nodes[b]["ticker"], self.nodes[a]["ticker"])
                if why and not (why.endswith("in both") and any(self.nodes[j]["type"] == "investor" for j in self.near[a].keys() & self.near[b].keys())):
                    self.link(a, b, 0.75, why, False)

    def _forget(self, i):
        for j in list(self.near.pop(i, ())):
            self.near[j].pop(i, None)
            self.edges.pop((i, j) if i < j else (j, i), None)
        self.nodes.pop(i, None)

    def _interest(self, interest):
        """What many people search for or share, tied to the topic, the country and the company it is about."""
        where = {"google": "on Google", "bluesky": "on Bluesky", "mastodon": "on Mastodon", "wiki": "on Wikipedia"}
        for x in [x for x in interest if not x["quiet"]][:60]:
            u, about = self.unit.get(x["story"]), [cc for cc in x["about"] if cc in self.known]
            if not u and not x["stocks"] and not (about and len(x["places"]) > 1):
                continue                            # it would stand alone in the picture
            n, places = x["from"].get("google", 0), [self.known[cc]["n"] for cc in x["places"][:4] if cc in self.known]
            much = f"{n:,}+ searches" + (f" in {', '.join(places)}" if places else "") if n else f"Many people talk about it {' and '.join(where[k] for k in x['from'])}"
            there = {self.nodes[j]["name"].lower() for j in self.near[u]} | {self.nodes[u]["name"].lower()} if u else set()
            term = next((w for t in x["terms"] if (w := t["english"] or t["term"]).lower() not in there), None)
            if u:
                self.nodes[u]["means"] += f" {much}."
            if not term:
                continue                            # people search for a name that is already in the picture
            i = self.node(f"search:{x['id']}", "search", term, means=much + ".", places=x["places"], searches=n, story=x["story"])
            if u:
                self.link(u, i, 0.75, "Many people look for this: " + much[:1].lower() + much[1:])
            for t in x["stocks"][:3]:
                self.link(i, self.company(t), 0.6, f"The headlines about this search name {self.signs.name(t)}")
            for cc in about[:2]:
                if f"country:{cc}" in self.nodes or not u:
                    self.link(i, self.country(cc), 0.4, f"The headlines about this search are about {self.known[cc]['n']}")

    def _cables(self, cables):
        for c in cables:
            if c["level"] < 2:
                continue
            i = self.node(f"cable:{c['name']}", "cable", c["name"], means="Headlines report damage to this undersea cable." if c["how"] == "named" else f"One of the cables that run through the {c['sea'] or 'area'} where damage is reported.", severity=c["level"])
            for s in c["stories"]:
                if u := self.unit.get(s["id"]):
                    self.link(u, i, 1.1 if c["how"] == "named" else 0.35, "Names this cable" if c["how"] == "named" else "Could be meant: the cable runs there", c["how"] == "named")
            for cc in c["lands"]:
                if f"country:{cc}" in self.nodes:
                    self.link(i, f"country:{cc}", 0.5, f"The cable comes ashore in {self.known[cc]['n']}")

    def node(self, i, kind, name, **more):
        if i not in self.nodes:
            self.nodes[i] = {"id": i, "type": kind, "name": name, **more}
        return i

    def country(self, cc):
        return self.node(f"country:{cc}", "country", self.known[cc]["n"], cc=cc)

    def company(self, t):
        q = self.signs.quotes.get(t)
        return self.node(f"company:{t}", "company", self.signs.name(t), ticker=t, d1=q["d1"] if q else None, w1=q["w1"] if q else None, gauge=t in MARKETS)

    def sensor(self, x):
        return self.node(f"sensor:{x['id']}", "sensor", x["title"], means=x["means"], severity=x["severity"], certainty=x["certainty"])

    def link(self, a, b, weight, why, sure=True):
        """sure: said in a headline or measured. Otherwise typical."""
        key = (a, b) if a < b else (b, a)
        if key not in self.edges or self.edges[key]["weight"] < weight:
            self.edges[key] = self.near[a][b] = self.near[b][a] = {"a": key[0], "b": key[1], "weight": round(weight, 2), "why": why, "sure": sure}

    def _structure(self, signs):
        """What is true independent of the news: what depends on what."""
        for i in [i for i, n in self.nodes.items() if n["type"] == "theme"]:
            e = signs.effects[self.nodes[i]["name"]]
            for way, tickers in ((1, e["up"]), (-1, e["down"])):
                for t in tickers[:7]:
                    self.link(i, self.company(t), 0.45, f"{signs.name(t)} usually {'rises' if way > 0 else 'falls'} when this gets worse", False)
            for p in e["passages"]:
                if p in signs.passage:
                    self.link(i, self.sensor(signs.passage[p]), 0.6, "Belongs to this theme", False)
        for cc, (theme, why) in [*PLACES.items(), *SOURCING.items()]:
            if f"country:{cc}" in self.nodes and f"theme:{theme}" in self.nodes:
                self.link(f"country:{cc}", f"theme:{theme}", 0.6, why[:1].upper() + why[1:], False)
        for s in signs.sensors:
            if s["country"] and s["severity"] and s["source"] != "attention" and f"country:{s['country']}" in self.nodes:
                self.link(f"country:{s['country']}", self.sensor(s), 0.7, "Measured there")
            if s["data"].get("ticker_of") and s["severity"] > 1:
                self.link(self.sensor(s), self.company(s["data"]["ticker_of"]), 0.8, f"Runs {s['data']['service']}")
        homes = analyse.companies()
        for i in [i for i, n in self.nodes.items() if n["type"] == "company" and not n["gauge"]]:
            cc = homes.get(self.nodes[i]["ticker"], {}).get("c")
            if cc and f"country:{cc}" in self.nodes:
                self.link(i, f"country:{cc}", 0.2, f"Based in {self.known[cc]['n']}")

    # --- asking ---------------------------------------------------------------------------------

    def start(self, most=30, hide=(), least=0):
        """The first picture: the most important topics, as different as possible, and what they share. No topic gets more than a quarter of it."""
        allowed = lambda i: self.nodes[i]["type"] not in hide and self.nodes[i].get("certainty", 100) >= least
        worth = {u: self.nodes[u]["impact"] * (0.4 + self.nodes[u]["certainty"] / 160) * (2 if self.nodes[u]["match"] else 1) for u, _ in self.units if self.nodes[u].get("certainty", 100) >= least}
        if len(strong := {u: w for u, w in worth.items() if not self.nodes[u]["quiet"]}) >= 5:
            worth = strong                          # minor topics can still be found, but they are not part of the first picture
        topics, country, group = [], Counter(), Counter()
        while worth and len(topics) < max(5, min(12, round(most * 0.36))):
            u = max(worth, key=lambda u: worth[u] * 0.55 ** country[self.nodes[u]["country"]] * 0.8 ** group[self.nodes[u]["group"]])
            worth.pop(u)
            topics.append(u)
            country[self.nodes[u]["country"]] += 1
            group[self.nodes[u]["group"]] += 1
        chosen, per = set(topics), Counter()
        things = Counter(i for u in topics for i in self.near[u] if i not in self.member and allowed(i))
        value = lambda i, u: self.near[u][i]["weight"] * {"vehicle": 1.6, "sensor": 1.5, "cable": 1.6, "search": 1.0, "company": 1.2, "theme": 1.1, "resource": 1.35, "investor": 1.3, "region": 1.7, "name": 0.8, "country": 0.9}.get(self.nodes[i]["type"], 1) * (0.3 if self.nodes[i].get("hub") else 1)
        shared = sorted((i for i, n in things.items() if n > 1 and not self.nodes[i].get("hub")), key=lambda i: -things[i] * max(value(i, u) for u in topics if i in self.near[u]))
        chosen.update(shared[:max(0, most - len(topics)) // 2])
        quarter = max(2, most // 4 - 1)
        for step in range(quarter):                 # in turns, so that everyone gets something before anyone gets a lot
            for u in topics:
                if len(chosen) >= most:
                    break
                own = [i for i in self.near[u] if i not in chosen and i not in self.member and allowed(i) and not (self.nodes[i].get("hub") and self.nodes[i]["type"] != "country")]
                if own and per[u] <= step and sum(i in chosen for i in self.near[u]) < quarter:
                    chosen.add(max(own, key=lambda i: value(i, u)))
                    per[u] += 1
        # Behind each company its largest owner, for a few of them: who earns or loses with it.
        behind = sorted(((self.near[c][i]["weight"], self.nodes[c].get("used", 0), i) for c in chosen if self.nodes[c]["type"] == "company" for i in self.near[c] if self.nodes[i]["type"] == "investor" and i not in chosen and allowed(i)), reverse=True)
        chosen.update(list(dict.fromkeys(i for *_, i in behind))[:max(2, most // 9)])
        return self._part(chosen) | {"center": "", "topics": n if (n := sum(not self.nodes[u]["quiet"] for u, _ in self.units)) >= 5 else len(self.units), "stories": sum(len(m) for _, m in self.units)}

    def around(self, center, most=30, hide=(), least=0):
        """The neighbourhood of one knot: what is next to it, and what those things have in common."""
        center = self.member.get(center, center)        # a story of a bigger topic: show that topic
        if center not in self.nodes:
            return None
        allowed = lambda i: self.nodes[i]["type"] not in hide and self.nodes[i].get("certainty", 100) >= least
        worth = lambda i, e: e["weight"] * (0.4 + self.nodes[i].get("impact", 55) / 100) * (1.3 if len(self.near[i]) > 1 else 0.6) * (0.4 if self.nodes[i].get("hub") else 1) * (0.7 if i in self.member else 1)
        ranked = sorted((i for i in self.near[center] if allowed(i)), key=lambda i: -worth(i, self.near[center][i]))
        first, parts = [], 0
        for i in ranked:                                # the parts of a topic must not push out what it is connected with
            parts += i in self.member
            if i not in self.member or parts <= max(3, most // 6):
                first.append(i)
        first = first[:max(8, most * 2 // 5)]
        chosen, score = {center, *first}, Counter()
        for i in first:
            if self.nodes[i].get("hub"):                # everything meets here, so it leads nowhere in particular
                continue
            hub, near = 1 + len(self.near[i]) / 6, sorted(((worth(j, e), j) for j, e in self.near[i].items() if j not in chosen and j not in self.member and allowed(j)), reverse=True)
            for value, j in near[:5 if self.nodes[i]["type"] == "country" else 8]:
                score[j] += value / hub
        for j, _ in score.most_common(max(0, most - len(chosen))):
            chosen.add(j)
        return self._part(chosen) | {"center": center}

    def _part(self, chosen):
        return {"nodes": [{**self.nodes[i], "degree": len(self.near[i])} for i in chosen],
                "edges": [e for e in self.edges.values() if e["a"] in chosen and e["b"] in chosen]}

    def path(self, a, b):
        """The most telling way from a to b. Going through things that everything is connected with costs extra."""
        a, b = (x if x in self.nodes else self.member.get(x, x) for x in (a, b))
        if a not in self.nodes or b not in self.nodes:
            return None
        best, before, queue = {a: 0.0}, {}, [(0.0, a)]
        while queue:
            cost, i = heapq.heappop(queue)
            if i == b:
                break
            if cost > best[i]:
                continue
            for j, e in self.near[i].items():
                c = cost + 1.3 - min(1.0, e["weight"]) + (0.45 * math.log2(1 + len(self.near[j])) if j != b else 0) + (0 if e["sure"] else 0.3)
                if c < best.get(j, 1e9):
                    best[j], before[j] = c, i
                    heapq.heappush(queue, (c, j))
        if b not in best:
            return []
        way = [b]
        while way[-1] != a:
            way.append(before[way[-1]])
        return way[::-1]

    def explain(self, way):
        """One line per step."""
        return [{"from": self.nodes[x]["name"], "to": self.nodes[y]["name"], "why": self.near[x][y]["why"], "sure": self.near[x][y]["sure"]} for x, y in zip(way, way[1:])]

    def hidden(self, most=20):
        """Pairs of topics that share something although they look unrelated, the most solid and surprising first."""
        n = max(20, len(self.units))
        pairs = defaultdict(list)                       # (a, b): [(strength, way, sentence)]
        holders = {i: [j for j in self.near[i] if j in self.words] for i, x in self.nodes.items() if x["type"] not in ("topic", "story")}
        weighty = lambda ids: sorted(ids, key=lambda i: -self.nodes[i]["impact"])[:14]
        for i, topics in holders.items():
            kind = self.nodes[i]["type"]
            if kind == "cable":                     # only cables that are named, not those that merely run there
                topics = [j for j in topics if self.near[i][j]["sure"]]
            if kind in WEIGHT and len(topics) > 1 and not self.nodes[i]["hub"]:
                rare = math.log(n / len(topics)) / math.log(n)
                ids = weighty(topics)
                for x, a in enumerate(ids):
                    for b in ids[x + 1:]:
                        both = min(self.near[a][i]["weight"], self.near[b][i]["weight"], 1)       # named in many reports, or only in passing
                        pairs[min(a, b), max(a, b)].append((WEIGHT[kind] * rare * both, [a, i, b], BOTH[kind].format(self.nodes[i]["name"])))
        # Chains: something happens in a place, a theme depends on that place, and a company in another topic depends on that theme.
        for t in [i for i, x in self.nodes.items() if x["type"] == "theme"]:
            companies = [c for c in self.near[t] if c.startswith("company:") and holders.get(c)]
            starts = [(s, [s, t]) for s in weighty(holders[t]) if self.near[s][t]["sure"] and self.nodes[s]["impact"] >= 25 and self.nodes[s]["certainty"] >= 40]
            for c in [c for c in self.near[t] if c.startswith("country:")]:
                starts += [(s, [s, c, t]) for s in weighty(holders[c])[:8] if self.near[s][c]["weight"] > 0.5 and self.nodes[s]["group"] in ("conflict", "nature") and self.nodes[s]["impact"] >= 25]
            for a, way in starts:
                for c in companies:
                    for b in weighty(holders[c])[:5]:
                        if b != a and t not in self.near[b] and self.near[b][c]["sure"]:
                            strength = 0.5 / math.log2(2 + len(holders[c])) * (1 if len(way) == 2 else 0.9)
                            pairs[min(a, b), max(a, b)].append((strength, [*way, c, b], ""))
        out = []
        for (a, b), ways in pairs.items():
            x, y = self.nodes[a], self.nodes[b]
            alike = len(self.words[a] & self.words[b]) / max(1, min(len(self.words[a]), len(self.words[b])))
            facts = [w for w in ways if w[2]]
            if x["quiet"] and y["quiet"] and len(facts) < 2 and not any(self.nodes[w[1][1]]["type"] in ("vehicle", "cable", "name") for w in facts):
                continue                            # two minor topics that both name a big company
            if alike > 0.45:                            # the same thing in other words
                continue
            themes = [{i for i in self.near[z] if i.startswith("theme:")} for z in (a, b)]
            apart = 1 + 0.5 * (x["country"] != y["country"]) + 0.35 * (x["group"] != y["group"]) - 0.8 * alike - 0.35 * bool(themes[0] & themes[1])
            total = sum(sorted((w[0] for w in ways), reverse=True)[:3])
            sure = min(x["certainty"], y["certainty"])
            ways.sort(key=lambda w: (not w[2], -w[0]))
            solid = sum(self.nodes[w[1][1]]["type"] in ("vehicle", "company", "cable") for w in facts)
            # Strong: at least two shared facts, or one ship or plane, and both sides are well reported.
            strong = sure >= 65 and (len(facts) >= 2 and solid or any(self.nodes[w[1][1]]["type"] in ("vehicle", "cable") for w in facts))
            strength = "strong" if strong else "possible" if facts and sure >= 40 else "loose"
            out.append({"score": total * apart * (0.4 + 0.6 * sure / 100) * (0.6 + (x["impact"] + y["impact"]) / 250), "a": a, "b": b, "way": ways[0][1], "strength": strength,
                        "reasons": list(dict.fromkeys(w[2] for w in facts))[:3]})
        used, shown, chains, level = Counter(), [], 0, {"strong": 0, "possible": 1, "loose": 2}
        # What fits the current view comes first, then the solid ones. Not ten times the same topic.
        for p in sorted((p for p in out if p["score"] >= 0.25), key=lambda p: (not (self.nodes[p["a"]]["match"] or self.nodes[p["b"]]["match"]), level[p["strength"]], -p["score"])):
            middle = p["way"][len(p["way"]) // 2]
            if used[p["a"]] >= 2 or used[p["b"]] >= 2 or used[middle] >= 2 or not p["reasons"] and chains >= most // 3:
                continue
            chains += not p["reasons"]
            used.update((p["a"], p["b"], middle))
            pick = lambda i: {k: self.nodes[i][k] for k in ("id", "name", "group", "impact", "certainty")} | {"country": self.known[self.nodes[i]["country"]]["n"] if self.nodes[i]["country"] else ""}
            shown.append({"a": pick(p["way"][0]), "b": pick(p["way"][-1]), "way": [{"id": i, "type": self.nodes[i]["type"], "name": self.nodes[i]["name"]} for i in p["way"]],
                          "why": p["reasons"] or self._sentence(p["way"]), "chain": not p["reasons"], "match": self.nodes[p["a"]]["match"] or self.nodes[p["b"]]["match"],
                          "strength": p["strength"], "score": round(p["score"], 2)})
            if len(shown) >= most:
                break
        return shown

    def _sentence(self, way):
        """A chain in words: topic, (country,) theme, company, topic."""
        theme, company = self.nodes[way[-3]], self.nodes[way[-2]]
        start = [self.near[way[1]][way[2]]["why"]] if len(way) == 5 else []
        rule = self.near[way[-3]][way[-2]]["why"].replace(" when this gets worse", "")
        return start + [f"If {theme['name']} gets worse, {rule}" if start else f"The first one touches {theme['name']}. If that gets worse, {rule}", f"The other one is about {company['name']}"]

    def search(self, text, most=12):
        words = text.lower().split()
        rank = {"topic": 2, "story": 0, "company": 2, "country": 3, "theme": 2, "name": 2, "vehicle": 2, "sensor": 1, "cable": 2, "search": 1, "region": 2, "investor": 2}
        hits = [(rank.get(n["type"], 2) + (3 if n["name"].lower().startswith(text.lower()) else 0) + min(2, len(self.near[i]) / 50) + n.get("impact", 0) / 60, i)
                for i, n in self.nodes.items() if words and all(w in (n["name"] + " " + n.get("ticker", "")).lower() for w in words)]
        return [{k: self.nodes[i][k] for k in ("id", "type", "name")} for _, i in heapq.nlargest(most, hits)]
