"""What people look for and talk about: Google searches, Bluesky and Mastodon, matched with the stories.

It shows what occupies people, not what is true. So it never raises the certainty of a story.
"""
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict

from . import analyse, stories

FROM = {"google_trends": "google", "bluesky_trends": "bluesky", "mastodon_links": "mastodon", "wiki_views": "wiki"}
# People online in millions, rounded. 2,000 searches are a lot in Singapore and nothing in India.
ONLINE = {"US": 310, "GB": 65, "DE": 78, "FR": 58, "IT": 51, "ES": 45, "NL": 17, "PL": 34, "AT": 8.4, "CH": 8.5, "IE": 5, "CA": 36, "AU": 25, "IN": 900, "JP": 105, "KR": 50, "TW": 21, "SG": 5.6, "BR": 185, "MX": 105, "TR": 74, "UA": 30,
          "IL": 8.5, "ZA": 45, "NG": 100, "ID": 210, "VN": 78, "TH": 63, "PH": 85, "MY": 33, "HK": 7, "AR": 41, "CO": 39, "CL": 18, "PE": 25, "EG": 82, "SA": 34, "KE": 23, "SE": 10, "PT": 8.8, "GR": 8.7, "RO": 17, "CZ": 9.3, "HU": 8.7, "NZ": 4.9}
# Words that people type every day: where they want to go on the web, and what they always want to know.
EVERYDAY = set("""news nachrichten noticias nouvelles notizie heute today hoje oggi hoy live breaking latest aktuell war krieg guerra guerre map karte flag population time zeit visa hotel hotels flight flights flüge airport currency exchange rate
 dollar euro pound yen rupee gold silver silber price preis prices stock stocks market markets aktie aktien aktienkurs börse bitcoin crypto youtube facebook google instagram whatsapp gmail amazon netflix tiktok twitter chatgpt gemini claude maps temu shein ebay ikea lidl aldi paypal
 the a an of in and und der die das le la el los de du il lo top best new neu neue near me what who is was wer how wie when wann why warum 2024 2025 2026 2027 president präsident government regierung election wahl police polizei bank school schule holiday holidays ferien feiertag feiertage""".split())
LIGHT = {"sports", "entertainment", "culture", "games", "gaming", "pop-culture", "music", "tv", "celebrity"}
# Searches that come back every day or every year and say nothing about the news.
ROUTINE = re.compile(r"\b(?:tv[- ]?(?:programm|guide|schedule|listings?)|fernsehprogramm|wetter\w*|weather|horoscope|horoskop|lott(?:o|ery)|powerball|mega millions|euromillion\w*|wordle|connections hint|crossword|"
                     r"spielplan|standings|tabelle|live ?stream|line-?ups?|score|spielstand|highlights|trailer|staffel|season \d|episode|box office|streaming|öffnungszeiten|opening (?:hours|times)|happy new year|"
                     r"frohes|silvester|new year'?s eve|feuerwerk|fireworks|christmas|weihnacht\w*|sunrise|sunset|full moon|vollmond|translate|calculator|vs\.?|versus|bowl|nfl|nba|premier league|bundesliga|"
                     r"champions league|la liga|serie a|cricket|ipl|ufc|wwe|grand prix|quarterback|touchdown|coach|striker)\b", re.I)


# People search for these when something happens to them. That is often minutes after it began and long before a report.
TROUBLE = {name: re.compile(words, re.I) for name, words in {
    "Power cut": r"stromausfall|blackout|power (?:cut|outage)|apag[oó]n|corte de (?:luz|energia)|sin luz|panne (?:de courant|d.[ée]lectricit[ée])|coupure (?:de courant|d.[ée]lectricit[ée])|black ?out|stroomstoring|(?:awaria|brak) pr[ąa]du|elektrik kesintisi|falta de energia|停電|정전",
    "Service down": r"\b(?:störung|down\b(?! ?(?:town|load|under|syndrome|the))|outage|ausfall|gestört|ca[ií]d[oa]\b|se cay[óo]|en panne|offline|storing\b|awaria|not working|fora do ar|caiu\b|çöktü)|障害|장애",
    "Water": r"\bwater (?:main|outage|cut|shortage|crisis)|boil water|trinkwasser|wasserrohrbruch|abkochgebot|coupure d.eau|corte de [aá]gua|su kesintisi|断水",
    "Money and bankruptcy": r"bank ?run|insolven\w*|bankrupt\w*|\bpleite|konkurs|quiebra|faillite|fallimento|fal[êe]ncia|zahlungsunfähig\w*|chapter 11|layoffs?|stellenabbau|liquidation|store closing|filialschließ\w*",
    "Fuel and shortages": r"spritpreis\w*|benzinpreis\w*|fuel (?:price|shortage)|gas (?:price|shortage)|prix (?:de l.)?essence|panic buying|hamsterk\w+|\bshortage|lieferengpass|p[ée]nurie|escasez|desabastecimiento",
    "Strike": r"\b(?:warn)?streik\w*|\bstrike\b(?! ?(?:out|zone|force))|gr[èe]ve\b|sciopero|\bhuelga|\bstaking\b|strajk|\bgrev\b",
    "Recall": r"\brecall\w*|rückruf\w*|rappel (?:de )?(?:produit|conso)|richiamo|warnung vor",
    "Danger": r"evacuat\w+|evakuier\w*|\bexplosion|explosi[óo]n|esplosione|mass shooting|active shooter|\bschüsse|amok\w*|bombenfund|\bsirene|earthquake|erdbeben|terremoto|\bsismo|temblor|s[ée]isme|deprem|地震|tsunami|unwetter|tornado|hurricane|flash flood|flood warning|hochwasser|inundaci\w+|alluvione|vigilance rouge|allerta (?:meteo|rossa)|alerta roja|air ?raid|curfew|martial law",
    "Health": r"\boutbreak|measles|masern|norovirus|salmonell\w*|listeri\w*|vogelgrippe|bird flu|cholera|\bmpox"}.items()}


def trouble(text):
    return next((name for name, p in TROUBLE.items() if p.search(text)), "")


def load(db, since):
    return [{**json.loads(r["data"]), "first": r["first"], "ts": r["ts"], "source": r["source"], "key": r["key"]} for r in db.execute(
        f"SELECT * FROM notes WHERE source IN ({','.join('?' * len(FROM))}) AND ts>=? ORDER BY ts DESC LIMIT 4000", (*FROM, since))]


def habits(db, now):
    """{(country, search): on how many of the last three weeks' days it was on the list}, without the last two days."""
    day = int(now // 86400)
    try:
        return {(p, t): n for p, t, n in db.execute("SELECT place, term, COUNT(*) FROM searched WHERE day>=? AND day<? GROUP BY place, term HAVING COUNT(*)>=3", (day - 22, day - 1))}
    except sqlite3.OperationalError:
        return {}


def general(term, index, n):
    """Is this a word that says nothing by itself? "china", "trump" or "news today" are searched everywhere, every day."""
    words = [w for w in re.findall(r"[^\W_]+", term.lower())]
    if not words or trouble(term):
        return False
    places, parts = analyse.place_words(), analyse.place_parts(term)
    common = lambda w: w in EVERYDAY or w in places or w in parts or len(index.get(stories.SAME.get(w, w), ())) > max(6, 0.04 * n)
    return all(common(w) or len(w) < 2 for w in words) or term.lower() in places


def _match(words, index, idf, by_id):
    """The story these words are about, if enough of them agree."""
    votes, shared = defaultdict(float), defaultdict(list)
    for w in words:
        for i in index.get(w, ()):
            votes[i] += idf(w) * words[w]
            shared[i].append(w)
    total = sum(idf(w) * x for w, x in words.items()) or 1
    best = max(votes, key=votes.get, default=None)
    if best is None:
        return None
    solid = [w for w in shared[best] if w[0] not in "@~"]
    enough = votes[best] / total >= 0.3 and (len(solid) >= 3 or len(solid) >= 2 and any(len(index[w]) <= 6 for w in solid) or len(solid) == 1 and len(solid[0]) > 4 and len(index[solid[0]]) <= 3 and len(shared[best]) > 1)
    return best if enough else None


def build(rows, shown, urls, stocks, names, looks=(), often=None):
    """[{terms, story, from, n, places, topic, quiet, ...}], what matters most first. urls: {address: story id} of articles we have."""
    index = defaultdict(set)
    for s in shown:
        for w in s["words"]:
            index[w].add(s["id"])
    by_id, n = {s["id"]: s for s in shown}, max(20, len(shown))
    idf = lambda w: math.log(1 + n / (1 + len(index.get(w, ()))))
    groups, sizes, often = {}, defaultdict(list), often or {}
    for r in rows:
        if r.get("geo") and r["n"] and r["source"] != "wiki_views":
            sizes[r["geo"]].append(r["n"])
    # Thousands of articles gain readers every day, most of them films, footballers and birthdays. Only names that the news use, or that several languages look up, are worth a closer look.
    seen_in = defaultdict(set)
    for r in rows:
        if r["source"] == "wiki_views":
            seen_in[r["term"].lower()].add(r.get("lang"))
    rows = [r for r in rows if r["source"] != "wiki_views" or len(seen_in[r["term"].lower()]) >= 4 or any(len(w) > 3 and w in index for w in re.findall(r"[^\W_]+", (r.get("text") or r["term"]).lower()))]
    normal = {cc: sorted(v)[len(v) // 2] for cc, v in sizes.items() if len(v) >= 8}      # what a usual entry of this country's list has
    for r in rows:
        text = r.get("text") or ". ".join([r["term"], *r.get("heads", [])])
        spots = analyse.locate(text)
        words = stories.tokens(text, "", spots)
        i = urls.get(r.get("url")) or _match(words, index, idf, by_id)
        i = i if i in by_id else None
        english = (text.split(". ")[0] if r.get("original") else r["term"])[:90]
        # A word like "china" gets its meaning from the headlines beside it. If they are not about one thing, it means nothing.
        vague = r["source"] != "mastodon_links" and (general(r["term"], index, n) or general(english, index, n))
        if vague and i and sum(bool(set(w for w in stories.tokens(h, "", ()) if w[0] not in "@~" and w not in stories.tokens(r["term"], "", ())) & set(by_id[i]["words"])) for h in r.get("heads", [])) < max(1, 0.6 * len(r.get("heads", []))):
            i = None
        key = f"story {i}" if i else r["term"].lower()
        g = groups.setdefault(key, {"terms": [], "story": i, "n": Counter(), "places": Counter(), "heads": [], "first": r["ts"], "ts": r["ts"], "url": r.get("url") or "", "light": 0, "rows": 0, "texts": [], "topics": Counter(), "spots": Counter(), "since": {}, "trouble": "", "times": 0.0, "share": 0.0, "vague": [], "often": [], "wiki": None, "langs": set()})
        term = r["term"] if len(r["term"]) <= 90 else r["term"][:89] + "…"
        plain = english
        g["vague"].append(vague)
        g["often"].append(often.get((r.get("geo"), r["term"].lower()), 0))
        if term.lower() not in (t["term"].lower() for t in g["terms"]) and len(g["terms"]) < 6:
            g["terms"].append({"term": term, "from": FROM[r["source"]], "english": plain if r.get("original") and plain.lower() != term.lower() else ""})
        kind = FROM[r["source"]]
        if kind == "wiki":                          # readers per language, not per country
            g["langs"].add(r.get("lang"))
            if not g["wiki"] or r["n"] * r.get("times", 1) > g["wiki"]["n"] * g["wiki"]["times"]:
                g["wiki"] = {"title": plain, "n": r["n"], "times": r.get("times", 1), "lang": r.get("lang"), "url": r.get("url")}
            r = {**r, "geo": None}
        g["n"][kind] = max(g["n"][kind], r["n"]) if kind != "google" else g["n"][kind] + r["n"]
        if r.get("geo"):
            g["places"][r["geo"]] += r["n"]
            g["since"][r["geo"]] = min(g["since"].get(r["geo"], 9e12), r.get("since") or r["first"])
            g["times"] = max(g["times"], r["n"] / normal[r["geo"]] if normal.get(r["geo"]) else 0)
            g["share"] = max(g["share"], r["n"] / ONLINE.get(r["geo"], 60) / 10)
        # The search itself must be about it, or two headlines beside it: "down" in one headline is not an outage.
        g["trouble"] = g["trouble"] or trouble(r["term"]) or next((t for t in {trouble(h) for h in r.get("heads", [])} - {"", "Service down"} if sum(trouble(h) == t for h in r["heads"]) >= 2), "")
        g["heads"] += [h for h in r.get("heads", []) if h not in g["heads"]][:3]
        g["first"], g["ts"], g["rows"] = min(g["first"], r.get("since") or r["first"]), max(g["ts"], r["ts"]), g["rows"] + 1
        g["texts"].append(text)
        g["light"] += (r.get("category") or "").lower() in LIGHT or bool(ROUTINE.search(r["term"])) or bool(analyse.SPORT.search(text))
        g["topics"][analyse.topic_of(r["term"], text)] += 1
        for cc, score, _ in spots[:2]:
            g["spots"][cc] += score
    out = []
    for key, g in groups.items():
        s, text = by_id.get(g["story"]), " ".join(g["texts"])[:1500]
        vague, habit = all(g["vague"]), min(g["often"], default=0)
        topic = s["topic"] if s else g["topics"].most_common(1)[0][0]
        found = stocks.find(text) if stocks else {}
        named = [t for t, why in found.items() if not why][:4] if not g["light"] else []
        weight = g["n"]["google"] + 20 * g["n"]["bluesky"] + 60 * g["n"]["mastodon"] + (g["n"]["wiki"] // 10 if g["wiki"] else 0)
        score = 12 * math.log10(1 + weight) + 6 * (len(g["places"]) - 1 if g["places"] else 0) + 6 * (len(g["n"]) - 1) + (0.5 * s["impact"]["score"] if s else 0) + (8 if named else 0) + (min(10, 2 * math.log2(max(1, g["wiki"]["times"]))) if g["wiki"] else 0) + min(10, 3 * math.log2(1 + g["share"] / 10)) - (12 if vague else 0) - 2 * min(8, habit)
        quiet = ""
        views = [name for name, look in looks if any(p.search(text.lower()) for _, p in look.words) or set(named) & look.stocks]
        score += (14 if g["trouble"] else 0) + 6 * bool(views) + min(12, 3 * math.log2(max(1, g["times"])))
        few = g["n"]["google"] and g["share"] < 12 and g["times"] < 2 and len(g["places"]) < 2 and len(g["n"]) < 2
        if vague and not s:
            quiet = "Too general: searched everywhere, every day"
        elif habit >= 5 and not g["trouble"] and g["times"] < 3:
            quiet = f"On this list on {habit} of the last 21 days"
        elif list(g["n"]) == ["wiki"] and not s and len(g["langs"]) < 4:
            quiet = "Read more on Wikipedia, but no link to the news found"
        elif few and not g["trouble"] and not views and not named:
            quiet = "Too few searches for a country of this size"
        elif s and s["group"] != "other" and not s.get("quiet"):
            pass
        elif (g["trouble"] or views) and not bool(analyse.SPORT.search(text)) and topic != "culture":
            pass
        elif g["light"] or topic == "culture" or s and s["group"] == "other":
            quiet = "Sport, entertainment or everyday life"
        elif topic == "other" and not named and len(g["places"]) < 3 and len(g["langs"]) < 4:
            quiet = "No link to the news found"
        elif not s and topic in ("crime", "health", "disaster", "politics") and len(g["places"]) < 2 and weight < 20000 and not named:
            quiet = "Local, and no story about it"
        out.append({"id": key, "terms": g["terms"], "story": g["story"], "title": s["title"] if s else "", "from": {k: g["n"][k] for k in ("google", "bluesky", "mastodon", "wiki") if g["n"][k]}, "wiki": g["wiki"], "langs": len(g["langs"]), "vague": vague, "share": round(g["share"], 1), "places": [cc for cc, _ in g["places"].most_common(8)],
                    "about": [cc for cc, x in g["spots"].most_common(2) if x >= 1], "topic": topic, "group": analyse.GROUPS[topic], "stocks": named, "names": [names.get(t, t) for t in named], "first": g["first"], "ts": g["ts"], "url": g["url"] if str(g["url"]).startswith("http") else "",
                    "heads": g["heads"][:3], "score": round(score, 1), "quiet": quiet, "trouble": "" if quiet else g["trouble"], "views": views, "times": round(g["times"], 1),
                    "spread": sorted(([cc, ts] for cc, ts in g["since"].items()), key=lambda x: x[1])[:8]})
    return sorted(out, key=lambda x: (bool(x["quiet"]), -x["score"]))[:160]
