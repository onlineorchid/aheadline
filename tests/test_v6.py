"""Version 0.6: accuracy. Where values come from, one topic instead of many stories, corrections, polite requests, the tunnel."""
import asyncio
import json
import sqlite3
import time

import aiohttp
import pytest
from test_extras import NOW, fake, news  # noqa: F401
from test_v5 import arrange
from test_web import signed_in, site  # noqa: F401

from aheadline import analyse, events, facts, fixes, graph, impact, notify, stories
from aheadline import tunnel as wg
from aheadline.config import ConfigError
from aheadline.net import Manners, Net, TunnelDown, Waiting, is_local, retry_after
from aheadline.store import changes

CUBA = [("BBC", "US strikes Havana port, Trump says Cuban drone programme destroyed"), ("CBS", "US strikes Havana port after weeks of threats against Cuba"),
        ("AP", "Cuba vows to respond after US strikes on Havana"), ("CNN", "UN chief condemns US strikes on Cuba, calls for restraint"),
        ("FT", "Canada tells citizens to leave Cuba after US strikes"), ("WSJ", "Markets dip as US strikes Cuba"),
        ("Dawn", "Bangladesh floods: garment factories shut near Dhaka"), ("ABC", "Parliament of Peru votes on a new budget law")]


# --- what a value says about itself -----------------------------------------------------------------

def test_every_value_has_a_source():
    p = facts.public()
    assert set(p["labels"]) == {"measured", "reported", "derived", "estimated"} and all(x["label"] in p["labels"] and x["from"] and x["note"] for x in p["catalog"].values())
    from aheadline.energy import METRICS
    assert set(METRICS) <= set(p["catalog"]) and {"sea_passages", "internet_outages", "space_weather", "air_emergencies", "markets", "attention"} <= set(p["catalog"])


def test_only_the_country_is_no_point_on_the_map(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, ("A", "Peru: parliament votes on a new budget law"), ("B", "Parliament of Peru votes on the budget law"), ("A", "Explosion at a hotel in Istanbul kills three"), ("B", "Explosion in Istanbul hotel kills three people"))
    found = {x["country"]: x for x in signed_in("GET", "/api/overview?hours=24")[1]["stories"]}
    assert found["PE"]["lat"] is None and found["PE"]["place"] == {"from": "headline", "agree": 2, "of": 2, "exact": False}
    assert found["TR"]["lat"] == pytest.approx(41, abs=.5) and found["TR"]["place"]["exact"]


def test_unofficial_prices_are_checked():
    days = [(20000 + n, 100.0 + n) for n in range(10)]
    official = [(d * 86400.0, c * 1.001) for d, c in days]
    assert facts.compare("^VIX", dict(days), official)["ok"] and not facts.compare("^VIX", dict(days), [(t, c * 1.05) for t, c in official])["ok"]
    assert facts.compare("^VIX", dict(days), official[:1]) is None                                   # one day proves nothing
    now = 20010 * 86400
    assert changes(days, 1090.0, now).get("odd") and not changes(days, 60.0, now).get("odd")          # ten times is a split, minus 45% can be news


def test_talk_and_prices_do_not_make_a_report_truer():
    s = {"raw": {"outlets": {"A": 3, "B": 3}, "hidden": 0, "event": None, "versions": [1, 2], "count": 2}, "fixed": []}
    assert impact.certainty_of_story(s)["score"] == impact.certainty_of_story({**s, "talked": True})["score"]
    assert impact.certainty_of_story({**s, "fixed": ["mixed"]})["score"] < impact.certainty_of_story(s)["score"]


@pytest.mark.parametrize("text, wrong", [
    ("US strikes port of Havana, at least four killed", []), ("US strikes Havana, 40 killed", ["40"]), ("Trump orders strikes on Cuba and Venezuela", ["Venezuela"]),
    ("Strike hit the Mariel terminal", ["Mariel"]), ("The United States attacked Cuba. Washington calls the drone programme destroyed.", [])])
def test_a_model_may_not_add_facts(text, wrong):
    source = "US strikes Havana port, Trump says Cuban drone programme destroyed\nAt least 4 killed as US strikes Cuba"
    assert analyse.invented(text, source) == wrong


# --- topics -----------------------------------------------------------------------------------------

def test_stories_about_one_event_are_one_topic(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *CUBA)
    d = signed_in("GET", "/api/overview?hours=24")[1]
    cuba = [x for x in d["stories"] if "Cuba" in x["title"] or "Havana" in x["title"]]
    assert len(cuba) >= 3 and len({x["about"] for x in cuba}) == 1 and d["topics"][str(cuba[0]["about"])]["stories"] == len(cuba)
    assert all(x["about"] == x["id"] for x in d["stories"] if x not in cuba)                           # floods and Peru stay on their own
    detail = signed_in("GET", f"/api/story/{cuba[0]['id']}")[1]
    assert {x["id"] for x in detail["same"]} == {x["id"] for x in cuba[1:]} and detail["place"]["agree"] >= 1


def test_the_first_picture_shows_many_topics(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *CUBA)
    w = signed_in("GET", "/api/web?hours=24&most=24")[1]
    heads = [n for n in w["nodes"] if n["type"] in ("topic", "story")]
    assert w["center"] == "" and len(heads) == w["topics"] == 3 and sum(n["type"] == "topic" for n in heads) == 1
    for n in heads:                                                                                # no topic takes more than a quarter
        assert sum(n["id"] in (e["a"], e["b"]) for e in w["edges"]) <= 24 // 4
    topic = next(n for n in heads if n["type"] == "topic")
    near = signed_in("GET", f"/api/web?hours=24&center={topic['id']}")[1]
    part = next(n for n in near["nodes"] if n["type"] == "story" and n["country"] == "CU")
    assert signed_in("GET", f"/api/web?hours=24&center={part['id']}")[1]["center"] == topic["id"]      # a part leads to the whole


def test_grouping_keeps_apart_what_only_shares_a_country():
    story = lambda i, words, cc, group="conflict": {"id": i, "country": cc, "countries": [cc], "group": group, "first": NOW - 600, "last": NOW, "raw": {"count": 2, "words": dict.fromkeys(words.split(), 2), "names": {}}}
    found = [story(1, "strike havana port drone", "CU"), story(2, "strike port havana respond", "CU"), story(3, "power cut hospital", "CU"), story(4, "football cup final", "CU", "other")]
    assert [[s["id"] for s in e] for e in events.group(found)] == [[1, 2], [3], [4]]


def test_phone_gets_one_message_for_each_topic():
    s = lambda i, about, score: {"id": i, "about": about, "impact": {"score": 80}, "certainty": {"score": 90}, "first": NOW, "group": "conflict", "score": score}
    c = {"quiet": [0, 0], "most_a_day": 6, "min_impact": 50, "min_certainty": 50, "only_view": ""}
    found = [s(1, 1, 9), s(2, 1, 8), s(3, 3, 5)]
    assert [x["id"] for x in notify.choose(c, found, set(), 0, NOW)] == [1, 3] and [x["id"] for x in notify.choose(c, found, {"story 2"}, 0, NOW)] == [3]


# --- corrections ------------------------------------------------------------------------------------

def test_corrections_count_at_once_and_stay(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, ("A", "Apple opens a new office in Lagos, Nigeria"), ("B", "Apple opens new office in Lagos in Nigeria"))
    st = signed_in("GET", "/api/overview?hours=24")[1]["stories"][0]
    assert st["country"] == "NG" and "AAPL" in st["stocks"]
    assert signed_in("POST", "/api/check", json={"story": st["id"], "wrong": {"country": "GH", "topic": "tech", "not": ["AAPL", "made up"], "mixed": True}})[0] == 200
    new = signed_in("GET", "/api/overview?hours=24")[1]["stories"][0]
    assert (new["country"], new["topic"], new["place"]["from"]) == ("GH", "tech", "you") and "AAPL" not in new["stocks"] and new["fixed"] == ["country", "mixed", "not", "topic"]
    a = signed_in("GET", "/api/accuracy")[1]
    assert a["n"] == 0 and a["fixed"] == 1                                                         # corrected while reading: does not count for the accuracy
    db = sqlite3.connect(s.cfg["database"])
    db.execute("UPDATE stories SET id=77 WHERE id=?", (st["id"],))
    db.commit(), db.close()
    s.radar.store.move_story(st["id"], 77)                                                          # merged with another story
    assert fixes.load(s.radar.store.db)[77]["country"] == "GH"
    assert signed_in("POST", "/api/check", json={"story": 77, "undo": True})[0] == 200 and not fixes.load(s.radar.store.db)
    assert signed_in("POST", "/api/check", json={"story": 77, "wrong": {"country": "XX"}})[0] == 400


def test_accuracy_counts_stories_drawn_by_chance(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *CUBA)
    seen = set()
    for n in range(3):
        st = signed_in("GET", "/api/check")[1]["story"]
        assert st["listed"] and st["id"] not in seen
        seen.add(st["id"])
        signed_in("POST", "/api/check", json={"story": st["id"], "drawn": True, "wrong": {} if n else {"topic": "culture"}})
    a = signed_in("GET", "/api/accuracy")[1]
    assert a["n"] == 3 and a["parts"]["topic"]["right"] == 2 and a["parts"]["place"]["right"] == 3
    low, high = a["parts"]["place"]["span"]
    assert low < 50 and high == 100                                                                # three stories prove little, and it says so
    text = signed_in("GET", "/api/report")[1]
    assert "3 stories by chance" in text and "culture" in text


# --- polite requests --------------------------------------------------------------------------------

class Answer:
    def __init__(self, status, url, **headers):
        self.status, self.headers, self.reason = status, headers, "No"
        self.request_info = aiohttp.RequestInfo(url, "GET", {}, url)


def test_waits_when_a_site_says_no(monkeypatch):
    from yarl import URL
    m, url = Manners(), URL("https://news.example.org/feed")

    async def ask(u=url):
        async with m.turn(u):
            pass
    asyncio.run(ask())
    m.note(url, Answer(403, url))
    with pytest.raises(Waiting) as e:
        asyncio.run(ask())
    assert e.value.status == 403 and "next try" in str(e.value)
    asyncio.run(ask(URL("https://news.example.org/other")))                                         # another page of the site is fine
    m.note(url, Answer(429, url, **{"Retry-After": "1800"}))
    with pytest.raises(Waiting) as e:                                                               # now the whole site
        asyncio.run(ask(URL("https://news.example.org/third")))
    assert e.value.status == 429 and 1700 < m.site("news.example.org").no[0] - time.time() < 1900
    m.forget("https://news.example.org/x")
    asyncio.run(ask())
    q = m.summary()
    assert q["requests"] == 3 and q["sites"] == 1 and q["refused"] == 2


def test_a_no_stays_a_problem_while_we_wait():
    from aheadline.health import Part, state
    p = lambda error: Part(first=NOW - 9999, last_try=NOW, fails=5, since=NOW - 9000, error=error)
    assert state(p("Waiting: 403, message='Forbidden', url='https://a.b/c', next try 14:20"), True, False, NOW, 0)[0] == "never"
    st, why = state(p("Waiting: 429, message='Too Many Requests', url='https://a.b/c', next try 14:20"), True, False, NOW, 0)
    assert st == "paused" and why.endswith("Next try 14:20")
    assert state(p("Needs the WireGuard tunnel, which is not connected"), True, False, NOW, 0)[0] == "paused"


def test_retry_after_and_local_addresses():
    assert retry_after("120", NOW) == 120 and retry_after(None, NOW) is None and retry_after("soon", NOW) is None
    assert retry_after("Wed, 21 Oct 2026 07:28:00 GMT", 1792567670) == pytest.approx(10, abs=1)
    assert all(map(is_local, ("localhost", "127.0.0.1", "192.168.1.9", "10.0.0.1", "nas.local", "nas", "::1"))) and not any(map(is_local, ("bbc.co.uk", "9.9.9.9", "2606:4700::1111")))


def test_slow_feeds_are_asked_less_often():
    from aheadline.sources.rss import Rss
    r = Rss("x", {"feeds": {}, "interval": 300}, None, None)
    assert r._pause(60, "") == 300 and r._pause(86400, "") == 3600 and r._pause(4000, "") == 1000
    assert r._pause(600, "60") == 300 and r._pause(7200, "60") == 3600                             # its wish counts, unless its own rhythm says otherwise


# --- the tunnel -------------------------------------------------------------------------------------

PRIVATE, PUBLIC = "XasIfmJKikt54X+Lg4AO5m87sSkmGLb9HC+LJ/+I4Os=", "3p7bfXt9wbTTW2HC7OQ1Nz+DQ8hbeGdNrfx+FG+IK08="      # RFC 7748, chapter 6.1, Bob
CONF = f"[Interface]\nPrivateKey = {PRIVATE}\nAddress = 10.8.0.5/24, fd00::5/64\nDNS = 10.8.0.1, home.lan\n\n[Peer]\nPublicKey = {PUBLIC}\nAllowedIPs = 0.0.0.0/0\nEndpoint = vpn.example.com:51820 # mine\n"


def test_keys():
    assert wg.public_key(PRIVATE) == PUBLIC and len(wg.new_key()) == 44 and wg.new_key() != wg.new_key()


def test_configuration_of_the_tunnel(tmp_path):
    t = wg.Tunnel(tmp_path / "radar.db")
    t.set({"text": CONF})
    p = t.public()
    assert p["key"] == PUBLIC and p["address"] == "10.8.0.5/32, fd00::5/128" and p["dns"] == "10.8.0.1" and p["endpoint"] == "vpn.example.com:51820" and p["complete"]
    assert PRIVATE not in json.dumps(p) and t.file.stat().st_mode & 0o777 == 0o600
    t.set({"server_key": PUBLIC, "endpoint": "[2a01::1]:443", "address": "10.8.0.9", "dns": "", "preshared_key": PRIVATE})
    assert t.load()["dns"] == "1.1.1.1" and t.load()["private_key"] == PRIVATE and t.public()["preshared"]
    t.set({"server_key": PUBLIC, "endpoint": "vpn.example.com:443", "address": "10.8.0.9", "dns": ""})
    assert t.load()["preshared_key"] == PRIVATE                                                     # empty means: keep it
    text = wg.helper_conf(t.load(), 1234, "u", "p")
    assert "BindAddress = 127.0.0.1:1234" in text and "Address = 10.8.0.9/32" in text and "AllowedIPs = 0.0.0.0/0, ::/0" in text
    t.forget()
    assert not t.load()


@pytest.mark.parametrize("change", [{"endpoint": "vpn.example.com"}, {"endpoint": "a:1\nPostUp = rm"}, {"endpoint": "$HOME:51820"}, {"address": "ten"}, {"dns": "$KEY"}, {"server_key": "abc"}, {"mtu": "9"}])
def test_nothing_else_slips_into_the_file(change):
    good = {"private_key": PRIVATE, "server_key": PUBLIC, "endpoint": "vpn.example.com:51820", "address": "10.8.0.5"}
    assert wg.check(good)
    with pytest.raises(ConfigError):
        wg.check({**good, **change})


def test_unknown_programs_are_thrown_away(tmp_path):
    t = wg.Tunnel(tmp_path / "radar.db")
    with pytest.raises(ConfigError, match="thrown away"):
        t._unpack(b"something else", wg.FILES["arm64"])
    assert not t.program.exists()


def test_which_way_a_request_takes():
    class Fake:
        up, proxy = True, {"proxy": "http://127.0.0.1:1"}

        async def ready(self):
            return self.up
    t, way = Fake(), lambda n, s, u: asyncio.run(n.way(s, u))
    net = Net(None, None, t, ["fred", "bbc.co.uk"])
    assert way(net, "news_us", "https://cnn.com/rss") == t.proxy and way(net, "Fred", "https://stlouisfed.org/x") == {} == way(net, "news_europe", "https://feeds.bbc.co.uk/x")
    assert way(net, "news_us", "http://192.168.1.4/feed") == {} == way(Net(None), "news_us", "https://cnn.com/rss")      # your own network, and no tunnel at all
    t.up = False
    with pytest.raises(TunnelDown):
        way(net, "news_us", "https://cnn.com/rss")                                                  # never quietly from home
    assert way(Net(None, None, t, when_down="direct"), "news_us", "https://cnn.com/rss") == {}


def test_tunnel_in_the_page(signed_in):  # noqa: F811
    d = signed_in("GET", "/api/tunnel")[1]
    assert d["enabled"] is False and d["when_down"] == "pause" and d["state"] == "off" and not d["key"]
    d = signed_in("POST", "/api/tunnel", json={"op": "key"})[1]
    assert len(d["key"]) == 44 and not d["complete"] and "private" not in json.dumps(d)
    assert signed_in("POST", "/api/tunnel", json={"op": "server", "server_key": "x", "endpoint": "a:1", "address": "10.0.0.2"})[0] == 400
    d = signed_in("POST", "/api/tunnel", json={"op": "server", "server_key": PUBLIC, "endpoint": "a.example.org:51820", "address": "10.0.0.2"})[1]
    assert d["complete"] and signed_in("POST", "/api/settings", json={"op": "wireguard", "values": {"direct": ["FRED"], "when_down": "direct"}})[0] == 200
    d = signed_in("GET", "/api/tunnel")[1]
    assert d["direct"] == ["fred"] and d["when_down"] == "direct"
    assert "a.example.org" not in signed_in("GET", "/api/report")[1]
    assert signed_in("POST", "/api/tunnel", json={"op": "forget"})[0] == 200 and not signed_in("GET", "/api/tunnel")[1]["key"]


def test_errors_of_the_page_reach_the_report(signed_in):  # noqa: F811
    signed_in("POST", "/api/oops", json={"text": "#world: x is undefined (app.js:12)"})
    assert "x is undefined" in signed_in("GET", "/api/report")[1]


def test_a_late_page_is_asked_again_soon_but_not_forever():
    from yarl import URL
    m, url, waits = Manners(), URL("https://data.example.org/file.zip"), []
    for _ in range(6):
        m.note(url, Answer(404, url))
        waits.append(round((m.pages[str(url)][0] - time.time()) / 60))
    assert waits[0] == 1 and 4 <= waits[1] <= 6 and all(1300 < w < 1550 for w in waits[4:])          # a minute, five minutes, ... once a day
    m.note(url, Answer(200, url))
    assert not m.pages
