"""Whose work is inside Aheadline, and what it may be used for.

One register for three purposes: the page "Sources and licences", the file THIRD_PARTY.md in the package, and the switch
`web: shared`, which pauses every source that is only for private use as soon as other people look at the page.
It is a careful reading of the published terms, not legal advice.
"""

# use:  open     may be shown to others and used commercially, usually if the source is named
#       terms    allowed with conditions: see the note
#       private  only for yourself, or not for business
#       ask      no clear permission found: ask before others see it for money
USES = {"open": "Open", "terms": "With conditions", "private": "Private use only", "ask": "Ask first"}
SEEN = "2026-12-29"         # the terms marked with a star were read again on this day, the others are from the documentation of earlier versions

# type of source: (use, who, licence or terms, note, address, read again)
SOURCES = {
    "agenda": ("ask", "Forex Factory; The Space Devs", "no licence stated for the calendar; Launch Library 2 has a free tier", "For commercial use: a licensed economic calendar.", "https://www.forexfactory.com", False),
    "air_emergencies": ("private", "adsb.fi", "personal, non-commercial", "For commercial use: a contract with adsb.fi or a paid plan of another network.", "https://github.com/adsbfi/opendata", True),
    "airports_us": ("open", "FAA", "work of the US government", "", "https://nasstatus.faa.gov", False),
    "airspace": ("private", "adsb.fi", "personal, non-commercial", "As above.", "https://github.com/adsbfi/opendata", True),
    "app_ranks": ("terms", "Apple, Marketing Tools", "public feed for showing charts; names and pictures belong to their owners", "Only names and places in the list are kept. For commercial use: read Apple's terms for the feed again.", "https://rss.marketingtools.apple.com", True),
    "bluesky": ("terms", "Bluesky", "developer terms; posts belong to their authors", "Only words and counts are kept, not posts.", "https://bsky.social/about/support/tos", False),
    "bluesky_trends": ("terms", "Bluesky", "developer terms", "", "https://bsky.social/about/support/tos", False),
    "cloud_status": ("terms", "the companies themselves", "public status pages", "Facts, with a link to the page. Do not show their logos.", "", False),
    "currencies": ("open", "fawazahmed0, currency-api", "CC0", "Collected from public sources; not the official rate of a bank.", "https://github.com/fawazahmed0/exchange-api", True),
    "emsc": ("open", "EMSC", "CC BY 4.0", "", "https://www.emsc-csem.org", False),
    "eu_imports": ("open", "Eurostat, Comext", "free reuse if the source is named (CC BY 4.0)", "", "https://ec.europa.eu/eurostat/help/copyright-notice", False),
    "exploited": ("open", "CISA", "CC0", "", "https://www.cisa.gov/known-exploited-vulnerabilities-catalog", False),
    "filings": ("open", "SEC EDGAR", "work of the US government", "The SEC wants a contact in every request.", "https://www.sec.gov/os/webmaster-faq", False),
    "fleet": ("ask", "USNI News", "copyright of the US Naval Institute", "Only the sea area of a ship is taken over, with a link.", "https://news.usni.org", False),
    "flights": ("private", "adsb.fi; adsb.lol", "personal, non-commercial; routes ODbL", "As above.", "https://github.com/adsbfi/opendata", True),
    "fred": ("terms", "Federal Reserve Bank of St. Louis", "terms of FRED; some series belong to others", "For commercial use: check each series.", "https://fred.stlouisfed.org/legal/", False),
    "fuel_prices": ("open", "European Commission, through DataHub", "CC BY 4.0", "", "https://datahub.io", False),
    "gas_storage": ("terms", "GIE AGSI", "free key, name the source", "For commercial use: ask GIE.", "https://agsi.gie.eu", False),
    "gdacs": ("open", "GDACS, United Nations and European Commission", "free, name the source", "", "https://www.gdacs.org", False),
    "gdelt": ("open", "The GDELT Project", "any use, also commercial, with a citation and link", "The articles it points to belong to their publishers.", "https://www.gdeltproject.org/about.html#termsofuse", True),
    "google_trends": ("ask", "Google Trends", "terms of Google; no licence for the feed", "For commercial use: the official Trends API or a data provider.", "https://policies.google.com/terms", False),
    "home_energy": ("open", "Eurostat", "CC BY 4.0", "", "https://ec.europa.eu/eurostat/about-us/policies/copyright", False),
    "internet_outages": ("ask", "IODA, Georgia Tech", "copyright of Georgia Tech Research Corporation, no licence stated", "Public dashboard for research. For commercial use: ask.", "https://ioda.inetintel.cc.gatech.edu", True),
    "heat_spots": ("open", "NASA FIRMS", "free and open; name NASA as the source", "Hours late, and not made for decisions on the spot.", "https://firms.modaps.eosdis.nasa.gov/active_fire/", True),
    "investors": ("open", "Wikidata; SEC EDGAR", "CC0; work of the US government", "", "https://www.wikidata.org/wiki/Wikidata:Licensing", False),
    "json_api": ("terms", "your own source", "whatever its owner says", "", "", False),
    "listings": ("ask", "rreichel3/US-Stock-Symbols, from Nasdaq", "no licence stated", "Only names and symbols. For commercial use: the files of the exchanges or a provider.", "https://github.com/rreichel3/US-Stock-Symbols", False),
    "mastodon_links": ("terms", "the servers you chose", "rules of each server", "Only links and counts.", "", False),
    "military_flights": ("private", "adsb.fi", "personal, non-commercial", "As above.", "https://github.com/adsbfi/opendata", True),
    "motorways": ("terms", "Autobahn GmbH", "public interface, no licence stated", "", "https://www.autobahn.de", False),
    "ownership": ("open", "Wikidata", "CC0", "", "https://www.wikidata.org/wiki/Wikidata:Licensing", False),
    "own_regions": ("private", "Open-Meteo; air quality from Copernicus", "data CC BY 4.0, but the free interface is not for commercial use", "For commercial use: their paid plan, nothing else changes.", "https://open-meteo.com/en/terms", True),
    "polymarket": ("ask", "Polymarket", "terms of Polymarket", "Betting is not allowed everywhere; for commercial use better leave it out.", "https://polymarket.com/tos", False),
    "port_countries": ("terms", "IMF PortWatch; UN Global Platform", "special terms for IMF data: name the source, keep it accurate", "Whoever passes the data on must pass on these terms.", "https://www.imf.org/en/About/copyright-and-terms", True),
    "ports": ("terms", "IMF PortWatch; UN Global Platform", "special terms for IMF data: name the source, keep it accurate", "As above.", "https://www.imf.org/en/About/copyright-and-terms", True),
    "power_prices": ("private", "Energy-Charts, Fraunhofer ISE", "CC BY 4.0 for some countries, for others only private and internal use", "Each answer names its licence. For commercial use: only the open countries, or a contract with the exchange.", "https://api.energy-charts.info", False),
    "rail": ("terms", "SBB; iRail", "open data terms of each railway", "", "https://data.sbb.ch", False),
    "ransomware": ("private", "Ransomware.live", "commercial use only with written approval; the free interface is for personal use", "For commercial use: ask, or leave it out.", "https://www.ransomware.live/t&c", True),
    "reservoirs": ("open", "MITECO, Spain; NVE, Norway", "open government data, name the source", "", "https://www.miteco.gob.es", False),
    "rivers": ("open", "PEGELONLINE, WSV", "open data, Germany (zero 2.0)", "", "https://www.pegelonline.wsv.de", False),
    "rivers_world": ("private", "Open-Meteo; GloFAS, Copernicus", "data CC BY 4.0, but the free interface is not for commercial use", "For commercial use: their paid plan, nothing else changes.", "https://open-meteo.com/en/terms", True),
    "rss": ("terms", "the outlets you see", "copyright of each publisher", "Headline, link and name of the outlet are shown, the text stays with the publisher. For commercial use: ask the publishers, in the EU they have rights of their own in such previews.", "", False),
    "sea_passages": ("terms", "IMF PortWatch; UN Global Platform", "special terms for IMF data: name the source, keep it accurate", "As above.", "https://www.imf.org/en/About/copyright-and-terms", True),
    "ships": ("open", "Fintraffic, digitraffic.fi", "CC BY 4.0", "", "https://www.digitraffic.fi/en/terms-of-service/", False),
    "shop_demand": ("open", "Eurostat", "free reuse if the source is named (CC BY 4.0)", "", "https://ec.europa.eu/eurostat/help/copyright-notice", False),
    "space_weather": ("open", "NOAA SWPC", "work of the US government", "", "https://www.swpc.noaa.gov", False),
    "stock_prices": ("private", "Yahoo Finance", "personal use; no income from it without written permission", "For commercial use: a licensed provider of prices.", "https://legal.yahoo.com/us/en/yahoo/terms/product-atos/apiforydn/index.html", True),
    "telecom": ("ask", "IODA, Georgia Tech", "copyright of Georgia Tech Research Corporation, no licence stated", "As above.", "https://ioda.inetintel.cc.gatech.edu", True),
    "trains": ("open", "OpenOV; SNCF; Renfe; Fintraffic; kasznia.net; livetransport.eu", "CC0, ODbL and CC BY 4.0", "", "https://transport.data.gouv.fr", False),
    "travel_advice": ("open", "German Foreign Office", "open data, name the source", "", "https://www.auswaertiges-amt.de/de/open-data-schnittstelle/736118", False),
    "weather": ("private", "Open-Meteo", "data CC BY 4.0, but the free interface is not for commercial use", "For commercial use: their paid plan, nothing else changes.", "https://open-meteo.com/en/terms", True),
    "wiki_views": ("open", "Wikimedia", "CC0", "", "https://dumps.wikimedia.org/legal.html", False),
    "wikipedia": ("open", "Wikimedia", "CC BY-SA 4.0 for texts; only titles and counts are used", "", "https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use", False)}

# what comes with the package: (what, who, licence, address)
PARTS = [
    ("Outlines of countries, railways, motorways", "Natural Earth, through world-atlas", "public domain", "https://www.naturalearthdata.com"),
    ("Names of places", "GeoNames", "CC BY 4.0", "https://www.geonames.org"),
    ("Sea lanes, simplified", "newzealandpaul/Shipping-Lanes", "CC BY-SA 4.0: a changed version must be passed on under the same licence", "https://github.com/newzealandpaul/Shipping-Lanes"),
    ("Public holidays of 77 countries", "python-holidays (vacanza), with own estimates of how long factories close", "MIT", "https://github.com/vacanza/holidays"),
    ("Your own places", "the file you add, for example from Open Supply Hub. It is not part of the package", "Open Supply Hub: CC BY-SA 4.0. Risks in the file: WRI Aqueduct, Probable Futures (CC BY 4.0)", "https://opensupplyhub.org"),
    ("Undersea cables", "own schematic drawing from public landing points", "own work", ""),
    ("Airports", "OurAirports", "public domain", "https://ourairports.com/data/"),
    ("Companies", "pytickersymbols, with own additions", "MIT", "https://github.com/portfolioplus/pytickersymbols"),
    ("Who mines and makes what", "US Geological Survey, Mineral Commodity Summaries 2026; USDA", "public domain", "https://doi.org/10.5066/P1WKQ63T"),
    ("Oil, gas and coal by country", "Our World in Data", "CC BY 4.0", "https://ourworldindata.org"),
    ("Food and trade by country", "FAO; WTO", "CC BY 4.0 (FAO); single figures quoted (WTO)", "https://www.fao.org/contact-us/terms/db-terms-of-use/en/"),
    ("Shares of sea routes", "US Energy Information Administration; IEA; UNCTAD; own estimates", "public domain (EIA); single figures quoted (IEA, UNCTAD)", "https://www.eia.gov/international/analysis/special-topics/World_Oil_Transit_Chokepoints"),
    ("Past cases, owners, investors, operators", "own lists from general knowledge, renewed from the sources above", "own work", ""),
    ("Font Libre Franklin", "Impallari Type and others", "SIL Open Font License 1.1", "https://github.com/impallari/Libre-Franklin")]

# loaded only if you switch it on
MODELS = [
    ("Meaning of headlines", "multilingual-e5-small by Microsoft (intfloat), converted by Xenova", "MIT", "https://huggingface.co/intfloat/multilingual-e5-small"),
    ("Translation", "OPUS-MT, University of Helsinki, and Argos", "CC BY 4.0; MIT", "https://github.com/argosopentech/argos-translate"),
    ("Tunnel", "wireproxy, a WireGuard client", "ISC. WireGuard is a registered trademark of Jason A. Donenfeld", "https://github.com/windtf/wireproxy"),
    ("Language model", "the provider you choose, for example Anthropic", "contract between you and the provider", "")]

# name of the package: licence
SOFTWARE = {"aiohappyeyeballs": "PSF-2.0", "aiohttp": "Apache-2.0 and MIT", "aiosignal": "Apache-2.0", "attrs": "MIT", "feedparser": "BSD-2-Clause", "feedparser-sgmllib": "PSF-2.0", "frozenlist": "Apache-2.0", "idna": "BSD-3-Clause", "multidict": "Apache-2.0",
            "propcache": "Apache-2.0", "ruamel-yaml": "MIT", "typing-extensions": "PSF-2.0", "yarl": "Apache-2.0", "click": "BSD-3-Clause", "cloudpickle": "BSD-3-Clause", "colorama": "BSD-3-Clause", "ctranslate2": "MIT", "joblib": "BSD-3-Clause",
            "mock": "BSD-2-Clause", "numpy": "BSD-3-Clause and others", "pyyaml": "MIT", "regex": "Apache-2.0 and CNRI-Python", "sacremoses": "MIT", "sentencepiece": "Apache-2.0", "subword-nmt": "MIT", "tqdm": "MPL-2.0 and MIT", "flatbuffers": "Apache-2.0",
            "onnxruntime": "MIT", "packaging": "Apache-2.0 or BSD-2-Clause", "protobuf": "BSD-3-Clause"}

# Who made the program and on what terms it may be used. Shown on the page; LICENSE has the full text. It is never sent to the sites that are read: the contact there is a setting.
OWNER = {"name": "Nico Reinhold", "since": 2026, "mail": "aheadline@nr-network.com", "profile": "https://de.linkedin.com/in/nico-reinhold",
         "licence": "PolyForm Noncommercial License 1.0.0", "url": "https://polyformproject.org/licenses/noncommercial/1.0.0"}
TRADEMARKS = "Names of companies, services and products belong to their owners. Aheadline is not connected with any of them."


def private(kind):
    return SOURCES.get(kind, ("ask",))[0] == "private"


def table(cfg=None):
    """Everything for the page. With settings: which types of source are in use."""
    on = {s["type"] for s in cfg["sources"].values() if s["enabled"]} if cfg else set()
    return {"owner": OWNER, "uses": USES, "seen": SEEN, "sources": [{"type": t, "use": u, "who": who, "licence": lic, "note": note, "url": url, "read": read, "on": t in on} for t, (u, who, lic, note, url, read) in SOURCES.items()],
            "parts": [dict(zip(("what", "who", "licence", "url"), p)) for p in PARTS], "models": [dict(zip(("what", "who", "licence", "url"), p)) for p in MODELS], "software": SOFTWARE, "trademarks": TRADEMARKS}


def document():
    """THIRD_PARTY.md, made from the same register. The tests check that the file in the package is current."""
    link = lambda name, url: f"[{name}]({url})" if url else name
    row = lambda *cells: "| " + " | ".join(cells) + " |"
    out = ["# Whose work is inside Aheadline", "", f"Aheadline itself is © {OWNER['since']} {OWNER['name']} and licensed under the [{OWNER['licence']}](LICENSE). The parts below belong to others and keep their own terms.", "",
           "Made from `aheadline/licences.py`. The same list is on the page under Settings, Sources and licences. A careful reading of the published terms, not legal advice.", "",
           "## Sources of data", "", f"A star marks terms that were read again on {SEEN}.", "", row("Source", "From", "Licence or terms", "Use", "Note"), row(*["---"] * 5)]
    out += [row(f"`{t}`", link(who, url), lic + (" *" if read else ""), USES[u], note) for t, (u, who, lic, note, url, read) in SOURCES.items()]
    out += ["", "## In the package", "", "The licence texts that have to go along with these parts are in [THIRD_PARTY_LICENCES.txt](THIRD_PARTY_LICENCES.txt).", "", row("What", "From", "Licence"), row(*["---"] * 3), *[row(what, link(who, url), lic) for what, who, lic, url in PARTS]]
    out += ["", "## Loaded only if you switch it on", "", row("What", "From", "Licence"), row(*["---"] * 3), *[row(what, link(who, url), lic) for what, who, lic, url in MODELS]]
    out += ["", "## Software", "", "Installed from pypi.org in exactly the versions of the lock files. All of these licences allow commercial use; keep their texts when you pass Aheadline on.", "", row("Package", "Licence"), row("---", "---"), *[row(n, lic) for n, lic in sorted(SOFTWARE.items())]]
    return "\n".join([*out, "", TRADEMARKS, ""])
