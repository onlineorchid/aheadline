"""Version 1.3: your own places, what happens around them, and who is behind them."""
import asyncio
import json
import sqlite3
import time
from collections import Counter
from pathlib import Path

import pytest

from aheadline import analyse, config, health, jsonstat, plants, store, web
from aheadline.sources import app_ranks, currencies, eu_imports, heat_spots, own_regions, ports, shop_demand, travel_advice

from standins import PLACES
from test_extras import fake, finish, full, news, use  # noqa: F401
from test_v7 import gather
from test_web import signed_in, site  # noqa: F401

NOW = time.time()
HEAD = "os_id,name,address,country_code,lat,lng,contributor (list),number_of_workers,parent_company,facility_type,processing_type,is_closed,claim_contact_email,wri_aqueduct_water_risk.riverine_flood_risk,wri_aqueduct_water_risk.water_stress_today,probable_futures_warming.days_above_35c\n"


def table(rows=PLACES, who="PVH (PVH Tier 1 (June 2026))|H&M|A Brand / Retailer|Social & Labor Convergence Program (SLCP)"):
    return (HEAD + "".join(f'{i},{n},"1 Road, Town",{cc},{lat},{lon},{who},"1001-2000|1,200|2-900",{n} Holding Ltd|{n} HOLDING LTD,Final Product Assembly,Sewing|Dyeing,False,anna@example.org,Extremely High (more than 1 in 100),High (40-80%),135 | 146 | 161 | 177\n' for i, n, lat, lon, cc in rows)).encode()


# --- reading a file ------------------------------------------------------------------------------------------

def test_a_file_is_read_without_contact_details():
    found = plants.digest(table() + b"XX1,Closed Mill,,BD,23.9,90.4,,,,,,True,,,,\nXX2,No Place,,BD,,,,,,,,False,,,,\n")
    assert len(found["rows"]) == 5 and found["skipped"] == {"closed": 1, "no position": 1}
    r = found["rows"][0]
    assert r["b"] == ["PVH", "H&M"] and r["w"] == 1350 and r["o"] == "Sun Knit Ltd Holding Ltd" and r["s"][0] == "sew" and r["f"] == 4 and r["ws"] == 3 and r["h"] == [135, 146, 161, 177]
    assert "anna@" not in json.dumps(found) and "1 Road" not in json.dumps(found)


def test_other_tables_work_too():
    found = plants.digest("Name;Latitude;Longitude;Land;Brand\nLager Süd;48,14;11,58;Deutschland;Zara|My Own Shop\nShop Paris;48.86;2.35;;\n".encode("cp1252"))["rows"]
    assert [(r["n"], r["cc"], r["lat"]) for r in found] == [("Lager Süd", "DE", 48.14), ("Shop Paris", "FR", 48.86)] and found[0]["b"] == ["Zara", "My Own Shop"]
    with pytest.raises(ValueError, match="first line"):
        plants.digest(b"a,b\n1,2\n")
    with pytest.raises(ValueError, match="Excel"):
        plants.digest(b"PK\x03\x04rest")
    assert plants.digest(b"name,lat,lng\nX,95,10\nY,0,0\nZ,abc,1\n") == {"rows": [], "skipped": {"no position": 3}}
    assert [r["cc"] for r in plants.digest(b"name,lat,lng,country\nRig,57.0,1.9,\nA,51.5,-0.1,UK\nB,40.7,-74,U.S.\nC,52,13,Germany\nD,52,13,DEU\n")["rows"]][1:] == ["GB", "US", "DE", "DE"]
    again = plants.digest(b"name,lat,lng\nX,10,10\nX,10,10\n")
    assert len(again["rows"]) == 1 and again["skipped"] == {"twice in the file": 1}


@pytest.mark.parametrize("name, same", [("Coats Group PLC", "coats"), ("Levi Strauss & Co.", "levi strauss"), ("H & M", "h&m"), ("Next Plc", "next"), ("HUGO BOSS AG", "hugo boss"), ("C&A Modas S/A", "c&a modas"), ("Victoria's Secret & Co.", "victorias secret"), ("Group", "group")])
def test_two_spellings_one_company(name, same):
    assert plants.plain(name) == same


def test_who_only_checks_is_no_customer():
    names = plants._names("Fair Wear Foundation|John Lewis Partnership|amfori|Better Cotton|Cotton On Group|WORLDLY|Global Legal Entity Identifier Foundation|An Other|Target Corporation (Target (Q2 (2026)) list)|Nike [Public List]|ZDHC Foundation")
    assert names == ["John Lewis Partnership", "Cotton On Group", "Target Corporation", "Nike"]


def test_every_listed_brand_leads_to_a_plausible_ticker():
    rows, known = plants.listed(), analyse.companies()
    assert len(rows) > 150 and all(t == t.strip() and " " not in t for t in rows.values())
    for name, t in (("tommy hilfiger", "PVH"), ("zara", "ITX.MC"), ("primark", "ABF.L"), ("north face", "VFC"), ("reiss", "NXT.L"), ("on running", "ONON")):
        assert rows[name] == t
    assert sum(t in known for t in set(rows.values())) >= 35


# --- regions, things and links -------------------------------------------------------------------------------

@pytest.fixture
def base(tmp_path):
    path = str(tmp_path / "r.db")
    store.Store(path).db.close()
    return path


def opened(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def test_places_become_things_with_links(base):
    done = plants.save(base, plants.digest(table()))
    assert (done["places"], done["new"], done["regions"]) == (5, 5, 4)
    db = opened(base)
    kinds = Counter(r["kind"] for r in db.execute("SELECT kind FROM things"))
    assert kinds["plant"] == 5 and kinds["region"] == 4 and kinds["brand"] == 2 and kinds["owner"] == 5
    links = {(r["a"], r["kind"], r["b"]) for r in db.execute("SELECT a, kind, b FROM links")}
    near = next(r["b"] for r in db.execute("SELECT b FROM links WHERE a='plant:BD2021336000001' AND kind='lies in'"))
    assert ("brand:pvh", "names", "plant:BD2021336000001") in links and (near, "lies in", "country:BD") in links and (near, "makes", "resource:clothes") in links
    port = next(int(b.split(":")[1]) for a, k, b in links if a == near and k == "ships through")
    assert ports.PORTS[port][2] == "Chattogram"
    own = plants.load(db, analyse.Stocks().names)
    r = own.regions[near]
    assert r["n"] == 2 and r["workers"] == 2700 and r["flood"] == (2, 2) and {"PVH", "HM-B.ST"} == set(own.firms) and own.lands["BD"]["n"] == 3
    assert plants.load(db, own.names) is own                                 # not read twice
    more = plants.save(base, {"rows": [{"id": "a", "n": "New Mill", "cc": "BD", "lat": 23.95, "lon": 90.38, "b": ["PVH"]}], "skipped": {}}, True)
    assert more["places"] == 6 and more["new"] == 1 and plants.load(db, own.names) is not own and plants.count(base) == 6
    assert plants.save(base, plants.digest(table(PLACES[:1])), False)["places"] == 1
    plants.clear(base)
    assert plants.count(base) == 0 and plants.load(db, own.names) is None and not db.execute("SELECT COUNT(*) FROM links").fetchone()[0]


def test_regions_are_named_after_places_that_people_know():
    rows = [{"id": str(n), "n": "x", "cc": cc, "lat": lat, "lon": lon} for n, (cc, lat, lon) in enumerate([("CN", 31.20, 121.40), ("CN", 31.25, 121.50), ("TR", 41.05, 28.95), ("BR", -26.92, -49.07), ("KH", 11.5, 104.9), ("LK", 6.9, 80.6)])]
    found = plants.regions(rows)
    assert {"region:cn-shanghai", "region:tr-istanbul"} <= set(found) and sum(len(g) for *_, g in found.values()) == 6
    assert all(cc == r["cc"] for _, cc, g in found.values() for r in g) and all(__import__("re").fullmatch(r"region:[a-z0-9-]+", i) for i in found)


def test_many_places_are_read_quickly(base):
    rows = [{"id": f"p{n}", "n": f"Mill {n}", "cc": ("CN", "IN", "BD", "VN")[n % 4], "lat": 10 + n % 97 / 5, "lon": 75 + n % 211 / 5, "b": ["PVH", f"Brand {n % 300}"], "w": 100} for n in range(5000)]
    start = time.perf_counter()
    plants.save(base, {"rows": rows, "skipped": {}})
    own = plants.load(opened(base), {})
    assert len(own.rows) == 5000 and time.perf_counter() - start < 6


# --- signs ---------------------------------------------------------------------------------------------------

def test_two_independent_signs_are_a_signal():
    x = lambda kind, level: {"kind": kind, "level": level}
    assert plants._weigh([x("rain", 1)])[1] == 1 and plants._weigh([x("rain", 1), x("rain", 1), x("rain", 1)])[1] == 1
    assert plants._weigh([x("rain", 2), x("news", 1)])[1] == 2 and plants._weigh([x("rain", 3)])[1] == 2 and plants._weigh([x("rain", 3), x("news", 2)])[1] == 3
    assert plants._weigh([x("air", 1)], [x("news", 1)])[1] == 1              # a weak sign far away does not make a signal


def test_ordinary_weather_is_no_hint():
    day = lambda **k: {"d": time.strftime("%Y-%m-%d"), "rain": 0, "hot": 30, "wet": 24, "gust": 30, **k}
    kinds = lambda note, flood=None: {(h["kind"], h["level"]) for h in plants.weather({"today": 0, **note}, flood)}
    assert not kinds({"days": [day()] * 5}) and not kinds({"days": []}) and not kinds({})
    assert kinds({"days": [day(rain=70)] * 1}) == {("rain", 1)} and kinds({"days": [day(rain=70)]}, 0.8) == {("rain", 2)}
    assert not kinds({"days": [day(rain=70)], "wet_days": 60})                # in the monsoon that is every other day
    assert kinds({"days": [day(gust=110)]}) == {("wind", 2)} and kinds({"days": [day(wet=30.5)]}) == {("heat", 2)} and kinds({"days": [day(hot=47)]}) == {("heat", 3)}
    assert not kinds({"days": [day()], "air": {"now": 190, "next": 180, "usual": 170}}) and kinds({"days": [day()], "air": {"now": 190, "usual": 90}}) == {("air", 2)} and kinds({"days": [day()], "air": {"now": 300, "usual": 280}}) == {("air", 1)}


def test_wet_bulb():
    assert own_regions.wet_bulb(20, 50) == pytest.approx(13.7, abs=0.2) and own_regions.wet_bulb(35, 75) == pytest.approx(30.9, abs=0.4)      # the example of the paper, and a day in the delta


def test_heat_spots_near_a_place_only():
    now = time.gmtime(NOW - 7200)
    row = lambda lat, lon, mw, sure="nominal": f"{lat},{lon},340,0.4,0.4,{time.strftime('%Y-%m-%d', now)},{time.strftime('%H%M', now)},N20,{sure},2.0NRT,290,{mw},N"
    text = "\n".join(["latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight", row(23.9012, 90.3311, 14.2), row(23.9031, 90.3325, 12.9, "h"), row(23.9, 90.33, 9, "low"), row(23.95, 90.33, 80), "broken,line"])
    found = heat_spots.digest(text.encode(), [[10, 10], [23.90, 90.33]])
    assert [(n, mw) for n, _, mw, *_ in found] == [(1, 14.2), (1, 12.9)] and all(m < 600 and abs(ts - NOW + 7200) < 61 for _, m, _, ts, _ in found)
    assert heat_spots.judge(found) == 2 and heat_spots.judge(found[:1]) == 1 and heat_spots.judge([(0, 0, 70)]) == 3
    with pytest.raises(ValueError):
        heat_spots.digest(b"<html>", [])
    assert {cc for ccs in heat_spots.FILES.values() for cc in ccs.split()} <= set(analyse.countries()) | {"XK"}


def test_closures_are_known_for_years():
    days = plants.closed({"CN": {"n": 5}, "BD": {"n": 9}, "VN": {"n": 1}}, "2027-01-20")
    new_year = next(c for c in days if c["cc"] == "CN" and c["long"])
    assert new_year["from"] < "2027-02-06" < new_year["to"] and "Chinese New Year" in new_year["name"] and any(c["cc"] == "BD" and c["moon"] and c["long"] for c in days)
    assert not any(c["cc"] == "CN" and not c["long"] and new_year["from"] <= c["from"] <= new_year["to"] for c in days)       # not once more as single days
    book = plants._calendar()
    assert set(book["days"]) <= set(analyse.countries()) and all(len(d[0]) == 10 for rows in book["days"].values() for d in rows)
    if book["until"] < time.strftime("%Y-%m-%d", time.gmtime(NOW + 120 * 86400)):
        pytest.fail("data/closures.json ends soon: run tools/closures.py")


# --- the new sources -----------------------------------------------------------------------------------------

def test_jsonstat():
    d = {"id": ["a", "b"], "size": [2, 3], "value": {"0": 1, "5": 2.5}, "dimension": {"a": {"category": {"index": {"x": 0, "y": 1}}}, "b": {"category": {"index": {"k": 0, "l": 1, "m": 2}}}}}
    assert jsonstat.cells(d) == [({"a": "x", "b": "k"}, 1.0), ({"a": "y", "b": "m"}, 2.5)] and len(jsonstat.cells({**d, "value": [1, None, 3, None, None, 6]})) == 3
    with pytest.raises(ValueError, match="No results"):
        jsonstat.cells({"error": [{"status": 400, "label": "No results found"}]})


def test_a_currency_that_falls():
    calm = [(NOW - n * 86400, 100 * (1 + 0.003 * (-1) ** n)) for n in range(40, 0, -1)]
    assert currencies.judge(calm, NOW)["level"] == 0 and currencies.judge(calm[:10], NOW) is None
    fell = calm[:-3] + [(t, v * 1.1) for t, v in calm[-3:]]
    x = currencies.judge(fell, NOW)
    assert x["level"] >= 2 and x["way"] == -1 and -10 < x["week"] < -8.5
    peg = [(NOW - n * 86400, 3.6725) for n in range(40, 0, -1)]
    assert currencies.judge(peg, NOW)["level"] == 0 and currencies.judge(peg[:-1] + [(NOW - 86400, 3.69)], NOW)["level"] == 0


@pytest.mark.parametrize("name, shop", [("Vinted: Kleidung kaufen", "Vinted"), ("Next: Fashion & Home", "Next"), ("Next Level Fitness", None), ("Shop Apotheke", None), ("Shop: Tracken", "Shop"), ("Nike Run Club", None), ("Nike: Shoes", "Nike"), ("Amazon Music", None), ("Amazon Shopping", "Amazon"),
                                        ("Zalando – Mode", "Zalando"), ("Zalando Lounge", "Zalando Lounge"), ("Target", "Target"), ("Target Shooter", None), ("H&M - we love fashion", "H&M"), ("ABOUT YOU Mode", "ABOUT YOU"), ("Gap Year Planner", None)])
def test_apps_of_shops(name, shop):
    assert app_ranks.read({"feed": {"results": [{"name": "Claude"}, {"name": name}]}}) == ({shop: 2} if shop else {})


def test_travel_warnings():
    body = json.dumps({"response": {"lastModified": 1, "contentList": [], "1": {"countryCode": "HT", "warning": True, "partialWarning": False}, "2": {"countryCode": "ET", "partialWarning": True}, "3": {"countryCode": "SE", "warning": False}, "4": {"countryCode": ""}}})
    assert {cc: x[0] for cc, x in travel_advice.digest(body).items()} == {"HT": 3, "ET": 2, "SE": 0}


def test_shop_numbers_against_two_years():
    assert shop_demand.judge([1, 2] * 12 + [1.5])[0] == 0 and shop_demand.judge([1, 2] * 12 + [-4])[:2] == (3, -1) and shop_demand.judge([1] * 5) == (0, 0, None)


def bring(full, rows=PLACES):  # noqa: F811
    status, d, _ = full("POST", "/api/plants/file?add=0", data=table(rows), headers={"X-Aheadline": "1", "Content-Type": "text/csv"})
    assert status == 200, d
    return d


def test_everything_together(full, fake):  # noqa: F811
    """A file is added in the page. The sources look there, and what they find meets the news."""
    assert full("GET", "/api/plants")[1]["n"] == 0 and full("GET", "/api/meta")[1]["plants"] == 0
    d = bring(full)
    assert d["places"] == 5 and d["regions"] == 4 and full("GET", "/api/meta")[1]["plants"] == 5
    news(full.service.radar, ("A", "Garment factories in Gazipur closed after floods"), ("B", "Floods close garment factories in Gazipur, Bangladesh"), ("C", "Gazipur floods stop garment factories, thousands of workers sent home"), ("D", "Bangladesh: floods hit factories in Gazipur"))
    gather(full, fake)
    health_ = {n: h["state"] for n, h in full.service.radar.health.items() if n in ("own_regions", "heat_spots", "travel_advice", "currencies", "eu_imports", "shop_demand", "app_ranks")}
    assert len(health_) == 7 and not {n: full.service.radar.health[n]["error"] for n, s in health_.items() if s not in ("ok", "working", "running", "up")}, health_
    d = full("GET", "/api/plants")[1]
    r = next(r for r in d["regions"] if r["cc"] == "BD" and r["n"] == 2)
    kinds = {h["kind"]: h for h in r["hints"]}
    assert r["level"] == 3 and {"rain", "news", "spot"} <= {h["kind"] for h in full("GET", "/api/plants/" + r["id"])[1]["hints"]} and "130 mm" in full("GET", "/api/plants/" + r["id"])[1]["hints"][0]["text"] + json.dumps(kinds)
    assert any(near[0][0] == r["id"] for near in d["near"].values()) and d["regions"][0]["id"] == r["id"]
    vietnam = next(r for r in d["regions"] if r["cc"] == "VN")
    assert vietnam["hints"][0]["kind"] == "heat" and "wet-bulb" in vietnam["hints"][0]["text"]
    land = {x["cc"]: x for x in d["lands"]}
    assert land["BD"]["imports"]["value"] == 3000 and land["BD"]["imports"]["kilo"] == 14 and land["BD"]["imports"]["share"] > 30 and land["PT"]["imports"]["share"] is None and land["PT"]["imports"]["value"] == 400 and land["PT"]["imports"]["month"] < land["BD"]["imports"]["month"] and land["BD"]["money"]["name"] == "Bangladeshi taka"
    assert {f["ticker"]: f["n"] for f in d["firms"]} == {"PVH": 5, "HM-B.ST": 5}
    page = full("GET", "/api/plants/" + r["id"])[1]
    assert page["n"] == 2 and page["port"]["name"] == "Chattogram" and len(page["places"]) == 2 and page["weather"]["days"] and set(page["places"][0]["b"]) == {"PVH", "H&M"}
    assert full("GET", "/api/plants/region:nowhere")[0] == 400
    vital = {g["id"]: g for g in full("GET", "/api/vitals")[1]["gauges"]}
    assert vital["currencies:TRY"]["level"] >= 2 and vital["currencies:TRY"]["way"] == -1 and vital["currencies:VND"]["level"] == 0
    assert vital["eu_imports:clothes TR"]["way"] == -1 and vital["shop_demand:prices DE"]["value"] == -1.5 and "Clothes and shoes in Germany cost 1.5% less" in vital["shop_demand:prices DE"]["title"] and "sales DE" in str(list(vital))
    app = vital["app_ranks:Vinted"]
    assert app["value"] == 99 and app["kind"] == "estimated" and "Germany 3" in app["title"] and app["learning"] and "app_ranks:Next" not in vital
    web = full("GET", f"/api/web?hours=24&center={r['id']}")[1]
    names = {n["id"]: n["type"] for n in web["nodes"]}
    assert web["center"] == r["id"] and names.get("company:PVH") == "company" and any(t in ("topic", "story") for t in names.values())
    assert "Sun Knit" not in json.dumps(full("GET", "/api/overview?hours=24")[1]) and full("POST", "/api/plants", json={"op": "clear"})[0] == 200 and full("GET", "/api/plants")[1]["n"] == 0


def test_the_owner_of_a_company_comes_into_the_picture(full, fake):  # noqa: F811
    bring(full)
    news(full.service.radar, *[(o, "H&M closes stores in Spain after weak sales") for o in "ABCDE"])
    gather(full, fake)
    w = full("GET", "/api/web?hours=24&center=company:HM-B.ST")[1]
    assert any(n["type"] == "investor" and "Ramsbury" in n["name"] or "Persson" in n["name"] for n in w["nodes"]), [n["name"] for n in w["nodes"]]
    start = full("GET", "/api/web?hours=24")[1]
    assert any(n["type"] == "investor" for n in start["nodes"])
    people = full("GET", "/api/plants")[1]["investors"]
    assert people and people[0]["via"] and people[0]["n"] == 5


def test_a_change_of_a_travel_warning_is_a_sign(full, fake):  # noqa: F811
    bring(full)
    gather(full, fake)
    assert not full("GET", "/api/plants")[1]["lands"][0].get("hints") or not any(h["kind"] == "travel" for x in full("GET", "/api/plants")[1]["lands"] for h in x.get("hints", ()))
    fake["travel"] = {"BD": "partialWarning"}
    gather(full, fake)
    full.app[web.READY].clear()
    bd = next(x for x in full("GET", "/api/plants")[1]["lands"] if x["cc"] == "BD")
    assert any(h["kind"] == "travel" and "parts of the country" in h["text"] for h in bd["hints"]) and bd["advice"]["level"] == 2
    assert any("Bangladesh" in x["title"] and x["source"] == "travel_advice" for x in full("GET", "/api/overview?hours=24")[1]["sensors"])


def test_what_does_not_fit_is_refused_politely(full):  # noqa: F811
    send = lambda data, **h: full("POST", "/api/plants/file", data=data, headers={"X-Aheadline": "1", **h})
    assert send(b"PK\x03\x04")[0] == 400 and "Excel" in send(b"PK\x03\x04")[1]["error"] and "first line" in send(b"hello")[1]["error"] and "no place" in send(b"name,lat,lng\n")[1]["error"]
    assert full("POST", "/api/plants/file", data=table(), headers={})[0] == 403 and full("POST", "/api/plants", json={"op": "x"})[0] == 400
    assert send(b"name,lat,lng\n" + b"x,1,1\n" * 300000)[0] == 200             # larger than what other requests may send


def test_guests_never_see_your_places(full, fake):  # noqa: F811
    d = bring(full)
    news(full.service.radar, *[(o, "Garment factories in Gazipur closed after floods") for o in "ABCDE"])
    gather(full, fake)
    region = next(r["id"] for r in full("GET", "/api/plants")[1]["regions"] if r["cc"] == "BD" and r["n"] == 2)
    assert any(n["type"] == "region" for n in full("GET", f"/api/web?hours=24&center={region}")[1]["nodes"])
    code = full("POST", "/api/guests", json={"op": "invite", "name": "Anna", "days": 7})[1]["code"]
    full("POST", "/api/logout")
    assert full("POST", "/api/login", json={"password": code})[0] == 200
    for path in ("/api/plants", "/api/plants/" + region):
        assert full("GET", path)[0] == 403
    assert full("POST", "/api/plants/file", data=table(), headers={"X-Aheadline": "1"})[0] == 403 and full("GET", "/api/meta")[1]["plants"] == 0
    for path in ("/api/web?hours=24", f"/api/web?hours=24&center={region}", "/api/web/find?hours=24&q=places", f"/api/web/path?hours=24&a={region}&b=company:PVH", "/api/web/hidden?hours=24", "/api/overview?hours=24", "/api/vitals", "/api/ahead"):
        status, d, _ = full("GET", path)
        assert status == 200 and "of your places" not in json.dumps(d) and region not in json.dumps(d), path


def test_the_model_gets_regions_but_no_names(full, fake):  # noqa: F811
    bring(full)
    gather(full, fake)
    use(full, fake)
    fake["seen"].clear()
    status, r = finish(full, fake, "/api/ask", {"question": "Where do my suppliers have trouble?", "look": {"page": "places", "words": "the page with your own places"}})
    text = json.dumps(fake["seen"], ensure_ascii=False, default=str)
    assert status == 200 and "places_of_the_person" in text and "Bangladesh" in text and "130 mm" in text and not any(n in text for _, n, *_ in PLACES)


def test_the_report_does_not_contain_them(full):  # noqa: F811
    bring(full)
    text = full("GET", "/api/report")[1]
    assert "Sun Knit" not in text and "gazipur" not in text.lower() and "places added" not in text or "5 read" in text


# --- update --------------------------------------------------------------------------------------------------

def test_an_update_brings_the_new_sources(tmp_path):
    root = Path(__file__).parent.parent
    path = tmp_path / "config.yaml"
    old = (root / "config.default.yaml").read_text().replace("version: 12\n", "version: 11\n")
    from ruamel.yaml import YAML
    y = YAML()
    doc = y.load(old)
    for n in ("own_regions", "heat_spots", "travel_advice", "currencies", "eu_imports", "shop_demand", "app_ranks", "investors"):
        del doc["sources"][n]                       # investors: deleted by the person, so it stays away
    with open(path, "w") as f:
        y.dump(doc, f)
    assert config.upgrade(path, root / "config.default.yaml").startswith("updated")
    new = config.load(path)
    assert new["version"] == 12 and "app_ranks" in new["sources"] and "own_regions" in new["sources"] and "investors" not in new["sources"] and health.VERSION
