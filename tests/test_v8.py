"""Version 0.8: how the world runs against the usual, planes with their path, stories that go on, and signs that point the same way."""
import asyncio
import json
import time
from pathlib import Path

import pytest
import standins
from standins import SKY, sources
from test_extras import collect, fake, full, news, use  # noqa: F401
from test_web import signed_in, site  # noqa: F401

from aheadline import VERSION, app, arcgis, config, converge, incidents, seas, stories, usual, vitals
from aheadline.core import Item
from aheadline.sources import air_emergencies, fleet, motorways, ports, rivers, weather
from aheadline.store import Store

NOW = time.time()


@pytest.fixture(autouse=True)
def sky():
    SKY.update(emergency=True, landed=False, cuba=0.1, jam=False)


def signs(full, hours=24):
    return full("GET", f"/api/overview?hours={hours}")[1]


# --- the usual value ---------------------------------------------------------------------------------

def test_the_usual_needs_days_and_the_same_time_of_day():
    rows = lambda days: [(NOW - d * 86400 - h * 3600, 100 if h % 24 < 12 else 10) for d in range(1, days + 1) for h in range(24)]
    assert usual.usual(rows(2), NOW)["usual"] is None and usual.usual(rows(2), NOW)["days"] <= 3
    here, night = usual.usual(rows(8), NOW), usual.usual(rows(8), NOW - 12 * 3600)
    assert here["usual"] > 60 and night["usual"] <= 40
    assert usual.level(5, 100, 4) == (3, -1) and usual.level(92, 100, 4)[0] == 0 and usual.level(50, None) == (0, 0)
    assert usual.level(3, 1, 0, floor=6)[0] == 0                      # three instead of one says nothing
    assert usual.ratio(12, 89) == (3, -1) and usual.ratio(85, 89)[0] == 0


def test_what_is_happening_does_not_count_as_usual():
    rows = [(NOW - d * 86400, 100) for d in range(1, 10)] + [(NOW - h * 3600, 0) for h in range(12)]
    assert usual.usual(rows, NOW)["usual"] == 100


# --- sources -----------------------------------------------------------------------------------------

def test_all_readings_arrive_with_their_usual(full, fake):  # noqa: F811
    store = full.service.radar.store                 # a week of normal traffic over Cuba, Germany and Poland
    slot = NOW // 1800 * 1800
    store.save_prices([("own:air", k, slot - n * 1800, 118, None, None) for k in ("cuba", "germany", "poland") for n in range(30, 400)] + [("own:gps", "poland", slot - n * 1800, 2, None, None) for n in range(30, 400)]
                      + [("own:military", "caribbean", slot - n * 1800, 0, None, None) for n in range(30, 400)])
    SKY["jam"] = True
    collect(fake, full.service, 7)
    d = full("GET", "/api/vitals")[1]
    g = {x["id"]: x for x in d["gauges"]}
    assert g["sea_passages:6"]["value"] == 12 and g["sea_passages:6"]["usual"] == 89 and g["sea_passages:6"]["level"] == 3 and g["sea_passages:6"]["way"] == -1
    havana = next(x for x in g.values() if x["name"] == "Havana")
    assert havana["level"] == 3 and havana["value"] < 0.35 * havana["usual"] and havana["goods"] == 0.3 and havana["country"] == "CU"
    assert g["airspace:air cuba"]["level"] == 3 and g["airspace:air cuba"]["usual"] == 118 and g["airspace:air germany"]["level"] == 0
    assert g["airspace:gps poland"]["level"] >= 2 and g["airspace:gps poland"]["value"] == 50
    assert g["military_flights:caribbean"]["value"] == 4 and g["military_flights:caribbean"]["level"] == 1            # tankers and reconnaissance, not the transport plane; four are few
    assert g["airports_us:MIA"]["level"] == 2 and "thunderstorms" in g["airports_us:MIA"]["text"].lower() and g["airports_us:EWR"]["value"] == 114
    assert "airports_us:LAX" not in g and g["airports_us:APF"]["level"] <= 1                   # closed for private planes only
    assert g["rivers:KAUB"]["level"] == 2 and "part of their load" in g["rivers:KAUB"]["text"]
    assert g["reservoirs:es segura"]["value"] == 30 and g["reservoirs:es segura"]["usual"] == 60 and g["reservoirs:es segura"]["level"] == 3 and g["reservoirs:no all"]["usual"] == 70
    assert g["rail:CH"]["value"] == 1 and "Lausanne" in g["rail:CH"]["items"][0]["title"] and g["rail:CH"]["learning"] and g["rail:BE"]["value"] == 1
    assert g["motorways:closed"]["value"] == 1 and g["motorways:jams"]["value"] == 35 and g["motorways:jams"]["items"][0]["road"] == "A5"
    assert g["weather:temp Berlin"]["now"] == 5.5 and g["weather:storm Hamburg"]["level"] == 2 and "weather:storm Berlin" not in g
    assert {p["name"] for p in d["forces"]["planes"]} >= {"RCH451", "OLIVE22", "GAF681"} and not any(p["name"] in ("HOME1", "DUKE") for p in d["forces"]["planes"])
    carib = next(f for f in d["forces"]["fleet"] if f["place"] == "Caribbean Sea")
    assert carib["ships"][0]["name"] == "USS Gerald R. Ford" and len(carib["ships"]) == 3 and "CU" in carib["countries"]
    assert all(s["state"] in ("working", "starting") for s in d["sources"]), d["sources"]
    o = signs(full, 33)
    assert {"Strait of Hormuz", "Havana", "Cuba and Florida Strait"} <= {x["name"] for x in o["odd"]}
    cuba = next(x for x in o["converging"] if x["country"] == "CU")          # ships stay away, planes avoid it, tankers in the air
    assert cuba["early"] and cuba["kinds"] >= 3 and cuba["score"] >= 60
    assert any("Cuba and Florida Strait" in x["text"] and x["kind"] == "measured" for x in o["fresh"])
    near = full("GET", "/api/web?hours=33")[1]
    assert near["nodes"]


def test_the_usual_weather_comes_from_earlier_years(full, fake):  # noqa: F811
    source = next(s for s in app.build(full.service.cfg, app.Net(None), full.service.radar) if s.name == "weather")
    source.places = source.places[:3]
    given = []
    full.service.radar.gauge = lambda *a: given.append(a)

    async def go():
        async with app.new_session(full.service.cfg) as session:
            source.session = app.Net(session).line("weather")
            for _ in range(3):
                await source.poll()
            source.asked = 0
            await source.poll()
    fake["run"](go())
    last = {key: data for _, key, _, data in given}
    berlin, rain = last["temp Berlin"], last["rain Berlin"]
    assert berlin["usual"] == pytest.approx(3, abs=0.2) and berlin["value"] > 13 and berlin["level"] == 3 and "warmer" in berlin["title"]
    assert rain["level"] == 3 and rain["way"] == -1 and rain["usual"] == 270
    assert last["temp Munich"]["level"] == 0


def test_rain_where_it_never_rains_is_no_drought():
    assert weather.rain_level(0, 3, 30)[0] == 0 and weather.rain_level(5, 300, 90) == (3, -1) and weather.rain_level(290, 300, 90)[0] == 0 and weather.rain_level(100, 3, 30)[0] == 2


def test_a_busy_service_is_asked_again(full, fake):  # noqa: F811
    class Source:
        n = 0

        async def get_json(self, url, params, timeout):
            self.n += 1
            return {"error": {"code": 429, "message": "Unable to perform query. Too many requests."}} if self.n < 3 else {"features": []}
    s = Source()
    assert asyncio.run(arcgis.ask(s, "x", [0, 0, 0])) == {"features": []} and s.n == 3
    s.n = -99
    with pytest.raises(arcgis.Busy, match="next try comes by itself"):
        asyncio.run(arcgis.ask(s, "x", [0]))


def test_ports_are_found_by_name():
    rows = [{"ISO3": "BGD", "portname": "Chittagong", "portid": "a", "n": 12}, {"ISO3": "USA", "portname": "Los Angeles-Long Beach", "portid": "b", "n": 20}, {"ISO3": "USA", "portname": "Long Beach", "portid": "c", "n": 9}, {"ISO3": "ITA", "portname": "Genova", "portid": "d", "n": 5}]
    found = {ports.PORTS[n][2]: i for n, i in ports.pick(rows).items()}
    assert found["Chattogram"] == "a" and found["Los Angeles"] == "b" and "Hamburg" not in found


def test_river_marks():
    marks = {"GlW": 77, "MW": 208, "M_I": 460, "HSW": 640}
    assert [rivers.judge(v, marks)[:2] for v in (30, 71, 100, 200, 500, 700)] == [(3, -1), (2, -1), (1, -1), (0, -1), (2, 1), (3, 1)]


def test_motorways_ignore_what_is_small_or_planned():
    item = {"coordinate": {"lat": "50", "long": "8"}, "title": "A3 | X - Y", "isBlocked": "true", "display_type": "CLOSURE"}
    assert motorways.read("A3", "closure", item)["title"] == "A3, X - Y"
    assert not motorways.read("A3", "closure", {**item, "future": True}) and not motorways.read("A3", "closure", {**item, "isBlocked": "false"}) and not motorways.read("A3", "warning", {**item, "delayTimeValue": "9"})


def test_fleet_ships_belong_to_their_heading():
    found = {s["hull"]: s for s in fleet.read("<h2>In the Eastern Mediterranean</h2><p>USS <i>Mason</i> (DDG-87)</p><figcaption>USS Mason (DDG-87) in the Red Sea</figcaption><h2>Ready Force</h2><p>USS <i>Nimitz</i> (CVN-68)</p>")}
    assert found["DDG-87"]["place"] == "Eastern Mediterranean" and "CVN-68" not in found
    assert seas.find("Strike group enters the eastern Mediterranean")[0] == "Eastern Mediterranean" and seas.find("Talks in Geneva") is None


# --- planes --------------------------------------------------------------------------------------------

def run_emergency(full, fake, steps):  # noqa: F811
    source = next(s for s in app.build(full.service.cfg, app.Net(None), full.service.radar) if s.name == "air_emergencies")

    async def go():
        async with app.new_session(full.service.cfg) as session:
            source.session = app.Net(session).line("air_emergencies")
            for step in steps:
                SKY.update(step)
                await source.poll()
    fake["run"](go())
    full.service.radar._tick([], [], NOW, True, True)


def test_a_diverted_plane_is_followed_and_finds_its_story(full, fake):  # noqa: F811
    news(full.service.radar, ("A", "Swiss jet with 236 on board lands in Gander after smoke in the cabin"), ("B", "Swiss plane diverts to Gander, Newfoundland, after smoke in cabin"), ("C", "Smoke in cabin: Swiss flight to Chicago lands in Gander"), ago=-30)
    run_emergency(full, fake, [{"emergency": True}, {"emergency": False}, {"landed": True}])
    o = signs(full, 34)
    v = next(v for v in o["vehicles"] if v["id"] == "plane|SWR8")
    assert v["guess"] and "Gander" in v["title"] and v["info"]["landed"]["how"] == "diverted" and [a["code"] for a in v["info"]["route"]] == ["ZRH", "ORD"] and len(v["track"]) >= 2
    s = next(x for x in o["sensors"] if x["source"] == "air_emergencies")
    assert s["severity"] == 2 and s["title"] == "Swiss 8, Zurich to Chicago, sent the emergency code 7700 and landed in Gander instead"
    story = full("GET", f"/api/story/{v['story']}")[1]
    assert [x["id"] for x in story["vehicles"]] == ["plane|SWR8"] and story["vehicles"][0]["guess"]


def test_a_plane_without_a_story_is_on_the_map(full, fake):  # noqa: F811
    run_emergency(full, fake, [{"emergency": True}])
    v = next(v for v in signs(full, 35)["vehicles"] if v["id"] == "plane|SWR8")
    assert v["story"] is None and v["live"] and v["name"] == "Swiss 8"


def test_other_flight_stories_do_not_get_the_plane():
    plane = {"id": "plane|SWR8", "call": "SWR8", "since": NOW - 7200, "info": {"airline": "Swiss", "type": "A333", "route": [{"name": "Zurich"}, {"name": "Chicago"}], "landed": {"name": "Gander", "country": "CA", "lat": 48.9, "lon": -54.6}}}
    story = lambda title, **kw: {"id": 1, "raw": {"title": title}, "first": NOW, "countries": ["CA"], "lat": None, "lon": None, "vehicles": {}, **kw}
    assert incidents.connect([story("Smoke in cabin: Swiss flight lands in Gander")], [plane]) == {1: "plane|SWR8"}
    for title in ("Swiss vote on new fighter jets", "Air Canada flight makes emergency landing in Toronto", "Swiss to cut flights to Chicago"):
        assert not incidents.connect([story(title)], [plane]), title
    assert not incidents.connect([story("Swiss flight lands in Gander after smoke", first=NOW - 5 * 86400)], [plane])


# --- stories go on --------------------------------------------------------------------------------------

def add(s, title, ago, outlet, weight=3):
    return s.add(Item(key=outlet + title, text=title, title=title, ts=NOW - ago * 3600, outlet=outlet, meta={"weight": weight}))


def test_the_headline_follows_the_story(tmp_path):
    from aheadline.analyse import Stocks
    s = stories.Stories(Store(tmp_path / "x.db"), Stocks(), NOW)
    i = add(s, "Fire breaks out at oil refinery in Rotterdam", 20, "A")
    add(s, "Oil refinery fire in Rotterdam: large fire breaks out", 19.8, "B")
    assert add(s, "Rotterdam refinery fire under control, three workers missing", 2, "A") == i
    x = s.active[i]
    assert "three workers missing" in x.title and x.past and "breaks out" in x.past[0][1]
    assert stories.Story.unpack({"id": i, "first": x.first, "last": x.last, "reach": x.reach, "data": x.pack()}).past == x.past


def test_yesterday_does_not_stand_in_the_way_of_now():
    hour = int(NOW // 3600)
    old = stories.pace({hour - h: 7 for h in range(3, 70)}, NOW - 70 * 3600, NOW)
    fresh = stories.pace({hour - h: 7 for h in range(0, 3)}, NOW - 3 * 3600, NOW)
    fading = stories.pace({hour - h: 9 if h > 12 else 1 for h in range(1, 40)}, NOW - 40 * 3600, NOW)
    assert fresh[0] == 1 and fresh[1] > 1 and old[0] < 0.4 and old[1] < fresh[1] and fading[1] < 0.75


def test_words_of_the_model_expire_when_the_story_goes_on(full, fake):  # noqa: F811
    news(full.service.radar, ("A", "Volcano erupts in Iceland near Grindavik"), ("B", "Volcano erupts near Grindavik in Iceland"), ago=9 * 3600)
    db = full.service.radar.store.db
    row = db.execute("SELECT * FROM stories WHERE json_extract(data, '$.title') LIKE '%olcano%'").fetchone()
    ai = {"title": "Eruption in Iceland", "summary": "x", "country": "IS", "topic": "disaster", "importance": 3, "stocks": {}, "moves": {}, "take": "Flights could be affected.", "base": json.loads(row["data"])["title"]}
    assert stories.summarise(row, NOW, full.service.cfg, ai)["title"] == "Eruption in Iceland"
    later = stories.summarise(row, NOW, full.service.cfg, {**ai, "base": "Another headline"})
    assert "olcano" in later["title"] and later["take"] is None and later["country"] == "IS"


# --- signs that point the same way -----------------------------------------------------------------------

def test_one_kind_of_sign_is_not_enough():
    news_ = {"id": 1, "group": "conflict", "impact": {"score": 80, "verdict": "", "expected": []}, "country": "CU", "certainty": {"score": 90}, "title": "x", "last": NOW, "outlets": 200, "live": 1, "lat": None, "lon": None}
    air = {"id": "a", "group": "air", "level": 3, "title": "Empty sky", "ts": NOW, "country": "CU", "extra": {"countries": ["CU", "BS"]}}
    assert converge.build([news_, {**news_, "id": 2}], [], [], [], [], {}, NOW) == []
    x = converge.build([news_], [air], [], [], [], {}, NOW)[0]
    assert x["country"] == "CU" and not x["early"] and x["signs"][0]["kind"] == "air"
    assert converge.build([{**news_, "outlets": 4}], [air], [], [], [], {}, NOW)[0]["early"]
    # A quake story does not explain jammed GPS, and an empty sky over California says nothing about Florida.
    assert converge.build([{**news_, "group": "cyber"}], [{**air, "group": "gps"}], [], [], [], {}, NOW) == []
    florida, coast = {**news_, "country": "US", "lat": 25.8, "lon": -80.2, "group": "nature"}, {**air, "country": "US", "extra": {"countries": ["US"]}, "lat": 34.0, "lon": -118.0}
    assert converge.build([florida], [coast], [], [], [], {}, NOW) == [] and converge.build([florida], [{**coast, "lat": 26, "lon": -80}], [], [], [], {}, NOW)


def test_all_companies_can_be_found(full, fake):  # noqa: F811
    status, d, _ = full("GET", "/api/companies?q=")
    assert status == 200 and d["total"] > 1500 and len(d["rows"]) == 50 and len(d["sectors"]) > 20
    first = full("GET", "/api/companies?q=spacex")[1]["rows"][0]
    assert first["name"] == "SpaceX" and full("GET", "/api/companies?q=sap")[1]["rows"][0]["ticker"] == "SAP.DE"
    assert "SAP.DE" in full.service.radar.wanted("stock")[:60]
    assert sources(fake["url"]) and vitals.GROUPS and air_emergencies.CODES and standins.NOW


def test_a_view_puts_its_own_topics_first(full, fake):  # noqa: F811
    text = (Path(app.__file__).parent.parent / "config.default.yaml").read_text().replace("you@example.com", "a@b.de")
    full.service.cfg["views"] = config.parse(text)["views"]
    news(full.service.radar, *((o, t) for t in ("Russia launches massive missile attack on Kyiv", "Earthquake kills dozens in Turkey", "Israel strikes targets in Lebanon", "Ransomware attack hits hospital group in Spain", "Hackers steal customer data of Telefonica in data breach", "Critical vulnerability in Fortinet firewalls exploited by hackers") for o in "ABCDE"))
    assert not all(x["group"] == "cyber" for x in signs(full, 36)["situation"]["lines"])
    lines = full("GET", "/api/overview?hours=36&view=Cyber%20%26%20Tech")[1]["situation"]["lines"]
    assert len(lines) == 3 and all(x["group"] == "cyber" for x in lines), lines


# --- the language model ----------------------------------------------------------------------------------

def turn(full, fake, *jobs):  # noqa: F811
    """What the background task does, once."""
    service = full.service

    async def go():
        for name in jobs:
            await getattr(service.assistant, name)(service)
    fake["run"](go())
    full.service.radar._tick([], [], NOW, True, True)


def test_every_story_gets_an_analysis(full, fake):  # noqa: F811
    use(full, fake)
    signs(full, 24)
    turn(full, fake, "improve")
    s = next(x for x in signs(full, 37)["stories"] if x["take"])
    assert s["take"] == "Freight firms gain, buyers wait longer." and s["watch"].startswith("Whether")
    news(full.service.radar, *((o, "Finland releases oil tanker Eagle S, captain charged with sabotage") for o in ("C", "D")), ago=-7200)
    s = next(x for x in signs(full, 38)["stories"] if "captain charged" in x["title"])
    assert s["take"] is None and s["steps"]                         # the story went on, the old analysis no longer fits


def test_a_closer_look_at_one_story(full, fake):  # noqa: F811
    use(full, fake)
    i = next(x["id"] for x in signs(full, 24)["stories"] if "Eagle" in x["title"])
    job = full("POST", f"/api/story/{i}/analysis", json={})[1]["job"]
    for _ in range(40):
        fake["run"](asyncio.sleep(0.05))
        d = full("GET", f"/api/job/{job}")[1]
        if d.get("done"):
            break
    a = d["result"]
    assert "4711" not in a["state"] and a["meaning"] == "This could make freight dearer." and a["next"] == ["Whether the port opens"] and a["reader"]
    assert full("GET", f"/api/story/{i}")[1]["ai_text"]["meaning"] == a["meaning"]


def test_a_new_view_gets_its_lines_at_once(full, fake):  # noqa: F811
    use(full, fake)
    news(full.service.radar, *((o, t) for t in ("Russia launches massive missile attack on Kyiv", "Earthquake kills dozens in Turkey", "Israel strikes targets in Lebanon", "Ransomware attack hits hospital group in Spain") for o in "ABCDE"))
    d = signs(full, 24)
    assert d["writing"] and not d["situation"]["by"] and full.service.assistant.wake.is_set()
    turn(full, fake, "_situations")
    d = signs(full, 39)
    assert d["situation"]["by"] == "small-model" and not d["writing"] and d["situation"]["lines"][0]["text"].startswith("In short")


def test_signs_are_explained(full, fake):  # noqa: F811
    use(full, fake)
    row = {"group": "air", "name": "Cuba", "value": 4, "usual": 60, "level": 3, "way": -1, "certainty": 80, "title": "Cuba: 4 planes in the air", "country": "CU", "valid": 9e9, "extra": {"countries": ["CU"]}}
    store = full.service.radar.store
    store.save_gauges([("airspace", "air cuba", NOW, row), ("ports", "p", NOW, {**row, "group": "port", "title": "Port of Havana: 1 ship"}), ("airspace", "gps", NOW, {**row, "group": "gps", "title": "GPS"})])
    turn(full, fake, "signs")
    assert next(x for x in signs(full, 40)["converging"] if x["country"] == "CU")["ai"].startswith("Perhaps only a storm")


def test_update_from_version_7(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("version: 7\nuser_agent: 'newsradar/0.7 (anna@example.org)'\nllm: {enabled: true, provider: anthropic, model: m, every_minutes: 60, daily_tokens: 300000}\n"
                    "views:\n  Investing: {blocks: [effects, stocks, talk, links]}\n  Mine: {blocks: [world]}\n"
                    "sources:\n  news_us: {type: rss, feeds: {NPR: 'https://x.y/z'}}\n  flights: {type: flights, url: 'https://api.adsb.lol/v2/callsign'}\n")
    config.upgrade(path, Path(app.__file__).parent.parent / "config.default.yaml")
    cfg = config.load(path)
    assert cfg["version"] == 12 and f"aheadline/{VERSION} (anna@example.org)" in cfg["user_agent"] and "url" not in cfg["sources"]["flights"]
    assert cfg["llm"]["every_minutes"] == 10 and cfg["llm"]["daily_tokens"] == 300000            # what it may cost stays your decision
    assert cfg["views"]["Investing"]["blocks"][:2] == ["signs", "odd"] and cfg["views"]["Mine"]["blocks"] == ["world"]
    assert {"weather", "ports", "airspace", "fleet"} <= set(cfg["sources"]) and not {"google_trends", "exploited", "gas_storage", "air_emergencies"} & set(cfg["sources"])     # what you deleted does not return
