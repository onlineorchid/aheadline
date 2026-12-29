"""Outages of cloud, security, work, payment and AI services, from their own status pages: AWS, Azure, Okta, Zscaler, Salesforce, Shopify and others."""
import asyncio
import json
import re
import time
import xml.etree.ElementTree as ET

from ..core import PollSource, parse_time
from ..hands import turn

# name: (kind of page, address, ticker, how much depends on it from 1 to 3)
PAGES = {
    "Cloud": {
        "AWS": ("aws", "https://health.aws.amazon.com/public/currentevents", "AMZN", 3),
        "Azure": ("rss", "https://rssfeed.azure.status.microsoft/en-us/status/feed/", "MSFT", 3),
        "Google Cloud": ("google", "https://status.cloud.google.com/incidents.json", "GOOGL", 3),
        "Cloudflare": ("page", "https://www.cloudflarestatus.com", "NET", 3),
        "Akamai": ("page", "https://www.akamaistatus.com", "AKAM", 3),
        "Oracle Cloud": ("page", "https://ocistatus.oraclecloud.com", "ORCL", 3),
        "DigitalOcean": ("page", "https://status.digitalocean.com", "DOCN", 2),
        "Linode": ("page", "https://status.linode.com", "AKAM", 1),
        "Snowflake": ("page", "https://status.snowflake.com", "SNOW", 2),
        "MongoDB": ("page", "https://status.mongodb.com", "MDB", 2),
        "Elastic": ("page", "https://status.elastic.co", "ESTC", 1),
    },
    "Security": {
        "Okta": ("atom", "https://feeds.feedburner.com/OktaStatusRSS", "OKTA", 3),
        "Zscaler": ("trust", "https://trust.zscaler.com/rss-feed/zscaler.net", "ZS", 3),
        "Palo Alto Networks": ("page", "https://status.paloaltonetworks.com", "PANW", 2),
        "SentinelOne": ("page", "https://status.sentinelone.com", "S", 2),
        "Cisco Duo": ("page", "https://status.duo.com", "CSCO", 2),
        "Cisco Umbrella": ("page", "https://status.umbrella.cisco.com", "CSCO", 2),
    },
    "Work": {
        "Microsoft 365": ("rss", "https://status.cloud.microsoft/api/feed/mac", "MSFT", 3),
        "Salesforce": ("salesforce", "https://api.status.salesforce.com/v1/incidents/active", "CRM", 3),
        "Slack": ("slack", "https://slack-status.com/api/v2.0.0/current", "CRM", 2),
        "Zoom": ("page", "https://status.zoom.us", "ZM", 2),
        "Atlassian Jira": ("page", "https://jira-software.status.atlassian.com", "TEAM", 2),
        "HubSpot": ("page", "https://status.hubspot.com", "HUBS", 2),
        "Dropbox": ("page", "https://status.dropbox.com", "DBX", 1),
        "Box": ("page", "https://status.box.com", "BOX", 1),
        "Notion": ("page", "https://www.notion-status.com", "", 1),
        "Figma": ("page", "https://status.figma.com", "FIG", 1),
        "Canva": ("page", "https://www.canvastatus.com", "", 1),
        "monday.com": ("page", "https://status.monday.com", "MNDY", 1),
        "Airtable": ("page", "https://status.airtable.com", "", 1),
    },
    "Shops and payments": {
        "Shopify": ("page", "https://www.shopifystatus.com", "SHOP", 3),
        "Stripe": ("page", "https://www.stripestatus.com", "", 3),
        "Twilio": ("page", "https://status.twilio.com", "TWLO", 2),
    },
    "Developers": {
        "GitHub": ("page", "https://www.githubstatus.com", "MSFT", 2),
        "Datadog": ("page", "https://status.datadoghq.com", "DDOG", 2),
        "New Relic": ("page", "https://status.newrelic.com", "", 1),
        "Docker": ("page", "https://www.dockerstatus.com", "", 1),
        "npm": ("page", "https://status.npmjs.org", "MSFT", 1),
        "PyPI": ("page", "https://status.python.org", "", 1),
        "Vercel": ("page", "https://www.vercel-status.com", "", 1),
        "Netlify": ("page", "https://www.netlifystatus.com", "", 1),
    },
    "AI": {
        "OpenAI": ("page", "https://status.openai.com", "", 2),
        "Claude": ("page", "https://status.claude.com", "ANT", 2),
    },
    "Social, media, games": {
        "Discord": ("page", "https://discordstatus.com", "", 1),
        "Reddit": ("page", "https://www.redditstatus.com", "RDDT", 1),
        "Epic Games": ("page", "https://status.epicgames.com", "", 1),
    },
}
SERVICES = {name: page for group in PAGES.values() for name, page in group.items()}
GROUP = {name: group for group, pages in PAGES.items() for name in pages}
STAGGER = 3                     # each round asks a third of the small ones; the big ones are asked every time

# Where the data centres stand, for the map: region: (country, latitude, longitude)
REGIONS = {
    "us-east-1": ("US", 38.9, -77.5), "us-east-2": ("US", 40.0, -83.0), "us-west-1": ("US", 37.4, -121.9), "us-west-2": ("US", 45.8, -119.7), "ca-central-1": ("CA", 45.5, -73.6), "ca-west-1": ("CA", 51.0, -114.1),
    "mx-central-1": ("MX", 20.6, -100.4), "sa-east-1": ("BR", -23.5, -46.6), "eu-west-1": ("IE", 53.3, -6.3), "eu-west-2": ("GB", 51.5, -0.1), "eu-west-3": ("FR", 48.9, 2.3), "eu-central-1": ("DE", 50.1, 8.7),
    "eu-central-2": ("CH", 47.4, 8.5), "eu-north-1": ("SE", 59.3, 17.8), "eu-south-1": ("IT", 45.5, 9.2), "eu-south-2": ("ES", 41.6, -0.9), "me-south-1": ("BH", 26.1, 50.5), "me-central-1": ("AE", 24.4, 54.5),
    "il-central-1": ("IL", 32.1, 34.8), "af-south-1": ("ZA", -33.9, 18.4), "ap-south-1": ("IN", 19.1, 72.9), "ap-south-2": ("IN", 17.4, 78.5), "ap-southeast-1": ("SG", 1.35, 103.8), "ap-southeast-2": ("AU", -33.9, 151.2),
    "ap-southeast-3": ("ID", -6.2, 106.8), "ap-southeast-4": ("AU", -37.8, 145.0), "ap-southeast-5": ("MY", 3.1, 101.7), "ap-southeast-7": ("TH", 13.8, 100.5), "ap-east-1": ("HK", 22.3, 114.2), "ap-east-2": ("TW", 25.0, 121.5),
    "ap-northeast-1": ("JP", 35.6, 139.8), "ap-northeast-2": ("KR", 37.5, 127.0), "ap-northeast-3": ("JP", 34.7, 135.5),
    "us-east1": ("US", 33.2, -80.0), "us-east4": ("US", 39.0, -77.5), "us-east5": ("US", 40.0, -83.0), "us-central1": ("US", 41.3, -95.9), "us-south1": ("US", 32.8, -96.8), "us-west1": ("US", 45.6, -121.2), "us-west2": ("US", 34.1, -118.2),
    "us-west3": ("US", 40.8, -111.9), "us-west4": ("US", 36.2, -115.1), "northamerica-northeast1": ("CA", 45.5, -73.6), "northamerica-northeast2": ("CA", 43.7, -79.4), "southamerica-east1": ("BR", -23.5, -46.6),
    "southamerica-west1": ("CL", -33.4, -70.7), "europe-west1": ("BE", 50.4, 3.8), "europe-west2": ("GB", 51.5, -0.1), "europe-west3": ("DE", 50.1, 8.7), "europe-west4": ("NL", 53.4, 6.8), "europe-west6": ("CH", 47.4, 8.5),
    "europe-west8": ("IT", 45.5, 9.2), "europe-west9": ("FR", 48.9, 2.3), "europe-west10": ("DE", 52.5, 13.4), "europe-west12": ("IT", 45.1, 7.7), "europe-north1": ("FI", 60.6, 27.2), "europe-central2": ("PL", 52.2, 21.0),
    "europe-southwest1": ("ES", 40.4, -3.7), "me-west1": ("IL", 32.1, 34.8), "me-central1": ("QA", 25.3, 51.5), "me-central2": ("SA", 26.4, 50.1), "africa-south1": ("ZA", -26.2, 28.0), "asia-east1": ("TW", 24.1, 120.5),
    "asia-east2": ("HK", 22.3, 114.2), "asia-northeast1": ("JP", 35.6, 139.8), "asia-northeast2": ("JP", 34.7, 135.5), "asia-northeast3": ("KR", 37.5, 127.0), "asia-south1": ("IN", 19.1, 72.9), "asia-south2": ("IN", 28.6, 77.2),
    "asia-southeast1": ("SG", 1.35, 103.8), "asia-southeast2": ("ID", -6.2, 106.8), "australia-southeast1": ("AU", -33.9, 151.2), "australia-southeast2": ("AU", -37.8, 145.0)}
PLANNED = re.compile(r"\b(?:maintenance|scheduled|planned|upcoming|deprecat\w*|end of (?:life|support))\b", re.I)
OVER = re.compile(r"^\W*(?:resolved|mitigated|completed)\b|\bresolved\]", re.I)
TAGS = re.compile(r"<[^>]+>")
WORD = {1: "minor problem", 2: "disruption", 3: "large outage"}


def _plain(text, most=300):
    return " ".join(TAGS.sub(" ", str(text or "")).split())[:most]


def aws(body):
    text = body.decode("utf-16" if body[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    for e in json.loads(text) or []:
        title, log = _plain(e.get("summary"), 160), e.get("event_log") or []
        if OVER.search(title) or str(e.get("status")) == "0" or PLANNED.search(title):
            continue
        region = (re.search(r"arn:aws:health:([\w-]*):", str(e.get("arn"))) or [0, ""])[1]
        hit = e.get("impacted_services") or {}
        level = {"1": 1, "2": 2, "3": 3}.get(str(e.get("status")), 1)
        what = e.get("service_name") or (f"{len(hit)} services" if len(hit) > 1 else "")
        yield {"id": str(e.get("arn")).rsplit("_", 1)[-1], "title": f"{title}{f', {what}' if what and what.lower() not in title.lower() else ''}", "level": level if len(hit) > 3 or level < 3 else 2, "since": parse_time(e.get("date")),
               "place": region, "where": e.get("region_name") or "", "text": _plain((log[-1] if log else {}).get("message"))}


def google(body):
    for e in json.loads(body):
        if e.get("end") or not e.get("id"):
            continue
        places = [p.get("id") for p in e.get("currently_affected_locations") or [] if p.get("id") in REGIONS]
        level = {"SERVICE_OUTAGE": 3, "SERVICE_DISRUPTION": 2, "SERVICE_INFORMATION": 1}.get(e.get("status_impact"), 1)
        yield {"id": e["id"], "title": _plain(e.get("external_desc"), 160), "level": level if e.get("severity") != "low" else 1, "since": parse_time(e.get("begin")), "place": places[0] if len(places) == 1 else "",
               "where": f"{len(places)} regions" if len(places) > 1 else "", "text": ", ".join(p.get("title", "") for p in (e.get("affected_products") or [])[:8]), "url": "https://status.cloud.google.com/" + str(e.get("uri") or "")}


def rss(body):
    for e in ET.fromstring(body).iter("item"):
        title, state = _plain(e.findtext("title"), 160), (e.findtext("status") or "").strip()
        if state.lower() in ("available", "resolved") or OVER.search(title) or PLANNED.search(title):
            continue
        from email.utils import parsedate_to_datetime
        try:
            since = parsedate_to_datetime(e.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            since = parse_time(e.findtext("pubDate"))
        if since and time.time() - since > 5 * 86400:       # the feed also keeps what is over
            continue
        text = _plain(e.findtext("description"))
        yield {"id": e.findtext("guid") or title, "title": title, "level": 3 if re.search(r"\b(?:outage|unavailable)\b", title + text, re.I) and re.search(r"multiple|global|all regions|worldwide", title + text, re.I) else 2,
               "since": since, "place": "", "where": "", "text": text, "url": e.findtext("link") or ""}


def slack(body):
    for e in json.loads(body).get("active_incidents") or []:
        if e.get("type") in ("incident", "outage"):
            yield {"id": str(e.get("id")), "title": _plain(e.get("title"), 160), "level": 3 if e.get("type") == "outage" else 2, "since": parse_time(e.get("date_created")), "place": "", "where": "", "text": ", ".join(e.get("services") or []), "url": e.get("url") or ""}


def page(body):
    for e in json.loads(body).get("incidents") or []:
        level = {"critical": 3, "major": 2, "minor": 1}.get(e.get("impact"), 0)
        if not level or e.get("status") in ("resolved", "postmortem", "completed") or PLANNED.search(e.get("name") or ""):
            continue
        if e.get("status") == "monitoring":         # repaired, they are only watching it
            level = max(1, level - 1)
        news = (e.get("incident_updates") or [{}])[0].get("body")
        yield {"id": str(e.get("id")), "title": _plain(e.get("name"), 160), "level": level, "since": parse_time(e.get("started_at") or e.get("created_at")), "place": "", "where": "", "text": _plain(news), "url": e.get("shortlink") or ""}


def atom(body):
    """Okta: one entry per disruption. The title says 'Resolved' when it is over."""
    ns = "{http://www.w3.org/2005/Atom}"
    for e in ET.fromstring(body).iter(ns + "entry"):
        title, since = _plain(e.findtext(ns + "title"), 160), parse_time(e.findtext(ns + "updated"))
        if not title or OVER.search(title) or PLANNED.search(title) or since and time.time() - since > 2 * 86400:
            continue
        link = e.find(ns + "link")
        yield {"id": e.findtext(ns + "id") or title, "title": title, "level": 1 if re.search(r"degrad|third", title, re.I) else 2, "since": since, "place": "", "where": "",
               "text": _plain(e.findtext(ns + "content") or e.findtext(ns + "summary")), "url": link.get("href", "") if link is not None else ""}


def trust(body):
    """Zscaler: a feed with the state of each entry and whether it was planned."""
    from email.utils import parsedate_to_datetime
    for e in ET.fromstring(body).iter("item"):
        title, state = _plain(e.findtext("title"), 160), (e.findtext("Status") or "").strip().lower()
        kind = f"{e.findtext('eventType') or ''} {e.findtext('category') or ''}"
        if state in ("resolved", "completed", "closed") or PLANNED.search(kind) or PLANNED.search(title):
            continue
        try:
            since = parsedate_to_datetime(e.findtext("startTime") or e.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            since = None
        if not since or time.time() - since > 3 * 86400 or since > time.time() + 600:
            continue
        yield {"id": e.findtext("guid") or title, "title": re.sub(r"\s+-\s+z\w+\.\w+.*$", "", title), "level": 2 if re.search(r"disrupt|outage|unavailab", kind + title, re.I) else 1, "since": since, "place": "", "where": "",
               "text": _plain(e.findtext("customerImpact") or e.findtext("summary") or e.findtext("description")), "url": e.findtext("link") or ""}


def salesforce(body):
    for e in json.loads(body) or []:
        hits = [i for i in e.get("IncidentImpacts") or [] if not i.get("endTime")]
        if not hits or e.get("status", "").lower() in ("resolved", "completed") or PLANNED.search(str(e.get("type") or "")):
            continue
        worst, places = 3 if any(i.get("type") == "serviceDisruption" and i.get("severity") == "major" for i in hits) else 2 if any(i.get("type") == "serviceDisruption" for i in hits) else 1, e.get("instanceKeys") or []
        if len(places) < 5:                         # one of many hundred instances
            worst = min(worst, 2 if len(places) > 1 else 1)
        news, what = (e.get("IncidentEvents") or [{}])[-1].get("message"), ", ".join(map(str, (e.get("serviceKeys") or [])[:4]))
        yield {"id": str(e.get("id")), "title": _plain(e.get("message") if isinstance(e.get("message"), str) else "", 160) or f"{'Disruption' if worst > 1 else 'Slower than usual'}{f' of {what}' if what else ''}", "level": worst,
               "since": min((t for i in hits if (t := parse_time(i.get("startTime")))), default=parse_time(e.get("createdAt"))), "place": "", "where": f"{len(places)} instances" if len(places) > 1 else "", "text": _plain(news),
               "url": f"https://status.salesforce.com/incidents/{e.get('id')}"}


READ = {"aws": aws, "google": google, "rss": rss, "slack": slack, "page": page, "atom": atom, "trust": trust, "salesforce": salesforce}


def digest(body, kind):
    """The open problems on a status page, as plain data. Runs in the process that reads the sources."""
    return list(READ[kind](body))


class CloudStatus(PollSource):
    kind = "data"
    # skip: names of services that do not interest you, for example [Discord, Reddit]
    defaults = {"interval": 420, "skip": [], "base": ""}

    def __init__(self, *args):
        super().__init__(*args)
        self.busy = set()                           # services with an open problem

    async def poll(self):
        limit, names = asyncio.Semaphore(4), [n for n in SERVICES if n.lower() not in {str(s).lower() for s in self.opt["skip"]}]
        number, self.turn = getattr(self, "turn", 0), getattr(self, "turn", 0) + 1
        if number and not self.opt["base"]:           # small services every third time, unless they report a problem
            names = [n for i, n in enumerate(names) if SERVICES[n][3] >= 3 or n in self.busy or i % STAGGER == number % STAGGER]

        async def ask(name):
            kind, url, ticker, weight = SERVICES[name]
            url = f"{self.opt['base']}/{name.replace(' ', '-').lower()}" if self.opt["base"] else url + ("/api/v2/incidents/unresolved.json" if kind == "page" else "")
            try:
                async with limit:
                    body = await self.get(url, timeout=40)
                found = await turn("status", body, kind=kind)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.problems[name] = f"{type(e).__name__}: {e}"
                return
            self.problems.pop(name, None)
            self.parts.ok(name)
            self.busy.add(name) if found else self.busy.discard(name)
            self.report(name, ticker, weight, found, SERVICES[name][1])
        await asyncio.gather(*(ask(n) for n in names))
        if names and all(n in self.problems for n in names):
            raise RuntimeError(f"no status page answered, e.g. {next(iter(self.problems.items()))}")

    def report(self, name, ticker, weight, found, home):
        now, worst, open_ = time.time(), 0, []
        home = {"AWS": "https://health.aws.amazon.com/health/status", "Azure": "https://azure.status.microsoft/en-us/status", "Google Cloud": "https://status.cloud.google.com", "Okta": "https://status.okta.com", "Zscaler": "https://trust.zscaler.com", "Salesforce": "https://status.salesforce.com", "Slack": "https://slack-status.com", "Microsoft 365": "https://status.cloud.microsoft"}.get(name, home)
        for x in found[:12]:
            age = now - (x["since"] or now)
            level = min(x["level"], weight)
            if age > 14 * 86400:                    # what has lasted for weeks is a state, not news
                level = 0
            elif age > 3 * 86400:
                level = min(level, 1)
            cc, lat, lon = REGIONS.get(x["place"], (None, None, None))
            where = x["where"] or x["place"]
            open_.append({"title": x["title"], "level": level, "since": x["since"], "where": where, "text": x["text"], "old": age > 14 * 86400})
            worst = max(worst, level)
            if level:
                self.sense(f"{name} {x['id']}", f"{name}: {x['title']}{f' ({where})' if where and where.lower() not in x['title'].lower() else ''}", level, 96, country=cc, lat=lat, lon=lon, begin=x["since"] or now, url=x.get("url") or home,
                           data={"service": name, "ticker_of": ticker, "word": WORD[level], "text": x["text"]})
        self.note(name, {"name": name, "group": GROUP[name], "ticker": ticker, "weight": weight, "level": worst, "open": sorted(open_, key=lambda o: -o["level"])[:6], "url": home})
