"""Honest states, report, archive, views, translation, track record, connections and messages."""
import asyncio
import json
import sqlite3
import time
from pathlib import Path

import pytest
from test_extras import NOW, collect, fake, news  # noqa: F401
from test_web import signed_in, site  # noqa: F401

from aheadline import app, config, graph, health, impact, notify, record, translate, views, web
from aheadline.core import Item
from aheadline.net import Net
from aheadline.discover import candidates

ROOT = Path(__file__).parent.parent
FASHION = [("BBC", "Floods stop garment factories in Bangladesh, exporters warn"), ("Reuters", "Garment factories in Bangladesh closed after floods"),
           ("Dawn", "Bangladesh floods: garment factories shut near Dhaka"), ("FT", "Zalando cuts its profit forecast, shares slump"), ("WSJ", "Zalando shares slump after profit warning"),
           ("AP", "Parliament of Peru votes on a new budget law"), ("CNN", "Tim Cook visits a school in Lagos, Nigeria"), ("ABC", "Apple chief Tim Cook meets the president of Brazil")]


# --- health -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("error, word", [
    ("ClientConnectorError: Cannot connect to host a.b:443 ssl:default [Connect call failed]", "connection broke"), ("ClientConnectorCertificateError: host a.b:443 ssl:True [SSLCertVerificationError]", "certificate"),
    ("ClientResponseError: 404, message='Not Found'", "no longer exists"), ("ClientResponseError: 403, message='Forbidden'", "refuses"), ("ClientResponseError: 402, url='https://tollbit.x'", "wants money"),
    ("ClientConnectorDNSError: Name or service not known", "cannot be found"), ("TimeoutError: ", "did not answer"), ("ValueError: not a readable feed", "not with a feed"), ("Needs a free key", "Needs a free key")])
def test_errors_are_explained(error, word):
    assert word in health.explain(error)


def test_states_say_the_truth(caplog):
    now, parts = time.time(), health.Parts("news")
    look = lambda name, news=True, stream=False, at=now: health.state(parts.get(name), news, stream, at, now - 3600)[0]
    assert look("A") == "starting"                                      # nothing tried is not "working"
    parts.fail("A", "404")
    assert look("A") == "starting"
    parts.fail("A", "404")
    assert look("A") == "never"
    parts.ok("A", now - 60, 600)
    assert look("A") == "working" and "answers again" not in "".join(r.message for r in caplog.records if r.levelname == "WARNING")
    parts.fail("A", "TimeoutError")
    assert look("A") == "failing" and sum(r.levelname == "WARNING" for r in caplog.records) == 2     # logged once per kind of error, not every time
    for c in "abcdefgh":                                                # an outage of everything does not flood the log
        parts.fail(c, "HTTP 503")
    assert sum("503" in r.message for r in caplog.records) == 3
    parts.ok("B", now - 20 * 86400, 600)
    assert look("B") == "silent"
    parts.ok("C", now - 20 * 86400, 7 * 86400)                          # a weekly column may be silent for three weeks
    assert look("C") == "working"
    parts.ok("", now - 3000)
    assert look("", False, True) == "silent"                            # a stream without anything for 15 minutes


FEEDS = lambda url: {"news": {"type": "rss", "feeds": {"Good": f"{url}/feeds/news", "Old": f"{url}/feeds/old", "Gone": f"{url}/feeds/gone", "Locked": f"{url}/feeds/locked", "Page": f"{url}/feeds/page",
                     "China": {"url": f"{url}/feeds/news", "lang": "zh"}}, "interval": 60}}


def arrange(call, fake, **more):
    """Real sources against the stand-ins, behind the real web page."""
    s = call.service
    raw = {"user_agent": "x (secret.person@example.com)", "web": s.cfg["web"], "database": s.cfg["database"], "stocks": {"follow": ["ZAL.DE", "SAP.DE"]}, "watchlist": ["Private Matter"], **more}
    raw["sources"] = more.get("sources") or FEEDS(fake["url"])
    s.cfg = config.parse(json.dumps(raw))
    s.radar = app.Radar(s.cfg, s.radar)
    s.started = time.time() - 60
    return s


def test_page_shows_which_feeds_work(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)

    async def go():
        async with app.new_session(s.cfg) as session:
            for source in app.build(s.cfg, Net(session), s.radar):
                s.radar.parts[source.name] = source.parts
                for _ in range(2):
                    await source.poll()
    fake["run"](go())
    h = signed_in("GET", "/api/health")[1]
    states = {p["part"]: p["state"] for p in h["parts"]}
    assert states == {"Good": "working", "Old": "silent", "Gone": "never", "Locked": "never", "Page": "working", "China": "paused"} and h["bad"] == 2
    assert "translation" in next(p["why"] for p in h["parts"] if p["part"] == "China").lower()
    assert signed_in("GET", "/api/overview?hours=24")[1]["trouble"] == 2


def test_report_helps_and_keeps_secrets(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake, alerts={"enabled": True, "url": "https://ntfy.sh/my-secret-topic"})
    s.radar.parts["news"] = p = health.Parts("news")
    p.fail("Gone", "404 for https://a.b/?api_key=abcdef123456 at 192.168.1.20 my-secret-topic sk-abcdefgh12345")
    p.fail("ZAL.DE", "not found")
    status, text, headers = signed_in("GET", "/api/report")
    assert status == 200 and "Gone (news)" in text and "no longer exists" in text and "attachment" in headers["Content-Disposition"]
    for secret in ("secret.person", "Private Matter", "SAP.DE", "ZAL.DE", "abcdef123456", "192.168.1.20", "my-secret-topic", "sk-abcdefgh", "correct horse"):
        assert secret not in text, secret


def test_log_continues(signed_in):  # noqa: F811
    first = signed_in("GET", "/api/log?after=0")[1]
    assert {"lines", "last"} <= set(first) or "lines" in first


# --- finding feeds ----------------------------------------------------------------------------------

def wait_for(call, answer):
    status, d, _ = answer
    assert status == 200, d
    for _ in range(100):
        r = call("GET", f"/api/job/{d['job']}")
        if r[0] != 200 or r[1].get("done", True):
            return r
        call.client._loop.run_until_complete(asyncio.sleep(0.1))
    raise AssertionError("no result")


def test_feeds_of_a_website(signed_in, fake):  # noqa: F811
    assert candidates('<a href="/feedback">x</a><a href="//a.b/rss.xml">y</a><a href="javascript:rss()">z</a>', "https://a.b/") == ["https://a.b/rss.xml"]
    status, d, _ = wait_for(signed_in, signed_in("POST", "/api/discover", json={"url": f"{fake['url']}/feeds/page"}))
    found = d["result"]
    assert status == 200 and [f["url"].rsplit("/", 1)[1] for f in found] == ["news", "old"] and found[0]["items"] == 2
    assert signed_in("POST", "/api/discover", json={"url": "file:///etc/passwd"})[0] == 400


# --- archive and views ------------------------------------------------------------------------------

def test_archive_keeps_and_finds_everything(signed_in):  # noqa: F811
    radar = signed_in.service.radar
    news(radar, *FASHION)
    r = signed_in("GET", "/api/search?q=garment bangla")[1]
    assert r["total"] == 1 and "Bangladesh" in r["stories"][0]["title"]
    assert signed_in("GET", '/api/search?q=")*:')[1]["total"] == 0                        # no search language from outside
    db = sqlite3.connect(signed_in.service.cfg["database"])
    db.execute("UPDATE stories SET first=first-400*86400, last=last-400*86400")
    db.commit()
    radar._tick([], [], time.time(), True, True)
    assert signed_in("GET", "/api/search?q=garment")[1]["total"] == 1                      # a year later still there
    radar.cfg["archive_days"] = 90
    radar._tick([], [], time.time(), True, True)
    assert signed_in("GET", "/api/search?q=garment")[1]["total"] == 0


def test_search_finds_stories_from_before_the_update(tmp_path):
    from aheadline.store import Store
    db = Store(str(tmp_path / "radar.db")).db
    with db:
        db.execute("INSERT INTO stories(id, first, last, reach, data) VALUES(5, 1, 2, 3, ?)", (json.dumps({"title": "Port strike in Rotterdam"}),))
    db.close()
    assert Store(str(tmp_path / "radar.db")).db.execute("SELECT rowid FROM story_search WHERE story_search MATCH 'strike'").fetchone()[0] == 5


def test_view_changes_order_and_hides_nothing(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake, views={"Fashion": {"words": ["garment"], "stocks": ["ZAL.DE"], "blocks": ["links", "effects"]}})
    news(s.radar, *FASHION)
    plain, view = (signed_in("GET", f"/api/overview?hours=24&view={v}")[1] for v in ("", "Fashion"))
    assert {x["id"] for x in plain["stories"]} == {x["id"] for x in view["stories"]}
    assert view["blocks"] == ["links", "effects"] and [bool(x["match"]) for x in view["stories"]][:3] == [True, True, False]
    assert any("garment" in m for m in view["stories"][0]["match"] + view["stories"][1]["match"]) and not plain["stories"][0].get("match")
    assert view["stocks"][0]["ticker"] == "ZAL.DE"
    assert signed_in("GET", "/api/overview?view=Nothing")[0] == 200                        # a deleted view does no harm


def test_views_are_checked():
    with pytest.raises(config.ConfigError, match="country"):
        views.parse({"A": {"places": ["XX"]}}, config.ConfigError)
    with pytest.raises(config.ConfigError, match="block"):
        views.parse({"A": {"blocks": ["nothing"]}}, config.ConfigError)


def test_settings_for_views_alerts_and_archive(signed_in):  # noqa: F811
    post = lambda **d: signed_in("POST", "/api/settings", json=d)
    assert post(op="put_view", name="Work", view={"words": ["denim"], "places": ["BD"], "topics": {"economy": 1.5}, "stocks": [], "themes": [], "blocks": ["links"]})[0] == 200
    assert post(op="put_view", was="Work", name="My work", view={"words": ["denim"], "places": [], "topics": {}, "stocks": [], "themes": [], "blocks": []})[0] == 200
    signed_in.service.cfg = config.load("config.yaml")
    assert list(signed_in("GET", "/api/settings")[1]["views"]) == ["My work"]
    assert post(op="drop_view", name="My work")[0] == 200
    assert post(op="archive", days=90)[0] == 200 and post(op="archive", days=-1)[0] == 400
    assert post(op="alerts", values={"enabled": True, "url": ""})[0] == 400 or not config.load("config.yaml")["alerts"]["url"]
    assert "# keep me" in Path("config.yaml").read_text()


# --- translation ------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, lang", [("美国在哈瓦那发动军事行动", "zh"), ("中国の輸出が増加", "ja"), ("한국 경제 성장", "ko"), ("Росія атакує Київ", "uk"), ("Россия атакует порт", "ru"),
                                       ("أمريكا تهاجم الميناء", "ar"), ("বাংলাদেশে বন্যা", "bn"), ("US strikes Havana port", "")])
def test_language_is_recognised(text, lang):
    assert (translate.guess(text) or "") == lang


def test_headlines_are_translated_before_they_count(tmp_path, monkeypatch):
    t = translate.Translator(str(tmp_path / "radar.db"))
    monkeypatch.setattr(translate, "available", lambda: True)
    assert "Install" in t.waiting("es") and t.waiting("en") == "" and not t.wants("es")
    (t.folder / "es").mkdir(parents=True)
    (t.folder / "es" / "metadata.json").write_text("{}")
    assert "switched off" in t.waiting("es")
    t.wanted = {"es"}
    assert t.waiting("es") == "" and t.wants("es")
    asked, got = [], []

    async def ask(lang, texts, timeout=300):
        asked.append(texts)
        return ["The port of Valencia is closed" for _ in texts]
    t._ask = ask
    item = lambda k, title: Item(key=k, text=title, title=title, ts=NOW, outlet="El País", url="https://x.y", meta={"lang": "es"})
    t.put("news", item("1", "El puerto de Valencia está cerrado"))
    t.put("news", item("2", "Ya conocido"))

    async def go():
        task = asyncio.create_task(t.run(lambda s, i: got.append(i), lambda keys: {k for k in keys if k[1] == "2"}, lambda s, i: False))
        await asyncio.sleep(0.3)
        task.cancel()
    asyncio.run(go())
    assert asked == [["El puerto de Valencia está cerrado"]] and got[0].title == "The port of Valencia is closed" and got[0].meta["original"].startswith("El puerto")
    for i in range(700):
        t.put("gdelt", item(str(i), "x"), patient=True)
    assert len(t.queue["es"]) == 601 and t.stats["es"]["skipped"] == 99                    # the Pi never drowns in work
    with pytest.raises(ValueError):
        asyncio.run(t.install("../x"))


def test_packages_cannot_write_elsewhere(tmp_path):
    import zipfile
    with zipfile.ZipFile(tmp_path / "bad.argosmodel", "w") as z:
        z.writestr("a/metadata.json", "{}")
        z.writestr("a/../../../evil.txt", "x")
    try:
        translate.unpack(str(tmp_path / "bad.argosmodel"), tmp_path / "models" / "es")
    except ValueError:
        pass
    assert not list(tmp_path.rglob("evil.txt")) and not (tmp_path.parent / "evil.txt").exists()


# --- connections ------------------------------------------------------------------------------------

def test_web_finds_links_that_are_not_obvious(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *FASHION)
    links = signed_in("GET", "/api/web/hidden?hours=24")[1]["links"]
    pairs = {frozenset((x["a"]["name"].split()[0], x["b"]["name"].split()[0])): x for x in links}
    chain = next(x for x in links if {"Zalando"} & {w["name"] for w in x["way"]})           # flood -> fashion -> retailer
    assert chain["chain"] and any("Bangladesh" in x["name"] for x in (chain["a"], chain["b"])) and any("Zalando" in w for w in chain["why"])
    assert "Bangladesh" in chain["a"]["name"] and "Zalando" in chain["b"]["name"]         # cause first, as the sentence says
    person = next(x for x in links if any("Cook" in w["name"] for w in x["way"]))           # the same person in Nigeria and Brazil
    assert "Both mention" in person["why"][0] and pairs
    assert not any("Peru" in x["a"]["name"] + x["b"]["name"] for x in links)               # what has nothing in common stays alone
    shown = signed_in("GET", f"/api/web/path?way={'|'.join(w['id'] for w in chain['way'])}")[1]
    assert shown["way"] == [w["id"] for w in chain["way"]] and len(shown["steps"]) == len(shown["way"]) - 1
    other = signed_in("GET", f"/api/web/path?a={chain['a']['id']}&b={chain['b']['id']}")[1]
    assert other["way"][0] == chain["a"]["id"] and other["way"][-1] == chain["b"]["id"]


def test_web_around_one_thing(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake)
    news(s.radar, *FASHION)
    found = signed_in("GET", "/api/web/find?q=bangla")[1]["found"]
    assert {"story", "country"} <= {x["type"] for x in found}
    part = signed_in("GET", "/api/web?center=country:BD&most=20&hide=subject")[1]
    ids = {n["id"] for n in part["nodes"]}
    assert part["center"] == "country:BD" and all(e["a"] in ids and e["b"] in ids and e["why"] for e in part["edges"]) and not any(n["type"] == "subject" for n in part["nodes"])
    assert signed_in("GET", "/api/web/path?a=country:BD&b=country:ZZ")[0] == 400


def test_strait_belongs_only_to_stories_from_there():
    sensor = {"id": "1", "title": "Strait of Hormuz: 12 ships a day", "severity": 3, "certainty": 90, "means": "", "country": "", "data": {"strait": 6}}
    assert impact.SHORES[6] >= {"IR", "OM"} and "FI" not in impact.SHORES[6] and sensor["data"]["strait"] in impact.SHORES
    assert "sensor" not in graph.WEIGHT                                                     # one measurement does not connect everything about oil


# --- track record -----------------------------------------------------------------------------------

def test_track_record_checks_its_own_claims(tmp_path):
    from aheadline.store import Store
    Store(str(tmp_path / "radar.db"))
    db = sqlite3.connect(tmp_path / "radar.db")
    db.row_factory = sqlite3.Row

    class Signs:
        quotes = {"X": {"price": 100.0, "ts": NOW}}
    story = lambda i, sure: {"id": i, "title": f"s{i}", "first": NOW - 3600, "outlets": 3, "certainty": {"score": sure},
                             "impact": {"score": 60, "expected": [{"ticker": "X", "way": 1}], "theme": "Oil supply", "way": 1}}
    record.note(db, [story(1, 50), story(2, 45)], [], Signs, NOW)
    record.note(db, [story(1, 90)], [], Signs, NOW + 3600)                                 # got confirmed, then left the time window
    assert record.summary(db)["story"]["open"] == 2 and record.check(db, Signs, {}.get, NOW + 3600) == 0
    record.check(db, Signs, {}.get, NOW + 2.1 * 86400)
    r = record.summary(db)["story"]
    assert (r["checked"], r["right"], r["levels"]["40-64"]) == (2, 1, [2, 1])               # judged by what was claimed at first
    Signs.quotes = {"X": {"price": 104.0, "ts": NOW + 5 * 86400}}
    record.check(db, Signs, {}.get, NOW + 5.1 * 86400)
    assert record.summary(db)["effect"]["right"] == 2 and record.summary(db)["effect"]["last"][0]["move"] == 4.0


# --- messages ---------------------------------------------------------------------------------------

def test_messages_are_rare_and_optional(signed_in, fake):  # noqa: F811
    noon = time.mktime((2026, 12, 28, 12, 0, 0, 0, 0, -1))
    c = {**config.ALERTS, "quiet": [22, 7]}
    s = {"id": 1, "group": "conflict", "first": noon - 60, "score": 5, "impact": {"score": 80}, "certainty": {"score": 90}}
    assert not config.ALERTS["enabled"] and notify.choose(c, [s], set(), 0, noon) == [s]
    assert not notify.choose(c, [s], {"story 1"}, 0, noon) and not notify.choose(c, [s], set(), c["most_a_day"], noon) and not notify.choose(c, [s], set(), 0, noon + 11 * 3600)
    assert not notify.choose({**c, "only_view": "Work"}, [s], set(), 0, noon)
    assert signed_in("POST", "/api/alerts/test", json={"url": f"{fake['url']}/phone"})[0] == 200 and fake["sent"][0][0] == "Aheadline"
    assert signed_in("POST", "/api/alerts/test", json={"url": "nonsense"})[0] == 400


# --- gas storage ------------------------------------------------------------------------------------

def test_gas_storage_waits_for_its_key(signed_in, fake):  # noqa: F811
    s = arrange(signed_in, fake, sources={"news": {"type": "rss", "feeds": {}}, "gas_storage": {"type": "gas_storage", "url": f"{fake['url']}/agsi", "pause": 0}})
    collect(fake, s, 0.5)
    h = signed_in("GET", "/api/health")[1]["parts"][0]     # news has no feeds, so this is the only one
    assert h["state"] == "paused" and "free key" in h["why"]
    assert signed_in("POST", "/api/key", json={"name": "agsi", "key": "gas-key-123"})[0] == 200
    assert signed_in("POST", "/api/key", json={"name": "other", "key": "gas-key-123"})[0] == 400
    keys = signed_in("GET", "/api/settings")[1]["keys"]
    assert keys["agsi"]["saved"] and "gas-key" not in json.dumps(keys)
    s.radar.parts.clear()
    collect(fake, s, 2)
    rows = sqlite3.connect(s.cfg["database"]).execute("SELECT country, COUNT(*), MAX(value) FROM prices WHERE series='gas_storage' GROUP BY country").fetchall()
    got = {c: (n, v) for c, n, v in rows}
    assert got["DE"] == (399, 61.5) and "HR" not in got                                    # one gap stays a gap


# --- the update -------------------------------------------------------------------------------------

@pytest.mark.parametrize("version", [2, 3, 4])
def test_update_adds_what_is_new(tmp_path, version):
    path = tmp_path / "config.yaml"
    path.write_text(f"# mine\nversion: {version}\nuser_agent: 'x (a@b.c)'\nwatchlist: [mine]\nsources:\n  news_us:\n    type: rss\n    feeds: {{Mine: 'https://my.own/feed'}}\n")
    config.upgrade(path, ROOT / "config.default.yaml")
    cfg = config.load(path)
    assert cfg["version"] == 12 and cfg["watchlist"] == ["mine"] and "# mine" in path.read_text() and "Mine" in cfg["sources"]["news_us"]["feeds"]
    assert {"news_fashion", "news_local", "gas_storage"} <= set(cfg["sources"]) and ("stock_prices" in cfg["sources"]) == (version < 4)
    assert list(cfg["views"]) == ["Investing", "Cyber & Tech", "Fashion retail"] and cfg["translate"]["languages"] == [] and cfg["archive_days"] == 0 and not cfg["alerts"]["enabled"]


def test_everything_new_needs_a_login(site):  # noqa: F811
    for path in ("web", "web/hidden", "web/path", "web/find?q=x", "search?q=x", "health", "log", "report", "record", "translate"):
        assert site("GET", "/api/" + path)[0] == 401, path
    for path in ("discover", "key", "alerts/test", "translate/install", "translate/switch", "translate/try"):
        assert site("POST", "/api/" + path, json={})[0] == 401, path


def test_a_named_company_always_shows_the_story_that_names_it(signed_in):  # noqa: F811
    """With real volume, stories about a theme used to push the one that names the company off the list."""
    places = "Japan Brazil Kenya Norway Peru Egypt India Chile Spain Ghana Cuba Nepal Iceland Mongolia Bolivia Croatia".split()
    lines = [(f"Outlet{i}{k}", f"{p} tightens semiconductor export controls after dispute number {i}") for i, p in enumerate(places) for k in range(4)]
    news(signed_in.service.radar, *lines, ("Blog", "Nvidia opens a small office in Porto"))
    d = signed_in("GET", "/api/overview?hours=24")[1]
    named = [x for x in d["stocks"] if x["named"]]
    assert any(len(x["stories"]) == 12 for x in named), "the test needs a full list"
    for x in named:
        assert not x["stories"][0]["why"], x["ticker"]


def test_unchanged_files_end_cleanly(signed_in):  # noqa: F811
    """'Not modified' must have no body at all. Stray bytes spoil the next answer on the same connection."""
    import socket

    def raw(path, extra=""):
        def go():
            with socket.create_connection(("127.0.0.1", signed_in.service.cfg["web"]["port"]), timeout=5) as s:
                s.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\nAccept-Encoding: gzip, deflate\r\nConnection: close\r\n{extra}\r\n".encode())
                data = b""
                while part := s.recv(65536):
                    data += part
                return data
        return signed_in.client._loop.run_until_complete(asyncio.to_thread(go))
    for path in ("/", "/static/app.js", "/static/style.css", "/static/world.json", "/static/icon.svg"):
        head, _, content = raw(path).partition(b"\r\n\r\n")
        assert head.startswith(b"HTTP/1.1 200") and content, path
        mark = next(x.split(b": ")[1].decode() for x in head.split(b"\r\n") if x.lower().startswith(b"etag"))
        head, _, content = raw(path, f"If-None-Match: {mark}\r\n").partition(b"\r\n\r\n")
        assert head.startswith(b"HTTP/1.1 304") and content == b"", path
