"""Version 0.7: cyber board, cloud outages, sea cables, Google Trends, less noise, the situation in three lines, better briefing."""
import json
import sqlite3
import time

import pytest
from test_extras import NOW, collect, fake, finish, full, news, use  # noqa: F401
from test_v5 import arrange
from test_web import signed_in, site  # noqa: F401

from aheadline import analyse, cables, config, cyber, digest, interest, listings, noise
from aheadline.analyse import topic_of
from aheadline.sources import cloud_status, google_trends


@pytest.mark.parametrize("title, topic", [
    ("Canadian telecom giant Rogers discloses second data breach of 2026", "cyber"), ("Massive AWS outage takes down Snapchat and Roblox", "cyber"), ("Störung bei Microsoft 365: Outlook und Teams ausgefallen", "cyber"),
    ("Ransomware attack forces hospital to cancel surgeries", "cyber"), ("Cloudflare down: websites worldwide unreachable", "cyber"), ("Power outage hits Havana after storm", "disaster"),
    ("Israel accuses Hezbollah of ceasefire breach", "conflict"), ("Nvidia unveils new AI chip", "tech"), ("Undersea cable between Finland and Germany damaged in Baltic Sea", "cyber")])
def test_cyber_is_a_subject_of_its_own(title, topic):
    assert topic_of(title) == topic and analyse.GROUPS[topic] == {"cyber": "cyber", "disaster": "nature", "conflict": "conflict", "tech": "power"}[topic]


# --- sea cables -------------------------------------------------------------------------------------

def test_cable_data_is_sound():
    rows, known = cables.systems(), analyse.countries()
    assert len(rows) >= 85 and len({c["n"] for c in rows}) == len(rows)
    for c in rows:
        assert set(c["cc"]) <= set(known) | {"SJ", "CX"} and c["at"] and c["l"], c["n"]
        for line in c["l"]:
            assert len(line) >= 2 and all(-90 < y < 90 for _, y in line) and all(abs(a[0] - b[0]) < 180 for a, b in zip(line, line[1:])), c["n"]


@pytest.mark.parametrize("title, expected", [
    ("Undersea cable between Finland and Germany damaged in Baltic Sea", {"C-Lion1"}), ("C-Lion1 cable severed, Finland opens sabotage probe", {"C-Lion1"}),
    ("Estlink 2 power cable outage: Finland seizes tanker Eagle S", {"Estlink 2"}), ("Taiwan says Chinese ship cut undersea cable near Matsu", {"Taiwan-Matsu No. 2", "Taiwan-Matsu No. 3"}),
    ("Meta to build new undersea cable linking five continents", None), ("Copper thieves cut data cable, trains stop in Germany", None), ("Cable news network cuts staff", None), ("Apollo 11 cable auctioned", None)])
def test_which_cable_is_meant(title, expected):
    hit = cables.about(title, "", [cc for cc, _, _ in analyse.locate(title)])
    assert (hit and {*hit["named"], *hit["near"]}) == expected


def test_a_damaged_cable_lights_up(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *[(o, "Undersea cable C-Lion1 damaged in the Baltic Sea, Finland opens sabotage probe") for o in ("A", "B")], ("C", "Finland probes sabotage after C-Lion1 undersea cable damaged in Baltic"))
    d = signed_in("GET", "/api/overview?hours=24")[1]
    c = d["cables"][0]
    assert c["name"] == "C-Lion1" and c["how"] == "named" and c["level"] >= 2 and c["stories"][0]["id"] in {x["id"] for x in d["stories"]} and "FI" in c["lands"]
    w = signed_in("GET", f"/api/web?hours=24&center=cable:C-Lion1")[1]
    assert any(e["why"] == "Names this cable" for e in w["edges"])


# --- searches ---------------------------------------------------------------------------------------

def test_google_feed():
    assert [google_trends.number(x) for x in ("2000+", "5K+", "1M+", "10,000+", "", None)] == [2000, 5000, 10**6, 10000, 0, 0]


def gather(full, fake):  # noqa: F811
    collect(fake, full.service)
    r = full.service.radar
    for _ in range(2):
        batch, r.batch = r.batch, []
        r._tick(batch, [], NOW, True, True)


def test_searches_find_their_story_and_noise_waits(full, fake):  # noqa: F811
    news(full.service.radar, ("A", "Port strike in Rotterdam delays containers"), ("B", "Rotterdam port strike: containers delayed for days"), ("C", "Dock workers strike in the port of Rotterdam"))
    gather(full, fake)
    d = full("GET", "/api/overview?hours=24")[1]
    port = next(x for x in d["interest"] if x["title"] and "otterdam" in x["title"])
    assert not port["quiet"] and port["from"]["google"] >= 70000 and port["from"]["mastodon"] == 100 and port["from"]["bluesky"] == 1800 and {"DE", "US"} <= set(port["places"])
    story = next(x for x in d["stories"] if x["id"] == port["story"])
    assert story["wanted"]["from"]["google"] >= 70000 and story["talked"]
    quiet = {t["term"] for x in d["interest"] if x["quiet"] for t in x["terms"]}
    assert {"tv programm heute", "nba scores", "Panthers vs. Steelers"} <= quiet
    spacex = next(x for x in d["interest"] if "SPCX" in x["stocks"])
    assert spacex["terms"][0]["term"] == "spacex aktie" and not spacex["quiet"]
    w = full("GET", f"/api/web?hours=24&center=story:{port['story']}")[1]
    assert any(n["type"] == "search" for n in w["nodes"])


def test_searches_do_not_make_a_story_truer(full, fake):  # noqa: F811
    news(full.service.radar, ("A", "Port strike in Rotterdam delays containers"))
    before = next(x for x in full("GET", "/api/overview?hours=24")[1]["stories"] if "Rotterdam" in x["title"])["certainty"]["score"]
    gather(full, fake)
    after = next(x for x in full("GET", "/api/overview?hours=25")[1]["stories"] if "Rotterdam" in x["title"])
    assert after["certainty"]["score"] == before and after["wanted"]


# --- the cyber board --------------------------------------------------------------------------------

def test_cyber_board(full, fake):  # noqa: F811
    gather(full, fake)
    d = full("GET", "/api/overview?hours=24")[1]
    board = {s["name"]: s for s in d["cyber"]["services"]}
    assert board["AWS"]["level"] == 3 and board["Cloudflare"]["level"] == 2 and board["Google Cloud"]["level"] == 2 and board["GitHub"]["level"] == 0 and "Dropbox" not in board
    assert [o["old"] for o in board["AWS"]["open"]] == [False, True]                                    # broken since months is a state, not news
    aws = next(x for x in d["sensors"] if x["source"] == "cloud_status" and x["title"].startswith("AWS"))
    assert aws["country"] == "US" and aws["lat"] and aws["severity"] == 3 and "Maintenance" not in str(d["cyber"]) and "Dropbox" in full.service.radar.parts["cloud_status"]
    assert [h["maker"] for h in d["cyber"]["holes"]] == ["Fortinet", "Cisco"] and d["cyber"]["holes"][0]["ransom"]
    r = d["cyber"]["ransom"]
    assert r["week"] == 3 and [v["name"] for v in r["victims"]] == ["Zalando SE", "Small Shop Ltd"] and r["victims"][0]["ticker"] == "ZAL.DE" and "onion" not in json.dumps(r) and "secret stuff" not in json.dumps(r)
    assert "ZZZQ" in full.service.radar.stories.stocks.names and full.service.radar.stories.stocks.find("Zzzquil Robotics shares soar") == {"ZZZQ": ""}


def test_status_pages_in_odd_formats():
    assert list(cloud_status.aws(b"[]")) == [] and list(cloud_status.google(b"[]")) == []
    assert list(cloud_status.page(b'{"incidents":[{"id":"1","name":"Errors","impact":"critical","status":"monitoring"}]}'))[0]["level"] == 2
    assert not list(cloud_status.page(b'{"incidents":[{"id":"1","name":"Planned maintenance","impact":"critical","status":"in_progress"},{"id":"2","name":"x","impact":"none","status":"identified"}]}'))


# --- companies --------------------------------------------------------------------------------------

def test_global_players_are_known():
    known, stocks = analyse.companies(), analyse.Stocks({}, None)
    assert len(known) > 1600 and {"SPCX", "ANT", "NET", "CRWV", "TSM", "ASML", "TD", "BUD", "D05.SI", "SBIN.NS"} <= set(known)
    assert stocks.find("SpaceX launches 60 satellites") == {"SPCX": ""} and "TOST" not in stocks.find("Fans toast the new year") and "NET" in stocks.find("Cloudflare says a bug caused the outage")
    row = lambda s, n, cap: {"symbol": s, "name": n, "marketCap": cap, "country": "United States", "sector": "Technology", "industry": ""}
    new = listings.unknown([row("NEWC", "Newcorp Dynamics Inc. Common Stock", "2e10"), row("AAPL", "Apple Inc. Common Stock", "4e12"), row("TINY", "Tiny Inc.", "1e6"), row("NEWCP", "Newcorp Dynamics Inc. 5% Preferred", "3e10")], known, 1e10)
    assert list(new) == ["NEWC"] and new["NEWC"]["n"] == "Newcorp Dynamics"


# --- noise ------------------------------------------------------------------------------------------

def test_noise_waits_but_nothing_is_lost(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *[(o, "Iran blocks Strait of Hormuz, oil tankers turn back") for o in "ABCDEF"], ("A", "Man arrested after burglary in Leeds"), *[(o, "Lakers beat Celtics in overtime thriller") for o in "ABC"], ("A", "Zalando to cut jobs in Berlin"))
    d = signed_in("GET", "/api/overview?hours=24")[1]
    quiet = {x["title"]: x["quiet"] for x in d["stories"]}
    assert len(quiet) == 4 and not next(v for k, v in quiet.items() if "Hormuz" in k) and quiet["Man arrested after burglary in Leeds"] and quiet["Lakers beat Celtics in overtime thriller"]
    assert not quiet["Zalando to cut jobs in Berlin"]                                                   # you follow it


def test_minor_for_the_model_is_minor():
    s = {"impact": {"score": 30, "theme": None}, "certainty": {"score": 70}, "ai": {"importance": 2}, "stocks": {}, "group": "power", "topic": "politics", "outlets": 20, "raw": {"outlets": {}}, "event": False, "fixed": []}
    assert "language model" in noise.why_quiet(s) and not noise.why_quiet({**s, "ai": {"importance": 4}}) and not noise.why_quiet({**s, "match": ["x"]})


# --- situation, briefing, links ---------------------------------------------------------------------

MANY = [(o, t) for t in ("Iran blocks Strait of Hormuz, oil tankers turn back", "Massive AWS outage takes down shops and banks", "Bangladesh floods stop garment factories near Dhaka", "European Central Bank raises interest rates to fight inflation") for o in "ABCDE"]


def test_situation_works_without_a_model(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *MANY)
    d = signed_in("GET", "/api/overview?hours=24")[1]
    assert d["situation"]["by"] == "" and len(d["situation"]["lines"]) == 3 and len({x["country"] for x in d["situation"]["lines"]}) == 3 and not d["ai"]
    b = signed_in("GET", "/api/briefings")[1]
    assert not b["enabled"] and {"world", "cyber", "markets", "supply"} & {r["key"] for r in b["now"]["areas"]} and b["now"]["count"]["topics"] == 4 and b["now"]["count"]["new"] is None


def test_the_model_words_the_situation(full, fake):  # noqa: F811
    news(full.service.radar, *MANY)
    use(full, fake)
    assert full("GET", "/api/overview?hours=24")[1]["ai"] and "" in full.service.assistant.seen
    assert fake["run"](full.service.assistant.situation(full.service, "")) is True
    d = full("GET", "/api/overview?hours=26")[1]["situation"]
    assert d["by"] == "small-model" and all(x["text"].startswith("In short") for x in d["lines"]) and 424242 not in {x["story"] for x in d["lines"]}
    calls = len(fake["seen"])
    assert fake["run"](full.service.assistant.situation(full.service, "")) is False and len(fake["seen"]) == calls       # nothing new, no cost
    status, r = finish(full, fake, "/api/briefing", {})
    assert status == 200
    news(full.service.radar, *[(o, "Volcano erupts in Iceland, flights to Europe cancelled") for o in "ABCDEFG"])
    now = full("GET", "/api/briefings")[1]["now"]
    change = {t["title"]: t["change"] for r in now["areas"] for t in r["topics"]}
    assert next(v for k, v in change.items() if "Iceland" in k) == "new" and next(v for k, v in change.items() if "Hormuz" in k) == "same" and now["count"]["new"] == 1


def test_sentences_that_no_headline_backs_are_dropped():
    source = "US strikes Havana port, 4 killed"
    assert digest.clean("US strikes hit Havana. At least 40 died. Four people were killed.", source, True, 300) == "US strikes hit Havana. Four people were killed."
    t = {"headlines": ["Fire in Leeds"], "country": "United Kingdom", "certainty": 98, "id": 179898, "impact": 40, "what_usually_follows": "Local."}
    assert "98" not in digest.words(t)


def test_analysis_of_links(full, fake):  # noqa: F811
    news(full.service.radar, *[(o, "Oil tanker Eagle S breaks undersea cable near Finland") for o in "ABC"], *[(o, "Egypt detains tanker Eagle S at Port Said over unpaid fees") for o in "ABC"], *[(o, "Zalando opens logistics centre in Poland") for o in "ABC"], *[(o, "Strike at Zalando in Spain ends") for o in "ABC"],
         *[(o, "Maersk ship attacked by drones in the Red Sea") for o in "ABC"], *[(o, "Maersk cuts 2,000 office jobs in Denmark") for o in "ABC"],
         *[(o, "Nvidia chips smuggled to Iran, US prosecutors say") for o in "ABC"], *[(o, "Earthquake in Taiwan halts Nvidia supplier's chip factory") for o in "ABC"])
    use(full, fake)
    r = full("GET", "/api/web/hidden?hours=72")[1]
    assert r["ai"] and r["analysis"] is None and len(r["links"]) >= 2
    status, done = finish(full, fake, "/api/web/analysis?hours=72", {})
    assert status == 200 and done["result"]["summary"].startswith("Several of these topics")
    note = full("GET", "/api/web/hidden?hours=72")[1]["analysis"]
    assert note["links"] and all(x["worth"] in ("look", "known", "chance") for x in note["links"].values())


def test_questions_know_the_page(full, fake):  # noqa: F811
    gather(full, fake)
    use(full, fake)
    i = full("GET", "/api/overview?hours=24")[1]["stories"][0]["id"]
    for look, key in (({"page": "world", "story": i, "words": "World, story open", "history": [{"question": "a", "answer": "b"}]}, "instruments"), ({"page": "rising"}, "security_holes_in_use"), ({"page": "stocks", "tickers": ["SAP.DE"]}, "stocks"),
                      ({"page": "energy"}, "energy"), ({"page": "system"}, "feeds"), ({"page": "web", "center": f"story:{i}"}, "unexpected_links"), ({"page": "nonsense", "history": "x", "story": "1"}, "stories")):
        status, r = finish(full, fake, "/api/ask?hours=24", {"question": "What does this mean?", "look": look})
        sent = json.loads(fake["seen"][-1][1]["messages"][1]["content"])
        assert status == 200 and r["result"]["answer"] and key in sent, (look, list(sent))
        if look.get("story") == i:
            assert sent["stories"][0]["id"] == i and sent["stories"][0]["the_person_has_this_open"] and sent["earlier"]


def test_contact_address(signed_in):  # noqa: F811
    assert signed_in("POST", "/api/settings", json={"op": "contact", "email": "radar@example.org"})[0] == 200
    assert config.load("config.yaml")["user_agent"].endswith("(radar@example.org)")
    assert signed_in("POST", "/api/settings", json={"op": "contact", "email": "x y"})[0] == 400


def test_update_turns_tech_into_cyber_and_tech(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("""version: 6
user_agent: "newsradar/0.6 (anna@example.org)"
views:
  Tech: {topics: {tech: 1.9, politics: 0.2}, words: [my own word, ai], stocks: [MINE], blocks: [stocks, effects]}
  Mine: {topics: {tech: 0.3}, blocks: [world]}
alerts: {only_view: Tech}
sources:
  news_security: {type: rss, feeds: {The Record: "https://therecord.media/feed/", Defense News: "https://d.example/feed"}}
""")
    import os
    config.upgrade(path, os.path.join(os.path.dirname(__file__), "..", "config.default.yaml"))
    c = config.load(path)
    v = c["views"]["Cyber & Tech"]
    assert list(c["views"]) == ["Cyber & Tech", "Mine"] and "my own word" in v["words"] and "ransomware" in v["words"] and "MINE" in v["stocks"] and v["blocks"][0] == "cyber" and v["topics"]["cyber"] == 2.0 and v["topics"]["politics"] == 0.2
    assert c["views"]["Mine"]["topics"]["cyber"] == 0.3 and c["alerts"]["only_view"] == "Cyber & Tech" and c["sources"]["news_security"]["feeds"]["The Record"]["topic"] == "cyber"
    assert {"google_trends", "cloud_status", "news_cyber", "exploited", "ransomware", "bluesky_trends", "mastodon_links", "listings"} <= set(c["sources"]) and "The Record" not in c["sources"]["news_cyber"]["feeds"]
    assert "gdelt" not in c["sources"] and "news_fashion" not in c["sources"]                           # what you deleted stays deleted


def test_matching_needs_more_than_one_common_word():
    shown = [{"id": 1, "words": {"port": 1, "rotterdam": 1, "strike": 1}, "title": "Port strike in Rotterdam", "group": "power", "topic": "economy", "quiet": "", "impact": {"score": 50}},
             {"id": 2, "words": {"strike": 1, "berlin": 1}, "title": "Berlin strike", "group": "power", "topic": "economy", "quiet": "", "impact": {"score": 50}}]
    row = lambda term, *heads: {"source": "google_trends", "key": term, "term": term, "geo": "DE", "n": 1000, "heads": list(heads), "url": "", "first": 1, "ts": 1}
    found = {x["terms"][0]["term"]: x["story"] for x in interest.build([row("rotterdam", "Strike at Rotterdam port"), row("strike the ball", "How to strike a ball")], shown, {}, None, {})}
    assert found == {"rotterdam": 1, "strike the ball": None}


def test_without_a_model_briefings_are_kept_too(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *MANY)
    fake["run"](s.assistant.plain_briefing(s))
    news(s.radar, *[(o, "Volcano erupts in Iceland, flights to Europe cancelled") for o in "ABCDEFG"])
    b = signed_in("GET", "/api/briefings")[1]
    assert b["briefings"][0]["headline"] and b["briefings"][0]["model"] == "" and b["now"]["count"]["new"] == 1 and "snapshot" not in b["briefings"][0]


def test_client_configuration_can_be_edited(signed_in):  # noqa: F811
    from aheadline import tunnel as wg
    peer, call = wg.public_key(wg.new_key()), lambda **d: signed_in("POST", "/api/tunnel", json=d)
    assert call(op="address", address="10.8.0.2/32")[1]["address"] == "10.8.0.2/32"               # before there is a key or a server
    key = call(op="key")[1]["key"]
    assert call(op="address", address="300.1.1.1")[0] == 400
    t = call(op="server", server_key=peer, endpoint="vpn.example.org:51820", dns="", preshared_key=wg.new_key())[1]
    assert t["complete"] and t["address"] == "10.8.0.2/32" and t["key"] == key
    text, old = t["text_"], signed_in.service.tunnel.load()
    assert "Address = 10.8.0.2/32" in text and text.count("(kept secret)") == 2 and old["private_key"] not in text and old["preshared_key"] not in text
    t = call(op="server", text=text.replace("10.8.0.2", "10.8.0.3").replace("PersistentKeepalive = 25", "PersistentKeepalive = 15\nMTU = 1380"))[1]
    new = signed_in.service.tunnel.load()
    assert new["address"] == "10.8.0.3/32" and new["private_key"] == old["private_key"] and new["preshared_key"] == old["preshared_key"] and new["keepalive"] == "15" and new["mtu"] == "1380"
    assert "PersistentKeepalive = 15" in wg.helper_conf(new, 1, "u", "p") and "MTU = 1380" in wg.helper_conf(new, 1, "u", "p")
    assert "0.0.0.0/0" in call(op="server", text=text.replace("0.0.0.0/0, ::/0", "10.8.0.0/24"))[1]["error"]
    assert "PresharedKey" not in call(op="server", text="\n".join(line for line in text.splitlines() if "Preshared" not in line))[1]["text_"]
