"""Where every value comes from, and how far it can be trusted. One list, so that every page says the same.

measured    read from an instrument, an exchange or an official register
reported    said by news outlets, authorities or people; Aheadline did not check it itself
derived     worked out by Aheadline from measured or reported data, by fixed rules
estimated   a rule of thumb, a model or an AI; can be wrong in the single case
"""
LABELS = {"measured": "Read from an instrument, an exchange or an official register.",
          "reported": "Said by news outlets, authorities or people. Aheadline did not check it itself.",
          "derived": "Worked out by Aheadline from measured or reported data, by fixed rules.",
          "estimated": "A rule of thumb, a model or an AI. It can be wrong in the single case."}

# key: (label, who says it, what to keep in mind, hours after which it counts as old)
CATALOG = {
    # measured signals, by source
    "sea_passages": ("measured", "IMF PortWatch", "Counted from the radio signals of ships. Appears about a week late, and ships that switch their signal off are missing.", 14 * 24),
    "internet_outages": ("measured", "IODA, Georgia Tech", "Up to three independent methods. With only one of them the signal stays at the lowest level.", 12),
    "space_weather": ("measured", "NOAA Space Weather Prediction Center", "Official US scales.", 6),
    "port_countries": ("measured", "IMF PortWatch", "Calls at all ports of a country, counted from satellite data, about a week late. The usual value is the average of a year.", 14 * 24),
    "rivers_world": ("derived", "GloFAS, Copernicus, through Open-Meteo", "A river model fed with measured rain, not a gauge in the water. The usual value comes from the same weeks of twelve earlier years.", 30),
    "trains": ("measured", "The railways' open data (GTFS-RT)", "The delay that the railway itself reports for each train. Compared with the same hour of the past weeks.", 2),
    "ports": ("measured", "IMF PortWatch", "Ship calls counted from satellite data. Appears about a week late. The usual value is the average of a year.", 14 * 24),
    "airspace": ("measured", "adsb.fi", "Planes that volunteers receive within 460 km of a point. The usual value is the same time of day in the past weeks.", 3),
    "military_flights": ("measured", "adsb.fi", "Only planes that transmit their position. Many switch it off when it matters, so few planes prove nothing.", 3),
    "fleet": ("reported", "USNI News", "Weekly report. It names the sea area, not the exact place.", 14 * 24),
    "airports_us": ("reported", "FAA", "The official status page of US air traffic control.", 1),
    "own_regions": ("derived", "Open-Meteo; Copernicus", "A forecast for the middle of each of your regions. In the mountains and at the coast it can differ within a few kilometres.", 14),
    "heat_spots": ("estimated", "NASA FIRMS", "Satellites see heat, not fires: burning fields, waste and furnaces look the same. Clouds hide fires, and the satellites pass over a few times a day.", 12),
    "travel_advice": ("reported", "German Foreign Office", "What the diplomats of one country advise. Others may see it differently.", 24),
    "currencies": ("reported", "currency-api", "Mean of public sources, once a day. Not the rate of a bank.", 3 * 24),
    "eu_imports": ("reported", "Eurostat, Comext", "The count of customs, six to ten weeks late. Compared with the same month a year before.", 60 * 24),
    "shop_demand": ("reported", "Eurostat", "Official statistics, two to six weeks late, corrected later.", 60 * 24),
    "app_ranks": ("estimated", "Apple", "A place in the list of most loaded apps stands in for interest in the shop. Advertising moves it too, and Android is missing.", 24),
    "weather": ("derived", "Open-Meteo", "Weather models and eight earlier years. Storms ahead are a forecast.", 14),
    "reservoirs": ("reported", "MITECO, Spain; NVE, Norway", "Official weekly reports.", 14 * 24),
    "rivers": ("measured", "PEGELONLINE, federal waterways", "Official gauges, raw values.", 12),
    "rail": ("reported", "SBB; iRail", "What the railways announce themselves.", 2),
    "motorways": ("reported", "Autobahn GmbH", "What the motorway company announces itself.", 3),
    "ships": ("measured", "Digitraffic, Fintraffic", "Positions sent by the ships. Covers the Baltic Sea.", 3),
    "air_emergencies": ("measured", "adsb.fi", "The code comes from the aircraft itself. Most of these end harmlessly.", 6),
    "investors": ("reported", "Wikidata, and form 13F at the SEC", "Checked once a quarter. A 13F shows only American shares, 45 days after the end of a quarter, without what is sold short.", 5400),
    "telecom": ("measured", "IODA, Georgia Tech", "Seen from outside: how much of the network of an operator answers and is announced. Mobile phones behind the network are not seen, so calls can fail without a sign here.", 3),
    "cloud_status": ("reported", "Status page of the provider", "The provider says so itself. Many admit a problem late, so news can be ahead.", 2),
    "exploited": ("reported", "CISA, US cyber agency", "Official list of security holes that attackers really use.", 14 * 24),
    "ransomware": ("reported", "Ransomware.live", "Claims of criminals on their own pages. Some are old, exaggerated or false.", 24),
    "google": ("measured", "Google Trends", "Rough numbers of searches in the last hours. They show curiosity, not facts.", 24),
    "wiki": ("measured", "Wikimedia", "Readers of an article in a day. They show curiosity, not facts.", 48),
    "engine": ("derived", "Aheadline", "Counts when each outlet reports a topic for the first time and compares the pace with the day before.", 0),
    "forecast": ("estimated", "Aheadline", "How often similar topics went on like this. Every forecast is checked a day later.", 0),
    "supply": ("estimated", "US Geological Survey, Our World in Data, USDA, FAO, WTO", "Shares of countries as published; the links between materials and products are typical, not measured.", 0),
    "bluesky": ("measured", "Bluesky", "Number of posts about a topic. Shows talk, not facts.", 24),
    "mastodon": ("measured", "Mastodon", "People who shared a link in the last two days. Shows talk, not facts.", 48),
    "cables": ("estimated", "Aheadline", "Routes are schematic: real landing points, joined through the sea. The state comes from headlines.", 0),
    "markets": ("measured", "Yahoo Finance", "Exchange prices through an unofficial way, partly delayed by 15 minutes or more.", 96),
    "attention": ("derived", "Aheadline", "Counts articles and compares with the days before. Shows how much is written, not whether it is true.", 12),
    # prices of energy, by metric
    "power_spot": ("measured", "Energy-Charts, Fraunhofer ISE", "Result of the daily auction at the electricity exchange.", 48),
    "power_home": ("reported", "Eurostat; US Bureau of Labor Statistics via FRED", "Official statistics, published twice a year; the United States monthly.", 420 * 24),
    "gas_home": ("reported", "Eurostat; US Bureau of Labor Statistics via FRED", "Official statistics, published twice a year; the United States monthly.", 420 * 24),
    "gas_storage": ("reported", "AGSI, Gas Infrastructure Europe", "Reported daily by the operators of the storages.", 96),
    "petrol": ("reported", "European Commission, Oil Bulletin; EIA via FRED", "Reported weekly by the countries.", 21 * 24),
    "diesel": ("reported", "European Commission, Oil Bulletin; EIA via FRED", "Reported weekly by the countries.", 21 * 24),
    "world_live": ("measured", "Yahoo Finance", "Exchange price through an unofficial way, partly delayed.", 96),
    "world": ("measured", "FRED, St. Louis Fed", "Official series, a few days to two months late.", 80 * 24),
    # prices of stocks
    "quotes": ("measured", "Yahoo Finance", "Exchange prices through an unofficial way, partly delayed by 15 minutes or more. There is no free official source for single stocks.", 96),
    # ships and planes
    "plane": ("measured", "adsb.fi, routes from adsb.lol", "Position sent by the aircraft. Airlines reuse flight numbers daily, so it may be a later flight.", 2),
    "ship": ("measured", "Digitraffic, Fintraffic", "Position sent by the ship. Covers the Baltic Sea only.", 12),
    # what Aheadline works out
    "place": ("derived", "Aheadline", "Read from the place names in the headlines.", 0),
    "certainty": ("derived", "Aheadline", "Counts independent reports, official sources and doubts, by fixed rules. It is no probability.", 0),
    "impact": ("estimated", "Aheadline", "Rules of thumb: how many outlets, which subject, which supply or price is usually touched.", 0),
    "typical": ("estimated", "Aheadline", "What this kind of news usually does. No forecast and no recommendation.", 0),
    "talk": ("derived", "Bluesky, Wikipedia, Hacker News and others", "Shows that many people talk about something, not that it is true.", 0),
    "links": ("derived", "Aheadline", "Things that several topics share. A link is a hint, not a proof of a cause.", 0),
    "ai": ("estimated", "Language model", "Written by an AI from the headlines. Texts with numbers or names that no headline contains are thrown away.", 0)}

# Official series that show whether the unofficial prices are right: ticker: (FRED series, name, tolerated difference in percent)
CHECKS = {"^VIX": ("VIXCLS", "Cboe", 1.0), "^GSPC": ("SP500", "S&P Dow Jones", 0.3), "^TNX": ("DGS10", "US Treasury", 2.0),
          "EURUSD=X": ("DEXUSEU", "Federal Reserve", 1.2), "BTC-USD": ("CBBTCUSD", "Coinbase", 4.0)}


def public():
    return {"labels": LABELS, "catalog": {k: {"label": v[0], "from": v[1], "note": v[2], "hours": v[3]} for k, v in CATALOG.items()}}


def compare(ticker, closes, official):
    """Do our closing prices agree with the official ones of the same days? closes: {day number: price}, official: [(ts, value)]."""
    pairs = [(day, closes[day], value) for ts, value in official if value and (day := int(ts // 86400)) in closes][-5:]
    if len(pairs) < 2:
        return None
    off = sorted(abs(ours / value - 1) * 100 for _, ours, value in pairs)[len(pairs) // 2]      # the middle one, so that one odd day decides nothing
    _, who, most = CHECKS[ticker]
    return {"ok": off <= most, "off": round(off, 2), "from": who, "ts": pairs[-1][0] * 86400}
