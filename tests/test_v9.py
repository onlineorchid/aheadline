"""Version 0.9: big stories and rising topics by their increment, searches without noise, forecasts that are checked, supply chains, owners,
and sources that treat the whole world alike."""
import json
import re
import sqlite3
import time

from aheadline import ahead, interest, momentum, owners, record, supply
from aheadline.analyse import Stocks
from aheadline.sources import trains, wiki_views
from aheadline.sources.rivers_world import judge
from standins import pb
from test_web import signed_in, site  # noqa: F401
from test_extras import fake, full, news  # noqa: F401
from test_v7 import gather  # noqa: F401

NOW = time.time()
HOUR = int(NOW // 3600)


def get(full, path):  # noqa: F811
    status, d, *_ = full("GET", path)
    assert status == 200, d
    return d


# --- the engine ------------------------------------------------------------------------------------

def test_gain_is_measured_against_everything_that_is_written():
    now = HOUR * 3600 + 3599
    even = {h: 1000 for h in range(HOUR - 60, HOUR + 1)}
    calm = {h: 2 for h in range(HOUR - 26, HOUR + 1)}
    a, expected, times, z = momentum.gain(calm, even, now)
    assert a == 6 and 5.5 < expected < 6.5 and 0.8 < times < 1.2 and abs(z) < 0.5
    jump = {**calm, HOUR: 15, HOUR - 1: 12}
    assert momentum.gain(jump, even, now)[2] > 3 and momentum.gain(jump, even, now)[3] > 6
    # At night ten times less is written about everything. A topic that keeps its pace gains, one that goes along does not fade.
    night = {**even, HOUR: 100, HOUR - 1: 100, HOUR - 2: 100}
    assert momentum.gain({**calm, HOUR: 0, HOUR - 1: 0, HOUR - 2: 1}, night, now)[2] > 0.9
    assert momentum.gain(calm, night, now)[2] > 2


def test_stories_from_before_the_update_do_not_look_new():
    from aheadline.stories import joined
    fresh, reached = joined({"outlets": {"a.de": 3, "b.co.uk": 1, "c.com": 1, "BBC": 3}, "hidden": 4, "hours": {str(HOUR - 20): 12, str(HOUR): 4}}, NOW - 7e4)
    assert sum(fresh.values()) == 8 and fresh[str(HOUR)] == 2 and reached == {"europe": [NOW - 7e4, 2]}


def test_the_same_outlet_or_agency_copy_is_no_gain(full, fake):  # noqa: F811
    r = full.service.radar
    news(r, *[("Daily A", f"Dam in Ruritania cracks after heavy rain, update {n}") for n in range(8)])
    s = next(x for x in r.stories.active.values() if "Ruritania" in x.title)
    assert sum(s.fresh.values()) == 1
    news(r, *[(f"Paper {n}", "Dam in Ruritania cracks after heavy rain, update 1") for n in range(10)])
    s = next(x for x in r.stories.active.values() if "Ruritania" in x.title)
    assert len(s.outlets) == 11 and 4 < sum(s.fresh.values()) <= 6                      # ten times the same agency text counts less


def _story(i, title, hours, reached=None, **more):
    fresh = {str(HOUR - h): n for h, n in hours.items()}
    n = sum(hours.values())
    return {"id": i, "title": title, "country": "TW", "countries": ["TW"], "lat": None, "lon": None, "group": "power", "topic": "economy", "quiet": "", "first": NOW - 3600 * max(hours), "last": NOW - 600, "outlets": n, "articles": n, "live": 1,
            "stocks": {}, "raw": {"title": title, "outlets": {f"o{k}": 1 for k in range(n)}, "hidden": 0, "fresh": fresh, "reached": reached or {"europe": [NOW - 9e4, n]}, "past": []}, "certainty": {"score": 80},
            "impact": {"score": 60, "means": "", "theme": None, "way": 1, "verdict": "", "expected": [], "links": []}} | more


def test_rising_needs_more_than_one_way_to_grow():
    flows = {h: 1000 for h in range(HOUR - 60, HOUR + 1)}
    up = _story(1, "Quake halts chip plants", {0: 9, 1: 8, 2: 3, 9: 1, 14: 2}, {"asia_pacific": [NOW - 5e4, 9], "europe": [NOW - 3600, 9]})
    flat = _story(2, "Long talks go on", {h: 3 for h in range(27)}, {r: [NOW - 9e4, 20] for r in ("europe", "africa", "china", "asia_pacific")})
    old = _story(3, "Yesterday's news", {h: 5 for h in range(12, 24)})
    lone = _story(4, "Tiny item", {0: 1, 5: 1})
    big, rising = momentum.build([up, flat, old, lone], [[up], [flat], [old], [lone]], [], [], flows, NOW)
    by = {t["id"]: t for t in big}
    assert [t["id"] for t in rising] == [1] and by[1]["stage"] == "rising" and by[1]["times"] > 3 and by[1]["wider"] == ["Europe"]
    assert by[2]["stage"] == "steady" and by[3]["stage"] == "fading" and by[2]["rank"] == 1
    # The same small gain counts once searches and betting odds agree.
    looked = [{"story": 4, "quiet": "", "from": {"google": 200000}, "places": ["US", "DE", "FR"], "first": NOW - 3600, "wiki": None}]
    signals = [{"story": 4, "ts": NOW - 3600, "kinds": ["odds"], "score": 20}]
    lone["raw"]["fresh"] = {str(HOUR): 2, str(HOUR - 1): 1}
    _, rising = momentum.build([up, flat, old, lone], [[up], [flat], [old], [lone]], looked, signals, flows, NOW)
    assert {t["id"] for t in rising} == {1, 4} and {c["kind"] for c in next(t for t in rising if t["id"] == 4)["channels"]} == {"news", "search", "odds"}


# --- searches without noise ----------------------------------------------------------------------------

def _look(*rows, shown=(), often=None):
    base = {"source": "google_trends", "heads": [], "url": "", "first": NOW - 3600, "ts": NOW - 60}
    return {x["terms"][0]["term"]: x for x in interest.build([{**base, "key": r["term"], **r} for r in rows], list(shown), {}, Stocks(), Stocks().names, (), often)}


def test_a_country_name_is_no_signal():
    # What the user saw: more than 2,000 searches for "china" in Singapore.
    found = _look({"term": "china", "geo": "SG", "n": 2000, "heads": ["China sends new panda to zoo", "Property slump deepens in China"]}, {"term": "news today", "geo": "US", "n": 500000}, {"term": "中国", "text": "China. China opens a bridge", "original": "x", "geo": "JP", "n": 5000})
    assert all(x["quiet"].startswith("Too general") for x in found.values()), found


def test_the_headlines_beside_a_search_give_it_a_meaning():
    story = {"id": 7, "words": {"@CN": 1, "gallium": 1, "export": 1, "ban": 1, "magnet": 1}, "title": "China bans gallium exports", "group": "power", "topic": "economy", "quiet": "", "impact": {"score": 60}}
    x = _look({"term": "china", "geo": "SG", "n": 20000, "heads": ["China bans exports of gallium", "Gallium export ban: what it means"]}, shown=[story])["china"]
    assert x["story"] == 7 and not x["quiet"] and x["vague"]


def test_what_is_searched_every_day_or_by_few_waits():
    found = _look({"term": "gemini outage map", "geo": "IN", "n": 500, "heads": []}, {"term": "blutmond uhrzeit", "geo": "DE", "n": 50000, "heads": ["So sehen Sie den Mond"]}, often={("DE", "blutmond uhrzeit"): 9})
    assert found["blutmond uhrzeit"]["quiet"].startswith("On this list on 9")
    assert _look({"term": "ministerium pressekonferenz", "geo": "IN", "n": 1000, "heads": ["Minister spricht"]})["ministerium pressekonferenz"]["quiet"].startswith("Too few")
    assert not _look({"term": "stromausfall köln", "geo": "DE", "n": 5000, "heads": ["Stromausfall in Köln"]})["stromausfall köln"]["quiet"]


def test_habits_come_from_our_own_notes(tmp_path):
    from aheadline.store import Store
    s, day = Store(str(tmp_path / "r.db")), int(NOW // 86400)
    s.save_notes([("google_trends", "DE|x", (day - d) * 86400 + 50, {"term": "X", "geo": "DE", "n": 100}) for d in range(12)])
    assert interest.habits(s.db, NOW) == {("DE", "x"): 10}


# --- the next 24 hours -----------------------------------------------------------------------------------

def test_dates_in_headlines():
    now = 1_798_534_800.0                               # Tuesday, 29 December 2026, 09:00 UTC
    day = lambda title: (r := ahead.dated(title, now - 3600, now)) and round((r[0] - now) / 86400 + 0.375)
    assert day("Parliament to vote on budget tomorrow") == 1 and day("Fed officials to meet on Wednesday") == 1 and day("Lokführer streiken ab Mittwoch") == 1 and day("Deadline for talks expires on December 30") == 1
    for past in ("Two killed in attack on Tuesday", "Company said on Monday it would close stores", "Trump may visit in May 2027", "Talks to resume next Wednesday", "Oil rises to $90"):
        assert day(past) is None, past


def test_exchanges_know_weekends_and_holidays():
    friday = 1_798_830_000.0 - 86400 * 7                # Friday, 25 December 2026: Christmas
    by = {x["name"]: x for x in ahead.sessions(friday)}
    assert not by["Frankfurt"]["open"] and time.gmtime(by["Frankfurt"]["opens"]).tm_wday == 0 and time.gmtime(by["New York"]["opens"]).tm_wday == 0


def test_forecasts_are_written_down_and_checked(full, fake):  # noqa: F811
    from aheadline.app import Service
    r = full.service.radar
    news(r, *[(f"Paper {n}", f"Port strike in Rotterdam delays containers, day {n}") for n in range(12)])
    keep = {}
    from aheadline.web import _overview
    _overview(full.service.cfg["database"], full.service.cfg, r.stories.stocks, 24, None, "", keep)
    record.everything(full.service.cfg["database"], keep)
    db = sqlite3.connect(full.service.cfg["database"])
    db.row_factory = sqlite3.Row
    rows = db.execute("SELECT * FROM forecasts").fetchall()
    assert {x["kind"] for x in rows} >= {"stay", "grow"} and all(0 < x["p"] < 1 for x in rows) and db.execute("SELECT COUNT(*) FROM pulse").fetchone()[0] >= 1
    topic, later = json.loads(rows[0]["data"])["story"], int((rows[0]["due"]) // 3600)
    with db:
        db.execute("INSERT INTO pulse VALUES(?,?,?)", (later, topic, json.dumps({"k": 2, "o": 60, "n": 1, "r": 1, "b": 1, "i": 1, "s": "steady", "c": 1})))
    assert ahead.check(db, keep["signs"], rows[0]["due"] + 3700) >= 2
    skill = ahead.skill(db)
    assert skill["kinds"]["stay"]["came"] == 1 and skill["kinds"]["grow"]["came"] == 1 and skill["last"][0]["right"] and skill["checked"] == 2
    db.close()


def test_own_experience_corrects_the_first_guess(tmp_path):
    from aheadline.store import Store
    db = Store(str(tmp_path / "r.db")).db
    base = HOUR // 24 * 24
    with db:
        for d in range(12):                             # rising topics of rank 1 always vanish here
            for n in range(20):
                db.execute("INSERT INTO pulse VALUES(?,?,?)", (base - 24 * d, d * 100 + n, json.dumps({"k": n + 1, "o": 30, "s": "rising"})))
    seen = ahead.learn(db, NOW)
    assert seen["stay"]["rising 0"][0] == 0 and seen["stay"]["rising 0"][1] >= 8
    assert ahead.blend(0.72, seen["stay"]["rising 0"]) < 0.6 and round(ahead.blend(0.72, None), 6) == 0.72


def test_next_day_page(full, fake):  # noqa: F811
    gather(full, fake)
    news(full.service.radar, *[(f"Paper {n}", f"Iran closes Strait of Hormuz, oil tankers turn back, report {n}") for n in range(14)])
    d = get(full, "/api/ahead")
    names = [p["name"] for p in d["plan"]]
    assert "FOMC Meeting Minutes" in names and any("Falcon 9" in n for n in names) and "Old" not in names and not any("Something" in n for n in names)
    assert d["topics"] and all(t["why"] and 0 < t["p"] < 1 for t in d["topics"]) and d["exchanges"] and "stay" in d["skill"]
    assert any(k["name"] == "Crude oil" and k["steps"][0]["when"] == "now" for k in d["knock"]) or not d["knock"]


def test_the_model_words_the_outlook_but_changes_no_number(full, fake):  # noqa: F811
    from test_extras import use
    use(full, fake)
    gather(full, fake)
    news(full.service.radar, *[(f"Paper {n}", f"Iran closes Strait of Hormuz, oil tankers turn back, report {n}") for n in range(14)])
    before = get(full, "/api/ahead")["topics"]
    assert fake["run"](full.service.assistant.ahead(full.service))
    d = get(full, "/api/ahead")
    assert d["ai"]["text"].startswith("The minutes") and "4711" not in d["ai"]["text"] and [p["text"] for p in d["ai"]["points"]][-1] == "When Tokyo opens" and len(d["ai"]["points"]) == 2
    assert [t["p"] for t in d["topics"]] == [t["p"] for t in before]


# --- supply chains and owners -------------------------------------------------------------------------------

def test_supply_map_is_sound():
    things = supply.things()
    from aheadline import analyse
    known, firms = analyse.countries(), analyse.companies()
    for i, t in things.items():
        assert t["n"] and t["k"] in supply.KINDS and set(t["from"]) <= set(things) and all(1 <= w <= 3 for w in t["from"].values()), i
        assert set(t["firms"]) <= set(firms) and all(cc in known or cc == "EU" for cc in t["made"]) and sum(t["made"].values()) <= 104 and (not t["made"] or t["src"]), i
        if t["k"] == "product":
            assert any(things[j]["k"] == "raw" for j in supply.reach(i, "from")), i
        assert i not in supply.reach(i)


def _hit(title, cc, group="conflict", topic="conflict", score=60):
    return {h["id"]: h for h in supply.hits({"raw": {"title": title}, "group": group, "topic": topic, "country": cc, "countries": [cc], "impact": {"score": score}}, {}, ("clothes",))}


def test_a_story_touches_a_supply_chain():
    congo = _hit("Rebels take mining town in eastern Congo, fighting goes on", "CD")
    assert congo["cobalt"]["how"] == "place" and congo["cobalt"]["share"] > 60 and [c["name"] for c in congo["cobalt"]["chain"]][-1] in ("Electric cars", "Cars", "Phones and computers")
    ban = _hit("China halts gallium exports", "CN", "power", "politics")
    assert ban["gallium"]["how"] == "named" and ban["gallium"]["share"] >= 95
    assert [c["id"] for c in _hit("Cotton harvest fails after floods in Pakistan", "PK", "nature", "disaster")["cotton"]["chain"]] == ["cotton", "yarn", "clothes"]
    assert not _hit("Congo wins football match against Zambia", "CD", "other", "culture") and not _hit("Pope visits Congo", "CD", "power", "politics") and not _hit("Shooting in Texas mall leaves two dead after fire", "US")


def test_deals_in_headlines():
    s = Stocks()
    d = owners.deal("UniCredit raises stake in Commerzbank to 29.9 percent", s)
    assert (d["buyer"], d["target"], d["share"], d["kind"], d["sells"]) == ("UCG.MI", "CBK.DE", 29.9, "stake", False)
    d = owners.deal("Zalando to buy About You for €1.1 billion", s)
    assert (d["buyer"], d["target"], d["amount"], d["open"]) == ("ZAL.DE", "About You", "€1.1 billion", True)
    assert owners.deal("BlackRock sells 3% stake in Vonovia", s)["sells"]
    for no in ("Amazon to buy fewer vans", "Man buys house in Berlin", "Tesla buys back shares", "Trump says US will take over Gaza"):
        assert owners.deal(no, s) is None, no


def test_owners_from_three_sources(full, fake):  # noqa: F811
    gather(full, fake)
    vw = get(full, "/api/money?t=VOW3.DE")
    held = {o["name"]: o for o in vw["owners"]}
    assert held["Porsche SE"]["share"] == 31.9 and held["Porsche SE"]["source"] == "wikidata" and "Wrong Company" not in held and not any(o["name"].startswith("Q1") for o in vw["owns"])
    assert {"Audi", "Porsche"} <= {o["name"] for o in vw["owns"]} and any(c["id"] == "cars" for c in vw["chain"])
    nike = {o["name"]: o for o in get(full, "/api/money?t=NKE")["owners"]}
    assert nike["Great Hill Capital LLC"]["share"] == 7.4 and nike["Great Hill Capital LLC"]["source"] == "sec"
    top = get(full, "/api/money")
    assert top["filings"][0]["ticker"] == "NKE" and top["sources"]["starter"] > 100 and any(i["name"].startswith("Germany") for i in top["investors"])


def test_stocks_that_move_together(tmp_path):
    from aheadline.store import Store
    import random
    r, db = random.Random(4), Store(str(tmp_path / "r.db")).db
    market, a, b, c, rows = 100.0, 50.0, 70.0, 90.0, {"^GSPC": [], "A": [], "B": [], "C": []}
    for d in range(100):
        m, own = r.gauss(0, 0.01), r.gauss(0, 0.01)
        market *= 1 + m
        a *= 1 + m + own
        b *= 1 + m + own * 0.9 + r.gauss(0, 0.002)
        c *= 1 + m + r.gauss(0, 0.01)
        for k, v in zip(rows, (market, a, b, c)):
            rows[k].append([20000 + d, v])
    with db:
        db.executemany("INSERT INTO quotes VALUES(?,?,?,?,?,?)", [(k, NOW, v[-1][1], "USD", "{}", json.dumps(v)) for k, v in rows.items()])
    found = owners.together(db, "A", {})
    assert [x["ticker"] for x in found] == ["B"] and found[0]["r"] > 0.9                    # C only follows the market


# --- sources that treat the whole world alike -------------------------------------------------------------------

def test_trains_from_the_binary_format():
    late = pb(2, pb(1, b"a") + pb(3, pb(1, pb(1, b"t")) + pb(2, pb(2, pb(1, 900) + pb(2, int(NOW) + 60)))))
    early = pb(2, pb(1, b"b") + pb(3, pb(1, pb(1, b"u")) + pb(5, -120)))
    gone = pb(2, pb(1, b"c") + pb(3, pb(1, pb(1, b"v") + pb(4, 3))))
    assert list(trains.trips(pb(1, pb(1, b"2.0")) + late + early + gone, NOW)) == [(900, False), (-120, False), (None, True)]
    for broken in (b"<html>Not found</html>", late[:-3]):
        try:
            list(trains.trips(broken, NOW))
            raise AssertionError("a broken file must not pass")
        except (ValueError, IndexError):
            pass


def test_rivers_against_earlier_years():
    past = [1000 + n % 50 * 10 for n in range(180)]
    assert judge(1200, past)[0] == 0 and judge(550, past)[:2] == (2, -1) and judge(350, past)[:2] == (3, -1) and judge(2600, past)[:2] == (2, 1) and judge(1200, past[:20]) == (0, 0, None)


def test_wikipedia_readers_count_against_the_days_before():
    page = lambda *rows: {"items": [{"articles": [{"article": a, "views": v, "rank": n + 1} for n, (a, v) in enumerate(rows)]}]}
    day = wiki_views.rows(page(("Main_Page", 9e6), ("Special:Search", 8e6), ("Strait_of_Hormuz", 90000), ("Avatar:_Fire_and_Ash", 80000), ("Evergreen", 50000)))
    before = wiki_views.rows(page(("Evergreen", 48000), ("Other", 9000)))
    assert set(day) == {"Strait_of_Hormuz", "Avatar:_Fire_and_Ash", "Evergreen"}
    assert [(a, x) for a, _, x in wiki_views.risen([day, before, before], 300)] == [("Strait_of_Hormuz", 10.0), ("Avatar:_Fire_and_Ash", 8.9)]


def test_new_readings_and_coverage(full, fake):  # noqa: F811
    gather(full, fake)
    g = {x["name"]: x for x in get(full, "/api/vitals")["gauges"]}
    assert g["Yangtze, Wuhan"]["level"] == 3 and g["Yangtze, Wuhan"]["way"] == -1 and g["Brahmaputra, Bahadurabad"]["way"] == 1 and g["Amazon, Manaus"]["level"] == 0
    assert g["All ports, Bangladesh"]["level"] >= 2 and g["All ports, Germany"]["level"] == 0 and "All ports, Nauru" not in g
    assert g["Dutch railways"]["value"] == 35.0 and "Mindoro Strait" in g and "Bering Strait" not in g
    c = get(full, "/api/coverage")
    by = {r["id"]: r for r in c["regions"]}
    assert len(by) == 7 and by["europe"]["channels"]["rail"]["n"] >= 3 and by["africa"]["channels"]["rail"]["level"] == 0


def test_supply_page(full, fake):  # noqa: F811
    gather(full, fake)
    news(full.service.radar, *[(f"Paper {n}", f"Rebels seize cobalt mine in Congo, exports halted, report {n}") for n in range(9)])
    d = get(full, "/api/supply")
    by = {t["id"]: t for t in d["things"]}
    assert by["cobalt"]["strain"]["level"] >= 1 and by["cobalt"]["made"][0][1] == "Democratic Republic of the Congo" and len(d["things"]) > 60 and any("cobalt" in s["things"] for s in d["stories"])
    story = next(s for s in d["stories"] if "cobalt" in s["things"])
    full_story = get(full, f"/api/story/{story['id']}")
    assert full_story["supply"][0]["id"] == "cobalt" and full_story["supply"][0]["firms"]
    web = get(full, f"/api/web?hours=24&center=story:{story['id']}")
    assert any(n["type"] == "resource" and n["name"] == "Cobalt" for n in web["nodes"])


def test_nothing_secret_or_foreign_in_the_new_answers(full, fake):  # noqa: F811
    gather(full, fake)
    for path in ("/api/ahead", "/api/supply", "/api/money", "/api/coverage"):
        assert not re.search(r"password|api_key|private_key", json.dumps(get(full, path)))
