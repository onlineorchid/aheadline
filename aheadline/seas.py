"""Sea areas: where they are, how reports call them, and which countries lie there."""
import re
from functools import cache

# name: (latitude, longitude, how reports write it, countries on its shores)
SEAS = {
    "Caribbean Sea": (17.5, -73.0, r"caribbean|karibi\w*|windward passage", "CU HT DO JM PR VE CO"), "Gulf of Mexico": (24.8, -89.5, r"gulf of (?:mexico|america)|golf von mexiko", "US MX CU"),
    "Florida Strait": (24.0, -81.0, r"florida strait\w*|straits? of florida|key west", "US CU BS"), "Mediterranean Sea": (36.0, 17.5, r"(?<!eastern )(?<!western )mediterranean|mittelmeer", "IT GR TN LY MT"),
    "Eastern Mediterranean": (33.8, 32.0, r"eastern mediterranean|östliches mittelmeer|levant", "CY LB IL SY TR EG"), "Western Mediterranean": (39.0, 4.5, r"western mediterranean|alboran", "ES FR DZ MA"),
    "Red Sea": (19.5, 38.8, r"red sea|rotes meer|roten meer", "EG SA YE SD ER"), "Gulf of Aden": (12.3, 47.5, r"gulf of aden|golf von aden|bab[ -]el[ -]mande[bs]", "YE SO DJ"),
    "Arabian Sea": (17.5, 62.5, r"arabian sea|arabisches meer|north arabian", "IR OM PK IN YE"), "Persian Gulf": (26.9, 51.6, r"(?:persian|arabian) gulf|persischer golf|persischen golf", "IR IQ KW SA BH QA AE"),
    "Gulf of Oman": (24.8, 58.6, r"gulf of oman|golf von oman|hormuz|hormus", "IR OM AE"), "Middle East": (24.0, 60.0, r"middle east|5th fleet|u\.?s\.? central command|centcom", "IR OM AE BH"), "Indian Ocean": (-4.0, 76.0, r"indian ocean|indischer ozean|diego garcia", "LK MV IN"),
    "Bay of Bengal": (14.0, 88.0, r"bay of bengal|andaman", "IN BD MM LK"), "South China Sea": (13.5, 114.0, r"south china sea|südchinesisch\w+", "CN VN PH MY BN TW"), "Philippine Sea": (20.0, 131.0, r"philippine sea|okinawa", "PH TW JP GU"),
    "Taiwan Strait": (24.5, 119.6, r"taiwan strait|straße von taiwan", "TW CN"), "East China Sea": (29.0, 125.0, r"east china sea|ostchinesisch\w+", "CN JP KR TW"), "Sea of Japan": (39.5, 134.5, r"sea of japan|east sea|japanisches meer", "JP KR KP RU"),
    "Yellow Sea": (36.0, 123.5, r"yellow sea|gelbes meer", "CN KR KP"), "Japan": (35.2, 140.6, r"\bjapan\b|yokosuka|sasebo", "JP"), "Singapore": (1.3, 104.4, r"singapore|malacca", "SG MY ID"),
    "Western Pacific": (14.0, 146.0, r"western pacific|guam|7th fleet", "GU"), "Eastern Pacific": (24.0, -122.0, r"eastern pacific|san diego|southern california|3rd fleet", "US MX"), "Pacific Ocean": (22.0, -160.0, r"pacific(?: ocean)?|hawaii|pearl harbor|pazifik", "US"),
    "South Pacific": (-22.0, 160.0, r"south pacific|coral sea|australia|südpazifik", "AU NZ FJ"), "Western Atlantic": (34.0, -73.5, r"western atlantic|east coast|norfolk|virginia|mayport", "US"), "Eastern Atlantic": (42.0, -14.0, r"eastern atlantic|rota|ostatlantik", "ES PT"),
    "Atlantic Ocean": (33.0, -42.0, r"atlantic|atlantik", "US PT"), "North Atlantic": (57.0, -28.0, r"north atlantic|nordatlantik|giuk", "IS GB IE GL"), "Norwegian Sea": (67.0, 5.0, r"norwegian sea|norwegen", "NO IS"), "Barents Sea": (73.0, 36.0, r"barents\w*", "NO RU"),
    "North Sea": (56.0, 3.5, r"north sea|nordsee|english channel|ärmelkanal", "GB NL DE DK NO BE FR"), "Baltic Sea": (57.0, 19.5, r"baltic|ostsee|gulf of finland", "DE PL SE FI EE LV LT DK RU"), "Black Sea": (43.6, 33.5, r"black sea|schwarzes meer|schwarzen meer", "UA RU TR RO BG GE"),
    "Adriatic Sea": (42.6, 16.6, r"adriatic|adria\b|split, croatia", "IT HR AL ME"), "Aegean Sea": (37.8, 25.2, r"aegean|ägäis|souda bay", "GR TR"), "Arctic Ocean": (77.0, 0.0, r"arctic|arktis", "NO RU GL"), "Gulf of Guinea": (2.5, 4.0, r"gulf of guinea|west africa", "NG GH BJ TG"),
    "Strait of Gibraltar": (36.0, -6.2, r"gibraltar", "ES MA GI")}


@cache
def _patterns():
    # Longer names first, so that "Eastern Mediterranean" is not read as "Mediterranean".
    return [(name, re.compile(rf"\b(?:{words})", re.I)) for name, (_, _, words, _) in sorted(SEAS.items(), key=lambda s: ("ocean" in s[0].lower(), s[0] in ("Japan", "Middle East"), -len(s[0])))]


def find(text):
    """The first sea area that a text names, as (name, latitude, longitude), or None."""
    return next(((name, *SEAS[name][:2]) for name, p in _patterns() if p.search(text or "")), None)


def shores(name):
    return SEAS[name][3].split() if name in SEAS else []


def beside(cc):
    """The sea areas a country lies at."""
    return [name for name in SEAS if cc in shores(name)]
