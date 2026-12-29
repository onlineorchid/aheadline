"""What an item usually affects, whether other signals already react, and how certain it is.

Everything here follows fixed rules, so every score can be explained. It describes what is typical.
It is no forecast, and the certainty is a score for the evidence, not a probability.
"""
import json
import math
import re
import time
from collections import Counter, defaultdict

from . import analyse, facts

# ticker: (name, unit, digits, what a rise means, what a fall means)
MARKETS = {
    "BZ=F": ("Oil, Brent", "$/barrel", 1, "Fuel, flights and plastics get dearer.", "Fuel and transport get cheaper."),
    "TTF=F": ("Gas, Europe", "€/MWh", 1, "Heating, electricity and fertiliser get dearer in Europe.", "Relief for industry and heating in Europe."),
    "GC=F": ("Gold", "$/ounce", 0, "Investors look for safety.", "Investors need less safety."),
    "^VIX": ("Fear index, VIX", "", 1, "Investors expect bigger swings.", "Investors relax."),
    "^TNX": ("US 10-year rate", "%", 2, "Loans get dearer, which weighs on property and growth stocks.", "Loans get cheaper, which helps property and growth stocks."),
    "EURUSD=X": ("Euro", "$", 3, "Imports to Europe get cheaper, exports harder.", "Imports to Europe get dearer, exports easier."),
    "^GSPC": ("US stocks, S&P 500", "", 0, "Investors are confident.", "Investors are worried."),
    "^GDAXI": ("German stocks, DAX", "", 0, "Investors are confident about German industry.", "Investors are worried about German industry."),
    "^HSI": ("Hong Kong stocks", "", 0, "Confidence in China's economy grows.", "Confidence in China's economy falls."),
    "HG=F": ("Copper", "$/pound", 2, "Strong demand from industry, or scarce supply.", "Weak demand from industry."),
    "ZW=F": ("Wheat", "¢/bushel", 0, "Bread and animal feed get dearer.", "Bread and animal feed get cheaper."),
    "CT=F": ("Cotton", "¢/pound", 1, "Clothes get dearer to make.", "Clothes get cheaper to make."),
    "BTC-USD": ("Bitcoin", "$", 0, "Investors take more risk.", "Investors avoid risk.")}

# Where something happens can matter even if the headline does not say why.
# Who lies at a strait or canal. A measurement there only belongs to a story from there, or one that names it.
SHORES = {1: "EG IL", 2: "PA", 3: "TR UA RU", 4: "YE DJ ER SO", 5: "MY SG ID", 6: "IR OM AE KW QA BH IQ", 7: "ZA", 8: "ES MA GI", 9: "GB FR", 10: "DK SE", 11: "TW CN", 12: "KR JP", 28: "UA RU",
          13: "JP", 14: "TW PH", 15: "ID", 16: "ID TL", 17: "CN", 18: "AU PG", 19: "ID", 20: "ID MY", 21: "CL AR", 22: "CU MX", 23: "CU HT", 24: "DO PR", 25: "PH MY", 26: "US RU", 27: "PH"}
SHORES = {k: set(v.split()) for k, v in SHORES.items()}
PLACES = {
    "IR": ("Oil supply", "Iran lies at the Strait of Hormuz, the way out for Gulf oil"), "SA": ("Oil supply", "Saudi Arabia is one of the largest oil exporters"),
    "AE": ("Oil supply", "the Emirates export oil and lie at the Strait of Hormuz"), "IQ": ("Oil supply", "Iraq is one of the largest oil exporters"),
    "KW": ("Oil supply", "Kuwait exports oil through the Strait of Hormuz"), "OM": ("Oil supply", "Oman lies at the Strait of Hormuz"),
    "LY": ("Oil supply", "Libya exports oil to Europe"), "NG": ("Oil supply", "Nigeria is Africa's largest oil producer"),
    "VE": ("Oil supply", "Venezuela has the largest oil reserves"), "KZ": ("Oil supply", "Kazakhstan exports oil and uranium"),
    "QA": ("Gas and LNG", "Qatar is one of the largest exporters of liquefied gas"), "RU": ("Oil supply", "Russia is a large exporter of oil, gas and grain"),
    "UA": ("Grain and fertiliser", "Ukraine is a large grain exporter"), "YE": ("Shipping routes", "Yemen lies at Bab el-Mandeb, the way to the Suez Canal"),
    "DJ": ("Shipping routes", "Djibouti lies at Bab el-Mandeb, the way to the Suez Canal"), "EG": ("Shipping routes", "Egypt runs the Suez Canal"),
    "PA": ("Shipping routes", "Panama runs the Panama Canal"), "TW": ("Chips and export controls", "Taiwan makes most of the world's advanced chips"),
    "BD": ("Fashion and textiles", "Bangladesh is the second largest exporter of clothes"), "KH": ("Fashion and textiles", "Cambodia lives on exporting clothes"),
    "CL": ("Rare earths and metals", "Chile is the largest copper producer"), "PE": ("Rare earths and metals", "Peru is a large copper producer"),
    "CD": ("Rare earths and metals", "Congo mines most of the world's cobalt"), "ZM": ("Rare earths and metals", "Zambia is a large copper producer"),
    "MM": ("Rare earths and metals", "Myanmar supplies rare earths to China"), "NE": ("Nuclear and uranium", "Niger exports uranium")}

# Where Europe's clothes come from. Used by the web of connections, not for the impact of every story there.
SOURCING = {cc: ("Fashion and textiles", why) for cc, why in {
    "BD": "Bangladesh is the second largest exporter of clothes", "VN": "Vietnam is a large exporter of clothes and shoes", "KH": "Cambodia lives on exporting clothes",
    "PK": "Pakistan exports cotton and textiles", "LK": "Sri Lanka lives on exporting clothes", "TR": "Turkey is the closest large clothing supplier of Europe",
    "IN": "India is one of the largest producers of cotton and textiles", "CN": "China is the largest exporter of clothes", "MA": "Morocco sews for European fashion chains",
    "TN": "Tunisia sews for European brands", "ET": "Ethiopia has a young clothing industry", "ID": "Indonesia is a large exporter of shoes and clothes",
    "IT": "Italy makes much of the world's luxury fashion", "PT": "Portugal makes textiles and shoes for European brands"}.items()}
HOME = {**dict.fromkeys(("DE", "PA", "AS", "MI", "MC", "BR", "SW", "ST", "HE", "CO", "OL", "VI", "L"), "^GDAXI"), "HK": "^HSI", "SS": "^HSI", "SZ": "^HSI"}
GENERAL = {"^VIX", "GC=F", "^TNX", "^GSPC", "^GDAXI", "^HSI", "EURUSD=X", "BTC-USD"}

BETTER = re.compile(
    r"\b(?:ceasefire|truce|peace (?:deal|talks|plan)|reopen\w*|resum\w+|lifts?|lifted|eas(?:e|es|ed|ing)|cuts? (?:interest )?rates?|rate cuts?|deal|agree\w*|"
    r"de-?escalat\w*|restor\w+|withdraw\w*|scraps?|scrapped|suspends? tariffs?|releases?|released|raises? output|boosts? output|approves?|approved|"
    r"waffenruhe|einigung|einig\w*|zinssenkung|gesenkt|freigegeben|wieder (?:frei|offen))\b", re.I)
WORSE = re.compile(
    r"\b(?:attack\w*|strikes?|struck|seiz\w+|block\w*|halt\w*|shut\w*|clos(?:e|es|ed|ure)|sanction\w*|escalat\w*|explo\w+|sinks?|sank|bans?|banned|hikes?|"
    r"rais\w+ (?:tariffs?|rates?)|threat\w*|warn\w*|kill\w*|dead|crash\w*|cuts? output|disrupt\w*|damag\w*|fires?|war|invasion|seized|fear\w*|crisis|collapse\w*|"
    r"hack\w*|outbreak|angriff\w*|angegriffen|krieg|gesperrt|beschädigt|explosion|droh\w*|warnt|tote|absturz|abgestürzt|zinserhöhung|streik)\b", re.I)
GOOD_NEWS = re.compile(r"\b(?:beats?|record (?:profit|sales|revenue|high)|wins?|won|order|contract|approval|approved|raises? (?:forecast|guidance|dividend)|buyback|upgrade[ds]?|"
                       r"surg\w+|soar\w*|jump\w*|rall(?:y|ies)|gewinnt|auftrag|rekord\w*|steigt|hebt)\b", re.I)
BAD_NEWS = re.compile(r"\b(?:falls?|drops?|plung\w+|slump\w*|tumbl\w+|cuts? (?:\w+ )?(?:jobs|staff|forecast|guidance|output)|to cut|layoffs?|lay off|recall\w*|fine[ds]?|lawsuit|sue[sd]?|"
                      r"probe|investigat\w+|strike|loss(?:es)?|miss(?:es|ed)|halts?|bankrupt\w*|insolven\w*|fraud|warns?|downgrade[ds]?|breach\w*|hack\w*|stellenabbau|streicht|"
                      r"sinkt|verlust|klage|rückruf|warnt|streik)\b", re.I)
LEVELS = ((75, "Very high"), (50, "High"), (25, "Medium"), (0, "Low"))
SURE = ((85, "Well confirmed"), (65, "Likely"), (40, "Few reports"), (0, "Unconfirmed"))
TOPIC = {"conflict": 1.1, "disaster": 1.0, "politics": 1.0, "economy": 1.0, "cyber": 1.0, "tech": 0.9, "health": 0.9, "crime": 0.5, "culture": 0.3, "other": 0.5}
NO_LINK = {"conflict": "Mainly local. No link to supply or prices found.", "disaster": "Local damage. No link to supply or prices found.",
           "politics": "Political. No direct effect on prices found.", "economy": "No link to other signals found.",
           "tech": "No link to other signals found.", "cyber": "Concerns those who use the service or product. No wider effect found.", "health": "No link to other signals found.", "crime": "Local. No wider effect expected."}


CYBER = {"Undersea cables and internet", "Cloud and internet outages", "Cyberattacks"}


def word(value, scale):
    return next(name for least, name in scale if value >= least)


def direction(text):
    """1 if things get worse, -1 if they get better, 0 if the headline does not say."""
    worse, better = len(WORSE.findall(text)), len(BETTER.findall(text))
    return (worse > better) - (better > worse)


# --- certainty --------------------------------------------------------------------------------------

def certainty_of_story(s, sensor=False):
    """0 to 100, and why. Independent reports add up, copies of the same text do not."""
    d = s["raw"]
    outlets, official = d["outlets"], d.get("official") or (["GDACS or EMSC"] if d["event"] else [])
    chosen = sum(w >= 3 and o not in official for o, w in outlets.items())
    others = max(0, len(outlets) - chosen - len(official)) + d["hidden"]
    versions = len(d.get("versions") or ()) or min(len(outlets), d["count"])
    selected = min(chosen, versions)
    rest = min(others, max(0, versions - selected), 25)
    doubt = 0.65 ** selected * 0.92 ** rest
    why = [f"{len(outlets) + d['hidden']} outlets, {versions} different reports" if versions > 1 else
           "One report" if len(outlets) < 2 else f"{len(outlets) + d['hidden']} outlets with the same text"]
    if selected:
        why[0] += f", {selected} from your own feeds"
    if official:
        doubt *= 0.15
        why.append("Official source: " + ", ".join(official[:3]))
    if sensor:
        doubt *= 0.7
        why.append(f"A measurement fits: {sensor}")
    # That people talk about it, or that prices move, does not make a report truer. Both are shown elsewhere but not counted.
    score, count = 1 - doubt, max(1, d["count"])
    if d.get("doubts"):
        score *= 1 - 0.4 * min(1, d["doubts"] / count)
        why.append(f"{d['doubts']} of {count} headlines hedge or ask, with words like “could” or “reportedly”")
    if d.get("denials"):
        score *= 1 - 0.3 * min(1, d["denials"] / count)
        why.append(f"{d['denials']} of {count} headlines mention a denial")
    if "mixed" in s.get("fixed", ()):
        score *= 0.6
        why.append("You marked it as several stories in one")
    score = min(98, max(5, round(score * 100)))
    return {"score": score, "word": word(score, SURE), "why": why}


def certainty_of_signal(a, story=None):
    weight = {"social": 0.75 - 0.25 * min(1, a["score"] / 40), "attention": 0.7 - 0.25 * min(1, a["score"] / 40), "records": 0.2, "odds": 0.6, "trends": 0.75}
    doubt, why = 1.0, []
    for kind in a["kinds"]:
        doubt *= weight.get(kind, 1)
    names = {"social": "many people on Bluesky", "attention": "many editors on Wikipedia", "records": "an official record", "odds": "betting odds", "trends": "a trend list"}
    why.append("Seen in " + " and ".join(names.get(k, k) for k in sorted(a["kinds"])))
    if n := len(a["outlets"]):
        doubt *= 0.65 ** min(n, 6)
        why.append(f"{n} {'outlet reports' if n == 1 else 'outlets report'} it")
    elif story:
        doubt *= 1 - 0.5 * story["score"] / 100
        why.append(f"Fits a story with certainty {story['score']}")
    else:
        why.append("No outlet has it yet")
    score = min(97, max(5, round((1 - doubt) * 100)))
    return {"score": score, "word": word(score, SURE), "why": why}


# --- impact -----------------------------------------------------------------------------------------

class Context:
    """Everything that is known right now, loaded once per page view."""

    def __init__(self, db, effects, names, now=None):
        self.now, self.effects, self.names = now or time.time(), effects, names
        self.quotes = {r["ticker"]: {"price": r["price"], "ts": r["ts"], "currency": r["currency"], **json.loads(r["data"])}
                       for r in db.execute("SELECT ticker, ts, price, currency, data FROM quotes")}
        self._check(db)
        self.sensors = [{**dict(r), "data": json.loads(r["data"])} for r in db.execute(
            "SELECT * FROM sensors WHERE ts>=? ORDER BY severity DESC, ts DESC LIMIT 300", (self.now - 36 * 3600,))]
        self.sensors += [{**dict(r), "data": json.loads(r["data"])} for r in db.execute(      # ship counts arrive late
            "SELECT * FROM sensors WHERE key LIKE 'strait %' AND ts<? AND ts>=?", (self.now - 36 * 3600, self.now - 30 * 86400))]
        self.sensors += self._attention(db) + self._swings()
        self.sensors.sort(key=lambda s: -s["severity"])
        for s in self.sensors:
            s["id"] = f"{s['source']}:{s['key']}"
            s["means"], s["theme"] = self._meaning(s)
        self.passage = {s["data"]["strait"]: s for s in self.sensors if "strait" in s["data"]}
        self.by_country, self.by_plane = defaultdict(list), {}
        for s in self.sensors:
            for cc in s["data"].get("countries") or [s["country"]]:
                if cc:
                    self.by_country[cc].append(s)
            if s["data"].get("plane"):
                self.by_plane[s["data"]["plane"]] = s

    def _check(self, db):
        """Compare the unofficial prices with official closing prices, where those are free."""
        for t, (series, _, _) in facts.CHECKS.items():
            if t in self.quotes:
                official = db.execute("SELECT ts, value FROM prices WHERE series=? AND country='' AND ts>=? ORDER BY ts", (f"check:{t}", self.now - 40 * 86400)).fetchall()
                closes = db.execute("SELECT closes FROM quotes WHERE ticker=?", (t,)).fetchone()
                self.quotes[t]["check"] = check = facts.compare(t, dict(json.loads(closes[0])), [tuple(r) for r in official]) if official and closes else None
                if check and not check["ok"]:
                    self.quotes[t]["odd"] = True

    def name(self, ticker):
        return MARKETS[ticker][0] if ticker in MARKETS else self.names.get(ticker, ticker)

    # measured signals that come from data we already have

    def _swings(self):
        """Unusually large moves of the markets."""
        out = []
        for t, (name, _, _, up, down) in MARKETS.items():
            q = self.quotes.get(t)
            if not q or q["d1"] is None or not q["usual"] or self.now - q["ts"] > 4 * 86400 or q.get("odd"):
                continue
            times = abs(q["d1"]) / q["usual"]
            if times >= 2:
                out.append({"source": "markets", "key": t, "title": f"{name} {q['d1']:+.1f}% in a day".replace("-", "−"), "severity": 3 if times >= 4 else 2 if times >= 3 else 1,
                            "certainty": 97 if (q.get("check") or {}).get("ok") else 85, "ts": q["ts"], "begin": q["ts"], "country": None, "lat": None, "lon": None, "value": q["d1"], "normal": q["usual"],
                            "url": None, "data": {"ticker": t, "times": round(times, 1), "text": up if q["d1"] > 0 else down}})
        return out

    def _attention(self, db):
        """Countries about which much more is written than usual."""
        out, last, first = [], self.now // 21600 * 21600 - 3 * 21600, self.now // 21600 * 21600 - 59 * 21600
        blocks = db.execute("SELECT COUNT(DISTINCT ts) FROM prices WHERE series>='news:' AND series<'news;' AND ts>=? AND ts<?", (first, last)).fetchone()[0]
        if blocks < 12:                             # three days, so that we know what is usual
            return out
        for r in db.execute("SELECT series, country, SUM(CASE WHEN ts>=? THEN value ELSE 0 END) AS new, SUM(CASE WHEN ts<? THEN value ELSE 0 END) AS old "
                            "FROM prices WHERE series>='news:' AND series<'news;' AND ts>=? GROUP BY series, country HAVING new>=25", (last, last, first)):
            usual, group = r["old"] / blocks * 4, r["series"].split(":")[1]
            times = r["new"] / max(usual, 5)
            if times >= 3:
                topic = {"conflict": "conflict and crime", "nature": "disasters and health", "power": "politics and economy", "cyber": "cyberattacks and outages"}.get(group, group)
                out.append({"source": "attention", "key": f"{group} {r['country']}", "title": f"{analyse.countries()[r['country']]['n']}: {times:.0f} times the usual news about {topic}",
                            "severity": 3 if times >= 10 else 2 if times >= 5 else 1, "certainty": min(95, 60 + blocks // 2), "ts": self.now, "begin": last, "country": r["country"],
                            "lat": None, "lon": None, "value": r["new"], "normal": round(usual, 1), "url": None, "data": {"group": group}})
        return out

    def _meaning(self, s):
        """(sentence, theme) for a measured signal."""
        d, theme = s["data"], None
        if "gauge" in d:                            # a reading that is compared with its usual value, see vitals.py
            return d["text"] if s["severity"] else "Back to normal.", d.get("theme") if s["severity"] and d.get("theme") in self.effects else None
        if "strait" in d:
            theme = min((n for n, e in self.effects.items() if d["strait"] in e["passages"]), key=lambda n: self.effects[n]["passages"].index(d["strait"]), default=None)
            if not s["severity"]:
                return "Ships pass as usual.", theme
            if s["value"] >= s["normal"] * 0.8 and d["change"] > 0:
                return "Traffic is recovering." if s["value"] < s["normal"] else "More ships than usual, perhaps because they avoid another route.", theme
            return self.effects[theme]["worse"] if theme else "Ships avoid this passage or cannot use it.", theme
        if "ticker" in d:
            theme = next((n for n, e in self.effects.items() if d["ticker"] in e["up"] and d["ticker"] in ("BZ=F", "TTF=F", "ZW=F", "^TNX", "CT=F")), None)
            return d["text"], theme
        if s["source"] == "attention":
            place = PLACES.get(s["country"])
            return (f"Something is going on there. It could matter because {place[1]}." if place and d["group"] != "power" else "Something is going on there. The stories show what."), \
                place[0] if place and d["group"] != "power" else None
        if d.get("service"):
            return f"Websites, shops and apps that run on {d['service']} may be slow or down.", "Cloud and internet outages" if s["severity"] > 1 and "Cloud and internet outages" in self.effects else None
        if d.get("plane"):
            return "Mostly a technical or medical case that ends well. Rarely the first sign of an accident.", "Air safety and disruption" if s["severity"] > 1 else None
        if "sensors" in d:
            return "Payments, communication and news from there may be interrupted. Often goes with unrest, storms or power cuts.", None
        if s["key"].startswith("space"):
            return ("Could disturb power grids, satellites, GPS and radio." if s["severity"] else "Hardly noticeable. Auroras are possible."), None
        return "", None

    # how prices moved since something began

    def move(self, ticker, since):
        """(percent, times the usual swing) since the last close before `since`, or None."""
        q = self.quotes.get(ticker)
        if not q or self.now - q["ts"] > 5 * 86400 or q["ts"] < since or q.get("odd"):
            return None                             # the exchange has not opened since then
        day = int((since + q["zone"]) // 86400)
        before = [c for d, c in q["recent"] if d < day] or [c for _, c in q["recent"][:1]]
        if not before or not before[-1]:
            return None
        percent = special = (q["price"] / before[-1] - 1) * 100
        days = max(1, sum(d >= day for d, _ in q["recent"]) + 1)
        if ticker not in MARKETS:                   # if everything rises by 1%, a stock that rises by 1% did not react
            market = self.move(HOME.get(ticker.rpartition(".")[2] if "." in ticker else "", "^GSPC"), since)
            special -= market[0] if market else 0
        return round(percent, 2), special / (q["usual"] * math.sqrt(days)) if q["usual"] else 0.0

    def expected(self, theme, way, since):
        """What usually moves with this theme, and what it does. way: 1 worse, -1 better, 0 unknown."""
        e, out = self.effects.get(theme), []
        for sign, tickers in ((1, e["up"]), (-1, e["down"])) if e else ():
            for t in tickers:
                m = self.move(t, since)
                fits = None if not m or not way or abs(m[1]) < 1 else (m[1] > 0) == (sign * way > 0)
                out.append({"ticker": t, "name": self.name(t), "way": sign * (way or 1), "move": m[0] if m else None, "times": round(m[1], 1) if m else None, "fits": fits})
        out.sort(key=lambda x: (x["ticker"] not in MARKETS, x["move"] is None, -abs(x["times"] or 0)))
        return out[:6]

    @staticmethod
    def verdict(expected, way):
        known = [x for x in expected if x["move"] is not None]
        if not known or not way:
            return ""
        yes, no = sum(x["fits"] is True for x in known), sum(x["fits"] is False for x in known)
        return "calm" if not yes + no else "fits" if yes and yes >= 2 * no else "against" if no >= 2 * yes else "mixed"

    # stories, signals and stocks

    def story(self, s):
        """Adds impact and certainty to a story from stories.summarise()."""
        d, ai, why = s["raw"], s["ai"] or {}, ""
        votes = Counter()
        for key, n in d["stocks"].items():
            theme = key.split("|", 1)[1]
            if theme and theme in s["stocks"].values():
                votes[theme] = max(votes[theme], n)
        if s["topic"] == "cyber" and (own := Counter({t: n for t, n in votes.items() if t in CYBER})):       # a cut cable in the Red Sea is not about freight
            votes = own
        theme = votes.most_common(1)[0][0] if votes else None
        if not theme and s["country"] in PLACES and not s["vehicles"] and (s["topic"] == "conflict" or d["event"]):      # not an accident that just happened there
            theme, why = PLACES[s["country"]]
        way = {"worse": 1, "better": -1}.get(ai.get("direction"), direction(d["title"]) if not ai.get("direction") else 0)
        named = [t for t, x in s["stocks"].items() if not x]
        effect, expected = self.effects.get(theme), self.expected(theme, way, s["first"]) if theme else []
        for t in named[:3]:                         # named companies react to their own news
            m = self.move(t, s["first"])
            own = ai.get("moves", {}).get(t) or bool(GOOD_NEWS.search(d["title"])) - bool(BAD_NEWS.search(d["title"]))
            if m and t not in {x["ticker"] for x in expected}:
                expected.insert(0, {"ticker": t, "name": self.name(t), "way": own, "move": m[0], "times": round(m[1], 1), "fits": None if not own or abs(m[1]) < 1 else (m[1] > 0) == (own > 0)})
        verdict = self.verdict(expected, way or any(x["fits"] is not None for x in expected))
        if ai.get("effect"):
            means = ai["effect"]
        elif effect:
            means = effect["better" if way < 0 else "worse"]
        elif named:
            means = f"Concerns {' and '.join(self.name(t) for t in named[:2])} directly."
        else:
            means = NO_LINK.get(s["topic"], "No effect on other signals expected.")
            if s["outlets"] >= 40 and s["group"] in ("conflict", "power", "nature"):        # hundreds of outlets worldwide are not "mainly local"
                means = "Followed far beyond the country. No typical effect on prices is known."
        near = lambda p: SHORES.get(p, set()) & set(s["countries"]) or self.passage[p]["title"].split(":")[0].lower().removeprefix("strait of ") in s["raw"]["title"].lower()
        links = [self.passage[p] for p in (effect or {}).get("passages", ()) if p in self.passage and self.passage[p]["severity"] and near(p)]
        if s["group"] in ("conflict", "nature"):
            links += [x for x in self.by_country.get(s["country"], ()) if "sensors" in x["data"] or x["data"].get("group") == s["group"]
                      or x["severity"] and x["data"].get("gauge") in ({"air", "gps", "military", "port", "sea"} if s["group"] == "conflict" else {"storm", "river", "airport", "port", "air"})]
        links += [self.by_plane[v] for v in s["vehicles"] if v in self.by_plane]
        if analyse.down(d["title"]):
            links += [x for x in self.sensors if (n := x["data"].get("service")) and x["severity"] and n.lower() in d["title"].lower()]
        proof = next((x["title"] for x in links if x["severity"] and "sensors" in x["data"] or x["data"].get("plane") or x["data"].get("service")), False)

        reach = min(1.0, math.log2(1 + s["outlets"]) / math.log2(200))
        level = 60 * reach * TOPIC.get(s["topic"], 0.6)
        level += (0 if not theme else 8 if why else 16) + (4 if len(s["countries"]) >= 3 else 0) + (10 if verdict == "fits" else 0) + 5 * min(3, max((x["severity"] for x in links), default=0))
        if ai.get("importance"):
            level = 0.5 * level + 10 * ai["importance"]
        level = min(100, round(level))
        s["impact"] = {"score": level, "word": word(level, LEVELS), "means": means, "theme": theme, "because": why, "way": way, "expected": expected, "verdict": verdict,
                       "by_llm": bool(ai.get("effect")), "links": [{k: x[k] for k in ("id", "title", "severity", "certainty", "means", "url")} for x in links[:5]]}
        s["certainty"] = certainty_of_story(s, proof)
        return s

    def signal(self, a, story, stocks):
        """The same for a topic that people suddenly discuss."""
        a["certainty"] = certainty_of_signal(a, story and story["certainty"])
        if story:
            a["impact"] = {k: story["impact"][k] for k in ("score", "word", "means", "theme", "verdict")}
            return a
        text = a["topic"] + ". " + " ".join(e["text"] for e in a["evidence"][:6])
        themes = Counter(x for x in stocks.find(text).values() if x) if stocks else Counter()
        theme = themes.most_common(1)[0][0] if themes else None
        score = min(100, round(12 + min(25, a["score"] / 3) + (20 if theme else 0) + 10 * (len(a["kinds"]) - 1)))
        a["impact"] = {"score": score, "word": word(score, LEVELS), "theme": theme, "verdict": "",
                       "means": self.effects[theme]["worse"] if theme in self.effects else "No link to supply or prices found. Watch whether outlets pick it up."}
        return a

    def stock(self, entry, found):
        """What the current stories mean for one company: wind from behind, against, or open."""
        t, total, best = entry["ticker"], 0.0, None
        for s in found:
            theme, i = s["stocks"].get(t), s["impact"]
            if theme is None:
                continue
            if theme:
                e = self.effects.get(theme, {})
                way = ((t in e.get("up", ())) - (t in e.get("down", ()))) * (i["way"] if theme == i["theme"] else direction(s["raw"]["title"]))
            else:
                way = (s["ai"] or {}).get("moves", {}).get(t) or bool(GOOD_NEWS.search(s["raw"]["title"])) - bool(BAD_NEWS.search(s["raw"]["title"]))
            weight = way * i["score"] * s["certainty"]["score"] / 10000 * (1 if not theme else 0.5)
            total += weight
            if best is None or abs(weight) > abs(best[0]):
                best = weight, s, theme
        q, m = self.quotes.get(t), self.move(t, self.now - 3600)
        entry["quote"] = {k: q[k] for k in ("price", "ts", "currency", "d1", "w1", "m1", "m6", "y1", "usual")} | {"odd": bool(q.get("odd"))} if q else None
        wind = "for" if total >= 0.08 else "against" if total <= -0.08 else "open"
        entry["impact"] = {"wind": wind, "strength": min(100, round(abs(total) * 100)), "story": best[1]["id"] if best else None,
                           "because": (best[2] or best[1]["title"]) if best and wind != "open" else "", "certainty": best[1]["certainty"]["score"] if best else None,
                           "market": "" if not m or abs(m[1]) < 1 or wind == "open" else "fits" if (m[1] > 0) == (wind == "for") else "against"}
        return entry

    def chains(self, found):
        """The themes that matter most right now: cause, typical effect, and what really happens."""
        groups = defaultdict(list)
        for s in found:
            if s["impact"]["theme"] and s["impact"]["score"] >= 25:
                groups[s["impact"]["theme"]].append(s)
        out = []
        for theme, items in groups.items():
            top = max(items, key=lambda s: s["impact"]["score"] * s["certainty"]["score"])
            i = top["impact"]
            out.append({"theme": theme, "means": self.effects[theme]["better" if i["way"] < 0 else "worse"] if theme in self.effects else i["means"], "stories": len(items),
                        "top": {"id": top["id"], "title": top["title"]}, "score": i["score"], "word": i["word"], "certainty": top["certainty"], "way": i["way"], "verdict": i["verdict"],
                        "expected": [x for x in i["expected"] if x["ticker"] in {*self.effects.get(theme, {}).get("up", ()), *self.effects.get(theme, {}).get("down", ())}][:4],
                        "passages": [{"title": p["title"], "severity": p["severity"], "change": p["data"]["change"], "value": p["value"], "normal": p["normal"], "ts": p["ts"]}
                                     for p in (self.passage.get(x) for x in self.effects.get(theme, {}).get("passages", ())) if p][:3]})
        return sorted(out, key=lambda c: -(c["score"] * (0.4 + 0.6 * c["certainty"]["score"] / 100) + 2 * min(5, c["stories"])))[:6]

    def markets(self):
        out = []
        for t, (name, unit, digits, up, down) in MARKETS.items():
            if q := self.quotes.get(t):
                big = q["d1"] is not None and q["usual"] and abs(q["d1"]) >= 1.5 * q["usual"]
                week = q["w1"] is not None and q["usual"] and abs(q["w1"]) >= 3 * q["usual"]
                way = q["d1"] if big else q["w1"] if week else 0
                out.append({"ticker": t, "name": name, "unit": unit, "digits": digits, **{k: q[k] for k in ("price", "ts", "d1", "w1", "m1", "m6", "y1", "usual")},
                            "check": q.get("check"), "odd": bool(q.get("odd")), "state": "" if q.get("odd") else "today" if big else "week" if week else "",
                            "means": "Does not agree with the official closing price, so Aheadline draws no conclusion from it." if q.get("odd") else (up if way > 0 else down) if way else "Moves as usual."})
        return out
