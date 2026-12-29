"""New in version 1.1."""
import asyncio
import json
import re
import time
from pathlib import Path

import aiohttp
import pytest

from aheadline import VERSION, analyse, config, door, investors, licences, outage, supply, web, whatif
from aheadline.sources import cloud_status
from aheadline.sources.investors import holdings

from test_extras import fake, full, news  # noqa: F401
from test_v7 import gather
from test_v9 import get
from test_web import signed_in, site  # noqa: F401

ROOT = Path(__file__).parent.parent


def test_no_personal_details_in_the_package():
    """Mail addresses only at example domains, private network addresses only the usual examples. Everything personal belongs into the settings."""
    found = []
    for f in ROOT.rglob("*"):
        if not f.is_file() or f.suffix in (".woff2", ".png", ".lock", ".pyc", ".gz") or f.name in ("files.sha256", "THIRD_PARTY_LICENCES.txt") or {"data", ".venv", ".git", ".pytest_cache", "__pycache__"} & set(f.relative_to(ROOT).parts[:-1]) - ({"data"} if "aheadline" in f.relative_to(ROOT).parts[:1] else set()) or f.name.startswith("config.yaml"):
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)", text):
            if m[0] == licences.OWNER["mail"] and (f.suffix in (".md", ".yml") or f.name in ("LICENSE", "NOTICE", "licences.py")):
                continue                            # the author wants to be named, but only where people read it
            if not re.fullmatch(r"example\.(?:com|org|net)|b\.(?:c|de)|raspberrypi\.local", m[1]) and m[0] != "git@github.com":
                found.append(f"{f.name}: {m[0]}")
        if f.suffix != ".json":
            for m in re.finditer(r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b(?!\.\d)", text):
                if len(m[0].split(".")) == 4 and not re.match(r"10\.8\.0\.|10\.0\.0\.|192\.168\.1(?:78)?\.", m[0]):
                    found.append(f"{f.name}: {m[0]}")
    assert not found


def test_contact_is_a_setting(tmp_path):
    base = {"sources": {}}
    assert config.parse(json.dumps(base))["user_agent"] == f"aheadline/{VERSION}"
    assert config.parse(json.dumps({**base, "contact": "https://example.org/bot"}))["user_agent"] == f"aheadline/{VERSION} (https://example.org/bot)"
    assert config.parse(json.dumps({**base, "user_agent": "newsradar/1.0 (you@example.com)"}))["contact"] == ""
    for bad in ("no address", "a@b.c)\r\nX: 1", "javascript:alert(1)"):
        with pytest.raises(config.ConfigError):
            config.parse(json.dumps({**base, "contact": bad}))
    path = tmp_path / "config.yaml"
    path.write_text("# mine\nversion: 10\nuser_agent: 'newsradar/1.0 (anna@example.org)'   # me\nsources: {}\n")
    config.upgrade(path, ROOT / "config.default.yaml")
    text, cfg = path.read_text(), config.load(path)
    assert cfg["contact"] == "anna@example.org" and "user_agent" not in text and "# mine" in text
    fresh = tmp_path / "new.yaml"
    config.upgrade(fresh, ROOT / "config.default.yaml")
    assert config.load(fresh)["contact"] == ""


@pytest.mark.parametrize("title, country, who", [
    ("Vodafone-Störung: Tausende Kunden ohne Internet", "DE", ["Vodafone Germany"]), ("Vodafone down: customers without signal", "GB", ["Vodafone UK"]), ("Vodafone outage", None, []),
    ("AT&T outage hits customers nationwide", "US", ["AT&T"]), ("Movistar sufre una caída masiva en España", "ES", ["Movistar Spain"]), ("Verizon shares down 3% after outage", "US", []),
    ("AT&T fined $950,000 over 911 outage", "US", []), ("Free concert goes down well in Paris", "FR", []), ("Orange juice prices up as harvest fails", "US", []),
    ("Orange network outage leaves customers without emergency calls", "FR", ["Orange France"]), ("Telekom Malaysia network failure hits Klang Valley", "MY", ["TM Malaysia"]),
    ("Netskope outage disrupts access for companies", None, ["Netskope"]), ("Instagram and Facebook are down", "US", ["Instagram", "Facebook"]), ("Power outage hits Cuba", "CU", []),
    ("Bell tolls as power outage hits Ottawa", "CA", []), ("Visa payment outage hits shops across Europe", None, ["Visa"]), ("Visa rules shut down for students", "US", [])])
def test_outages_in_headlines(title, country, who):
    assert [f["name"] for f, _, _ in outage.says(title, country)] == who


def test_outages_from_three_sides():
    now = time.time()
    story = lambda i, title, cc, outlets, h=1: {"id": i, "title": title, "country": cc, "outlets": outlets, "first": now - h * 3600, "last": now - 600}
    notes = [{"name": "Movistar Spain", "level": 2, "depth": 40, "since": now - 3600, "until": 0, "sensors": ["bgp", "ping-slash24"], "ts": now}]
    found = [story(1, "Movistar sufre una caída en España", "ES", 4), story(2, "T-Mobile outage resolved after four hours", "US", 5), story(3, "Verizon outage reported", "US", 1)]
    asked = [{"terms": [{"term": "verizon down"}], "places": ["US"], "from": {"google": 50000}}, {"terms": [{"term": "vodafone störung"}], "places": ["DE"], "from": {"google": 500}}]
    by = {x["name"]: x for x in outage.board(notes, found, asked, now)}
    assert by["Movistar Spain"]["level"] == 3 and by["Movistar Argentina"]["level"] == 0            # two sides that agree
    assert by["T-Mobile US"]["level"] == 0 and by["T-Mobile US"]["stories"][0]["over"]
    assert by["Verizon"]["level"] == 3 and by["Vodafone Germany"]["level"] == 1 and by["Vodafone UK"]["level"] == 0
    assert by["AT&T"]["seen"] is False                                                             # no reading is not the same as no outage
    names = [f["name"] for f in outage.watched()]
    assert len(names) == len(set(names)) and sum(f["group"] == "telecom" for f in outage.watched()) > 110
    assert {f["name"] for f in outage.watched() if f["group"] == "page"} <= set(cloud_status.SERVICES)
    nets = [n for f in outage.watched() for n in f["nets"]]
    assert len(nets) == len(set(nets)) and all(n.isdigit() for n in nets)


def test_outage_board(full, fake):  # noqa: F811
    news(full.service.radar, *[(f"Paper {n}", f"WhatsApp down worldwide, users report, part {n}") for n in range(7)], ("A", "Cloudflare outage hits websites"), ("B", "Cloudflare outage: websites offline"))
    gather(full, fake)
    d = full("GET", "/api/overview?hours=24")[1]["cyber"]
    loud, services = {x["name"]: x for x in d["loud"]}, {s["name"]: s for s in d["services"]}
    assert loud["Movistar Spain"]["level"] == 3 and loud["Movistar Spain"]["measured"]["depth"] == 62 and loud["Airtel"]["level"] == 1       # one sensor alone is a hint
    assert loud["Telstra"]["level"] == 0 and loud["Telstra"]["measured"]["until"] and "BT and EE" not in loud                                # over again, and a broken sensor
    assert loud["WhatsApp"]["level"] >= 2 and loud["WhatsApp"]["stories"]
    assert services["Okta"]["level"] == 2 and services["Zscaler"]["level"] == 1 and services["Zscaler"]["open"][0]["title"] == "Zscaler Cellular Connectivity Degradation" and len(services["Zscaler"]["open"]) == 1
    assert services["Salesforce"]["level"] == 3 and len(services["Salesforce"]["open"]) == 1 and services["Cloudflare"]["news"]["stories"]
    assert ["AT&T", "US", True] in d["calm"]["Telecom"] and ["Netskope", "", False] in d["calm"]["Security"]
    sensors = {x["title"] for x in full("GET", "/api/overview?hours=24")[1]["sensors"]}
    assert any(t.startswith("Movistar Spain: about 62%") for t in sensors)


def test_list_of_investors():
    all_ = investors.known()
    assert len(all_) > 170 and {x["kind"] for x in all_.values()} == set(investors.KINDS) == set(investors.ONE)
    for n, x in all_.items():
        assert x["country"] in analyse.countries() and x["about"] and x["link"].startswith("https://"), n
        assert all(share is None or 0 < share <= 100 for _, share in x["holds"]) and (not x["sec"] or x["sec"].isdigit()) and (not x["wikidata"] or x["wikidata"][1:].isdigit()), n
    by = {}
    for r in investors.starter():                   # nobody owns more than all of it
        by[r["owned"]] = by.get(r["owned"], 0) + (r["share"] or 0)
    assert not {k: v for k, v in by.items() if v > 101}
    assert investors.canonical("BlackRock, Inc.") == "BlackRock" and investors.canonical("Amancio Ortega (Pontegadea)") == "Pontegadea" and investors.canonical("BRK-B") == "Berkshire Hathaway"
    assert investors.canonical("Blackstone Minerals of somewhere quite different") == "Blackstone Minerals of somewhere quite different"
    assert investors.named("Citadel of Aleppo reopens") == () and investors.named("Ackman builds stake in Meta") == ("Pershing Square",) and investors.named("Apollo 11 anniversary") == ()


def test_shares_from_a_13f():
    table = lambda rows: f"<informationTable xmlns='http://x'>{rows}</informationTable>".encode()
    row = "<infoTable><nameOfIssuer>A CO</nameOfIssuer><value>{}</value><shrsOrPrnAmt><sshPrnamt>5</sshPrnamt></shrsOrPrnAmt>{}</infoTable>"
    assert holdings(table(row.format(10, "") + row.format(20, "") + row.format(99, "<putCall>Call</putCall>") + row.format("x", ""))) == [("A CO", 30.0, 10.0)]


def test_investors_are_renewed_and_shown(full, fake):  # noqa: F811
    news(full.service.radar, *[(o, "Warren Buffett's Berkshire Hathaway raises its stake in Chevron") for o in "ABCDEF"], *[(o, "Kering shares jump on report about new chief") for o in "ABCDE"])
    gather(full, fake)
    get = lambda path: full("GET", "/api/" + path)[1]
    rows = {r["name"]: r for r in get("investors")["rows"]}
    assert rows["Berkshire Hathaway"]["total"] == 101_000_000_000 and rows["Berkshire Hathaway"]["period"] == "2026-09-30" and rows["Berkshire Hathaway"]["news"] >= 1
    p = get("money?t=Berkshire Hathaway")
    top = {t["name"]: t for t in p["investor"]["report"]["top"]}
    assert top["Apple"]["ticker"] == "AAPL" and top["Apple"]["weight"] == 60.4 and next(t for t in top.values() if t["ticker"] == "GOOGL")["change"] == "new" and top["Chevron"]["change"] == -50 and top["Chevron"]["ticker"] == "CVX" and p["investor"]["report"]["gone"] == ["Bank of America"]
    assert "Nvidia" not in top and p["named"] and p["investor"]["link"].endswith("/Berkshire_Hathaway")
    assert get("money?t=BRK-B")["investor"]["name"] == "Berkshire Hathaway"
    pershing = get("money?t=Pershing Square")["investor"]                    # the number at the SEC belongs to somebody else: nothing is shown, and the log says why
    assert pershing["report"] is None and "Somebody Else" in str(full.service.radar.parts["investors"]["Pershing Square"].error)
    kering = get("money?t=KER.PA")
    artemis = next(o for o in kering["owners"] if o["name"] == "Groupe Artémis")
    assert artemis["share"] == 42.4 and artemis["source"] == "wikidata" and artemis["url"] == "https://www.wikidata.org/wiki/Q2866000" and sum(o["name"].startswith(("Pinault", "Groupe Art")) for o in kering["owners"]) == 1
    story = next(s for s in full("GET", "/api/overview?hours=24")[1]["stories"] if "Buffett" in s["title"])
    assert get(f"story/{story['id']}")["investors"][0]["name"] == "Berkshire Hathaway" and "roots" not in get(f"story/{story['id']}")
    web = get(f"web?hours=24&center=story:{story['id']}")
    assert any(n["type"] == "investor" and n["name"] == "Berkshire Hathaway" for n in web["nodes"])
    assert full("GET", "/api/web/find?hours=24&q=berkshire")[0] == 200


# --- guests and a shared page ----------------------------------------------------------------------

class Guest:
    """A second browser, with cookies of its own."""

    def __init__(self, base):
        self.base, self.cookies, self.loop = base, {}, asyncio.get_event_loop()

    def __call__(self, method, path, data=None, **headers):
        async def go():
            async with aiohttp.ClientSession(cookies=self.cookies, cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
                async with s.request(method, self.base + path, json=data, headers={"X-Aheadline": "1", **headers}) as r:
                    body = await r.read()
                    for k, c in r.cookies.items():
                        self.cookies[k] = c.value
                    return r.status, body, r.headers
        return self.loop.run_until_complete(go())


def test_guests_look_but_do_not_touch(full, fake):  # noqa: F811
    gather(full, fake)
    base = f"http://127.0.0.1:{full.service.cfg['web']['port']}"
    assert full("POST", "/api/guests", json={"op": "invite", "name": "", "days": 5})[0] == 400 and full("POST", "/api/guests", json={"op": "invite", "name": "Anna", "days": 0})[0] == 400
    code = full("POST", "/api/guests", json={"op": "invite", "name": "Anna", "days": 7})[1]["code"]
    assert door.CODE.fullmatch(code) and code not in (Path(full.service.cfg["database"]).parent / "guests.json").read_text()
    g = Guest(base)
    assert g("GET", "/api/overview")[0] == 401 and g("POST", "/api/login", {"password": code[:-1] + ("a" if code[-1] != "a" else "b")})[0] == 401
    status, _, headers = g("POST", "/api/login", {"password": code})
    assert status == 200 and "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
    for path in ("overview?hours=24", "meta", "supply", "investors", "money", "vitals", "energy", "web?hours=24", "ahead", "about", "coverage", "search?q=port"):
        assert g("GET", "/api/" + path)[0] == 200, path
    m = json.loads(g("GET", "/api/meta")[1])
    assert m["guest"]["name"] == "Anna" and not m["ai"] and full("GET", "/api/meta")[1]["guest"] is None
    # every address of the program that is not on the short list is closed, whatever will be added later
    routes = {(r.method, r.resource.canonical) for r in full.app.router.routes() if r.resource and r.resource.canonical.startswith("/api/")}
    closed = 0
    for method, path in sorted(routes):
        concrete = re.sub(r"\{thing\}", "cotton", re.sub(r"\{(?:id|n)\}", "1", re.sub(r"\{\w+\}", "x", path)))
        if method in ("GET", "POST") and path not in ("/api/login", "/api/hello", "/api/logout", "/api/feedback", "/api/oops") and (method == "POST" or not door.GUEST.fullmatch(concrete)):
            assert g(method, concrete, {} if method == "POST" else None)[0] == 403, (method, path)
            closed += 1
    assert closed > 30
    text = " ".join(g("GET", "/api/" + p)[1].decode() for p in ("meta", "overview?hours=24", "about"))
    assert "@" not in re.sub(r"[\w.]+@example", "", full.service.cfg["contact"]) or full.service.cfg["contact"] not in text
    assert g("POST", "/api/feedback", {"text": "The map is great", "page": "world"})[0] == 200 and g("POST", "/api/feedback", {"text": " "})[0] == 400
    d = full("GET", "/api/guests")[1]
    assert d["feedback"][0]["who"] == "Anna" and d["guests"][0]["seen"] and "stock_prices" in d["private"]
    assert not any(s.get("guest") for s in full("GET", "/api/sessions")[1]["sessions"])
    full("POST", "/api/guests", json={"op": "remove", "id": d["guests"][0]["id"]})
    assert g("GET", "/api/overview")[0] == 401 and g("POST", "/api/login", {"password": code})[0] == 401
    late = full("POST", "/api/guests", json={"op": "invite", "name": "Ben", "days": 1})[1]["code"]
    b = Guest(base)
    assert b("POST", "/api/login", {"password": late})[0] == 200
    guests = full.app[web.GUESTS]
    next(iter(guests.all.values()))["until"] = time.time() - 1
    assert b("GET", "/api/overview")[0] == 401 and not json.loads(b("GET", "/api/hello")[1])["signed_in"]


def test_feedback_has_limits(tmp_path):
    f = door.Feedback(tmp_path / "x.db")
    for n in range(30):
        f.add("a", f"text {n}", "world")
    with pytest.raises(config.ConfigError):
        f.add("a", "one more", "world")
    f.add("b", "x" * 9000, "p" * 900)
    assert len(f.list()) == 31 and len(f.list()[0]["text"]) == 2000 and oct(f.path.stat().st_mode)[-3:] == "600"


def test_public_page_and_shared_sources():
    base = {"sources": {"stock_prices": {"type": "stock_prices"}, "gdelt": {"type": "gdelt"}, "weather": {"type": "weather"}}}
    c = config.parse(json.dumps({**base, "web": {"public": "radar.example.org", "https": True, "host": "0.0.0.0"}}))
    assert c["web"]["host"] == "127.0.0.1" and not c["web"]["https"] and not c["sources"]["stock_prices"]["enabled"] and not c["sources"]["weather"]["enabled"] and c["sources"]["gdelt"]["enabled"]
    assert config.parse(json.dumps(base))["sources"]["stock_prices"]["enabled"] and not config.parse(json.dumps({**base, "web": {"shared": True}}))["sources"]["stock_prices"]["enabled"]
    for bad in ({"public": "https://radar.example.org"}, {"public": "radar.example.org:443"}, {"public": "localhost"}, {"shared": "yes"}, {"imprint": "javascript:x"}):
        with pytest.raises(config.ConfigError):
            config.parse(json.dumps({**base, "web": bad}))


def test_behind_a_proxy(full):  # noqa: F811
    c = full.service.cfg["web"]
    base = f"http://127.0.0.1:{c['port']}"
    full.service.cfg = {**full.service.cfg, "web": {**c, "public": "radar.example.org"}}
    try:
        g = Guest(base)
        assert g("GET", "/api/hello", Host="evil.example.com")[0] == 421
        status, _, headers = g("GET", "/api/hello", Host="radar.example.org")
        assert status == 200 and headers["Strict-Transport-Security"] and "noindex" in headers["X-Robots-Tag"]
        for n in range(5):                          # the address that the proxy noted counts, not what a stranger claims before it
            assert g("POST", "/api/login", {"password": "wrong one"}, **{"X-Forwarded-For": f"10.0.0.{n}, 203.0.113.9"})[0] == 401
        assert g("POST", "/api/login", {"password": "wrong one"}, **{"X-Forwarded-For": "10.0.0.9, 203.0.113.9"})[0] == 429
        assert g("POST", "/api/login", {"password": "wrong one"}, **{"X-Forwarded-For": "198.51.100.7"})[0] == 401
        code = full.app[web.GUESTS].invite("Cem", 3)
        cookie = g("POST", "/api/login", {"password": code}, **{"X-Forwarded-For": "198.51.100.8"})[2]["Set-Cookie"]
        assert cookie.startswith("__Host-session=") and "Secure" in cookie and "Domain" not in cookie and "Path=/" in cookie
    finally:
        full.service.cfg = {**full.service.cfg, "web": c}


def test_licences_are_complete():
    from aheadline import licences, sources
    assert set(licences.SOURCES) == set(sources.available()) and {x[0] for x in licences.SOURCES.values()} <= set(licences.USES)
    assert (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8") == licences.document()
    for name in ("requirements", "requirements-translate", "requirements-meaning"):
        assert set(re.findall(r"^([A-Za-z0-9_.-]+)==", (ROOT / f"{name}.lock").read_text(), re.M)) <= set(licences.SOFTWARE)
    page = (ROOT / "aheadline/static/index.html").read_text()
    modules = {m for f in (ROOT / "aheadline/static").glob("*.js") for m in re.findall(r'from "\./(\w+)\.js"', f.read_text(encoding="utf-8"))}
    assert modules == set(re.findall(r'modulepreload" href="/static/(\w+)\.js', page))


# --- the supply chain engine ----------------------------------------------------------------------------------

PAPERS = ("Reuters", "BBC", "AP", "DW", "NHK", "AFP", "CNBC", "Guardian", "Hindu")
STRIKE = "Israel kills Hezbollah military chief in Lebanon attack"
HORMUZ = "Iran closes Strait of Hormuz to oil tankers after attack"
CUBA = "US Navy blockade of Cuba stops all ships in Florida Strait"
RUSSIA = "Ukraine drones destroy Russia oil export terminal at Novorossiysk"
FLOOD = "Floods in Bangladesh stop garment factories in Gazipur"


def matters(full, thing):  # noqa: F811
    return {r["title"]: r for r in get(full, f"/api/supply/{thing}")["now"]}


def test_routes_and_energy_reach_the_clothes_and_a_killed_commander_does_not(full, fake):  # noqa: F811
    for title in (STRIKE, HORMUZ, CUBA, RUSSIA, FLOOD):
        news(full.service.radar, *((o, title) for o in PAPERS))
    now = matters(full, "clothes")
    assert STRIKE not in now and {HORMUZ, RUSSIA, FLOOD} <= set(now), list(now)
    assert next(iter(now)) == FLOOD                                       # where they are sewn comes before the oil far up the chain
    way = [p["id"] for p in now[HORMUZ]["path"]]
    assert way[0] in ("oil", "gas") and way[-1] == "clothes" and len(way) >= 3 and "Hormuz" in now[HORMUZ]["why"]
    assert now[FLOOD]["strong"] > now[HORMUZ]["strong"] > 0.07
    oil = matters(full, "oil")
    assert {HORMUZ, RUSSIA} <= set(oil) and STRIKE not in oil and oil[HORMUZ]["strong"] > now[HORMUZ]["strong"]       # weaker with every step
    assert CUBA in {t for i in ("cotton", "soy", "gas", "oil", "wheat", "maize") if i in supply.things() for t in matters(full, i)}


def test_words_that_only_sound_like_a_supply_chain():
    def found(title, group="politics", topic="politics", cc="", score=60):
        return supply.sources({"raw": {"title": title}, "group": group, "topic": topic, "country": cc, "countries": [cc] if cc else [], "impact": {"score": score}})
    assert not found("Man drowned in a steel pool", "crime", "crime", "US", 20)
    assert not any(x["how"] == "route" for x in found("Undersea data cable cut in the Red Sea", "cyber", "tech", "YE").values())
    assert any(x["how"] == "route" for x in found("Houthis attack ships in the Red Sea", "conflict", "conflict", "YE").values())
    harbour = found("Dockers strike shuts port of Rotterdam", "economy", "economy", "NL")
    assert "freight" in harbour and not any(x["how"] == "place" for x in harbour.values())
    assert not any(x["how"] == "place" for x in found("Two uranium ETFs to buy now in Kazakhstan", "economy", "economy", "KZ").values())


def test_what_if_a_strait_closes():
    """The first losses are the shares that pass there, not a guess."""
    six = next(n for n, name in supply.SEAS.items() if "Hormuz" in name)
    r = whatif.run("route", str(six), 100, {})
    at_once, after = {t["id"]: t for t in r["first"]}, {t["id"]: t for t in r["later"]}
    assert "20%" in at_once["oil"]["why"] and "gas" in at_once
    assert "clothes" in after or "polyester" in after, list(after)
    half = {t["id"]: t for t in whatif.run("route", str(six), 50, {})["first"]}
    assert "oil" in half
