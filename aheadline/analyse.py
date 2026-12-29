"""Reads a headline and says where it happens, what it is about and which stocks it touches.

Everything is a dictionary lookup, so it runs on a Pi without any model or internet access.
"""
import json
import re
from functools import cache
from pathlib import Path

from ruamel.yaml import YAML

DATA = Path(__file__).parent / "data"
WORD = re.compile(r"[^\W_]+")

REGIONS = {"north_america": "US and Canada", "europe": "Europe", "china": "China",
           "asia_pacific": "Asia and Pacific", "middle_east": "Middle East",
           "latin_america": "Latin America", "africa": "Africa"}


class Phrases:
    """Finds many fixed phrases in a text in one pass. The longest match wins."""

    def __init__(self):
        self.by_first: dict[str, list] = {}

    def put(self, phrase, value, fold=True):
        key = tuple(w.lower() if fold else w for w in WORD.findall(phrase))
        if key:
            self.by_first.setdefault(key[0], []).append((key, value))

    def ready(self):
        for found in self.by_first.values():
            found.sort(key=lambda kv: -len(kv[0]))
        return self

    def scan(self, words):
        i = 0
        while i < len(words):
            for key, value in self.by_first.get(words[i], ()):
                if tuple(words[i:i + len(key)]) == key:
                    yield i, len(key), value
                    i += len(key) - 1
                    break
            i += 1


# --- where ----------------------------------------------------------------------------------------

# Added to the list of GeoNames: short forms that headlines use, and British counties, which local papers name without the country.
MORE_NAMES = {"n korea": "KP", "s korea": "KR", "st moritz": "CH", "saint moritz": "CH", **dict.fromkeys(
    "essex sussex devon cornwall yorkshire lancashire cumbria dorset somerset wiltshire oxfordshire cambridgeshire leicestershire nottinghamshire derbyshire "
    "staffordshire shropshire gloucestershire warwickshire northamptonshire lincolnshire hertfordshire bedfordshire buckinghamshire worcestershire merseyside "
    "northumberland colchester chelmsford".split(), "GB")}


@cache
def places():
    p = json.loads((DATA / "places.json").read_text(encoding="utf-8"))
    p["names"] = {**{k: v for k, v in MORE_NAMES.items() if k not in p["cities"]}, **p["names"]}
    return p


def countries():
    return places()["countries"]


@cache
def _fips():
    return {c["f"]: cc for cc, c in countries().items()}


@cache
def _place_phrases():
    p, known = Phrases(), countries()
    for name, cc in places()["names"].items():
        p.put(name, (cc, 2.0, None))
    for name, cc in places()["adj"].items():
        p.put(name, (cc, 1.0, None))
    for name, cc in places()["meto"].items():
        p.put(name, (cc, 1.2, None))
    for name, (cc, lat, lon) in places()["cities"].items():
        p.put(name, (cc, 2.2, (lat, lon)))
    p.by_first = {k: [x for x in v if x[1][0] in known] for k, v in p.by_first.items()}
    return p.ready()


@cache
def place_words():
    """Single words that name a place. Stories compare the place itself, not its spelling."""
    p = places()
    return {name for part in ("names", "adj", "cities") for name in p[part] if " " not in name}


def place_parts(text):
    """The single words of places with longer names: 'hong' and 'kong' say nothing on their own."""
    words = [w.lower() for w in WORD.findall(text)]
    return {w for i, n, _ in _place_phrases().scan(words) if n > 1 for w in words[i:i + n]}


NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
COUNT_WORDS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {
    w: str(n) for n, w in enumerate("null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf".split())}


def invented(text, source, english=True):
    """What a text claims that its source does not contain: numbers, countries, and in English also names. An empty list means all is well."""
    plain = lambda n: re.sub(r"[.,](?=\d{3}\b)", "", n).replace(",", ".")
    have = {plain(n) for n in NUMBER.findall(source)} | {COUNT_WORDS[w] for w in re.findall(r"\w+", source.lower()) if w in COUNT_WORDS}
    out = [n for n in NUMBER.findall(text) if plain(n) not in have and not any(plain(n) in h for h in have if len(plain(n)) > 1)]
    known = {cc for cc, _, _ in locate(source)}
    out += [countries()[cc]["n"] for cc, s, _ in locate(text) if s >= 2 and cc not in known]
    if english:
        low = source.lower()
        for m in NAMES.finditer(text):
            begins = text[:m.start()].strip() == "" or text[:m.start()].rstrip()[-1:] in ".!?:"
            for w in m[0].split()[1 if begins else 0:]:
                w = w.strip("'’").removesuffix("'s").removesuffix("’s")
                if len(w) >= 4 and w[:1].isupper() and w.lower() not in NO_NAME and w.lower()[:5] not in low and w.lower() not in place_words() | country_words():
                    out.append(w)
    return list(dict.fromkeys(out))


PREPOSITION = {"in", "near", "off", "against", "at", "around", "into", "inside", "across", "on",
               "nach", "gegen", "bei", "vor", "aus", "auf"}
ENDINGS = ("em", "en", "er", "es", "e", "")
# Who speaks or acts is usually not where it happens: "Trump says US ...", "Israel strikes ...", "US-Militär greift Kuba an".
ACTS = set("""says said say warns warned urges urged tells told calls accuses condemns condemned vows slams rejects denies strikes struck attacks launches launched bombs hits invades
    expels imposes bans sanctions declares offers demands threatens wants plans has sees backs seeks greift warnt sagt fordert verhängt droht will plant weist kündigt""".split())
# Institutions that point to a country if a headline names no place at all.
HINTS = {"US": re.compile(r"\b(?:U\.?S\.? Senate|Senate|House (?:Republicans|Democrats|speaker)|Congress|FTC|Federal Trade Commission|FDA|DOJ|Justice Department|Homeland Security|FAA|NTSB|IRS|"
                          r"Medicaid|Medicare|GOP|National Guard|Super Bowl|Nor'?easter)\b"),
         "GB": re.compile(r"\b(?:NHS|House of Commons|House of Lords|Ofcom|Ofsted|HMRC|Scotland Yard|Labour MPs?|Tory|Tories)\b"),
         "DE": re.compile(r"\b(?:BaFin|Bundesbank|Verfassungsschutz|Bundespolizei|Autobahn|Deutsche Bahn)\b")}


def hint(text):
    """The country that institutions in a headline point to, or None. Weak, so only used when no place is named."""
    found = [cc for cc, p in HINTS.items() if p.search(text)]
    return found[0] if len(found) == 1 else None


def locate(text):
    """[(country, score, coordinates or None)], most likely scene first.

    A place name counts more than an adjective: 'US strikes Cuba' happens in Cuba.
    """
    text = EVENT.sub(lambda m: "·" * len(m[0]), text)
    raw = WORD.findall(text)
    low = [w.lower() for w in raw]
    score, point, named = {}, {}, set()
    stems = places()["stems"]
    after = [text[m.end():m.end() + 1] for m in WORD.finditer(text)]        # the character behind each word

    def add(cc, s, xy):
        score[cc] = min(score.get(cc, 0) + s, 5)
        if xy and s >= point.get(cc, (0, None))[0]:
            point[cc] = (s, xy)

    for i, n, (cc, s, xy) in _place_phrases().scan(low):
        first = raw[i]
        if not first[0].isupper() or (len(first) == 2 and n == 1 and not first.isupper()):
            continue                                        # 'turkey', 'us'
        if i and low[i - 1] in PREPOSITION and (s >= 2 or low[i] in ("us", "uk")):
            s += 1                                          # 'in Israel', but not 'in Israeli strike'
        end = i + n
        if after[end - 1] == "-" and end < len(low):
            s *= 0.15 if low[end] in ("bound", "born") else 0.5         # 'London-bound flight', 'US-backed', 'US-Militär'
        elif end < len(low) and low[end] in ACTS and s >= 2:
            s -= 0.5
        if s >= 1.4:
            named.add(cc)
        add(cc, s, xy)
    for cc in score:                                        # 'Trump' and 'US' together still say less than the name of a place
        if cc not in named:
            score[cc] = min(score[cc], 1.4)
    for w in low:
        if len(w) > 6 and "sch" in w:
            for end in ENDINGS:
                if w.endswith(end) and (cc := stems.get(w[:len(w) - len(end)] if end else w)):
                    add(cc, 1.0, None)
                    break
    return sorted(((cc, s, point.get(cc, (0, None))[1]) for cc, s in score.items() if cc in countries()),
                  key=lambda x: -x[1])


def locate_gdelt(field):
    """The location column of GDELT's knowledge graph, already geocoded by GDELT."""
    score, point = {}, {}
    for block in field.split(";"):
        p = block.split("#")
        cc = _fips().get(p[2]) if len(p) > 6 else None
        if not cc:
            continue
        shift = 1 if len(p) >= 9 else 0
        exact = p[0] not in ("1", "")                       # 1 is a whole country
        score[cc] = score.get(cc, 0) + 0.5
        if exact and cc not in point:
            try:
                point[cc] = (round(float(p[4 + shift]), 2), round(float(p[5 + shift]), 2))
            except ValueError:
                pass
    top = sorted(score.items(), key=lambda x: -x[1])[:3]
    return [(cc, min(s, 1.5), point.get(cc)) for cc, s in top]


# --- what -----------------------------------------------------------------------------------------

# Matched at the start of a word, English and German. The first list with the most hits wins.
TOPICS = {
    "cyber": ("Cyberattacks and outages", """cyber hack hacks hacker hacked hacking hackt malware ransomware phishing botnet ddos spyware trojan infostealer
        zero-day breach datenleck datenpanne datendiebstahl sicherheitslücke schwachstelle vulnerabilit backdoor cve- credential
        encryptor lockbit shinyhunters rechenzentrumsausfall seekabel it-störung it-ausfall serverausfall"""),
    "conflict": ("Conflict and security", """war krieg strike* airstrike luftangriff missile rakete drone drohne
        troop soldat soldier military militär army armee navy marine ceasefire waffenruhe hostage geisel invasion attack angriff
        angriffe bomb bombe explosi shell offensive rebel militia miliz insurgent terror hezbollah hisbollah hamas houthi huthi
        idf nato defence defense verteidigung nuclear weapon warhead coup putsch airspace frontline kampf kämpfe gefecht al-shabaab
        islamic state clash sabotage spy spion"""),
    "disaster": ("Disaster and weather", """earthquake quake erdbeben beben flood flut hochwasser überschwemm storm sturm hurricane
        hurrikan typhoon taifun cyclone tornado wildfire waldbrand bushfire landslide erdrutsch volcano vulkan eruption tsunami drought
        dürre heatwave hitzewelle avalanche lawine crash absturz abgestürzt derail entgleis collapse einsturz fire feuer brand blaze
        stampede crush massenpanik evacuat evakuier rescue rettung blackout stromausfall snow schnee nor'easter blizzard haze capsiz
        trinkwasser unwetter dead killed tote todesopfer el niño shipwreck drown"""),
    "politics": ("Politics", """election wahl vote votes voter ballot president präsident prime minister premier minister parliament parlament
        bundestag bundesrat government regierung senate senat congress kongress lawmaker abgeordnet party partei coalition koalition
        protest demonstration sanction sanktion treaty abkommen summit gipfel diplomat ambassador botschaft foreign ministry außenminist
        bill gesetz law supreme court verfassung referendum resign rücktritt impeach white house weißes haus weiße haus kremlin kreml
        g20 un security council brics eu commission eu-kommission migration asyl visa border grenze campaign wahlkampf reform"""),
    "economy": ("Economy and markets", """econom wirtschaft inflation tariff zoll zölle trade handel gdp bip interest rate zins central bank
        zentralbank federal reserve ecb ezb stock aktie shares market börse dax nasdaq dow earnings gewinn profit revenue umsatz
        merger fusion acqui übernahme takeover ipo bankrupt insolven layoff stellenabbau jobs arbeitslos unemployment oil öl gas opec
        bank investor budget haushalt debt schulden tax steuer export import factory fabrik price preis wage lohn company konzern
        strike* streik supply chain lieferkette euro dollar yuan bitcoin crypto krypto bln trillion billion milliard property"""),
    "tech": ("Technology and science", """ai ki artificial intelligence künstliche intelligenz chip semiconductor halbleiter software
        app data daten robot smartphone iphone satellite satellit rocket launch space weltraum iss
        astronaut nasa spacewalk quantum quanten scientist forscher study studie research battery batterie data center rechenzentr
        internet google openai anthropic claude chatgpt linux open source open-source"""),
    "health": ("Health", """virus outbreak ausbruch epidemic epidemie pandemic pandemie vaccine impf ebola cholera flu grippe measles masern
        hospital krankenhaus klinik disease krankheit cancer krebs who patient doctor arzt ärzte drug medikament health gesundheit
        poisoning vergiftung mpox polio surgery medicine infection infektion"""),
    "crime": ("Crime and justice", """police polizei murder mord arrest festnahme festgenommen court gericht trial prozess prison jail gefängnis
        sentenced verurteilt shooting schüsse gunfire gunman stabbing messer robbery raub fraud betrug corruption korruption prosecutor
        staatsanwalt suspect verdächtig kidnap entführ lawsuit klage charged angeklagt burglary probe ermittlung drug trafficking cartel"""),
    "culture": ("Sport and culture", """football fußball soccer match goal tor coach trainer league liga bundesliga nba nfl nhl mlb cup pokal
        olympi tennis cricket golf formula formel grand prix quarterback playoff touchdown championship meister weltmeister wm em
        tournament turnier player spieler team vs film movie kino album singer sänger rapper actor schauspiel celebrity star concert konzert
        tour festival fashion mode recipe rezept restaurant museum exhibition ausstellung book buch novel roman royal tv series serie
        netflix show horoscope horoskop lottery lotto biathlon ski handball transfer quiz christmas weihnacht new year silvester neujahr
        tradition holiday decor travel reise dog hund cat katze"""),
}
GROUPS = {"cyber": "cyber", "conflict": "conflict", "crime": "conflict", "disaster": "nature", "health": "nature",
          "politics": "power", "economy": "power", "tech": "power", "culture": "other", "other": "other"}
WHOLE = {"hack", "hacks", "breach", "trojan", "credential", "ai", "ki", "app", "who", "vs", "em", "wm", "tor", "war", "un", "tv", "cat", "law", "bill", "tour", "star",
         "team", "show", "mode", "party", "oil", "öl", "gas", "bank", "iss", "tax", "flu", "fire", "brand", "votes", "vote",
         "export", "import", "coup", "who", "dow", "nba", "hund", "holiday", "market", "data", "space", "probe", "match", "spy", "dead", "border", "shell", "gold", "ski", "bln"}


@cache
def _topic_patterns():
    out = {}
    for topic, (_, words) in TOPICS.items():
        text = " ".join(words.split())
        multi = [m for m in ("prime minister", "white house", "weißes haus", "weiße haus", "supreme court", "foreign ministry",
                             "central bank", "federal reserve", "interest rate", "supply chain", "artificial intelligence",
                             "künstliche intelligenz", "data center", "un security council", "eu commission", "grand prix",
                             "new year", "el niño", "open source", "nuclear weapon", "islamic state", "tv series",
                             "drug trafficking") if m in text]
        if topic == "cyber":
            multi = MANY
        for m in multi:
            text = text.replace(m, "")
        single = [w.rstrip("*") for w in text.split()]
        out[topic] = re.compile(r"(?<!\w)(?:" + "|".join(
            re.escape(w) + (r"(?!\w)" if w in WHOLE else "") for w in sorted({*multi, *single}, key=len, reverse=True)) + ")")
    return out


# "Outage" alone can be about electricity. Together with a service or the internet it is about computers.
MANY = ("data breach", "security breach", "data leak", "cloud outage", "internet outage", "service outage", "network outage", "aws outage", "azure outage", "cloudflare outage",
        "undersea cable", "submarine cable", "subsea cable", "data cable", "fibre cable", "fiber cable", "stolen data", "zero day", "remote code execution", "security flaw",
        "security update", "security patch", "security hole", "supply chain attack", "customer data", "in the wild", "actively exploited", "flaw exploited", "exploit code", "authentication bypass", "critical flaw")
DOWN = re.compile(r"\b(?:aws|azure|google cloud|cloudflare|github|chatgpt|claude|whatsapp|instagram|facebook|slack|zoom|outlook|spotify|playstation network)(?: (?:is|goes|went|are))? (?:down|offline)\b|"
                  r"\b(?:aws|amazon web services|azure|google cloud|gcp|microsoft 365|office 365|outlook|teams|cloudflare|github|chatgpt|openai|claude|whatsapp|instagram|facebook|slack|zoom|"
                  r"akamai|fastly|crowdstrike|starlink|telekom|vodafone|verizon|at&t|paypal|visa|mastercard|playstation|internet|network|systems?|website|servers?|netz|dienste?)\b"
                  r"(?=.*\b(?:outages?|down for|goes down|went down|is down|are down|hit by outage|disruptions?|störung(?:en)?|ausfall|ausgefallen|gestört|lahmgelegt)\b)|"
                  r"\b(?:outages?|störung|ausfall)\b(?=.*\b(?:aws|azure|google cloud|microsoft|cloudflare|github|openai|chatgpt|whatsapp|facebook|instagram|slack|zoom|internet|online|websites?|rechenzentrum|data cent(?:er|re)s?)\b)", re.I)
NO_CYBER = re.compile(r"\b(?:breach(?:es|ed)? of (?:contract|the peace|trust|duty|ceasefire|truce)|ceasefire breach\w*|power outages?|stromausfall|dam breach\w*|levee breach\w*|growth hack\w*|life ?hacks?|hacksaw|"
                      r"hackathon\w*|cyberonics|cybersquat\w*|airport security breach|security breach (?:at|shuts|closes) .{0,30}airport|exploited (?:workers|labou?r|children|women|migrants)|vulnerable (?:people|groups|communit\w+|children|women))\b", re.I)


def down(title):
    """Is this headline about a service that does not work?"""
    return bool(DOWN.search(title)) and not re.search(r"\bpower\b|\bstrom\b|\bflight", title, re.I)


def topic_of(title, summary=""):
    broken = down(title)
    title, summary = NO_CYBER.sub("", title).lower(), NO_CYBER.sub("", summary).lower()
    best, most = "other", 0
    for topic, pattern in _topic_patterns().items():
        n = 2 * len(set(pattern.findall(title))) + min(2, len(set(pattern.findall(summary))))
        if topic == "cyber":                        # a ransomware attack on a hospital is about computers, whatever else is in the headline
            n += 2 * len(set(pattern.findall(title))) + 3 * broken
        if n > most:
            best, most = topic, n
    return best


# --- which ships and planes -------------------------------------------------------------------------

@cache
def airlines():
    """{name or IATA code: ICAO code}. A flight number becomes the callsign that planes transmit."""
    out = {}
    for line in (DATA / "airlines.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            iata, icao, *names = line.split("|")
            out[iata] = icao
            out.update(dict.fromkeys(names, icao))
    return out


@cache
def _flight_patterns():
    names = "|".join(re.escape(n) for n in sorted((n for n in airlines() if len(n) > 2), key=len, reverse=True))
    codes = "|".join(n for n in airlines() if len(n) == 2)
    return (re.compile(rf"\b(?:[Ff]light|[Ff]lug)(?:\s+(?:number|no\.?|Nr\.?))?\s+({codes})\s?-?0*(\d{{1,4}})\b"),
            re.compile(rf"\b({names})(?:'s)?\s+(?:[Ff]light|[Ff]lug)\s+(?:{codes})?\s?-?0*(\d{{1,4}})\b"),
            re.compile(rf"\b({codes})-?0*(\d{{2,4}})\b"), re.compile(names),
            # "plane CX251", but not "plane A330" or "jet TU-154", which are types of aircraft
            re.compile(rf"\b(?:[Pp]lane|[Jj]et|[Aa]ircraft|[Aa]irliner|[Ff]lugzeug|[Mm]aschine)\s+(?!A\d|TU-?1|TU-?2|AN|IL)({codes})\s?-?0*(\d{{3,4}})\b"))


SHIP_NAME = r"((?:[A-Z]\.|[A-ZÄÖÜ][\w'’\-]*|\d{1,4})(?:\s+(?:of\s+the\s+|of\s+|de\s+la\s+|de\s+|van\s+|von\s+|del\s+|al\s+)?(?:[A-Z]\.|[A-ZÄÖÜ][\w'’\-]*|\d{1,4})){0,3})"
SHIP_PREFIX = re.compile(r"\b(MV|M/V|MT|M/T|MS|SS|USS|USNS|USCGC|HMS|HMCS|HMAS|INS|FGS|ITS|BRP|KRI)\s+[\"“„'‘]?" + SHIP_NAME)
SHIP_TYPE = re.compile(
    r"\b(?:[Tt]anker|[Öö]ltanker|[Cc]ontainer ?ship|[Cc]ontainerschiff|[Cc]argo (?:ship|vessel)|[Ff]reighter|[Ff]rachter|[Ff]rachtschiff|"
    r"[Bb]ulk carrier|[Bb]ulker|(?:LNG|LPG|gas) carrier|[Cc]ruise (?:ship|liner)|[Kk]reuzfahrtschiff|[Ff]erry|[Ff]ähre|[Ff]rigate|[Ff]regatte|"
    r"[Dd]estroyer|[Zz]erstörer|[Aa]ircraft carrier|[Ff]lugzeugträger|[Ii]cebreaker|[Ee]isbrecher|[Rr]esearch (?:ship|vessel)|"
    r"[Ff]orschungsschiff|[Ff]ishing (?:boat|vessel)|[Tt]rawler|[Ss]uperyacht|[Yy]acht|[Ss]ailing ship|[Vv]essel|[Ss]hip named|(?:Schiff|Frachter|Tanker|Yacht)s? namens)\s+"
    r"(?:named\s+|called\s+|namens\s+|the\s+)?([\"“„'‘]?)" + SHIP_NAME)
# Container lines put their own name first. It is only a ship if the text is about the sea and more than the company follows.
SHIP_FLEET = re.compile(r"\b((?:MSC|CMA CGM|Ever|Maersk|COSCO Shipping|COSCO|HMM|Hapag-Lloyd|Yang Ming)\s+" + SHIP_NAME[1:])
SEA = re.compile(r"\b(?:ships?|vessels?|boxship|containers?|containership|aground|sinks?|sank|sunk|sinking|canal|strait|port|harbou?r|seafarers|"
                 r"Schiff\w*|Frachter|Containerschiff|Hafen|gesunken|sinkt|Kanal|Houthis?|Huthi\w*|coast|crew)\b", re.I)
AT_SEA = re.compile(r"\b(?:ships?|vessels?|tankers?|ferr(?:y|ies)|aground|sinks?|sank|sunk|sinking|port|harbou?r|crew|captain|cruise|voyage|containers?|cargo|coast\s?guard|navy|"
                    r"Schiff\w*|Frachter|Hafen|Reederei|Kreuzfahrt\w*|gesunken|sinkt|Fähre)\b", re.I)
NOT_A_SHIP = {"shares", "shipping", "line", "lines", "group", "ceo", "says", "since", "more", "cruises", "announces", "reports", "stock", "attack", "attacks", "crew", "off", "in", "near", "hit", "hits", "sinks", "sunk", "seized", "fire", "captain", "traffic", "strike",
              "operator", "owner", "passenger", "passengers", "company", "disaster", "accident", "capsizes", "industry", "market", "rates",
              "driver", "week", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "nach", "vor", "aus", "mit",
              "am", "im", "bei", "und", "für", "der", "die", "das", "and", "from", "to", "at", "was", "is", "the", "with", "after", "carrying",
              "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"}


TROUBLE = re.compile(r"\b(?:sink(?:s|ing)?|sank|sunk(?:en)?|sinkt|gesunken|aground|adrift|collision|collides?|kollid\w*|diverted|missing|vermisst|"
                     r"emergency landing|Notlandung|Havarie\w*|evacuated)\b", re.I)
SMALL = {"with", "from", "into", "over", "after", "amid", "that", "than", "near", "this", "when", "will", "upon", "under"}   # lower case even then


def vehicles(title, summary=""):
    """{'plane|CPA251': 'Cathay Pacific 251', 'ship|EAGLE S': 'Eagle S'} for everything named in the text."""
    found = {}
    for text in (title, summary):
        code, named, loose, name, craft = _flight_patterns()
        for m in [*code.finditer(text), *craft.finditer(text), *named.finditer(text), *(loose.finditer(text) if name.search(text) else ())]:
            found.setdefault(f"plane|{airlines()[m[1]]}{m[2]}", re.sub(r"\s+(?:flight|Flug)\s+", " ", m[0].strip(), flags=re.I)
                             if len(m[1]) > 2 else f"{m[1]}{m[2]}")
        every_word_capital = not any(len(w) > 3 and w.islower() and w not in SMALL for w in WORD.findall(text))
        # "MS" is also a title, an illness and a font, so it needs a word about the sea. "HMS" and "USNS" do not.
        ships = [m[2] for m in SHIP_PREFIX.finditer(text) if m[1] not in ("MS", "MT", "SS", "INS", "ITS") or AT_SEA.search(text)]
        # 'Tanker Attacks Mount Off Iraq' is a headline in capitals, not a tanker called Attacks.
        ships += [m[2] for m in SHIP_TYPE.finditer(text) if m[1] or not every_word_capital]
        if SEA.search(text) and not every_word_capital:
            ships += [m[1] for m in SHIP_FLEET.finditer(text) if m[1].split()[2 if m[1].startswith(("CMA", "Yang")) else 1].lower() not in NOT_A_SHIP]
        for ship in ships:
            words = ship.split()
            while len(words) > 1 and words[-1].lower() in NOT_A_SHIP:
                words.pop()
            first = words[0].lower()
            if first in NOT_A_SHIP or (len(words) == 1 and (first in place_words() or len(first) < 3 or first.isdigit())):
                continue
            found.setdefault("ship|" + " ".join(words).upper().replace("’", "'"), " ".join(words))
    return found


# --- names of people and organisations ----------------------------------------------------------------

NAME_WORD = r"(?:[A-ZÄÖÜÉ][\w'’\-]*[a-zäöüßé][\w'’\-]*|[A-Z]{3,}|[A-Z]\.)"
NAMES = re.compile(rf"{NAME_WORD}(?:\s+(?:(?:of|the|al|bin|ibn|de|del|van|von|el|and)\s+)?{NAME_WORD}){{0,3}}")
GERMAN = re.compile(r"\b(?:der|die|das|und|im|den|dem|nach|mit|für|auf|von|zu|zum|zur|bei|wegen|gegen|über|ein|eine|einen|nicht|ist|sind|wird|aus|vor|am)\b|\b[a-z]*[äöüß][a-zäöüß]*\b")
NO_NAME = set("""monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december
    president prime minister ministers minister's pm ceo chief king queen prince pope king's judge general governor senator mayor police army navy court parliament government
    state states united nations european union commission western eastern northern southern north south east west new live breaking watch video photos exclusive opinion analysis
    update updates report reports world news today why how what who when where this that these here inside after before from with more most first last top big day week year christmas eve
    the a an in on at for and or but if as is are his her their its our your my no not all one two three four five six seven eight nine ten us uk eu un nato ai it tv gdp dollar euro
    muslim christian jewish catholic arab african asian latin internet covid olympics cup league
    africa asia europe america americas middle gulf republic democratic kingdom emirates island islands federation congo korea guinea balkans caribbean mediterranean pacific atlantic arctic antarctica african european asian minutes hours days percent""".split())


@cache
def country_words():
    return {w.lower() for c in countries().values() for w in re.findall(r"[^\W\d_]{3,}", c["n"])}


def proper_names(title, confirmed):
    """{key: name} of people and organisations. confirmed counts names seen in the middle of normal sentences, and learns."""
    lower = [w for w in WORD.findall(title) if len(w) > 3 and w.islower() and w not in SMALL]
    normal, out = bool(lower) and not GERMAN.search(title), {}     # in German every noun has a capital, in some headlines every word
    for m in NAMES.finditer(title):
        words = m[0].replace("’", "'").split()
        while words and words[0].lower().removesuffix("'s") in NO_NAME | {"of", "and"}:
            words.pop(0)
        words = [w.removesuffix("'s") for w in words]
        while words and words[-1].lower() in NO_NAME:
            words.pop()
        if not words or len(words[0]) < 3 and len(words) == 1 or all(w.lower() in place_words() or w.lower() in NO_NAME for w in words):
            continue
        starts = title[:m.start()].strip() == "" or title[:m.start()].rstrip()[-1:] in ":.!?–-|\"“‘'"
        name = " ".join(words).strip("'’")
        if len(words) == 1 and name.lower() in country_words():
            continue                                # Jordan and Chad are countries first
        if len(words) <= 3 and "of" not in words and (places := locate(name)) and places[0][1] >= 2:
            continue                                # Hong Kong and Tel Aviv have their own place on the map
        if len(words) == 2 and len(words[1]) >= 4 and confirmed[words[1].lower()] >= 2:
            name = words[1]                         # Volodymyr Zelenskyy and Zelenskyy are one
        key = name.lower()
        if normal and (len(words) > 1 or not starts):
            confirmed[key] += 1
        elif not confirmed[key]:
            continue
        out[key] = name
    return out


# --- which stocks ---------------------------------------------------------------------------------

BUSINESS = re.compile(r"\b(?:shares?|stocks?|CEO|earnings|profits?|revenue|quarterly|investors?|dividend|Aktien?|Konzern\w*|"
                      r"Umsatz|Quartal\w*|Börse\w*|Vorstand\w*|Gewinnwarnung)\b", re.I)
SECTOR = {"semicond": r"\b(?:chips?|processors?|foundry|Chip\w*|Prozessor\w*)\b", "oil": r"\b(?:oil|gas|LNG|refinery|Öl\w*)\b",
          "energy": r"\b(?:oil|gas|LNG|refinery|Öl\w*)\b", "financ": r"\b(?:banks?|banking|lender|takeover|loans?|mortgages?|insurer|Bank\w*|Kredit\w*|Versicher\w*)\b", "auto": r"\b(?:cars?|trucks?|EVs?|vehicles?|recall|Autos?|Autobauer)\b",
          "telecom": r"\b(?:telecom\w*|broadband|network|mobile|Mobilfunk)\b", "mining": r"\b(?:mine|mining|miner|Mine)\b"}
# Names that rarely mean anything else when written with a capital and followed by what companies do.
LIKELY = {"Oracle", "Intel", "Merck", "Ford", "Caterpillar", "Baxter", "Eaton", "Linde", "Corning", "Prudential", "Canon", "Snowflake", "Puma", "Gucci", "Hermes", "Babcock", "Eni",
          "HP", "Paramount", "Campbell's", "Shell", "Meta", "Continental", "Lucid", "Santander", "Schneider", "Vinci", "BT", "BAE", "Nio", "NIO", "Orange"}
DOES = set("""plans planning to will launches launch unveils buys buy buying sells sell cuts cut names reports report posts uses expands hires sues faces wins agrees recalls signs raises opens
    closes joins leaves offers acquires invests delays halts lays builds teams partners sets sees beats misses chairman ceo cfo executive executives engineers employees workers software stores
    sign plan report buy seek seeks agree join face offer store plant plants factory unit customers rival plant kauft verkauft streicht baut meldet senkt erhöht investiert""".split()) - {"will"}
HEARSAY = re.compile(r"(?:according to|analysts? (?:at|from|with|of)|economists? (?:at|from|of)|strategists? (?:at|from)|research(?:ers?)? (?:at|by|from)|conducted by|survey by|study by|"
                     r"polled by|estimates by|said [\w. ]{0,40} (?:of|at)|laut|Analysten von)\s+(?:the\s+)?$", re.I)      # who is only quoted is not what the story is about
PLATFORMS = {"Facebook", "Instagram", "WhatsApp", "YouTube", "LinkedIn", "Reddit", "Truth Social", "Snapchat"}
NOT_THIS = {"DTE.DE": re.compile(r"telekom (?:malaysia|austria|srbija|slovenije)|(?:türk|turk|magyar|hrvatski|makedonski) telekom", re.I),
            "AMZN": re.compile(r"rainforest|river|deforest|regenwald|indigenous|basin", re.I), "BAYN.DE": re.compile(r"Leverkusen|Bundesliga|Bayer 04|Champions League", re.I),
            "SCMN.SW": re.compile(r"Challenge|Swisscom Cup", re.I), "NDAQ": re.compile(r"Nasdaq[- ](?:composite|100|index|futures|listed|traded)|:\s?Nasdaq|Nasdaq:|\bS&P\b|\bDow\b|(?:on|the) (?:the )?Nasdaq\b", re.I)}
SPORT = re.compile(r"\b(?:tennis|golf|football|soccer|basketball|baseball|hockey|rugby|cricket|marathon|grand prix|world cup|championships?|quarter-?finals?|semi-?finals?|second round|"
                   r"first round|coach|striker|touchdown|innings|halftime|medal\w*|bundesliga|premier league|champions league|trainer|torhüter|spieltag)\b", re.I)
# Tournaments are named after countries but take place anywhere, and are often mentioned only as a title.
EVENT = re.compile(r"\b(?:French|Australian|U\.?S\.?|British|Italian|Dutch|Swiss|Swedish|Austrian|Scottish|Irish|Canadian|Japan|China) Open\b")


@cache
def companies():
    return json.loads((DATA / "companies.json").read_text(encoding="utf-8"))


class Stocks:
    """Named companies, plus stocks exposed through themes. Rebuilt when settings change."""

    def __init__(self, extra=None, themes_file=None):
        self.names, self.phrases, self.unsure = {}, Phrases(), {}
        for ticker, c in companies().items():
            self._put(ticker, c)
        for ticker, aliases in (extra or {}).items():
            aliases = [aliases] if isinstance(aliases, str) else list(aliases)
            self.names[ticker] = aliases[0]
            for alias in aliases:
                self.phrases.put(alias, (ticker, alias), fold=False)
                self.unsure.pop((ticker, alias), None)
        self.phrases.ready()
        self.themes = self.load_themes(themes_file)
        own = Path(themes_file) if themes_file else None
        builtin = parse_effects((DATA / "themes.yaml").read_text(encoding="utf-8"))
        mine = parse_effects(own.read_text(encoding="utf-8")) if own and own.exists() else {}
        self.effects = {name: mine.get(name) or builtin[name] for name in self.themes if name in mine or name in builtin}

    def _put(self, ticker, c):
        self.names[ticker] = c["n"]
        for alias in c["a"]:
            self.phrases.put(alias, (ticker, alias), fold=False)
        for alias in {*c["w"], *(PLATFORMS & set(c["a"]))}:
            sector = next((p for s, p in SECTOR.items() if s in c["s"].lower()), None)
            self.unsure[ticker, alias] = re.compile(sector, re.I) if sector else None

    def learn(self, new):
        """Companies that were listed after this version was made, see sources/listings.py."""
        new = {t: c for t, c in new.items() if t not in self.names}
        for t, c in new.items():
            companies().setdefault(t, {k: c[k] for k in "ncsaw"})
            self._put(t, c)
        if new:
            self.phrases.ready()

    def _acts(self, words, i, size, alias, hits):
        """Is this the company, judged by the words around it? 'Oracle plans', 'Ford, GM', but not 'Doug Ford says'."""
        if alias not in LIKELY or i and words[i - 1][:1].isupper() and i > 1 and words[i - 1].lower() not in ("inside", "how", "why", "as"):
            return False
        if i and i == 1 and words[0][:1].isupper() and not any(j <= 0 < j + n for j, n, _ in hits) and words[0].lower() not in ("inside", "how", "why", "as", "the", "is"):
            return False                                    # 'Harrison Ford'
        nearby = any(j != i and abs(j - i) <= size + 1 and t != alias for j, _, (t, a) in hits if (t, a) not in self.unsure)
        follow = words[i + size].lower() if i + size < len(words) else ""
        return nearby or follow in DOES or follow in ("says", "said") and alias != "Intel"          # "intel says" is about spies

    @staticmethod
    def _which(ticker, text):
        """Two companies are called Merck, and two Prudential."""
        if ticker in ("MRK", "MRK.DE"):
            return "MRK.DE" if re.search(r"Darmstadt|KGaA|\bDAX\b|\b(?:der|die|das|und)\b", text) else "MRK"
        if ticker in ("PRU", "PRU.L"):
            return "PRU.L" if re.search(r"£|\bUK\b|London|Hong Kong|\bplc\b", text, re.I) else "PRU"
        return ticker

    @staticmethod
    def load_themes(file=None):
        path = Path(file) if file and Path(file).exists() else DATA / "themes.yaml"
        return parse_themes(path.read_text(encoding="utf-8"))

    def find(self, text, context=None):
        """{ticker: reason}. The reason is '' if the company is named, else the theme. context: more text that says what this is about."""
        spans, context, found = list(WORD.finditer(text)), context or text, {}
        words = [m[0] for m in spans]
        hits = list(self.phrases.scan(words))
        for n, (i, size, (ticker, alias)) in enumerate(hits):
            if HEARSAY.search(text[:spans[i].start()]):
                continue
            if (ticker, alias) in self.unsure:
                sector = self.unsure[ticker, alias]
                if not BUSINESS.search(context) and not (sector and sector.search(context)) and not self._acts(words, i, size, alias, hits):
                    continue                                # 'Target', 'Visa', 'posted on Facebook'
            if ticker in NOT_THIS and NOT_THIS[ticker].search(context):
                continue
            found[self._which(ticker, context)] = ""
        low = text.lower()
        for theme, (patterns, tickers) in self.themes.items():
            if any(all(p.search(low) for p in group) for group in patterns):
                for t in tickers:
                    found.setdefault(t, theme)
        return found


def parse_themes(text):
    """Raises ValueError with a readable message if the file has a mistake."""
    raw = YAML(typ="safe").load(text) or {}
    if not isinstance(raw, dict):
        raise ValueError("the file must be a list of themes, each with words and stocks")
    themes = {}
    for name, t in raw.items():
        if not isinstance(t, dict) or not isinstance(t.get("words"), list) or not isinstance(t.get("stocks"), list):
            raise ValueError(f"theme '{name}' needs a list of words and a list of stocks")
        themes[str(name)] = ([[re.compile(r"(?<!\w)" + re.escape(part.strip().lower())) for part in str(w).split("+")]
                              for w in t["words"]], [str(s) for s in t["stocks"]])
    return themes


def parse_effects(text):
    """{theme: {worse, better, up, down, passages}}. Every key is optional in the file."""
    out = {}
    for name, t in (YAML(typ="safe").load(text) or {}).items():
        if "worse" in t or "up" in t or "down" in t:
            out[str(name)] = {"worse": str(t.get("worse") or "Could matter for the stocks listed."), "better": str(t.get("better") or "Could ease the situation."),
                              "up": [str(x) for x in t.get("up") or ()], "down": [str(x) for x in t.get("down") or ()],
                              "passages": [int(x) for x in t.get("passages") or ()]}
    return out
