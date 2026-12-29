"""Groups articles from many outlets into stories, so 200 headlines about one event become one entry.

Each article becomes a small set of weighted words. It joins the most similar recent story, or
starts a new one. English and German headlines meet through place names and a short dictionary.
"""
import gzip
import json
import logging
import math
import re
import time
import zlib
from collections import Counter
from pathlib import Path

from . import VERSION, analyse

SIMILAR = 0.24              # how alike an article and a story must be (0 to 1)
MERGE = 0.45                # how alike two stories must be to become one
QUIET = 30 * 3600           # a story nobody added to for this long is closed
LONELY = 6 * 3600           # GDELT articles that nobody else reports are dropped from memory
KEEP_DAYS = 14
FADE = 0.2                  # how much a headline loses per hour against a newer one
log = logging.getLogger("stories")

# Different words for the same thing, so that outlets and languages meet.
SAME = {}
for line in """
strike strikes airstrike airstrikes struck attack attacks attacked bombing bombed hits angriff angriffe luftangriff luftangriffe angegriffen attacke
kill kills killed killing dead death deaths die dies died slain tote toter tot toten getötet todesopfer sterben gestorben starb
injured hurt wounded injures verletzt verletzte
crush stampede stampedes massenpanik gedränge
concert show gig gastspiel konzert auftritt
earthquake quake tremor erdbeben beben
flood floods flooding floodwaters überschwemmung überschwemmungen hochwasser flut
fire blaze fires feuer brand brände wildfire wildfires waldbrand waldbrände
crash crashes crashed absturz abgestürzt stürzt
drone drones uav drohne drohnen
missile missiles rocket rockets rakete raketen
military army troops militär armee truppen soldaten soldiers forces
president präsident präsidentin
government regierung govt
election elections vote votes polls ballot wahl wahlen
wins win victory winner sieg gewinnt siegt
protest protests protesters demonstration demonstrations demonstrators rally proteste demonstranten demo unrest
police polizei cops
arrested arrests arrest detained festgenommen festnahme festnahmen
ban bans banned prohibit verbot verbietet verboten verbieten
transfer transfers remittance remittances geldtransfer überweisungen überweisung
money geld
tariff tariffs zoll zölle zöllen strafzölle
export exports ausfuhr exporte exportkontrolle exportkontrollen
chip chips semiconductor semiconductors halbleiter
bill law gesetz legislation
sign signs signed unterschreibt unterzeichnen unterzeichnet
cyberattack cyberattacks hack hacks hacked hackers hacker cyberangriff cyberangriffe hackerangriff
outage outages downtime störung störungen ausfall ausgefallen
vulnerability vulnerabilities flaw flaws bug schwachstelle schwachstellen sicherheitslücke sicherheitslücken
chief leader head commander boss chef anführer kommandeur befehlshaber
talks negotiations negotiate verhandlungen gespräche verhandeln
ceasefire truce waffenruhe waffenstillstand feuerpause
outbreak epidemic ausbruch epidemie
port harbour harbor hafen
ship ships vessel tanker schiff schiffe frachter
plane aircraft jet flight airliner flugzeug maschine flug
court tribunal gericht
shares stocks stock aktie aktien
nuclear atom nuklear
satellite satellites satellit satelliten
spacewalk spacewalkers weltraumspaziergang außenbordeinsatz
astronaut astronauts astronauten
""".strip().splitlines():
    first, *rest = line.split()
    SAME.update(dict.fromkeys(rest, first))

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)?")
HEDGE = re.compile(r"\b(?:reportedly|allegedly|alleged|unconfirmed|rumou?r(?:s|ed)?|sources say|said to|could|might|suspected|possibl[ey]|"
                   r"appears? to|claims(?! (?:\w+ ){0,2}(?:lives|life))|claimed|angeblich\w*|mutma(?:ß|ss)lich\w*|offenbar|unbestätigt\w*|gerücht\w*|"
                   r"könnten?|soll(?:en)?)\b|\?\s*$", re.I)
DENY = re.compile(r"\b(?:den(?:y|ies|ied)|disput(?:es|ed)|hoax|fake|false claims?|debunk\w*|dementier\w*|bestreite\w*|falschmeldung)\b", re.I)
OFFICIAL = {"Federal Reserve", "European Central Bank", "UN News", "WHO", "IAEA", "GDACS", "EMSC", "CISA", "CERT-Bund", "NCSC UK", "NINA"}
TAIL = re.compile(r"\s+[|–—\-]\s+|\s*\|\s*")


class Endings:
    """Takes the name of the outlet off a headline: 'Trump strikes Cuba | Maldon Standard'. Otherwise it looks like a person or a place."""

    def __init__(self):
        self.seen = Counter()                       # how often different headlines ended the same way

    def clean(self, title, outlet=""):
        site = re.sub(r"[^a-z0-9]", "", re.sub(r"^www\.|\.(?:com|net|org|co\.uk|co|de|info|news)\b.*$", "", outlet.lower()))
        for _ in range(3):
            cuts = list(TAIL.finditer(title))
            if not cuts:
                break
            head, tail, bar = title[:cuts[-1].start()], title[cuts[-1].end():], "|" in cuts[-1][0]
            plain, short = re.sub(r"[^a-z0-9]", "", tail.lower()), len(tail.split()) <= 8
            self.seen[plain] += 1
            if len(head) >= 15 and short and (bar or len(plain) > 3 and site and (plain in site or site in plain) or self.seen[plain] >= 4):
                title = head
            elif bar and len(title[:cuts[0].start()].split()) <= 3:         # 'LIVE | US strikes Cuba'
                title = title[cuts[0].end():]
            else:
                break
        if len(self.seen) > 20000:
            self.seen = Counter({k: n for k, n in self.seen.items() if n > 2})
        return title.strip()


VANITY = {"tv", "io", "co", "me", "ai", "fm", "cc", "ws", "la", "ly", "to", "gg", "im", "sh", "am", "st", "nu", "eu"}       # endings that say nothing about the country


def home_of(outlet, url="", home=None):
    """The country an outlet is at home in, by its feed or by the ending of its address. '' if that cannot be told: most .com sites."""
    if home:
        return home
    for address in (url.split("/")[2] if url.count("/") >= 2 else "", outlet):
        end = address.lower().rpartition(".")[2]
        cc = "GB" if end == "uk" else end.upper()
        if len(end) == 2 and end not in VANITY and cc in analyse.countries():
            return cc
    return ""


def joined(d, first):
    """When outlets joined in and where they are at home: (fresh, reached). For stories from before version 0.9 both are worked out
    from the articles per hour, so that an old story does not look new after an update."""
    if "fresh" in d:
        return Counter(d["fresh"]), d.get("reached", {})
    n, total, reached = len(d["outlets"]) + d.get("hidden", 0), sum(d["hours"].values()) or 1, {}
    for outlet in d["outlets"]:
        if cc := home_of(outlet):
            region = analyse.countries()[cc]["r"]
            reached[region] = [first, reached.get(region, [0, 0])[1] + 1]
    return Counter({h: round(n * x / total, 2) for h, x in d["hours"].items()}), reached


SKIP = re.compile(r"news bulletin|full transcript|transcript:|podcast|newsletter|crossword|horoscope|horoskop|kreuzworträtsel|"
                  r"^open: |in pictures|news briefs|morning brief|evening brief|notable deaths|all of africa today|"
                  r"liveblog|newsblog|live updates|biggest stories|key reads|\bquiz\b|^\d+/\d+/\d{4}", re.I)


def tokens(title, summary, cc):
    from .terms import STOP
    out, parts = {}, analyse.place_parts(f"{title} {summary[:240]}") if cc else ()
    for text, weight in ((summary[:240], 0.35), (title, 1.0)):
        for w in WORD.findall(text.lower()):
            w = w.split("'")[0].split("’")[0]
            w = SAME.get(w, w)
            if len(w) < 2 or w in STOP or (w.isdigit() and len(w) == 4):    # years say little
                continue
            if cc and (w in analyse.place_words() or w in parts):
                continue                            # counted once below, as the place it names
            if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
            out[w] = max(out.get(w, 0), weight * (0.6 if w.isdigit() else 1))
    for code, score, _ in cc[:3]:
        out["@" + code] = min(1.0, score / 2)       # Kuba, Cuba and Havana are one word here
    return out


class Story:
    __slots__ = ("id", "title", "url", "outlet", "first", "last", "count", "outlets", "reach", "topics", "places",
                 "spots", "stocks", "words", "hours", "event", "best", "size", "hidden", "vehicles", "versions", "doubts", "denials",
                 "official", "names", "how", "titled", "past", "fresh", "reached", "foreign")

    def __init__(self, id, ts):
        self.id, self.first, self.last, self.count = id, ts, ts, 0
        self.title = self.url = self.outlet = ""
        self.outlets, self.reach, self.event = {}, 0, None
        self.topics, self.places, self.stocks, self.words, self.hours, self.how = (Counter() for _ in range(6))
        self.vehicles = {}                          # {'ship|EAGLE S': ['Eagle S', articles]}
        # for the certainty score: different wordings, headlines that hedge or deny, official sources
        self.versions, self.doubts, self.denials, self.official = [], 0, 0, []
        self.names = {}                             # {'zelenskyy': ['Zelenskyy', articles]}
        self.spots, self.best, self.size, self.hidden = {}, -1.0, 1.0, 0
        self.fresh = Counter()                      # outlets that reported it for the first time, per hour. The increment, not the noise
        self.reached = {}                           # {region: [when the first outlet there reported it, how many outlets]}
        self.foreign = Counter()                    # {language: outlets that report it in that language, matched by meaning}
        self.titled, self.past = ts, []             # since when it has this headline, and the ones before: [[time, headline, outlet, address], ...]

    def pack(self):
        return json.dumps({
            "title": self.title, "url": self.url, "outlet": self.outlet, "count": self.count, "event": self.event,
            "outlets": dict(sorted(self.outlets.items(), key=lambda o: -o[1])[:80]), "best": self.best,
            "hidden": self.hidden + max(0, len(self.outlets) - 80),
            "topics": self.topics, "places": self.places, "spots": self.spots, "hours": self.hours,
            "stocks": self.stocks, "vehicles": self.vehicles, "versions": self.versions, "doubts": self.doubts,
            "denials": self.denials, "official": self.official, "titled": self.titled, "past": self.past, "fresh": self.fresh, "reached": self.reached, "foreign": self.foreign, "how": self.how, "names": dict(sorted(self.names.items(), key=lambda n: -n[1][1])[:12]), "words": dict(self.words.most_common(30))}, ensure_ascii=False)

    @classmethod
    def unpack(cls, row):
        s, d = cls(row["id"], row["first"]), json.loads(row["data"])
        for k in ("title", "url", "outlet", "count", "event", "outlets", "best", "spots", "hidden"):
            setattr(s, k, d[k])
        for k in ("topics", "places", "stocks", "words", "hours"):
            setattr(s, k, Counter(d[k]))
        s.vehicles, s.versions, s.official = d.get("vehicles", {}), d.get("versions", []), d.get("official", [])
        s.doubts, s.denials, s.names = d.get("doubts", 0), d.get("denials", 0), d.get("names", {})
        s.how, s.foreign = Counter(d.get("how", {})), Counter(d.get("foreign", {}))
        s.titled, s.past = d.get("titled", row["first"]), d.get("past", [])
        s.fresh, s.reached = joined(d, row["first"])
        s.last, s.reach = row["last"], row["reach"]
        return s


class Stories:
    def __init__(self, store, stocks, now=None, file=None):
        """file: where the vocabulary is kept, so that a start need not read 20,000 headlines again."""
        self.store, self.stocks, self.file = store, stocks, file and Path(file)
        now = now or time.time()
        self.active: dict[int, Story] = {}
        self.index: dict[str, set] = {}             # word -> stories that contain it
        self.df, self.docs = Counter(), 0           # how common each word is
        self.confirmed = Counter()                  # names of people and organisations we are sure of
        self.endings = Endings()
        if not self._recall() and not file:         # with a file: study() is called when nobody waits for the first page any more
            self.study()
        for row in store.load_stories(now - QUIET):
            self._activate(Story.unpack(row))
        self.touched, self.swept = set(), 0.0
        self.tally = Counter()                      # articles per topic group and country since the last save
        self.next_id = max(store.last_story_id() + 1, int(now) * 1000)

    def _recall(self):
        try:
            have = json.loads(gzip.decompress(self.file.read_bytes()))
            if have["version"] != VERSION or have["docs"] < 1:          # words may be cut differently now
                return False
            self.docs, self.df, self.confirmed, self.endings.seen = have["docs"], Counter(have["df"]), Counter(have["confirmed"]), Counter(have["endings"])
            return True
        except (OSError, AttributeError, ValueError, KeyError, TypeError, EOFError):
            return False

    def study(self):
        """Learns from the headlines in the database which words are common, once after an update. Later starts read it from the file."""
        if self.docs:
            return
        for title in self.store.recent_titles(20000):
            title = self.endings.clean(title)
            self._learn(tokens(title, "", analyse.locate(title)))
            analyse.proper_names(title, self.confirmed)
        for s in self.active.values():
            self._measure(s)
        self.remember()

    def remember(self):
        """Writes the vocabulary to the disk."""
        if not self.file or not self.docs:
            return
        data = {"version": VERSION, "docs": self.docs, "df": self.df, "confirmed": dict(self.confirmed.most_common(60000)), "endings": self.endings.seen}
        part = self.file.with_suffix(".part")
        try:
            part.touch(0o600)
            part.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False).encode(), 4))
            part.replace(self.file)
        except OSError as e:
            log.warning("the vocabulary could not be saved: %s", e)

    # --- similarity ---------------------------------------------------------------------------

    def _learn(self, words):
        self.df.update(words.keys())
        self.docs += 1

    def _idf(self, w):
        return math.log(1 + (self.docs + 200) / (1 + self.df[w]))

    def _measure(self, s):
        """Length of the story's word vector. Kept, because it is needed for every comparison."""
        s.size = math.sqrt(sum((x * self._idf(w)) ** 2 for w, x in s.words.items())) or 1

    def _activate(self, s):
        self.active[s.id] = s
        self._measure(s)
        for w in s.words:
            self.index.setdefault(w, set()).add(s.id)

    def _drop(self, s):
        del self.active[s.id]
        for w in s.words:
            ids = self.index.get(w)
            if ids:
                ids.discard(s.id)
                if not ids:
                    del self.index[w]

    @staticmethod
    def _same_scene(s, spots):
        """Local news everywhere uses the same words. What sets it apart is where it happens."""
        here = {cc for cc, score, _ in spots if score >= 2}
        most = max(s.places.values(), default=0)
        there = {cc for cc, x in s.places.items() if x >= 0.3 * most}
        if here and there and not here & there:
            return 0.2
        for cc, _, xy in spots[:1]:
            known = [k.split()[1:] for k in s.spots if k.startswith(cc + " ")]
            if xy and known and all(abs(float(a) - xy[0]) + abs(float(b) - xy[1]) > 1.5 for a, b in known):
                return 0.6
        return 1.0

    def _match(self, words, ts, event, spots, least=None, skip=None):
        """The most similar open story, if any is similar enough."""
        idf = {w: self._idf(w) for w in words}
        vec = {w: x * idf[w] for w, x in words.items()}
        norm = math.sqrt(sum(x * x for x in vec.values())) or 1
        rare = sorted((w for w in vec if not w.startswith("@")), key=lambda w: -vec[w])[:8]
        votes = Counter()
        for n, w in enumerate(rare):
            ids = self.index.get(w, ())
            if len(ids) < 400 or n < 2:             # words that are everywhere point nowhere
                votes.update(ids)
        best, top = None, least or SIMILAR
        for i, shared in votes.most_common(25):
            s = self.active[i]
            if i == skip or ts - s.last > QUIET or (event and not s.event):
                continue
            sim = sum(x * s.words[w] * idf[w] for w, x in vec.items() if w in s.words) / norm / s.size
            if shared < 2 and len(rare) > 2:
                sim *= 0.6                          # one common word is rarely the same event
            if not any(w[0] == "~" and w in s.words for w in vec):     # the same ship or flight is the same event anywhere
                sim *= self._same_scene(s, spots) if sim > top else 1
            if sim > top:
                best, top = s, sim
        return best, top

    # --- adding articles ----------------------------------------------------------------------

    def add(self, item):
        """Returns the id of the story this article belongs to, or None."""
        meta = item.meta or {}
        full = item.title or item.text
        title = self.endings.clean(full, item.outlet)
        if SKIP.search(title) or len(title) < 12:
            return None
        summary = item.text[len(item.title):] if item.title else ""
        spots = analyse.locate(title)
        how = "headline" if spots and spots[0][1] >= 1 else "text"      # where we know the place from
        if not spots or spots[0][1] < 2:            # nothing definite in the headline
            spots = self._add_up(spots, [(c, s * 0.5, xy) for c, s, xy in analyse.locate(summary)])
        if meta.get("places"):
            spots = self._add_up(spots, meta["places"])
        if not spots and meta.get("home"):
            spots, how = [(meta["home"], 0.5, None)], "outlet"          # a US outlet that names no place means the US
        elif not spots and (cc := analyse.hint(title)):
            spots, how = [(cc, 0.5, None)], "hint"
        words = tokens(title, summary, spots)
        if len(words) < 2:
            return None
        found = analyse.vehicles(title, summary)
        words |= {f"~{key}": 1.0 for key in found}
        self._learn(words)
        event = meta.get("point")                   # a quake or storm with exact coordinates
        s, sim = (self._same_event(event, item.ts) if event else None), 1.0
        if not s:
            s, sim = self._match(words, item.ts, event, spots)
            if event and s:
                s = None                            # two quakes with the same wording are two events
        if not s:
            s, sim = Story(self.next_id, item.ts), 0.0
            self.next_id += 1
            self.active[s.id] = s
        self._join(s, item, title, summary, spots, words, sim, event, meta, found, how)
        return s.id

    def adopt(self, i, item):
        """An outlet that reports this story in a language we cannot read, matched by meaning. It counts as an outlet and shows where
        in the world people hear of it. Its words, places and companies do not count: nobody here has read them."""
        s, meta = self.active.get(i), item.meta or {}
        if not s:
            return False
        outlet, weight = item.outlet or meta.get("source", ""), meta.get("weight", 1)
        s.count, s.last = s.count + 1, max(s.last, item.ts)
        hour = str(int(item.ts // 3600))
        s.hours[hour] += 1
        if outlet not in s.outlets:
            s.reach, s.outlets[outlet] = s.reach + weight, weight
            s.fresh[hour] += 1
            s.foreign[meta.get("lang") or "?"] += 1
            if cc := home_of(outlet, item.url, meta.get("home")):
                seen = s.reached.get(region := analyse.countries()[cc]["r"], [item.ts, 0])
                s.reached[region] = [min(seen[0], item.ts), seen[1] + 1]
        self.touched.add(i)
        return True

    @staticmethod
    def _add_up(a, b):
        out = {}
        for cc, score, xy in [*a, *b]:
            old = out.get(cc, (0, None))
            out[cc] = (old[0] + score, old[1] or xy)
        return sorted(((cc, s, xy) for cc, (s, xy) in out.items()), key=lambda x: -x[1])

    def _same_event(self, point, ts):
        for s in self.active.values():
            if s.event and abs(ts - s.first) < 6 * 3600 and abs(s.event[0] - point[0]) < 1.5 and abs(s.event[1] - point[1]) < 1.5:
                return s
        return None

    def _join(self, s, item, title, summary, spots, words, sim, event, meta, found, how="headline"):
        outlet, weight = item.outlet or meta.get("source", ""), meta.get("weight", 1)
        s.count += 1
        s.first, s.last = min(s.first, item.ts), max(s.last, item.ts)
        s.hours[str(int(item.ts // 3600))] += 1
        first_time = outlet not in s.outlets
        if weight > s.outlets.get(outlet, 0):
            s.reach += weight - s.outlets.get(outlet, 0)
            s.outlets[outlet] = weight
        topic = meta.get("topic") or analyse.topic_of(title, summary)
        if topic in ("other", "tech", "crime") and meta.get("lean"):        # what this outlet writes about, if the headline does not say otherwise
            topic = meta["lean"]
        if topic == "other" and found:              # shipping and aviation news, or an accident
            topic = "disaster" if analyse.TROUBLE.search(title) else "economy"
        s.topics[topic] += weight
        if analyse.GROUPS[topic] != "other" and spots and spots[0][1] >= 1:
            self.tally[analyse.GROUPS[topic], spots[0][0]] += 1
        wording = zlib.crc32(" ".join(sorted(w for w in words if w[0] not in "@~")).encode())
        if first_time:                              # an outlet that joins in is news about the news; its fifth article is not
            s.fresh[str(int(item.ts // 3600))] += 0.4 if wording in s.versions else 1
            if cc := home_of(outlet, item.url, meta.get("home")):
                seen = s.reached.get(region := analyse.countries()[cc]["r"], [item.ts, 0])
                s.reached[region] = [min(seen[0], item.ts), seen[1] + 1]
        if wording not in s.versions and len(s.versions) < 60:      # agency copy has the same words everywhere
            s.versions.append(wording)
        s.doubts += bool(HEDGE.search(title))
        s.denials += bool(DENY.search(title))
        if (outlet in OFFICIAL or event) and outlet not in s.official:
            s.official.append(outlet)
        for n, (cc, score, xy) in enumerate(spots[:4]):
            s.places[cc] += score * weight
            if xy:
                key = f"{cc} {xy[0]} {xy[1]}"
                s.spots[key] = s.spots.get(key, 0) + weight
        if spots:
            s.how[f"{spots[0][0]} {how}"] += 1
        text = f"{title}. {summary}"
        heads = self.stocks.find(title, text)
        if "" not in heads.values() and not analyse.SPORT.search(text):       # a sponsor or stadium is no news about a company. 'Colgate to cut workforce. Colgate-Palmolive said ...'
            heads |= self.stocks.find(summary[:150], text)
        for ticker, why in self.stocks.find(text).items():          # named further down is not what the story is about
            s.stocks[f"{ticker}|{why}"] += weight * (1 if why or heads.get(ticker) == "" else 0.25)
        for key, name in found.items():
            s.vehicles[key] = [name, s.vehicles.get(key, ["", 0])[1] + 1]
        found_names = [(name,) for name in found.values()]
        for key, name in analyse.proper_names(title, self.confirmed).items():
            if not self.stocks.find(name) and not any(key in v[0].lower() or v[0].lower() in key for v in found_names):   # ships and companies have their own way
                s.names[key] = [name, s.names.get(key, ["", 0])[1] + 1]
        if len(s.names) > 40:
            s.names = dict(sorted(s.names.items(), key=lambda n: -n[1][1])[:20])
        for w, x in words.items():
            s.words[w] += x
            self.index.setdefault(w, set()).add(s.id)
        if len(s.words) > 60:                       # forget words that only one article used
            for w, _ in s.words.most_common()[40:]:
                del s.words[w]
                self.index.get(w, set()).discard(s.id)
        self._measure(s)
        if event:
            s.event = list(event)
        quality = weight + sim + (0.5 if spots else 0)  # headline of a trusted outlet, close to the core
        # The headline must show where things stand now. So the old one loses weight by the hour, and a newer good one takes over.
        lead = s.best - max(0.0, item.ts - s.titled) / 3600 * FADE
        if (quality > s.best or quality > lead and sim >= 0.3 and item.ts > s.titled) and not (s.event and not event):
            if s.title and self._news(s.title, title):
                s.past = [*s.past, [int(s.titled), s.title, s.outlet, s.url]][-12:]
            s.best, s.title, s.url, s.outlet = quality, title[:220], item.url, outlet
            s.titled = max(s.titled, item.ts) if s.past or s.count > 1 else item.ts
        self.touched.add(s.id)

    @staticmethod
    def _news(old, new):
        """Does this headline say something else, or the same in other words?"""
        a, b = set(tokens(old, "", ())), set(tokens(new, "", ()))
        return len(a & b) < 0.55 * min(len(a), len(b))

    def _merge(self, s):
        """Early reports are worded differently. Once two stories have grown alike, make them one."""
        if s.event or s.count < 2:
            return None
        places = [(cc, x / s.count, None) for cc, x in s.places.most_common(3)]
        twin, _ = self._match({w: x / s.count for w, x in s.words.items()}, s.last, None, places, MERGE, s.id)
        return self._join_stories(s, twin) if twin and not twin.event else None

    def _join_stories(self, s, twin):
        big, small = (s, twin) if s.reach >= twin.reach else (twin, s)
        self._drop(small)
        twice = len(big.outlets.keys() & small.outlets.keys())      # outlets that reported both joined only once
        for hour in sorted(small.fresh, key=int, reverse=True):
            less = min(twice, small.fresh[hour])
            small.fresh[hour] -= less
            twice -= less
        for name in ("topics", "places", "stocks", "words", "hours", "how", "fresh", "foreign"):
            getattr(big, name).update(getattr(small, name))
        for region, (ts, n) in small.reached.items():
            seen = big.reached.get(region, [ts, 0])
            big.reached[region] = [min(seen[0], ts), seen[1] + n]
        for w in small.words:
            self.index.setdefault(w, set()).add(big.id)
        for key, n in small.spots.items():
            big.spots[key] = big.spots.get(key, 0) + n
        for key, (name, n) in small.vehicles.items():
            big.vehicles[key] = [name, big.vehicles.get(key, ["", 0])[1] + n]
        for key, (name, n) in small.names.items():
            big.names[key] = [name, big.names.get(key, ["", 0])[1] + n]
        big.versions = list(dict.fromkeys([*big.versions, *small.versions]))[:60]
        big.official = list(dict.fromkeys([*big.official, *small.official]))
        extra = [[int(small.titled), small.title, small.outlet, small.url]] if small.title and self._news(big.title, small.title) else []
        big.past = sorted((p for p in [*big.past, *small.past, *extra] if p[0] <= big.titled), key=lambda p: p[0])[-12:]
        big.doubts, big.denials = big.doubts + small.doubts, big.denials + small.denials
        for outlet, weight in small.outlets.items():
            big.outlets[outlet] = max(weight, big.outlets.get(outlet, 0))
        self._measure(big)
        big.reach, big.count = sum(big.outlets.values()), big.count + small.count
        big.first, big.last = min(big.first, small.first), max(big.last, small.last)
        self.store.move_story(small.id, big.id)
        self.touched.discard(small.id)
        self.touched.add(big.id)
        return big

    def unite(self, a, b):
        """Join two stories on request, if both are still open."""
        if a != b and a in self.active and b in self.active:
            self._join_stories(self.active[a], self.active[b])

    def add_vehicle(self, i, key, name):
        if i in self.active and key not in self.active[i].vehicles:
            self.active[i].vehicles[key] = [name, max(2, self.active[i].count)]
            self.touched.add(i)

    def on_story(self, now):
        """The ships and planes of the last two days, those in the biggest stories first."""
        found, stocks = {"plane": {}, "ship": {}}, Counter()
        for s in self.active.values():
            if s.reach >= 2 and now - s.last < 48 * 3600:
                for key, n in s.stocks.items():
                    ticker, theme = key.split("|", 1)
                    if n >= 0.3 * s.reach:
                        stocks[ticker] += math.log2(1 + s.reach) * (0.35 if theme else 1)
            if s.vehicles and now - s.last < 48 * 3600:
                for key in s.vehicles:
                    group = found[key.split("|")[0]]
                    group[key] = max(group.get(key, 0), s.reach)
        return {kind: sorted(group, key=group.get, reverse=True) for kind, group in found.items()} | {"stock": [t for t, _ in stocks.most_common(120)]}

    def counts(self, now):
        """How much was written per topic group and country, in blocks of 6 hours. Shows unusual attention."""
        tally, self.tally = self.tally, Counter()
        block = now // 21600 * 21600
        return [(f"news:{group}", cc, block, n) for (group, cc), n in tally.items()]

    # --- housekeeping -------------------------------------------------------------------------

    def flush(self, now):
        """Save what changed. Single GDELT articles stay in memory only until someone else joins in."""
        for i in list(self.touched):
            if i in self.active:
                self._merge(self.active[i])
        rows = []
        for i in self.touched:
            s = self.active.get(i)
            if s and s.reach >= 2:
                known, more = analyse.countries(), [n for n, _ in s.names.values()] + [v[0] for v in s.vehicles.values()]
                rows.append((s.id, s.first, s.last, s.reach, s.pack(), s.title, " ".join(
                    [known[cc]["n"] for cc, _ in s.places.most_common(3) if cc in known] + more + [w for w, _ in s.words.most_common(15) if w[0] not in "@~"])))
        self.touched.clear()
        self.store.save_stories(rows)
        if now - self.swept > 300:
            self.swept = now
            for s in list(self.active.values()):
                if now - s.last > (LONELY if s.reach < 2 else QUIET):
                    self._drop(s)
        if self.docs > 200_000:                     # let old vocabulary fade
            self.docs //= 2
            self.df = Counter({w: n // 2 for w, n in self.df.items() if n > 1})


# --- what the dashboard shows -----------------------------------------------------------------------

def pace(hours, first, now, window=24, step=0):
    """(share of the reports that still count, how alive the story is). A story that runs for days must not stand in the way of
    what happens now: old reports lose weight, by half every 8 hours when you look at one day. step: when it last got a new headline."""
    hour, half = int(now // 3600), max(5, 8 * window / 24)
    ages = {max(0, hour - int(h)): n for h, n in hours.items()}
    total = sum(ages.values()) or 1
    share = min(1.0, 1.4 * sum(n * 0.5 ** (a / half) for a, n in ages.items()) / total)
    age = max(0.0, (now - first) / 3600)
    if age < 10:
        return share, 1.15
    day = sum(n for a, n in ages.items() if a < 24) / min(24, age + 1)
    live = min(1.2, max(0.5, 0.55 + 0.45 * (sum(n for a, n in ages.items() if a < 6) / 6) / day)) if day else 0.5
    if now - step < 8 * 3600:
        live += 0.1
    elif age > 60:
        live *= 0.8                                 # days old, and nobody says anything new
    return share, round(live, 2)


def summarise(row, now, settings, ai=None, fixed=None, window=24):
    """Turn a stored story into what the page needs, with a score that reflects your priorities. fixed: what you corrected by hand.
    window: the hours the person looks at; the longer, the more slowly older reports lose weight."""
    d = json.loads(row["data"])
    if "fresh" not in d:
        d["fresh"], d["reached"] = joined(d, row["first"])
    if ai and ai.get("base", d["title"]) != d["title"]:     # the story went on since the model read it, so its words are out of date
        ai = {**ai, "title": "", "summary": "", "take": "", "old": True}
    steps = d.get("past", [])
    share, live = pace(d["hours"], row["first"], now, window, d.get("titled", 0) if steps else 0)
    known = analyse.countries()
    places = sorted(((cc, x) for cc, x in d["places"].items() if cc in known), key=lambda p: -p[1])
    main = places[0][0] if places else None
    total = sum(d["topics"].values()) or 1
    topic = max(d["topics"], key=d["topics"].get) if d["topics"] else "other"
    if topic == "other" and d["topics"]["other"] < 0.7 * total:
        topic = max((t for t in d["topics"] if t != "other"), key=d["topics"].get)
    if ai:                                          # an LLM has read the headlines and knows better
        topic = ai["topic"] or topic
        if ai["country"] and ai["country"] != main:
            main, places = ai["country"], [(ai["country"], 99.0), *((cc, x) for cc, x in places if cc != ai["country"])]
    fixed = fixed or {}
    topic = fixed.get("topic") or topic
    if "country" in fixed and fixed["country"] != main:
        main = fixed["country"] or None
        places = [(main, 99.0), *((cc, x) for cc, x in places if cc != main)] if main else []
    # Where we know the place from: how many headlines say so, and whether we know the exact spot or only the country.
    how = Counter()
    for key, n in d.get("how", {}).items():
        cc, _, origin = key.partition(" ")
        how[cc == main, origin] += n
    agree, exact = sum(n for (same, _), n in how.items() if same), False
    origin = "you" if "country" in fixed else "coordinates" if d["event"] else "model" if ai and ai["country"] == main and not agree else (
        max((o for same, o in how if same), key=lambda o: how[True, o]) if agree else "text" if main and how else "")
    if d["event"]:
        exact, (lat, lon) = True, d["event"][:2]
    else:
        spots = {k: n for k, n in d["spots"].items() if main and k.startswith(main + " ")}
        if spots and max(spots.values()) >= 0.25 * row["reach"]:
            exact, (_, lat, lon) = True, max(spots, key=spots.get).split()
        else:
            lat = lon = None                        # we know the country only, so there is no point on the map
    weights = settings["regions"]
    involved = [known[cc]["r"] for cc, x in places[:3] if x >= 0.3 * places[0][1]]
    region = max((weights.get(r, 0.5) for r in involved), default=0.5)
    age = max(0, now - row["last"]) / 3600
    hour = int(now // 3600)
    recent = sum(n for h, n in d["hours"].items() if hour - int(h) < 3)
    before = sum(n for h, n in d["hours"].items() if 3 <= hour - int(h) < 9) / 2
    stocks = {}
    for key, n in d["stocks"].items():
        ticker, why = key.split("|", 1)
        if n >= 0.3 * row["reach"] or (not why and n >= 3):
            if ticker not in stocks or stocks[ticker]:
                stocks[ticker] = why
    if ai:      # a model may take themes away, but not add companies that no headline names
        stocks = {t: why for t, why in stocks.items() if not why or t in ai["stocks"]}
    never = set(fixed.get("not", ()))
    stocks = {t: why for t, why in stocks.items() if t not in never}
    return {
        "id": row["id"], "raw": d, "ai": ai, "live": live, "steps": len(steps), "titled": d.get("titled") if steps else None, "take": ai.get("take") or None if ai else None, "watch": ai.get("watch") or None if ai and not ai.get("old") else None, "raw_title": d["title"], "title": ai["title"] or d["title"] if ai else d["title"], "summary": ai["summary"] or None if ai else None,
        "why": ai["stocks"] if ai else {}, "vehicles": {k: v[0] for k, v in d.get("vehicles", {}).items()
                                                        if (v[1] >= 2 or v[1] >= 0.15 * d["count"]) and k not in never}, "url": d["url"], "outlet": d["outlet"], "first": row["first"],
        "last": row["last"], "articles": d["count"], "outlets": len(d["outlets"]) + d["hidden"], "topic": topic,
        "group": analyse.GROUPS[topic], "country": main, "countries": [cc for n, (cc, x) in enumerate(places[:4]) if not n or x >= 0.2 * places[0][1] or (ai and x >= 2)],
        "place": {"from": origin, "agree": agree, "of": sum(how.values()), "exact": exact}, "fixed": sorted(k for k in fixed if fixed[k] or k == "country"),
        "region": known[main]["r"] if main else None, "lat": float(lat) if lat is not None else None,
        "lon": float(lon) if lon is not None else None, "event": bool(d["event"]),
        "words": list(d["words"]), "rising": recent >= 3 and recent > 1.5 * before, "stocks": stocks,
        "score": round((0.55 + 0.15 * ai["importance"] if ai else 1) * math.log2(1 + row["reach"] * share) * live ** 0.5 * region * settings["topics"].get(topic, 0.7) * 0.5 ** (age / max(8, 14 * window / 24)), 3),
    }
