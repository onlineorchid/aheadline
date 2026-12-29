"""Stand-ins for the price, position and language model services, in the formats of the real ones."""
import asyncio
import json
import re
import datetime
import itertools
import math
import time
from datetime import date, timedelta

from aiohttp import web

NOW = int(time.time())


# --- energy ---------------------------------------------------------------------------------------

async def power(request):
    zone, day, end = request.query["bzn"], date.fromisoformat(request.query["start"]), date.fromisoformat(request.query["end"])
    if zone == "CZ":
        raise web.HTTPTooManyRequests()
    base = 40 + sum(map(ord, zone)) % 90
    rows = []
    while day <= end:
        rows += [{"timestamp": f"{day}T{h:02}:00:00+01:00", "values": {"4169": base + h - 12 + day.day % 5}} for h in range(24)]
        day += timedelta(1)
    return web.json_response({"license_info": "CC BY 4.0", "unit": "EUR / MWh", "data": rows})


async def eurostat(request):
    geos, times = ["EU27_2020", "DE", "EL", "SE", "FR", "UK"], ["2025-S1", "2025-S2", "2026-S1"]
    value = {str(g * 3 + t): 0.1 + g / 50 + t / 100 for g in range(6) for t in range(3) if geos[g] != "UK"}
    value["15"] = 0.0                               # the UK no longer reports
    one = lambda x: {"category": {"index": {x: 0}}}
    return web.json_response({"id": ["freq", "nrg_cons", "geo", "time"], "size": [1, 1, 6, 3], "value": value, "dimension": {
        "freq": one("S"), "nrg_cons": one(request.query["nrg_cons"]), "geo": {"category": {"index": {g: i for i, g in enumerate(geos)}}},
        "time": {"category": {"index": {t: i for i, t in enumerate(times)}}}}})


async def fuel(request):
    out = ["date,country_code,country,petrol_with_tax,diesel_with_tax,petrol_without_tax", "2020-01-06,UK,United Kingdom,1.5,1.6,0.5"]
    for week in range(12):
        day = date.today() - timedelta(7 * week + 3)
        out += [f"{day},{cc},{cc},{p + (12 - week) / 100:.3f},{p - .1:.3f},0.7" for cc, p in (("DE", 1.75), ("NL", 2.01), ("PL", 1.38), ("EU", 1.7))]
    return web.Response(text="\n".join(out), content_type="text/csv")


async def fred(request):
    code = request.query["id"]
    if code == "GASDESW":
        raise web.HTTPForbidden()
    start = {"DEXUSEU": 1.17, "DCOILBRENTEU": 62, "DCOILWTICO": 58, "DHHNGSP": 3.9, "PNGASEUUSDM": 9.4, "PNGASJPUSDM": 10.8,
             "GASREGW": 2.95, "APU000072610": 0.19, "APU000072620": 1.6}.get(code)
    if start is None:                               # official closing prices: they agree with /chart, except those of Bitcoin
        t = {"VIXCLS": "^VIX", "SP500": "^GSPC", "DGS10": "^TNX", "CBBTCUSD": "BTC-USD"}[code]
        rows = [f"{date.fromordinal(719163 + d)},{c * (1.1 if code == 'CBBTCUSD' else 1):.4f}" for d, c in closes(t, 390)[:-1]]
        return web.Response(text="observation_date," + code + "\n" + "\n".join(rows))
    step = 30 if code.startswith(("PN", "APU")) else 7 if code == "GASREGW" else 1
    rows = [f"{date.today() - timedelta(n)},{'.' if n == 5 else start * (1 + n % 60 / 600):}" for n in range(390, 2, -step)]
    return web.Response(text="observation_date," + code + "\n" + "\n".join(rows))


# --- planes and ships -----------------------------------------------------------------------------

async def plane_route(request):
    if request.match_info["f"] == "SWR8.json":
        return web.json_response({"callsign": "SWR8", "_airports": [{"iata": "ZRH", "icao": "LSZH", "location": "Zurich", "lat": 47.46, "lon": 8.55}, {"iata": "ORD", "icao": "KORD", "location": "Chicago", "lat": 41.98, "lon": -87.9}]})
    if request.match_info["f"] != "CPA251.json":
        raise web.HTTPNotFound()
    return web.json_response({"callsign": "CPA251", "_airport_codes_iata": "HKG-LHR", "_airports": [
        {"iata": "HKG", "icao": "VHHH", "name": "Chek Lap Kok", "location": "Hong Kong", "lat": 22.308901, "lon": 113.915001},
        {"iata": "LHR", "icao": "EGLL", "name": "Heathrow", "location": "London", "lat": 51.4706, "lon": -0.461941}]})


async def vessels(request):
    ship = {"name": "EAGLE S", "mmsi": 518998865, "imo": 9329760, "destination": "PORT SAID ", "shipType": 80, "timestamp": NOW * 1000}
    return web.json_response([ship, {"name": None, "mmsi": 1}, {"name": "FINNSTAR", "mmsi": 2}])


async def locations(request):
    return web.json_response({"type": "FeatureCollection", "features": [{"mmsi": 518998865, "type": "Feature", "geometry": {
        "type": "Point", "coordinates": [25.6, 59.9]}, "properties": {"sog": 11.3, "cog": 254.0, "timestampExternal": NOW * 1000 - 60000}}]})


# --- stocks and measured signals ------------------------------------------------------------------

PRICES = {"SAP.DE": (231.0, "EUR", 3600), "BP.L": (512.4, "GBp", 0), "LYC.AX": (12.1, "AUD", 39600), "BZ=F": (66.0, "USD", -18000), "TTF=F": (31.2, "EUR", 3600),
          "EURUSD=X": (1.17, "USD", 0), "^VIX": (24.0, "USD", -21600), "XOM": (118.0, "USD", -18000), "LHA.DE": (7.4, "EUR", 3600)}


def closes(t, back):
    """[(day number, closing price)], the last one is the price right now."""
    price, _, zone = PRICES.get(t, (100 + sum(map(ord, t)) % 50, "USD", -18000))
    jump = {"BZ=F": 1.06, "^VIX": 1.3, "LHA.DE": 0.95, "XOM": 1.03}.get(t, 1.004)          # today against yesterday
    today = (NOW + zone) // 86400
    return [(d, round(price / jump * (1 - (today - d) / 1000) * (1 + (d % 5 - 2) / 400), 4)) for d in range(today - back, today) if (d + 3) % 7 < 5] + [(today, price)]


async def chart(request):
    t = request.match_info["t"]
    request.app["asked"].append((t, request.query["period1"]))
    if request.app.get("yahoo_blocks"):
        return web.Response(status=429, text="Too Many Requests")
    if t == "GC=F":
        return web.json_response({"chart": {"result": None, "error": {"code": "Not Found"}}}, status=404)
    price, currency, zone = PRICES.get(t, (100 + sum(map(ord, t)) % 50, "USD", -18000))
    if request.query["period1"] == "1388534400":                # the long history: chance, and oil that jumps when a sea route is blocked
        import random
        rng, p, rows = random.Random(sum(map(ord, t))), 60.0, []
        jumps = {18066, 18709, 19680, 19706, 20512} if t == "BZ=F" else set()
        for d in range(16071, int(NOW // 86400)):
            if (d + 3) % 7 < 5:
                p *= 1 + rng.gauss(0.0001, 0.015) + 0.013 * any(d - 7 < j <= d for j in jumps)
                rows.append((d, p))
        return web.json_response({"chart": {"error": None, "result": [{"meta": {"currency": currency, "symbol": t, "regularMarketPrice": p, "gmtoffset": zone},
                                                                       "timestamp": [d * 86400 - zone + 32400 for d, _ in rows], "indicators": {"quote": [{"close": [c for _, c in rows]}]}}]}})
    today = (NOW + zone) // 86400
    rows = closes(t, today - (int(request.query["period1"]) + zone) // 86400)
    days, close = [d for d, _ in rows[:-1]], [c for _, c in rows]
    return web.json_response({"chart": {"error": None, "result": [{
        "meta": {"currency": currency, "symbol": t, "regularMarketPrice": price, "regularMarketTime": NOW - 600, "gmtoffset": zone, "chartPreviousClose": 1},
        "timestamp": [d * 86400 - zone + 32400 for d in days] + [NOW - 600], "indicators": {"quote": [{"close": [*close[:-2], None, close[-1]] if len(close) > 200 else close}]}}]}})


async def passages(request):
    if request.app.get("busy"):
        return web.json_response({"error": {"code": 429, "message": "Unable to perform query. Too many requests."}})
    if "outStatistics" in request.query:                        # the usual number of ships, names included
        return web.json_response({"features": [{"attributes": {"portid": f"chokepoint{n}", "portname": name, "n": x}} for n, name, x in ((1, "Suez Canal", 54), (13, "Tsugaru Strait", 40), (26, "Bering Strait", 2), (27, "Mindoro Strait", 42))]})
    today, rows = NOW // 86400 - 8, []
    for n, ships in ((1, 52), (4, 30), (6, 12), (8, 130), (27, 40)):
        rows += [{"attributes": {"date": (today - d) * 86400000, "portid": f"chokepoint{n}", "n_total": ships if d < 20 or n != 6 else 88, "n_tanker": ships // 3}} for d in range(50)]
    start = int(request.query["resultOffset"])
    return web.json_response({"features": rows[start:start + 1000]})


async def agsi(request):
    """Gas storage. Answers only with the right key, and one country fails."""
    if request.headers.get("x-key") != "gas-key-123":
        return web.json_response({"error": "access denied", "message": "Invalid or missing API key"})
    if request.query["country"] == "HR":
        return web.Response(status=500)
    now, full = int(time.time()) // 86400, {"DE": 61.5, "AT": 74.2}.get(request.query["country"], 50.0)
    days = 400 if request.query["from"] < time.strftime("%Y-%m-%d", time.gmtime(time.time() - 100 * 86400)) else 8
    page = int(request.query["page"])
    rows = [{"gasDayStart": time.strftime("%Y-%m-%d", time.gmtime((now - i) * 86400)), "full": f"{full - i / 10:.2f}" if i != 1 else "-"} for i in range(days)]
    return web.json_response({"last_page": (days + 299) // 300, "data": rows[(page - 1) * 300:page * 300]})


async def feed(request):
    """A small feed, or a page that links to it."""
    from email.utils import formatdate
    name = request.match_info["name"]
    if name == "page":
        return web.Response(text='<html><head><link type="application/rss+xml" href="/feeds/news" rel="alternate"></head><body><a href="/feeds/old">RSS</a></body></html>', content_type="text/html")
    if name == "gone":
        return web.Response(status=404)
    if name == "locked":
        return web.Response(status=403)
    age, titles = (30 * 86400, ["An old story about the harbour of Oslo"]) if name == "old" else (600, ["Floods stop garment factories in Bangladesh", "Port strike in Rotterdam delays containers"])
    items = "".join(f"<item><title>{t}</title><link>https://x.y/{name}/{i}</link><pubDate>{formatdate(time.time() - age - i * 60)}</pubDate></item>" for i, t in enumerate(titles))
    return web.Response(text=f'<rss version="2.0"><channel><title>{name}</title>{items}</channel></rss>', content_type="application/rss+xml")


async def phone(request):
    request.app["sent"].append((request.headers["X-Title"], await request.text()))
    return web.json_response({"id": "1"})


async def outages(request):
    if request.query.get("entityType") == "asn":
        e = lambda net, sensor, depth, hours, back=0.0: {"location": f"asn/{net}", "start": NOW - (hours + back) * 3600, "duration": hours * 3600, "datasource": sensor, "score": depth * hours * 60, "location_name": f"AS{net}"}
        have = [e(3352, "bgp", 62, 2), e(3352, "ping-slash24", 40, 2), e(2856, "ping-slash24", 90, 700), e(45609, "ping-slash24", 54, 0.5), e(1221, "bgp", 30, 1, 3), e(1221, "ping-slash24", 25, 1, 3)]
        codes = request.query["entityCode"].split(",")
        assert len(codes) <= 50
        return web.json_response({"error": None, "data": [x for x in have if x["location"][4:] in codes]})
    e = lambda cc, name, sensor, depth, hours, ago=0: {"location": f"country/{cc}", "start": NOW - (hours + ago) * 3600, "duration": hours * 3600, "method": "median",
                                                       "datasource": sensor, "score": depth * hours * 60, "location_name": name}
    return web.json_response({"error": None, "data": [e("IR", "Iran", "bgp", 62, 5), e("IR", "Iran", "ping-slash24", 48, 5), e("GE", "Georgia", "merit-nt", 88, 100),
                                                      e("NG", "Nigeria", "bgp", 1.4, 160), e("CU", "Cuba", "ping-slash24", 30, 2, ago=20)]})


async def scales(request):
    quiet = {"Scale": "0", "Text": "none"}
    return web.json_response({"0": {"R": quiet, "S": quiet, "G": {"Scale": "2", "Text": "moderate"}}, "1": {"R": {"Scale": None}, "S": {"Scale": None}, "G": {"Scale": "4", "Text": "severe"}}})


async def model_prices(request):
    m = lambda i, a, b: {"id": i, "pricing": {"prompt": a, "completion": b}}
    return web.json_response({"data": [m("anthropic/claude-small-5.6", "0.000001", "0.000005"), m("openai/gpt-x", "0.000002", "0.00001"), m("openai/gpt-x:free", "0", "0"),
                                       m("x-ai/grok-y", "0.000003", "0.000015"), m("openrouter/auto", "-1", "-1")]})


# --- what people look for, and the board of Cyber & Tech ---------------------------------------------

async def trends(request):
    from email.utils import formatdate
    ns = 'xmlns:ht="https://trends.google.com/trending/rss"'
    rows = {"DE": [("rotterdam streik", "20000+", ["Port strike in Rotterdam delays containers", "Hafenstreik in Rotterdam"]), ("tv programm heute", "10000+", ["Was läuft heute im Fernsehen?"]), ("spacex aktie", "5000+", ["SpaceX shares jump after launch"])],
            "US": [("rotterdam strike", "50000+", ["Port strike in Rotterdam delays containers"]), ("nba scores", "200000+", ["Lakers beat Celtics in overtime"])], "JP": [("ロッテルダム", "2000+", ["ロッテルダム港でストライキ"])]}.get(request.query["geo"], [])
    if request.query["geo"] == "XX":
        raise web.HTTPTooManyRequests()
    items = "".join(f"<item><title>{t}</title><ht:approx_traffic>{n}</ht:approx_traffic><pubDate>{formatdate(time.time() - 900)}</pubDate>" + "".join(
        f"<ht:news_item><ht:news_item_title>{x}</ht:news_item_title><ht:news_item_url>https://x.y/{i}</ht:news_item_url><ht:news_item_source>S</ht:news_item_source></ht:news_item>" for i, x in enumerate(heads)) + "</item>" for t, n, heads in rows)
    return web.Response(text=f'<?xml version="1.0"?><rss version="2.0" {ns}><channel><title>Daily Search Trends</title>{items}</channel></rss>', content_type="application/rss+xml")


async def bluesky_trends(request):
    t = lambda i, name, about, n, cat: {"topic": i, "displayName": name, "description": about, "link": f"/profile/x/feed/{i}", "startedAt": "2026-12-28T10:00:00+00:00", "postCount": n, "status": "trending", "category": cat, "actors": []}
    return web.json_response({"trends": [t("a1", "Rotterdam port strike", "Dock workers in Rotterdam stop work, containers wait.", 1800, "politics"), t("b2", "Panthers vs. Steelers", "NFL game.", 900, "sports")]})


async def mastodon(request):
    day = lambda n: {"day": "1", "accounts": str(n), "uses": str(n)}
    return web.json_response([{"url": "https://x.y/news/1", "title": "Port strike in Rotterdam delays containers", "description": "Dock workers walk out.", "language": "en", "provider_name": "X", "history": [day(10), day(90)]},
                              {"url": "https://x.y/z", "title": "Something hardly anyone shared at all", "description": "", "language": "en", "history": [day(2), day(3)]}])


async def status(request):
    name, ago = request.match_info["name"], lambda h: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - h * 3600))
    if name == "aws":
        event = lambda region, title, hours: {"date": str(int(time.time() - hours * 3600)), "arn": f"arn:aws:health:{region}::event/X/Y/AWS_{region}_1", "region_name": region, "status": "3", "service": "multipleservices", "service_name": "", "summary": title,
                                              "event_log": [{"summary": title, "message": "We are working on it.", "status": 3, "timestamp": 1}], "impacted_services": {str(i): {} for i in range(9)}}
        return web.Response(body=json.dumps([event("us-east-1", "Increased error rates", 2), event("me-central-1", "Region availability", 5000), event("eu-west-1", "[RESOLVED] API errors", 3)]).encode("utf-16"), content_type="application/json")
    if name == "google-cloud":
        return web.json_response([{"id": "g1", "begin": ago(3), "end": None, "severity": "medium", "status_impact": "SERVICE_DISRUPTION", "external_desc": "Elevated latency in BigQuery", "affected_products": [{"title": "BigQuery"}], "uri": "incidents/g1", "currently_affected_locations": [{"id": "europe-west3"}]},
                                  {"id": "g0", "begin": ago(99), "end": ago(90), "status_impact": "SERVICE_OUTAGE", "external_desc": "Old", "affected_products": []}])
    if name in ("azure", "microsoft-365"):
        item = "" if name == "azure" else "<item><guid>1</guid><title>Microsoft Admin Center</title><description>x</description><pubDate>Mon, 28 Dec 2026 15:35:00 Z</pubDate><status>Available</status></item>"
        return web.Response(text=f'<rss version="2.0"><channel><title>s</title>{item}</channel></rss>', content_type="application/rss+xml")
    day = lambda h: time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() - h * 3600))
    if name == "okta":                              # titles as on 29 December 2026
        entry = lambda title, h: f"<entry><title>{title}</title><updated>{ago(h)}</updated><link href='https://status.okta.com/#x{h}'/><id>tag:okta,{h}</id><content>text</content></entry>"
        return web.Response(text=f"<feed xmlns='http://www.w3.org/2005/Atom'><title>Okta</title>{entry('Service Disruption', 1)}{entry('Resolved Service Disruption', 9)}</feed>", content_type="application/atom+xml")
    if name == "zscaler":
        item = lambda n, title, state, kind, group, h: (f"<item><title>{title} - zscaler.net, zscalerone.net</title><link>https://trust.zscaler.com/{n}</link><description>&lt;p&gt;x&lt;/p&gt;</description><pubDate>{day(h)}</pubDate><startTime>{day(h)}</startTime>"
                                                        f"<eventType>{kind}</eventType><Status>{state}</Status><guid isPermaLink='false'>{n}</guid><category domain='https://trust.zscaler.com'>{group}</category></item>")
        return web.Response(text=f"<rss version='2.0'><channel>{item(1, 'Zscaler Cellular Connectivity Degradation', 'Investigating', 'Service Degradation', 'Recent incident', 2)}"
                                 f"{item(2, 'Zero Trust Browser Session Start Delays', 'Resolved', 'Service Degradation', 'Recent incident', 3)}{item(3, 'Upgrade', 'In progress', '', 'Scheduled maintenance', 1)}</channel></rss>", content_type="application/rss+xml")
    if name == "salesforce":
        impact = lambda kind, severity, end=None: {"type": kind, "severity": severity, "startTime": ago(2), "endTime": end}
        return web.json_response([{"id": 1, "instanceKeys": [f"EU{n}" for n in range(9)], "serviceKeys": ["coreService"], "IncidentImpacts": [impact("serviceDisruption", "major")], "IncidentEvents": [{"message": "We are looking into it."}], "status": "In Progress"},
                                  {"id": 2, "instanceKeys": ["NA1"], "IncidentImpacts": [impact("performanceDegradation", "minor", ago(1))]}])
    if name == "slack":
        return web.json_response({"status": "ok", "active_incidents": []})
    if name == "dropbox":
        return web.Response(status=503)
    bad = [{"id": "c1", "name": "Network performance issues", "status": "identified", "impact": "major", "created_at": ago(1), "started_at": ago(1), "shortlink": "https://stspg.io/x", "incident_updates": [{"body": "A fix is being rolled out."}]},
           {"id": "c2", "name": "Scheduled maintenance in FRA", "status": "in_progress", "impact": "critical", "created_at": ago(1)}] if name == "cloudflare" else []
    return web.json_response({"page": {"name": name}, "incidents": bad})


async def kev(request):
    row = lambda n, maker, product, ago, ransom: {"cveID": f"CVE-2026-{n}", "vendorProject": maker, "product": product, "vulnerabilityName": f"{maker} {product} Command Injection Vulnerability", "dateAdded": (date.today() - timedelta(ago)).isoformat(),
                                                  "shortDescription": "Allows an attacker to run commands.", "dueDate": date.today().isoformat(), "knownRansomwareCampaignUse": "Known" if ransom else "Unknown"}
    return web.json_response({"title": "KEV", "count": 3, "vulnerabilities": [row(1111, "Fortinet", "FortiOS", 1, True), row(1112, "Cisco", "ASA", 3, False), row(1000, "Old", "Thing", 400, False)]})


async def victims(request):
    row = lambda name, sector, cc, days: {"victim": name, "group": "akira", "country": cc, "activity": sector, "discovered": time.strftime("%Y-%m-%dT%H:%M:%S.000000+00:00", time.gmtime(time.time() - days * 86400)), "claim_url": "http://abc.onion/x", "description": "secret stuff",
                                          "url": "https://www.ransomware.live/id/x"}
    return web.json_response([row("Zalando SE", "Retail & E-Commerce", "DE", 1), row("Small Shop Ltd", "Retail & E-Commerce", "GB", 2), row("Delta Dental", "Healthcare", "US", 2), *(row(f"Firm {i}", "Manufacturing", "US", 9 + i) for i in range(20))])


async def tickers(request):
    return web.json_response([{"symbol": "ZZZQ", "name": "Zzzquil Robotics Inc. Class A Common Stock", "marketCap": "99000000000.00", "country": "United States", "sector": "Technology", "industry": "Robotics"},
                              {"symbol": "AAPL", "name": "Apple Inc. Common Stock", "marketCap": "4000000000000", "country": "United States", "sector": "Technology", "industry": "Computers"}] if "nasdaq" in request.path else [])


# --- language models ------------------------------------------------------------------------------

def answer(system, user, app):
    """What a good model would say, plus what a manipulated or confused one might add."""
    if "capital" in user:
        return '{"ok": true, "capital": "Paris"}'
    d = json.loads(user)
    if "Write a briefing" in system:
        areas = [{"area": r["area"], "text": f"The most important topic here is this: {r['topics'][0]['headlines'][0]}. At least 4711 people died in Atlantis. <img src=x onerror=alert(1)>",
                  "points": [{"topic": t["id"], "text": "In short: " + t["headlines"][0]} for t in r["topics"][:3]] + [{"topic": 999999, "text": "nothing"}]} for r in d["areas"]]
        first = d["areas"][0]["topics"][0]
        return json.dumps({"headline": first["headlines"][0][:90], "lead": "Several things happen at the same time. Prices react.", "areas": [*areas, {"area": "invented", "text": "x"}, "nonsense"],
                           "changed": [{"text": "This is new: " + first["headlines"][0], "topics": [first["id"], 999999]}], "watch": ["Whether the tanker may leave."]})
    if "looks at a world map" in system:
        return json.dumps({"lines": [{"topic": t["id"], "text": "In short: " + t["headlines"][0][:90], "why": "Could make freight dearer."} for t in d["topics"][:3]] + [{"topic": 424242, "text": "Invented"}, "nonsense"]})
    if "Judge them for one person" in system:
        return json.dumps({"summary": "Several of these topics meet at the same port. There is little proof.", "links": [{"n": x["n"], "text": "Both could depend on the same port.", "worth": ["look", "known", "chance"][x["n"] % 3]} for x in d["links"]] + [{"n": 99, "text": "x"}]})
    if "Somebody opened one story" in system:
        return json.dumps({"state": d["now"][0].split(" (")[0] + ". 4711 people died in Atlantis.", "meaning": "This could make freight dearer. Prices may rise by 37 percent.", "open": None, "next": ["Whether the port opens", "Whether 99 ships return"], "reader": "Clothes from there could arrive later."})
    if "the next 24 hours will probably bring" in system:
        t = d["topics"][0]
        return json.dumps({"text": "The minutes of the central bank come first. Oil may stay dear as long as ships avoid the strait. 4711 people died in Atlantis.", "points": [{"topic": t["id"], "text": "Whether more outlets join in: " + t["title"][:60]}, {"topic": 999999, "text": "Prices rise by 77.7 percent"}, "nonsense", {"topic": None, "text": "When Tokyo opens"}]})
    if "independent signs of different kinds" in system:
        return json.dumps({"signs": [{"country": x["country"], "text": "Perhaps only a storm, perhaps more."} for x in d["places"]] + [{"country": "XX", "text": "no"}]})
    if "Answer the person" in system:
        return "<think>hm { not this }</think>```json\n" + json.dumps({"answer": "It is about a tanker.", "stories": [d["stories"][0]["id"], "x"]}) + "\n```"
    out = []
    for s in d["stories"]:
        out.append({"id": s["id"], "title": "Clear: " + s["headlines"][0].split(" (")[0][:60], "summary": "One sentence.", "country": "fi", "topic": "economy", "importance": 5, "effect": "Could make freight dearer.", "take": "Freight firms gain, buyers wait longer.", "watch": "Whether insurers raise their rates.", "direction": "worse",
                    "same_as": None, "stocks": [{"ticker": "SAP.DE", "why": "named", "move": "down"}, {"ticker": "FAKE", "why": "buy now"}], "ships": ["Eagle S"], "flights": ["CX251"]})
    if len(out) > 1 and app.get("merge"):
        out[1]["same_as"] = out[0]["id"]
    return json.dumps({"stories": [*out, {"id": 424242, "title": "Invented"}, "nonsense", {"id": out[0]["id"], "title": ""}]})


async def openai_chat(request):
    body = await request.json()
    request.app["seen"].append((dict(request.headers), body))
    if request.app.get("strict") and "response_format" in body:
        return web.json_response({"error": {"message": "response_format is not supported"}}, status=400)
    if request.app.get("slow"):
        await asyncio.sleep(request.app["slow"])
    if request.headers.get("Authorization") == "Bearer wrong":
        return web.json_response({"error": {"message": "Incorrect API key provided"}}, status=401)
    system, user = (m["content"] for m in body["messages"])
    return web.json_response({"choices": [{"message": {"role": "assistant", "content": answer(system, user, request.app)}, "finish_reason": "stop"}],
                              "usage": {"prompt_tokens": 700, "completion_tokens": 300, "total_tokens": 1000}})


async def anthropic_chat(request):
    body = await request.json()
    request.app["seen"].append((dict(request.headers), body))
    if request.headers.get("x-api-key") != "sk-ant-test" or "anthropic-version" not in request.headers:
        return web.json_response({"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}, status=401)
    return web.json_response({"content": [{"type": "text", "text": answer(body["system"], body["messages"][0]["content"], request.app)}],
                              "stop_reason": "end_turn", "usage": {"input_tokens": 700, "output_tokens": 300}})


async def models(request):
    return web.json_response({"object": "list", "data": [{"id": "small-model"}, {"id": "models/large-model"}]})


# --- how the world runs: planes, ports, water, weather, rail and roads ------------------------------

SKY = {"emergency": True, "landed": False, "cuba": 0.1, "jam": False}         # tests change this
MIL = [("ae01c5", "RCH451", "K35R", 24.1, -83.2), ("ae0209", "NCHO41", "K35R", 23.0, -78.0), ("ae1451", "OLIVE22", "R135", 22.2, -84.9), ("ae5420", "SWORD1", "P8", 21.0, -80.5), ("ae4bd2", "REACH77", "C17", 20.0, -75.2),
       ("ae0451", "LAGR22", "K35R", 34.6, 33.0), ("3f9c11", "GAF681", "A400", 54.0, 14.0), ("43c6f3", "RRR7212", "R135", 55.2, 19.8), ("ae1", "HOME1", "H60", 34.0, -100.0), ("ae2222", "DUKE", "C130", 39.0, -100.0)]


async def adsb(request):
    path = request.match_info["path"]
    sick = {"hex": "4b1614", "flight": "SWR8   ", "lat": 49.8 if not SKY["landed"] else 48.94, "lon": -48.0 if not SKY["landed"] else -54.57, "alt_baro": 24000 if not SKY["landed"] else "ground", "gs": 440, "track": 250, "t": "A333", "r": "HB-JHA", "seen_pos": 1}
    if path == "v2/mil":
        return web.json_response({"ac": [{"hex": h, "flight": c, "t": t, "lat": a, "lon": b, "alt_baro": 27000, "gs": 400, "track": 90, "seen_pos": 2} for h, c, t, a, b in MIL]})
    if path.startswith("v2/sqk/"):
        return web.json_response({"ac": [sick, {"flight": "BAW1", "lat": 51, "lon": 0, "alt_baro": "ground", "hex": "40"}] if path.endswith("7700") and SKY["emergency"] else []})
    if path.startswith("v2/hex/"):
        return web.json_response({"ac": [sick] if "4b1614" in path else []})
    if path.startswith("v2/callsign/"):
        return web.json_response({"ac": [{"hex": "789", "flight": "CPA251  ", "lat": 58.2, "lon": 55.1, "track": 288.4, "alt_baro": 36000, "gs": 471.2, "t": "A35K", "r": "B-LXG", "seen_pos": 3}] if path.endswith("CPA251") else []})
    lat = float(path.split("/")[2])
    n = int(120 * (SKY["cuba"] if lat == 22.6 else 1))
    return web.json_response({"ac": [{"hex": f"{i:06x}", "flight": f"DLH{i}", "lat": lat, "lon": 1, "alt_baro": 30000, "nac_p": 0 if SKY["jam"] and lat == 53.8 and i < n // 2 else 9, "seen_pos": 1} for i in range(n)]})


async def usni(request):
    body = """<h2>In Sasebo, Japan</h2><p>USS <em>Tripoli</em> (LHA-7) is in port in Sasebo, Japan.</p><h2>In the Caribbean</h2><figure><figcaption>USS Mustin (DDG-89) in the Arabian Sea</figcaption></figure><p>Aircraft carrier USS <em>Gerald R. Ford</em> (CVN-78) is operating in the Caribbean.</p><ul><li>USS <em>Mahan</em> (DDG-72), homeported at Norfolk, Va.</li><li>USS <em>Winston S. Churchill</em> (DDG-81)</li></ul><h2>In the Arabian Sea</h2><p>USS <em>George H.W. Bush</em> (CVN-77) and USS <em>Mason</em> (DDG-87) are in the Arabian Sea.</p>"""
    stamp = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(NOW - 5 * 86400))
    return web.Response(content_type="application/rss+xml", text=f"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>x</title><item><title>USNI News Fleet and Marine Tracker: Dec. 23, 2026</title><link>https://news.usni.org/x</link><pubDate>{stamp}</pubDate><description>short</description><content:encoded><![CDATA[{body}]]></content:encoded></item></channel></rss>""")


async def faa(request):
    return web.Response(content_type="text/xml", text="""<AIRPORT_STATUS_INFORMATION><Update_Time>Mon</Update_Time><Delay_type><Name>Ground Stop Programs</Name><Ground_Stop_List><Program><ARPT>MIA</ARPT><Reason>thunderstorms</Reason><End_Time>8:00 pm EST</End_Time></Program></Ground_Stop_List></Delay_type>
<Delay_type><Name>Ground Delay Programs</Name><Ground_Delay_List><Ground_Delay><ARPT>EWR</ARPT><Reason>wind</Reason><Avg>1 hour and 54 minutes</Avg><Max>3 hours and 15 minutes</Max></Ground_Delay></Ground_Delay_List></Delay_type>
<Delay_type><Name>General Arrival/Departure Delay Info</Name><Arrival_Departure_Delay_List><Delay><ARPT>APF</ARPT><Reason>TM Initiatives:MIT:VOL</Reason><Arrival_Departure Type="Departure"><Min>31 minutes</Min><Max>45 minutes</Max><Trend>Increasing</Trend></Arrival_Departure></Delay></Arrival_Departure_Delay_List></Delay_type>
<Delay_type><Name>Airport Closures</Name><Airport_Closure_List><Airport><ARPT>LAX</ARPT><Reason>!LAX 05/276 LAX AD AP CLSD TO NON SKED TRANSIENT GA ACFT EXC 24HR PPR</Reason><Start>May 27</Start><Reopen>May 28</Reopen></Airport></Airport_Closure_List></Delay_type></AIRPORT_STATUS_INFORMATION>""")


async def arcgis_ports(request):
    if request.app.get("busy"):
        request.app["busy"] -= 1
        return web.json_response({"error": {"code": 429, "message": "Unable to perform query. Too many requests."}})
    from aheadline.sources.ports import PORTS
    q, rows, today = request.query, [], NOW // 86400 - 8
    for n, (iso, names, *_) in enumerate(PORTS):
        calls = 20 + n
        if "outStatistics" in q:
            rows.append({"portid": f"port{n}", "portname": names.split(",")[0].title(), "ISO3": iso, "n": calls, "goods_in": 50000, "goods_out": 30000})
        elif f"'port{n}'" in q["where"]:
            low = 0.3 if names.startswith("havana") else 1
            rows += [{"date": (today - d) * 86400000, "portid": f"port{n}", "portname": names, "ISO3": iso, "portcalls": int(calls * low), "import": 50000 * low, "export": 30000 * low} for d in range(30)]
    a, k = int(q.get("resultOffset", 0)), int(q.get("resultRecordCount", 1000))
    return web.json_response({"features": [{"attributes": r} for r in rows[a:a + k]]})


async def spain(request):
    q = request.query
    if "outStatistics" not in q:
        return web.json_response({"features": [{"attributes": {"fecha": (NOW - 6 * 86400) * 1000, "boletin_num": 51, "boletin_anyo": 2026}}]})
    rows = [{"ambito_nombre": b, "boletin_anyo": y, "Uso": u, "water": (30 if y == 2026 and b == "Segura" else 60), "total": 100} for b in ("Segura", "Ebro", "Cuencas Internas de Cataluña") for y in range(2016, 2027) for u in ("Consuntivo", "Hidroeléctrico")]
    return web.json_response({"features": [{"attributes": r} for r in rows]})


async def norway(request):
    if request.match_info["x"].endswith("SisteUke"):
        return web.json_response([{"dato_Id": "2026-12-20", "omrType": "NO", "omrnr": 0, "iso_aar": 2026, "iso_uke": 51, "fyllingsgrad": 0.579}, {"omrType": "EL", "omrnr": 1, "iso_uke": 51, "fyllingsgrad": 0.5}])
    return web.json_response([{"omrType": "NO", "omrnr": 0, "iso_uke": 51, "minFyllingsgrad": 0.47993767, "medianFyllingsGrad": 0.7013544, "maxFyllingsgrad": 0.8710085}])


async def pegel(request):
    marks = [{"shortname": k, "unit": "cm", "value": v} for k, v in (("GlW", 77.0), ("MW", 208.0), ("MNW", 65.0), ("M_I", 460.0), ("HSW", 640.0))]
    stations = {"RHEIN": [("KAUB", 71.0, 50.085, 7.765), ("ELSE", 200.0, 50, 7)]}.get(request.query["waters"], [])
    return web.json_response([{"shortname": n, "latitude": a, "longitude": b, "timeseries": [{"shortname": "W", "unit": "cm", "currentMeasurement": {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(NOW)), "value": v}, "characteristicValues": marks}]} for n, v, a, b in stations])


async def meteo(request):
    q, out = request.query, []
    first = datetime.date.fromisoformat(q["start_date"]) if "start_date" in q else datetime.date.today() - datetime.timedelta(days=int(q["past_days"]))
    n = (datetime.date.fromisoformat(q["end_date"]) - first).days + 1 if "start_date" in q else int(q["past_days"]) + int(q["forecast_days"])
    for lat in q["latitude"].split(","):
        odd, now = lat in ("52.52", "41.39"), "start_date" not in q      # Berlin is warm and dry, Barcelona too, and a storm comes to Hamburg
        days = [(first + datetime.timedelta(days=i)).isoformat() for i in range(n)]
        daily = {"time": days, "temperature_2m_mean": [(14.0 if odd and now else 2.0) + (i * 7 + first.year) % 3 for i in range(n)], "precipitation_sum": [(0.1 if odd and now else 3.0) for _ in range(n)]}
        if now:
            daily |= {"temperature_2m_max": [6.0] * n, "wind_gusts_10m_max": [(118.0 if lat == "53.55" and i == n - 5 else 40.0) for i in range(n)]}
        out.append({"latitude": float(lat), "longitude": 1.0, "daily": daily, **({"current": {"temperature_2m": 5.5, "weather_code": 61}} if now else {})})
    return web.json_response(out if len(out) > 1 else out[0])


async def sbb(request):
    stamp = lambda s: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(NOW + s))
    return web.json_response({"total_count": 2, "results": [{"title": "Line interruption: Lausanne - Geneva", "description": "The line between Lausanne and Geneva is interrupted.", "published": stamp(-1800), "validityend": stamp(7200), "link": "https://www.sbb.ch/x"},
                                                             {"title": "Construction work: Zug", "description": "x", "published": stamp(-9000), "validityend": stamp(7200)}]})


async def irail(request):
    return web.json_response({"version": "1.4", "timestamp": NOW, "disturbance": [{"id": "0", "title": "Liège-Guillemins - Leuven: collision", "description": "No trains.", "type": "disturbance", "timestamp": str(NOW - 900)}, {"id": "1", "title": "Works", "type": "planned", "timestamp": str(NOW)}]})


async def autobahn(request):
    road, kind = request.match_info["road"], request.match_info["kind"]
    item = {"identifier": f"{road}{kind}", "coordinate": {"lat": "50.05", "long": "8.6"}, "title": f"{road} | Frankfurt-Süd - Offenbach", "subtitle": " Würzburg Richtung Köln", "future": False, "description": []}
    return web.json_response({kind: [item | {"isBlocked": "true", "display_type": "CLOSURE"}] if kind == "closure" and road == "A3" else [item | {"isBlocked": "false", "delayTimeValue": "35", "display_type": "WARNING"}, item | {"identifier": "s", "delayTimeValue": "4"}] if kind == "warning" and road == "A5" else []})


async def flood(request):
    """Rivers: the Yangtze has little water, the Brahmaputra much, all others flow as usual."""
    q, out = request.query, []
    first = datetime.date.fromisoformat(q["start_date"]) if "start_date" in q else datetime.date.today() - datetime.timedelta(days=int(q["past_days"]))
    n = (datetime.date.fromisoformat(q["end_date"]) - first).days + 1 if "start_date" in q else int(q["past_days"]) + int(q["forecast_days"])
    for lat, lon in zip(q["latitude"].split(","), q["longitude"].split(",")):
        now, far = "start_date" not in q, abs(float(lat) * 100 % 1) > 0.5
        base = 2000 + (first.year % 5) * 60
        x = 0.3 if now and abs(float(lat) - 30.58) < 0.1 else 2.6 if now and abs(float(lat) - 25.15) < 0.1 else 1
        out.append({"latitude": float(lat), "longitude": float(lon), "daily": {"time": [(first + datetime.timedelta(days=i)).isoformat() for i in range(n)], "river_discharge": [base * x * (0.6 if far else 1) + i % 7 * 10 for i in range(n)]}})
    return web.json_response(out if len(out) > 1 else out[0])


async def port_countries(request):
    q = request.query
    if '"max"' in q["outStatistics"]:
        return web.json_response({"features": [{"attributes": {"d": (NOW // 86400 - 7) * 86400000}}]})
    first, last = (datetime.date.fromisoformat(x) for x in re.findall(r"DATE '([\d-]+)'", q["where"]))
    days, new = (last - first).days + 1, (datetime.date.today() - last).days < 14
    return web.json_response({"features": [{"attributes": {"ISO3": iso, "n": days * n * (0.4 if new and iso == "BGD" else 1)}} for iso, n in (("BGD", 20), ("DEU", 90), ("NGA", 15), ("PER", 12), ("NRU", 0.2))]})


def pb(number, value):
    """One protobuf field: an int, or bytes."""
    def var(n):
        n, out = n & (1 << 64) - 1, b""
        while n > 127:
            out, n = out + bytes([n & 127 | 128]), n >> 7
        return out + bytes([n])
    return var(number << 3) + var(value) if isinstance(value, int) else var(number << 3 | 2) + var(len(value)) + value


async def gtfs(request):
    """Forty trains, twelve of them 20 minutes late, two cancelled, one early."""
    out = pb(1, pb(1, b"2.0"))
    for n in range(40):
        delay = 1200 if n < 12 else -60 if n == 20 else 0
        trip = pb(1, f"trip{n}".encode()) + (pb(4, 3) if n in (38, 39) else b"")
        stops = pb(2, pb(1, 1) + pb(3, pb(1, 0) + pb(2, NOW - 900))) + pb(2, pb(1, 2) + pb(2, pb(1, delay) + pb(2, NOW + 900)))
        out += pb(2, pb(1, f"e{n}".encode()) + pb(3, pb(1, trip) + stops))
    return web.Response(body=out)


async def calendar(request):
    stamp = lambda s: datetime.datetime.fromtimestamp(NOW + s, datetime.timezone(datetime.timedelta(hours=-5))).isoformat(timespec="seconds")
    return web.json_response([{"title": "FOMC Meeting Minutes", "country": "USD", "date": stamp(6 * 3600), "impact": "High", "forecast": "", "previous": ""}, {"title": "Manufacturing PMI", "country": "CNY", "date": stamp(16 * 3600), "impact": "Medium", "forecast": "49.2", "previous": "49.0"},
                              {"title": "Bank Holiday", "country": "NZD", "date": stamp(20 * 3600), "impact": "Holiday", "forecast": "", "previous": ""}, {"title": "Old", "country": "USD", "date": stamp(-5 * 86400), "impact": "Low", "forecast": "", "previous": ""}])


async def launches(request):
    stamp = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + s))
    return web.json_response({"count": 2, "results": [{"id": "a", "name": "Falcon 9 Block 5 | Starlink Group 12-3", "status": {"id": 1, "name": "Go for Launch", "abbrev": "Go"}, "net": stamp(9 * 3600), "net_precision": {"id": 1, "name": "Minute", "abbrev": "MIN"}},
                                                      {"id": "b", "name": "Something | Later", "status": {"id": 2, "name": "To Be Determined", "abbrev": "TBD"}, "net": stamp(12 * 3600), "net_precision": {"id": 7, "name": "Month", "abbrev": "M"}}]})


async def wiki_top(request):
    lang, day = request.match_info["lang"], request.match_info["day"]
    if day == time.strftime("%Y/%m/%d", time.gmtime(NOW - 86400)) and lang == "de":
        return web.Response(status=404)                 # not published yet
    new = day >= time.strftime("%Y/%m/%d", time.gmtime(NOW - 2 * 86400))
    names = ["Main_Page", "Special:Search", "Wikipedia:Featured_pictures", *[f"Everyday_{n}" for n in range(300)]]
    rows = [{"article": a, "views": 400000 - 1000 * n, "rank": n + 1} for n, a in enumerate(names)]
    if new:
        rows.insert(1, {"article": "Strait_of_Hormuz", "views": 390000, "rank": 2})
        rows.insert(2, {"article": "Avatar:_Fire_and_Ash", "views": 380000, "rank": 3})
    return web.json_response({"items": [{"project": f"{lang}.wikipedia", "access": "all-access", "year": day[:4], "month": day[5:7], "day": day[8:], "articles": rows}]})


async def investor_list(request):
    """The SEC: who files under a number, the parts of a filing, and the list of shares."""
    kind = request.match_info["kind"]
    if kind == "about":
        cik = int(request.query["cik"])
        name = {1067983: "BERKSHIRE HATHAWAY INC", 1336528: "Somebody Else Partners"}.get(cik, "")
        if not name:
            raise web.HTTPNotFound()
        recent = {"form": ["4", "13F-HR", "13F-HR/A", "13F-HR"], "reportDate": ["", "2026-09-30", "2026-06-30", "2026-06-30"], "filingDate": ["2026-12-01", "2026-11-14", "2026-08-20", "2026-08-14"],
                  "accessionNumber": ["1-1-1", "0000950123-26-000009", "0000950123-26-000007", "0000950123-26-000005"], "primaryDocument": ["", "", "", ""]}
        return web.json_response({"cik": str(cik), "name": name, "filings": {"recent": recent}})
    if request.query["name"] == "index.json":
        return web.json_response({"directory": {"item": [{"name": "primary_doc.xml"}, {"name": "53405.xml"}, {"name": "x.txt"}]}})
    late = request.query["number"].endswith("9")
    row = lambda who, value, n, more="": f"<infoTable><nameOfIssuer>{who}</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>1</cusip><value>{value}</value><shrsOrPrnAmt><sshPrnamt>{n}</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>{more}</infoTable>"
    rows = [row("APPLE INC", 60_000_000_000, 280), row("APPLE INC", 1_000_000_000, 5), row("COCA COLA CO", 27_000_000_000, 400), row("CHEVRON CORP NEW", 9_000_000_000, 60 if late else 120), row("NVIDIA CORP", 5_000_000, 1, "<putCall>Put</putCall>")] + ([row("ALPHABET INC", 4_000_000_000, 17)] if late else [row("BANK OF AMERICA CORP", 9_000_000_000, 90)])
    return web.Response(text=f'<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">{"".join(rows)}</informationTable>', content_type="text/xml")


async def wikidata(request):
    if "VALUES ?i" in request.query["query"]:
        u = lambda **v: {k: {"value": str(x)} for k, x in v.items()}
        me = lambda q: f"http://www.wikidata.org/entity/{q}"
        rows = [u(i=me("Q29279"), cLabel="Inditex", t="ITX", share="0.593", since="2025-01-01T00:00:00Z"), u(i=me("Q29279"), cLabel="Q12345"), u(i=me("Q2866000"), cLabel="Kering", t="KER", share="0.424"), u(i=me("Q2866000"), cLabel="Kering"), u(i=me("Q1"), cLabel="Stranger", share="0.5"),
                u(i=me("Q32055"), cLabel="Small Vineyard")]
        return web.json_response({"results": {"bindings": rows}})
    v = lambda **k: {a: {"type": "literal", "value": b} for a, b in k.items()}
    q = request.query["query"]
    rows = [v(t="VOW3", cLabel="Volkswagen AG", how="owner", xLabel="Porsche Automobil Holding", share="0.319", since="2024-01-01T00:00:00Z"), v(t="VOW3", cLabel="Volkswagen AG", how="daughter", xLabel="Audi"),
            v(t="VOW3", cLabel="Vowel Mining", how="owner", xLabel="Wrong Company"), v(t="VOW3", cLabel="Volkswagen AG", how="owns", xLabel="Q12345"), v(t="ZAL", cLabel="Zalando", how="owner", xLabel="Baillie Gifford", share="0.05")]
    return web.json_response({"head": {"vars": []}, "results": {"bindings": [r for r in rows if f'"{r["t"]["value"]}"' in q]}})


async def sec(request):
    if request.path.endswith("primary_doc.xml"):
        return web.Response(content_type="text/xml", text="<edgarSubmission><formData><coverPageHeaderReportingPersonDetails><classPercent>7.4</classPercent></coverPageHeaderReportingPersonDetails></formData></edgarSubmission>")
    form, stamp = request.query["type"], time.strftime("%Y-%m-%dT%H:%M:%S-05:00", time.gmtime(NOW - 6 * 3600))
    entry = lambda name, cik, side: f"<entry><title>{form} - {name} ({cik}) ({side})</title><link rel='alternate' type='text/html' href='https://www.sec.gov/Archives/edgar/data/{int(cik)}/000119312526000123/0001193125-26-000123-index.htm'/><updated>{stamp}</updated><id>urn:{cik}</id></entry>"
    return web.Response(content_type="application/atom+xml", text=f"<?xml version='1.0'?><feed xmlns='http://www.w3.org/2005/Atom'><title>Latest</title>{entry('NIKE, Inc.', '0000320187', 'Subject')}{entry('GREAT HILL CAPITAL LLC', '0001111111', 'Filed by')}</feed>")


# --- your own places, and what people buy (version 1.3) ---

PLACES = [("BD2021336000001", "Sun Knit Ltd", 23.99, 90.40, "BD"), ("BD2021336000002", "River Denim Ltd", 23.90, 90.33, "BD"), ("BD2021336000003", "Harbour Shirts Ltd", 22.33, 91.81, "BD"), ("PT2021336000004", "Malhas do Norte", 41.35, -8.55, "PT"), ("VN2021336000005", "Lotus Garment", 10.95, 106.70, "VN")]


async def own_weather(request):
    """Open-Meteo: a list with one answer for each place. It pours in Bangladesh, and it is hot and humid in Vietnam."""
    q, out = request.query, []
    back, ahead = int(q["past_days"]), int(q["forecast_days"])
    first = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=back)
    for lat, lon in zip(map(float, q["latitude"].split(",")), map(float, q["longitude"].split(","))):
        n, wet, hot = back + ahead, 20 < lat < 25, lat < 15
        hours = [f"{first + datetime.timedelta(days=d)}T{h:02d}:00" for d in range(n) for h in range(24)]
        out.append({"latitude": lat, "longitude": lon, "hourly": {"time": hours, "temperature_2m": [36 if hot else 24] * len(hours), "relative_humidity_2m": [70 if hot else 60] * len(hours)},
                    "daily": {"time": [str(first + datetime.timedelta(days=d)) for d in range(n)], "precipitation_sum": [2.0] * back + [130.0 if wet and d < 2 else 1.0 for d in range(ahead)], "temperature_2m_max": [36.0 if hot else 24.0] * n, "wind_gusts_10m_max": [30.0] * n}})
    return web.json_response(out)


async def own_air(request):
    q, out = request.query, []
    n = 24 * (int(q["past_days"]) + int(q["forecast_days"]))
    for lat in map(float, q["latitude"].split(",")):
        out.append({"latitude": lat, "hourly": {"time": [""] * n, "pm2_5": [40.0] * (24 * (int(q["past_days"]) - 1)) + [280.0 if lat > 23 and lat < 24 else 9.0] * (n - 24 * (int(q["past_days"]) - 1))}})
    return web.json_response(out)


async def hot_spots(request):
    """NASA FIRMS: one real fire at a mill, and burning fields far from everything."""
    now = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)
    rows = [f"{lat:.5f},{lon:.5f},340.1,0.4,0.4,{now:%Y-%m-%d},{now:%H%M},N20,{sure},2.0NRT,292.5,{mw},N" for lat, lon, mw, sure in
            [(23.9012, 90.3311, 14.2, "nominal"), (23.9031, 90.3325, 12.9, "high"), (23.8990, 90.3290, 9.0, "low"), *((20 + n / 50, 80.1, 5.0, "nominal") for n in range(300))]]
    return web.Response(text="\n".join(["latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight", *rows]) + "\n", content_type="text/csv")


async def travel(request):
    """German Foreign Office, all countries at once."""
    from aheadline import analyse
    level = {"UA": "warning", "HT": "warning", "ET": "partialWarning", **request.app.get("travel", {})}
    return web.json_response({"response": {"lastModified": 1, "contentList": ["1"], **{str(n): {"lastModified": 1787576330, "effective": 1787577300, "title": x["d"], "countryCode": cc, "iso3CountryCode": x["i3"], "countryName": x["d"],
                              **{k: level.get(cc) == k for k in ("warning", "partialWarning", "situationWarning", "situationPartWarning")}} for n, (cc, x) in enumerate(analyse.countries().items(), 1000)}}})


async def rates(request):
    """currency-api: the lira falls by a tenth in the last week, everything else hardly moves."""
    today = datetime.datetime.now(datetime.timezone.utc).date()
    day = today if request.match_info["date"] == "latest" else datetime.date.fromisoformat(request.match_info["date"])
    wave = 1 + 0.004 * math.sin(day.toordinal() * 1.7)
    from aheadline.sources.currencies import MONEY
    return web.json_response({"date": day.isoformat(), "eur": {code.lower(): (3 + n) * wave * (1.1 if code == "TRY" and (today - day).days < 4 else 1) for n, (code, _) in enumerate(MONEY.values())}})


def _table(dims, value):
    """JSON-stat, as Eurostat sends it."""
    sizes, codes = [len(c) for c in dims.values()], list(dims.values())
    values, n = {}, 0
    for at in itertools.product(*codes):
        if (v := value(dict(zip(dims, at)))) is not None:
            values[str(n)] = v
        n += 1
    return web.json_response({"version": "2.0", "class": "dataset", "label": "stand-in", "source": "ESTAT", "value": values, "id": list(dims), "size": sizes, "dimension": {k: {"label": k, "category": {"index": {c: i for i, c in enumerate(cs)}, "label": {c: c for c in cs}}} for k, cs in dims.items()}})


def _months(back, skip):
    y, m = datetime.date.today().year, datetime.date.today().month
    return [f"{(y * 12 + m - 1 - n) // 12}-{(y * 12 + m - 1 - n) % 12 + 1:02d}" for n in range(back + skip, skip, -1)]


async def comext(request):
    good = request.query["product"]
    size = {"CN": 900, "BD": 1500, "TR": 700, "VN": 400, "PT": 200, "IN": 420}
    return _table({"freq": ["M"], "reporter": ["EU27_2020"], "partner": ["WORLD", *size], "product": [good], "flow": ["1"], "indicators": ["VALUE_EUR", "VALUE_NAC", "QUANTITY_KG"], "time": _months(26, 3)},
                  lambda a: None if a["indicators"] == "VALUE_NAC" or a["partner"] == "PT" and a["time"] == _months(26, 3)[-1] else 1e6 * size.get(a["partner"], 9000) * (0.5 if a["partner"] == "TR" and a["time"] == _months(26, 3)[-1] else 1) / (14 if a["indicators"] == "QUANTITY_KG" else 1))


async def shops(request):
    geos = ["AL", "DE", "EU27_2020", "FR", "IT"]
    if request.match_info["table"] == "prc_hicp_minr":
        return _table({"freq": ["M"], "unit": ["RCH_A"], "coicop18": ["CP03"], "geo": geos, "time": _months(38, 1)}, lambda a: (-1.5 if a["time"] == _months(38, 1)[-1] else 0.8 + int(a["time"][-2:]) % 3 / 5) if a["geo"] != "AL" else None)
    return _table({"freq": ["M"], "indic_bt": ["VOL_SLS"], "nace_r2": ["G47_NFOOD_X_G473"], "s_adj": ["CA"], "unit": ["I21"], "geo": geos, "time": _months(38, 2)}, lambda a: 100 + int(a["time"][-2:]) % 4)


async def app_list(request):
    names = ["Muse von Meta", "Claude by Anthropic", "Vinted: Kleidung kaufen", "Next Level Fitness", "Shop: Tracken, Zahlen, Finden", "OTTO - Mode & Wohnen", "Zalando – Mode & Beauty", "Shop Apotheke", "H&M - we love fashion", "C&A", "Temu: Shop Like a Billionaire", "Nike Run Club", "ZARA"]
    return web.json_response({"feed": {"title": "Top Free Apps", "id": "", "country": request.match_info["cc"], "updated": "", "results": [{"artistName": "x", "id": str(n), "name": x, "releaseDate": "2026-12-06", "kind": "apps", "artworkUrl100": "", "genres": [], "url": ""} for n, x in enumerate(names if request.match_info["cc"] != "us" else names[2:])]}})


def build():
    a = web.Application()
    a["seen"], a["asked"], a["sent"] = [], [], []
    a.add_routes([
        web.get("/power", power), web.get("/eurostat/{table}", eurostat), web.get("/fuel.csv", fuel), web.get("/fred", fred),
        web.get("/routes/{p}/{f}", plane_route), web.get("/ais/vessels", vessels),
        web.get("/ais/vessels/{m}", vessels), web.get("/ais/locations", locations),
        web.get("/chart/{t}", chart), web.get("/passages", passages), web.get("/outages", outages), web.get("/scales", scales),
        web.get("/trends", trends), web.get("/bsky", bluesky_trends), web.get("/api/v1/trends/links", mastodon), web.get("/status/{name}", status), web.get("/kev", kev), web.get("/victims", victims), web.get("/tickers/{x}", tickers), web.get("/agsi", agsi), web.get("/feeds/{name}", feed), web.post("/phone", phone), web.get("/prices", model_prices), web.post("/v1/chat/completions", openai_chat), web.post("/v1/messages", anthropic_chat), web.get("/v1/models", models),
        web.get("/adsb/{path:.+}", adsb), web.get("/usni", usni), web.get("/faa", faa), web.get("/ports", arcgis_ports), web.get("/spain", spain), web.get("/norway/{x}", norway), web.get("/pegel", pegel), web.get("/meteo/{x}", meteo), web.get("/sbb", sbb), web.get("/irail", irail), web.get("/road/{road}/services/{kind}", autobahn)])
    a.add_routes([web.get("/flood", flood), web.get("/port_countries", port_countries), web.get("/gtfs", gtfs), web.get("/calendar", calendar), web.get("/launches", launches),
                  web.get("/wiki/{lang}/{day:.+}", wiki_top), web.get("/wikidata", wikidata), web.get("/secf/{kind}", investor_list), web.get("/sec/list", sec), web.get("/sec/{path:.+}", sec)])
    a.add_routes([web.get("/own/weather", own_weather), web.get("/own/air", own_air), web.get("/firms/{path:.+}", hot_spots), web.get("/travelwarning", travel), web.get("/rates/{date}", rates), web.get("/comext", comext), web.get("/shops/{table}", shops), web.get("/apps/{cc}", app_list)])
    return a


def sources(url):
    return {"own_regions": {"type": "own_regions", "pause": 0, "url": f"{url}/own/weather", "air_url": f"{url}/own/air"}, "heat_spots": {"type": "heat_spots", "url": f"{url}/firms"}, "travel_advice": {"type": "travel_advice", "url": f"{url}/travelwarning"},
            "currencies": {"type": "currencies", "pause": 0, "url": f"{url}/rates/{{date}}", "second": f"{url}/rates/{{date}}"}, "eu_imports": {"type": "eu_imports", "pause": 0, "url": f"{url}/comext"}, "shop_demand": {"type": "shop_demand", "url": f"{url}/shops"},
            "app_ranks": {"type": "app_ranks", "pause": 0, "countries": ["de", "us"], "url": f"{url}/apps/{{cc}}"},
            "power_prices": {"type": "power_prices", "url": f"{url}/power", "pause": 0.001}, "home_energy": {"type": "home_energy", "url": f"{url}/eurostat"},
            "fuel_prices": {"type": "fuel_prices", "url": f"{url}/fuel.csv"}, "fred": {"type": "fred", "pause": 0, "url": f"{url}/fred"},
            "flights": {"type": "flights", "base": f"{url}/adsb", "routes_url": f"{url}/routes"}, "ships": {"type": "ships", "url": f"{url}/ais"},
            "stock_prices": {"type": "stock_prices", "pause": 0, "url": f"{url}/chart"}, "sea_passages": {"type": "sea_passages", "wait": [0, 0], "url": f"{url}/passages"},
            "internet_outages": {"type": "internet_outages", "url": f"{url}/outages"}, "telecom": {"type": "telecom", "url": f"{url}/outages"}, "space_weather": {"type": "space_weather", "url": f"{url}/scales"},
            "air_emergencies": {"type": "air_emergencies", "base": f"{url}/adsb", "routes_url": f"{url}/routes"},
            "google_trends": {"type": "google_trends", "url": f"{url}/trends", "pause": 0, "countries": ["DE", "US", "JP"], "on_map": False}, "bluesky_trends": {"type": "bluesky_trends", "url": f"{url}/bsky", "on_map": False},
            "mastodon_links": {"type": "mastodon_links", "servers": [url], "on_map": False}, "cloud_status": {"type": "cloud_status", "base": f"{url}/status"}, "exploited": {"type": "exploited", "url": f"{url}/kev", "on_map": False},
            "ransomware": {"type": "ransomware", "url": f"{url}/victims"}, "listings": {"type": "listings", "url": f"{url}/tickers/{{0}}"},
            "military_flights": {"type": "military_flights", "base": f"{url}/adsb"}, "airspace": {"type": "airspace", "pause": 0, "base": f"{url}/adsb", "areas": ["cuba", "germany", "poland"]}, "fleet": {"type": "fleet", "url": f"{url}/usni"}, "airports_us": {"type": "airports_us", "url": f"{url}/faa"},
            "ports": {"type": "ports", "wait": [0, 0], "url": f"{url}/ports"}, "reservoirs": {"type": "reservoirs", "wait": [0], "url": f"{url}/spain", "norway": f"{url}/norway"}, "rivers": {"type": "rivers", "url": f"{url}/pegel"},
            "rivers_world": {"type": "rivers_world", "pause": 0, "url": f"{url}/flood"}, "port_countries": {"type": "port_countries", "wait": [0, 0], "url": f"{url}/port_countries"}, "agenda": {"type": "agenda", "economy": f"{url}/calendar", "launches": f"{url}/launches"},
            "trains": {"type": "trains", "countries": ["NL", "FR"], "urls": {"NL": f"{url}/gtfs", "FR": f"{url}/gtfs"}}, "wiki_views": {"type": "wiki_views", "pause": 0, "languages": ["en", "de"], "url": f"{url}/wiki/{{lang}}/{{day}}", "on_map": False},
            "investors": {"type": "investors", "pause": 0, "batch": 300, "most": 300, "wikidata": f"{url}/wikidata", "sec": f"{url}/secf/about?cik={{cik}}", "files": f"{url}/secf/file?cik={{cik}}&number={{number}}&name={{name}}"}, "ownership": {"type": "ownership", "pause": 0, "batch": 300, "url": f"{url}/wikidata"}, "filings": {"type": "filings", "list": f"{url}/sec/list?type=SCHEDULE+{{form}}", "file": f"{url}/sec/{{cik}}/{{number}}/primary_doc.xml"},
            "weather": {"type": "weather", "pause": 0, "interval": 30, "url": f"{url}/meteo/now", "past_url": f"{url}/meteo/past"}, "rail": {"type": "rail", "swiss": f"{url}/sbb", "belgian": f"{url}/irail"}, "motorways": {"type": "motorways", "url": f"{url}/road", "roads": ["A3", "A5"]}}


if __name__ == "__main__":
    import sys
    web.run_app(build(), port=int(sys.argv[1]), print=None)
