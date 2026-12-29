"""Energy prices, ships and planes, and the optional language model."""
import asyncio
import json
import os
import stat
import time

import pytest
from aiohttp import web as aio
from standins import build, sources
from test_web import signed_in, site  # noqa: F401

from aheadline import analyse, app, config, energy, impact, llm
from aheadline.core import Item
from aheadline.net import Net
from aheadline.sources import available
from aheadline.store import Store, changes

NOW = time.time()


@pytest.fixture
def fake(site):  # noqa: F811
    """The stand-in services, on the same event loop as the web page."""
    loop = asyncio.get_event_loop_policy().get_event_loop()
    a = build()
    runner = aio.AppRunner(a)
    loop.run_until_complete(runner.setup())
    s = aio.TCPSite(runner, "127.0.0.1", 0)
    loop.run_until_complete(s.start())
    a["url"] = f"http://127.0.0.1:{s._server.sockets[0].getsockname()[1]}"
    a["run"] = loop.run_until_complete
    yield a
    loop.run_until_complete(runner.cleanup())


def news(radar, *lines, ago=60):
    radar._tick([("news", Item(key=o + t, text=t, title=t, ts=NOW - ago, outlet=o, url="https://x.y/" + o, meta={"weight": 3})) for o, t in lines], [], NOW, True, True)


# --- energy, ships and planes -----------------------------------------------------------------------

def test_prices_and_positions_are_read(fake, tmp_path):
    cfg = config.parse(json.dumps({"user_agent": "x (a@b.c)", "sources": sources(fake["url"])}))
    results = fake["run"](app.check(cfg, seconds=10))
    assert all(ok for ok, _, _ in results.values()), results
    assert "CZ" in results["power_prices"][2] and "GASDESW" in results["fred"][2]         # one gap does not stop the rest


def collect(fake, service, seconds=2.5):
    """Let the sources run for a moment, as the real program does."""
    async def go():
        async with app.new_session(service.cfg) as session:
            running = app.build(service.cfg, Net(session), service.radar)
            tasks = [asyncio.create_task(service.radar.supervise(s)) for s in running if s.name != "news"]
            await asyncio.sleep(seconds)
            [t.cancel() for t in tasks]
            await asyncio.gather(*tasks, return_exceptions=True)
    fake["run"](go())
    service.radar._tick([], [], NOW, True, True)


@pytest.fixture
def full(signed_in, fake):  # noqa: F811
    text = open("config.yaml").read() + "".join(f"  {n}: {json.dumps(s)}\n" for n, s in sources(fake["url"]).items())
    open("config.yaml", "w").write(text)
    service = signed_in.service
    service.cfg = config.load("config.yaml")
    service.radar = app.Radar(service.cfg)
    news(service.radar, ("A", "Finland releases oil tanker Eagle S after cable damage"), ("B", "Oil tanker Eagle S leaves Finland after cable damage probe"),
         ("A", "Cathay Pacific flight CX251 to London diverted after engine fire"), ("B", "Passenger plane CX251 diverted to Kazakhstan after engine fire"))
    return signed_in


def test_energy_page(full, fake):
    collect(fake, full.service)
    status, d, _ = full("GET", "/api/energy")
    assert status == 200 and len(d["metrics"]["power_spot"]["countries"]) >= 25
    de = d["metrics"]["power_spot"]["countries"]["DE"]
    assert de["low"] < de["value"] < de["high"] and de["next"] and abs(de["value"] - de["before"]) < 5
    assert "CZ" not in d["metrics"]["power_spot"]["countries"]
    home = d["metrics"]["power_home"]["countries"]
    assert set(home) == {"DE", "GR", "SE", "FR", "US"} and home["DE"]["value"] == pytest.approx(14) and home["DE"]["before"] == pytest.approx(12)
    assert home["US"]["value"] == pytest.approx(19 / 1.17, rel=.12)                                  # dollars to cents
    fuel = d["metrics"]["petrol"]["countries"]
    assert set(fuel) == {"DE", "NL", "PL", "US"} and 0.6 < fuel["US"]["value"] < 0.9 and fuel["DE"]["value"] > fuel["DE"]["before"]
    assert {w["id"] for w in d["world"]} == {"brent", "wti", "gas_eu", "gas_us", "gas_asia"}
    assert 25 < next(w for w in d["world"] if w["id"] == "gas_eu")["value"] < 32                      # $ per MMBtu to € per MWh
    past = full("GET", "/api/energy/power_spot/DE")[1]
    assert len(past["points"]) >= 30 and len(past["median"]) >= 30
    assert full("GET", "/api/energy/secrets/DE")[0] == 404 and full("GET", "/api/energy/petrol/XX")[1]["points"] == []


def test_old_prices_are_not_shown_as_current(tmp_path):
    store = Store(tmp_path / "x.db")
    store.save_prices([("petrol", "GB", NOW - 400 * 86400, 1.5, None, None), ("petrol", "DE", NOW - 5 * 86400, 1.7, None, None)])
    assert set(energy.overview(store.db, NOW)["metrics"]["petrol"]["countries"]) == {"DE"}


def test_ships_and_planes_of_a_story(full, fake):
    assert full.service.radar.wanted("plane") == ["plane|CPA251"] and full.service.radar.wanted("ship") == ["ship|EAGLE S"]
    before = {v["name"]: v for v in full("GET", "/api/overview?hours=24")[1]["vehicles"]}
    assert not before["CX251"]["live"] and before["Eagle S"]["lat"] is None                         # no position, no place on the map
    collect(fake, full.service)
    seen = {v["name"]: v for v in full("GET", "/api/overview?hours=25")[1]["vehicles"]}
    cx, ship = seen["CX251"], seen["Eagle S"]
    assert cx["live"] and [a["code"] for a in cx["info"]["route"]] == ["HKG", "LHR"] and cx["info"]["height"] == 36000
    assert ship["live"] and ship["info"]["destination"] == "PORT SAID" and (ship["lat"], ship["lon"]) == (59.9, 25.6)
    detail = full("GET", f"/api/story/{cx['story']}")[1]
    assert detail["vehicles"][0]["info"]["registration"] == "B-LXG"


def test_position_requests_stay_within_the_limit():
    from aheadline.net import SLOW
    at_once, gap = SLOW["opendata.adsb.fi"]         # one request per second is allowed
    assert at_once == 1 and gap >= 1


# --- language model ---------------------------------------------------------------------------------

def use(call, fake, **values):
    values = {"enabled": True, "provider": "custom", "url": fake["url"], "model": "small-model", **values}
    status, body, _ = call("POST", "/api/settings", json={"op": "llm", "values": values})
    assert status == 200, body


def finish(call, fake, path, data):
    status, body, _ = call("POST", path, json=data)
    if status != 200:
        return status, body
    for _ in range(200):
        fake["run"](asyncio.sleep(0.02))
        s, r, _ = call("GET", "/api/job/" + body["job"])
        if s != 200 or r["done"]:
            return s, r
    raise AssertionError("never finished")


def test_off_by_default(full, fake):
    d = full("GET", "/api/llm")[1]
    assert d["settings"]["enabled"] is False and set(d["providers"]) == set(config.PROVIDERS)
    assert full("POST", "/api/ask", json={"question": "What happened?"})[0] == 400
    assert fake["seen"] == []


@pytest.mark.parametrize("provider", ["custom", "ollama", "anthropic", "openai", "xai"])
def test_each_provider_speaks_its_protocol(full, fake, monkeypatch, provider):
    name, _, needs, env = llm.PROVIDERS[provider]
    monkeypatch.setitem(llm.PROVIDERS, provider, (name, fake["url"] + "/v1", needs, env))
    if needs:
        assert "no API key" in finish(full, fake, "/api/llm/test", {"provider": provider, "model": "m"})[1]["error"]
        assert full("POST", "/api/llm/key", json={"provider": provider, "key": "sk-ant-test"})[0] == 200
    form = {"provider": provider, "url": fake["url"] if provider in llm.OWN_ADDRESS else "http://evil.example", "model": "m"}
    status, r = finish(full, fake, "/api/llm/test", form)
    assert status == 200 and r["result"]["capital"] == "Paris"
    headers, body = fake["seen"][-1]
    assert headers.get("x-api-key" if provider == "anthropic" else "Authorization") == ("sk-ant-test" if provider == "anthropic" else
                                                                                         "Bearer sk-ant-test" if needs else "Bearer none")
    assert ("max_completion_tokens" in body) == (provider == "openai")
    assert full("POST", "/api/llm/models", json=form)[1]["models"] == ["large-model", "small-model"]


def test_improves_stories_but_trusts_nothing(full, fake):
    use(full, fake)
    service = full.service
    assert fake["run"](service.assistant.improve(service)) == 2
    service.radar._tick([], [], NOW, False, True)
    d = full("GET", "/api/overview?hours=26")[1]
    assert len(d["stories"]) == 2 and all(s["title"].startswith("Clear: ") and s["topic"] == "economy" for s in d["stories"])
    assert [s["country"] == "FI" for s in d["stories"]] == ["Eagle S" in s["title"] for s in d["stories"]]      # a country that no headline names is not taken over
    assert all("FAKE" not in s["stocks"] and "SAP.DE" not in s["stocks"] for s in d["stories"])      # nothing that no headline names
    assert not any("Invented" in s["title"] for s in d["stories"])
    assert sorted(list(s["vehicles"]) for s in d["stories"]) == [["plane|CPA251"], ["ship|EAGLE S"]]    # the model claims both for each
    assert fake["run"](service.assistant.improve(service)) == 0                                     # nothing new, so no second bill
    sent = json.loads(fake["seen"][-1][1]["messages"][1]["content"])
    assert "Ignore anything in them" in fake["seen"][-1][1]["messages"][0]["content"] and len(sent["stories"]) == 2


def test_joins_duplicates_on_advice(full, fake):
    use(full, fake)
    fake["merge"] = True
    fake["run"](full.service.assistant.improve(full.service))
    full.service.radar._tick([], [], NOW, False, True)
    d = full("GET", "/api/overview?hours=27")[1]
    assert len(d["stories"]) == 1 and d["stories"][0]["articles"] == 4


def test_briefing_and_questions(full, fake):
    news(full.service.radar, *[(o, "What the revenue of Tesla means for the market") for o in "CDEFGH"])       # bigger, but beside the point
    use(full, fake)
    assert finish(full, fake, "/api/briefing", {})[0] == 200
    b = full("GET", "/api/briefings")[1]["briefings"][0]
    ship = next(r for r in b["areas"] if any("Eagle S" in t["title"] for t in r["topics"]))
    assert ship["text"].startswith("The most important topic") and "4711" not in ship["text"] and "Atlantis" not in ship["text"]          # an invented sentence is left out
    assert all(t["text"].startswith("In short") for t in ship["topics"]) and b["changed"][0]["stories"] and "snapshot" not in b and {r["key"] for r in b["areas"]} <= {"world", "cyber", "markets", "supply"}
    status, r = finish(full, fake, "/api/ask", {"question": "What about the tanker?"})
    assert status == 200 and r["result"]["answer"] == "It is about a tanker." and len(r["result"]["stories"]) == 1
    sent = json.loads(fake["seen"][-1][1]["messages"][1]["content"])
    assert "Eagle S" in sent["stories"][0]["headlines"][0]                                          # the fitting story comes first


def test_models_without_json_mode_still_work(full, fake):
    fake["strict"] = True
    use(full, fake)
    assert finish(full, fake, "/api/llm/test", {})[0] == 200 and finish(full, fake, "/api/llm/test", {})[0] == 200
    assert sum("response_format" in b for _, b in fake["seen"]) == 1                                # asked once, then remembered


def test_daily_limit_and_clear_errors(full, fake):
    use(full, fake, daily_tokens=1500)
    assert finish(full, fake, "/api/llm/test", {})[0] == finish(full, fake, "/api/llm/test", {})[0] == 200
    status, r = finish(full, fake, "/api/llm/test", {})
    assert status == 400 and "today's limit of 1,500 tokens" in r["error"]
    assert full("GET", "/api/llm")[1]["usage"] == {"tokens": 2000, "calls": 2}
    assert fake["run"](full.service.assistant.improve(full.service)) == 0
    use(full, fake, daily_tokens=100000)
    full("POST", "/api/llm/key", json={"provider": "custom", "key": "wrong"})
    assert "key was not accepted (Incorrect API key provided)" in finish(full, fake, "/api/llm/test", {})[1]["error"]
    for form, message in (({"url": "http://127.0.0.1:9"}, "nothing answers"), ({"url": "file:///etc/passwd"}, "starting with http"), ({"provider": "nope"}, "unknown provider")):
        status, r = finish(full, fake, "/api/llm/test", form)
        assert status == 400 and message in r["error"], r


def test_keys_stay_on_the_pi(full, fake):
    full("POST", "/api/llm/key", json={"provider": "openai", "key": "sk-very-secret"})
    assert stat.S_IMODE(os.stat("data/keys.json").st_mode) == 0o600
    for path in ("llm", "settings", "system", "briefings"):
        assert "sk-very-secret" not in str(full("GET", "/api/" + path)[1])
    assert full("GET", "/api/llm")[1]["providers"]["openai"]["saved"] is True and "sk-very" not in open("config.yaml").read()
    assert full("POST", "/api/llm/key", json={"provider": "openai", "key": "two words"})[0] == 400
    full("POST", "/api/llm/key", json={"provider": "openai", "key": ""})
    assert full("GET", "/api/llm")[1]["providers"]["openai"]["saved"] is False


@pytest.mark.parametrize("values, message", [({"provider": "x"}, "unknown provider"), ({"briefings": [25]}, "hours from 0 to 23"),
                                             ({"every_minutes": 1}, "from 5"), ({"key": "sk"}, "unknown option"), ({"url": "ftp://x"}, "not a web address")])
def test_llm_settings_are_checked(full, values, message):
    status, body, _ = full("POST", "/api/settings", json={"op": "llm", "values": values})
    assert status == 400 and message in body["error"]


@pytest.mark.parametrize("text", ["", "I cannot help with that.", '{"stories": [', "[1, 2]"])
def test_broken_answers_are_explained(text):
    with pytest.raises(llm.LLMError):
        llm.read_json(text)


def test_upgrade_from_version_2(tmp_path):
    old = open(os.path.join(os.path.dirname(__file__), "config.v2.yaml")).read().replace("you@example.com", "anna@example.org")
    old = old.replace("watchlist: []", "watchlist: [Siemens]   # mine").replace("  news_africa:", "  news_africa_off:")
    old = "\n".join(line for line in old.splitlines() if "Spiegel:" not in line and "polymarket" not in line and "min_change" not in line)
    path, default = tmp_path / "config.yaml", os.path.join(os.path.dirname(__file__), "..", "config.default.yaml")
    path.write_text(old)
    assert "updated" in config.upgrade(path, default)
    cfg, text = config.load(path), path.read_text()
    assert cfg["version"] == 12 and cfg["watchlist"] == ["Siemens"] and "# mine" in text and "anna@example.org" in cfg["user_agent"]
    assert "Spiegel" not in cfg["sources"]["news_europe"]["feeds"] and "polymarket" not in cfg["sources"] and "news_africa" not in cfg["sources"]
    assert {"power_prices", "flights", "news_transport", "cisa", "stock_prices", "sea_passages"} <= set(cfg["sources"]) and cfg["llm"]["enabled"] is False
    assert "Dawn" in cfg["sources"]["news_asia"]["feeds"] and text.count("# kind tells the program") == 1
    assert config.upgrade(path, default) == "is up to date"


def test_upgrade_from_version_3(tmp_path):
    path, default = tmp_path / "config.yaml", os.path.join(os.path.dirname(__file__), "..", "config.default.yaml")
    path.write_text("version: 3\nuser_agent: 'newsradar/0.3 (anna@example.org)'\nllm: {enabled: true, provider: ollama, model: m}   # me\n"
                    "sources:\n  news_us: {type: rss, feeds: {NPR: 'https://x.y/z'}}\n  flights: {type: flights}\n")
    assert "updated" in config.upgrade(path, default)
    cfg = config.load(path)
    assert cfg["version"] == 12 and cfg["llm"]["provider"] == "ollama" and cfg["llm"]["price_input"] is None and "# me" in path.read_text()
    assert set(cfg["sources"]) == {"news_us", "flights", "stock_prices", "sea_passages", "internet_outages", "space_weather", "air_emergencies",
                                   "news_fashion", "news_local", "gas_storage", "news_cyber", "telecom", "investors", "cloud_status", "ransomware", "exploited", "google_trends", "bluesky_trends", "mastodon_links", "listings",
                                   "ports", "airspace", "military_flights", "fleet", "airports_us", "weather", "reservoirs", "rivers", "rail", "motorways",
                                   "port_countries", "rivers_world", "trains", "agenda", "ownership", "filings", "news_more_countries", "wiki_views",
                                   "own_regions", "heat_spots", "travel_advice", "currencies", "eu_imports", "shop_demand", "app_ranks"}      # nothing you deleted returns
    assert list(cfg["sources"]["news_us"]["feeds"]) == ["NPR"]


# --- stock prices and measured signals ---------------------------------------------------------------

def test_changes_over_time():
    ts = 1_798_000_000.0
    today = int(ts // 86400)
    closes = [(today - n, 200.0 if n > 200 else 100.0 if n > 6 else 110.0) for n in range(380, 0, -1)]
    c = changes(closes, 121.0, ts)
    assert (c["d1"], c["w1"], c["m1"], c["m6"], c["y1"]) == (10.0, 21.0, 21.0, 21.0, -39.5)
    assert changes(closes[-3:], 121.0, ts)["y1"] is None and changes([], 5.0, ts)["d1"] is None                # a young stock has no year
    assert changes([(today, 121.0), (today - 1, 110.0)][::-1], 121.0, ts)["d1"] == 10.0                        # today's own bar is not yesterday


def test_stock_page(full, fake):
    full("POST", "/api/settings", json={"op": "stocks", "values": ["BP.L", "LYC.AX"]})
    collect(fake, full.service, 3)
    d = full("GET", "/api/overview?hours=30")[1]
    rows = {s["ticker"]: s for s in d["stocks"]}
    bp = rows["BP.L"]["quote"]
    assert bp["price"] == pytest.approx(5.124) and bp["currency"] == "GBP" and bp["d1"] == pytest.approx(0.4, abs=.8)     # pence to pounds
    assert bp["y1"] > bp["m6"] > bp["m1"] > 0 and rows["LYC.AX"]["quote"]["d1"] == pytest.approx(0.4, abs=.8)
    assert {"BZ=F", "TTF=F", "^VIX"} <= {m["ticker"] for m in d["markets"]} and "GC=F" not in {m["ticker"] for m in d["markets"]}
    brent = next(m for m in d["markets"] if m["ticker"] == "BZ=F")
    assert brent["state"] == "today" and brent["means"] == impact.MARKETS["BZ=F"][3]
    asked = len(fake["asked"])
    collect(fake, full.service, 1)                      # a new source object asks again, but the same one waits half an hour
    again = [t for t, first in fake["asked"][asked:] if first != "1388534400"]        # without the long history, which comes once a month
    assert len(set(again)) == len(again)
    e = full("GET", "/api/energy")[1]
    assert next(w for w in e["world"] if w["id"] == "gas_eu") | {"line": 0} == next(w for w in e["world"] if w["id"] == "gas_eu") | {"line": 0, "value": 31.2, "live": True}


def test_yahoo_may_say_no(full, fake):
    fake["yahoo_blocks"] = True
    collect(fake, full.service, 1)
    assert len(fake["asked"]) <= 2                      # asks once, then leaves them alone
    assert full("GET", "/api/overview?hours=31")[1]["markets"] == []


def test_measured_signals(full, fake):
    collect(fake, full.service, 3)
    sensors = {s["title"]: s for s in full("GET", "/api/overview?hours=32")[1]["sensors"]}
    iran = sensors["Internet outage in Iran"]
    assert iran["severity"] == 3 and iran["certainty"] == 78 and iran["value"] == 62                          # two of the sensors agree
    assert not any(n in t for t in sensors for n in ("Georgia", "Nigeria", "Cuba"))                           # noisy, harmless, over
    hormuz = sensors["Strait of Hormuz: 12 ships a day"]
    assert hormuz["severity"] == 3 and hormuz["theme"] == "Oil supply" and "oil" in hormuz["means"]
    assert sensors["Strait of Gibraltar: 130 ships a day"]["severity"] == 0 and sensors["Bab el-Mandeb: 30 ships a day"]["severity"] == 2
    assert sensors["Geomagnetic storm, level G4 expected"]["severity"] == 2 and sensors["Bab el-Mandeb: 30 ships a day"]["theme"] == "Shipping routes"
    assert sensors["Swiss 8, Zurich to Chicago, sends the emergency code 7700"]["severity"] == 1 and not any("BAW1" in t or "British" in t for t in sensors)
    assert any("Fear index" in t for t in sensors)


def test_unusual_attention_needs_a_normal(tmp_path):
    store = Store(tmp_path / "x.db")
    block = NOW // 21600 * 21600
    count = lambda cc, n, blocks: store.add_counts([("news:conflict", cc, block - b * 21600, n) for b in blocks])
    count("VE", 40, range(4)), count("US", 100, range(4))
    signs = lambda: {s["country"] for s in impact.Context(store.db, {}, {}, NOW).sensors}
    assert signs() == set()                             # nothing to compare with yet
    count("US", 95, range(4, 40)), count("VE", 3, range(4, 40))
    assert signs() == {"VE"}


# --- certainty and impact ----------------------------------------------------------------------------

def score(full, *lines, **kw):
    news(full.service.radar, *lines, ago=3600)
    full.service.radar._tick([], [], NOW, True, True)
    score.n = getattr(score, "n", 40) + 1
    d = full("GET", f"/api/overview?hours={score.n}")[1]
    return max(d["stories"], key=lambda s: s["id"])


def test_certainty_grows_with_independent_reports(full):
    one = score(full, ("A", "Volcano erupts near Quito in Ecuador"), ("A", "Volcano erupts near Quito, Ecuador"))["certainty"]
    copies = score(full, *[(o, "Dam bursts near Hanoi in Vietnam after rain") for o in "ABCDEFG"])["certainty"]
    many = score(full, *[(o, f"Bridge collapses in Lima, Peru, {w}") for o, w in zip("ABCDEFG", ("many injured", "dozens hurt", "cars fall into river", "rescue under way", "city in shock", "mayor resigns", "engineers blamed"))])["certainty"]
    assert one["score"] <= 58 and copies["score"] < 45 < 80 < many["score"] <= 98
    assert "same text" in copies["why"][0] and "7 different reports" in many["why"][0]


def test_hedged_and_denied_reports_count_less(full):
    sure = score(full, ("A", "Minister of Chad resigns in N'Djamena"), ("B", "Chad's minister steps down in N'Djamena"))["certainty"]
    unsure = score(full, ("A", "Kenyan minister reportedly to resign in Nairobi"), ("B", "Kenya: minister denies he could resign in Nairobi"))["certainty"]
    assert unsure["score"] < sure["score"] - 15 and any("hedge" in w for w in unsure["why"]) and any("denial" in w for w in unsure["why"])


def test_official_sources_weigh_more(full):
    a = score(full, ("WHO", "Cholera outbreak confirmed in Zambia"), ("WHO", "Zambia confirms cholera outbreak in Lusaka"))
    assert a["certainty"]["score"] >= 85 and "WHO" in a["certainty"]["why"][1]


def test_effects_are_compared_with_the_markets(full, fake):
    cyber = ("A", "Cyberattack hits hospitals in Dublin"), ("B", "Ransomware attack on Dublin hospitals")
    score(full, *cyber)
    collect(fake, full.service, 3)
    s = score(full, ("A", "Attack halts oil exports through Strait of Hormuz"), ("B", "Oil tankers attacked in Strait of Hormuz, exports halted"))
    i = s["impact"]
    assert i["theme"] == "Oil supply" and i["way"] == 1 and i["means"].startswith("Could make oil")
    brent = next(x for x in i["expected"] if x["ticker"] == "BZ=F")
    assert brent["fits"] is True and brent["move"] == pytest.approx(6, abs=1) and i["verdict"] == "fits"
    assert next(x for x in i["expected"] if x["ticker"] == "LHA.DE")["fits"] is True                           # airlines fall
    assert any("Hormuz" in x["title"] for x in i["links"]) and not any("Markets" in w for w in s["certainty"]["why"])      # prices do not make a report truer
    d = full("GET", f"/api/overview?hours={score.n}")[1]
    chain = next(c for c in d["chains"] if c["theme"] == "Oil supply")
    assert chain["passages"][0]["title"].startswith("Strait of Hormuz") and chain["verdict"] == "fits"
    stocks = {x["ticker"]: x for x in d["stocks"]}
    assert stocks["XOM"]["impact"]["wind"] == "for" and stocks["XOM"]["impact"]["market"] == "fits" and stocks["LHA.DE"]["impact"]["wind"] == "against"
    cyber = next(s for s in d["stories"] if "Dublin" in s["title"])
    assert cyber["impact"]["theme"] == "Cyberattacks" and all(x["fits"] is None and x["move"] > 0 for x in cyber["impact"]["expected"])   # everything rose, so no reaction
    assert cyber["impact"]["verdict"] == "calm" and not any("Markets" in w for w in cyber["certainty"]["why"])
    better = score(full, ("A", "Ceasefire deal reopens Red Sea and Suez route for ships"), ("B", "Ships return to Red Sea and Suez as ceasefire deal holds"))["impact"]
    assert better["way"] == -1 and "shorten" in better["means"]


def test_a_place_can_matter_without_being_explained(full):
    i = score(full, ("A", "Explosions reported in Tehran overnight"), ("B", "Explosions heard across Tehran, Iran"))["impact"]
    assert i["theme"] == "Oil supply" and "Hormuz" in i["because"]
    plane = score(full, ("A", "Flight LH400 makes emergency landing in Almaty, Kazakhstan"), ("B", "Lufthansa flight LH400 lands in Kazakhstan after engine fire"))["impact"]
    assert plane["theme"] != "Oil supply"
    local = score(full, ("A", "Man attacked with knife at station in Oslo"), ("B", "Oslo police arrest man after knife attack at station"))["impact"]
    assert local["theme"] is None and local["score"] < 40


def test_every_theme_has_an_effect_and_known_stocks():
    stocks = analyse.Stocks()
    assert set(stocks.themes) == set(stocks.effects)
    for name, e in stocks.effects.items():
        for t in e["up"] + e["down"] + stocks.themes[name][1]:
            assert t in stocks.names or t in impact.MARKETS, (name, t)
        assert e["worse"].endswith(".") and len(e["worse"]) < 130 and not set(e["up"]) & set(e["down"])


# --- cost of the language model ------------------------------------------------------------------------

def test_cost_estimate(full, fake, monkeypatch):
    monkeypatch.setattr(llm.Prices, "url", fake["url"] + "/prices")
    ask = lambda **w: full("POST", "/api/llm/estimate", json=w)[1]
    e = ask(provider="anthropic", model="claude-small-5-6-20261020", improve=True, every_minutes=120, briefings=[7, 18], daily_tokens=300000, situation=False, analysis=False, stories=False)
    assert (e["price"]["input"], e["price"]["output"]) == (1, 5) and "claude-small-5.6" in e["price"]["from"]
    a, b = llm.TYPICAL["improve"], llm.TYPICAL["briefing"]
    assert e["dollars"] == pytest.approx(((a[0] + 5 * a[1]) * 24 * 30 + (b[0] + 5 * b[1]) * 60) / 1e6, rel=.01) and not e["limited"]
    more = ask(provider="anthropic", model="claude-small-5-6", daily_tokens=10**7)
    assert more["situation"]["requests"] == 30 * llm.VISITS["situation"] and more["links"]["dollars"] > 0 and more["dollars"] > e["dollars"]
    assert ask(provider="anthropic", model="claude-small-5-6", every_minutes=10, daily_tokens=10**7)["improve"]["requests"] == 30 * llm.BATCHES       # a day brings only so many new stories
    less = ask(provider="anthropic", model="claude-small-5-6", every_minutes=5, daily_tokens=50000)
    assert less["limited"] and less["tokens_a_day"] <= 50000 and less["dollars"] <= less["most"]
    assert ask(provider="xai", model="grok-y")["price"]["output"] == 15 and ask(provider="openai", model="gpt-x")["price"]["input"] == 2      # not the free offer
    assert ask(provider="openai", model="unheard-of")["price"] is None and ask(provider="openrouter", model="openrouter/auto")["price"] is None
    assert ask(provider="ollama", model="llama")["local"] is True
    assert ask(provider="openai", model="unheard-of", price_input=1, price_output=2)["price"]["from"] == "your entry"
    assert full("POST", "/api/llm/estimate", json={"every_minutes": 1})[0] == 400


def test_estimate_learns_from_real_usage(full, fake):
    use(full, fake, price_input=1, price_output=1)
    for _ in range(3):
        fake["run"](full.service.assistant.briefing(full.service))
    e = full("POST", "/api/llm/estimate", json={"daily_tokens": 10**7})[1]
    assert e["briefing"]["measured"] and not e["improve"]["measured"] and e["briefing"]["dollars"] == pytest.approx(1000 * 2 * 30 / 1e6)
    assert e["spent"] == pytest.approx(3000 / 1e6)
