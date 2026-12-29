"""Runs every source against a local server that sends the real services' formats."""
import asyncio
import io
import json
import time
import zipfile
from pathlib import Path

import pytest
from aiohttp import web

from aheadline import app, detect
from aheadline import config as settings
from aheadline.core import Item
from aheadline.net import Net
from aheadline.store import Store
from aheadline.terms import terms

NOW = int(time.time())
hold = asyncio.sleep         # the real one; a test below speeds up the other


# --- fake services ------------------------------------------------------------------------------

def post(n, text, langs=("en",), op="create"):
    p = {"$type": "network.bsky.jetstream.subscribeEvents#commit", "did": f"did:plc:{n}", "seq": n,
         "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "operation": op,
         "collection": "app.bsky.feed.post", "rkey": f"3k{n}"}
    if op == "create":
        p["record"] = {"text": text, "langs": list(langs), "createdAt": "1999-01-01T00:00:00Z"}
    return json.dumps({"$type": "message", "payload": p})


async def bluesky(request):
    request.app["cursors"].append(request.query.get("cursor"))
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    if len(request.app["cursors"]) == 1:
        for m in (post(1, "Hello from Izmir"), post(2, "こんにちは", ["ja"]), post(3, "to be deleted"),
                  post(3, "", op="delete")):
            await ws.send_str(m)
        await ws.close()                        # simulate a dropped connection
    else:
        await ws.send_str(post(3, "to be deleted", op="delete"))
        await ws.send_str(post(4, "back again"))
        await hold(30)
    return ws


async def wikipedia(request):
    r = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
    await r.prepare(request)

    def change(i, **kw):
        c = {"meta": {"id": f"w{i}", "uri": "https://en.wikipedia.org/wiki/X", "domain": "en.wikipedia.org"},
             "server_name": "en.wikipedia.org", "namespace": 0, "bot": False, "type": "edit",
             "title": "2026 Izmir earthquake", "user": f"u{i}", "timestamp": NOW, "comment": "x" * 100_000, **kw}
        return f"event: message\nid: [{{\"offset\":{i}}}]\ndata: {json.dumps(c)}\n\n".encode()

    for chunk in (b":ok\n\n", change(1), change(2, bot=True), change(3, namespace=1),
                  change(4, server_name="fr.wikipedia.org"), change(5)):
        await r.write(chunk)
    await hold(30)
    return r


async def emsc(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    for unid, mag in (("a", 6.1), ("b", 2.0)):
        await ws.send_json({"action": "create", "data": {"properties": {
            "unid": unid, "mag": mag, "flynn_region": "WESTERN TURKEY", "time": "2026-12-28T10:00:00.5Z"}}})
    await hold(30)
    return ws


async def rss(request):
    if request.headers.get("If-None-Match") == "v1":
        request.app["not_modified"].append(1)
        return web.Response(status=304)
    return web.Response(headers={"ETag": "v1"}, content_type="application/rss+xml", text="""<rss version="2.0"><channel>
      <item><title>Beben in Izmir &amp;amp; Umgebung</title><link>http://n/1</link><guid>1</guid>
      <description>&lt;p&gt;Viele &lt;b&gt;Verletzte&lt;/b&gt;&lt;/p&gt;</description><pubDate>Mon, 28 Dec 2026 10:05:00 GMT</pubDate></item>
      <item><title>No date</title><link>http://n/2</link></item></channel></rss>""")


async def polymarket(request):
    def m(i, q, change, **kw):
        return {"id": i, "slug": f"s{i}", "question": q, "outcomePrices": '["0.35", "0.65"]',
                "oneHourPriceChange": change, "volume24hr": 50000.5, **kw}
    rows = [m("1", "Will X resign?", 0.17), m("2", "Quiet?", 0.01), m("3", "Will Chelsea win?", 0.3,
            sportsMarketType="moneyline"), {k: v for k, v in m("4", "No change field", 0).items() if k != "oneHourPriceChange"}]
    return web.json_response(rows if request.query["offset"] == "0" else [])


async def gdelt_list(request):
    base = f"http://{request.host}"
    return web.Response(text=f"1 a {base}/x.export.CSV.zip\n1 b {base}/x.mentions.CSV.zip\n1 c {base}/x.gkg.csv.zip\n")


async def gdelt_file(request):
    row = ["20261228081500-1", "20261228081500", "1", "example.org", "http://example.org/a"] + [""] * 21 + \
          ["<PAGE_TITLE>Beben in &#x130;zmir</PAGE_TITLE><PAGE_LINKS>x</PAGE_LINKS>"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x.gkg.csv", "\t".join(row) + "\n" + "\t".join(row[:-1] + [""]) + "\n")
    return web.Response(body=buf.getvalue())


async def gdacs(request):
    def e(i, title, level):
        return f"""<item><title>{title}</title><description>d</description><link>http://g/{i}</link><guid>G{i}</guid>
          <pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate><geo:Point><geo:lat>31.2</geo:lat><geo:long>104.1</geo:long></geo:Point>
          <georss:point>31.2 104.1</georss:point><gdacs:alertlevel>{level}</gdacs:alertlevel></item>"""
    return web.Response(content_type="application/rss+xml", text=f"""<rss version="2.0" xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"
      xmlns:gdacs="http://www.gdacs.org" xmlns:georss="http://www.georss.org/georss"><channel>
      {e(1, "Orange earthquake (Magnitude 5.1M, Depth:10km) in China 26/12/2026 08:58 UTC, 20 million in 100km.", "Orange")}
      {e(2, "Green forest fire notification in Australia", "Green")}</channel></rss>""")


async def warnings(request):
    return web.json_response([{"id": "mow.DE-1", "startDate": "2026-12-28T09:00:00+01:00", "severity": "Minor",
                               "i18nTitle": {"de": "Trinkwasser verunreinigt", "en": "Contaminated drinking water"}}])


async def broken(request):
    return web.Response(status=500)


@pytest.fixture
def server(tmp_path):
    """Start the fake services and return a function that builds a config against them."""
    loop = asyncio.new_event_loop()
    a = web.Application()
    a["cursors"], a["not_modified"] = [], []
    for path, h in {"/bsky": bluesky, "/wiki": wikipedia, "/emsc": emsc, "/rss": rss, "/markets": polymarket,
                    "/lastupdate.txt": gdelt_list, "/x.gkg.csv.zip": gdelt_file, "/nina": warnings, "/gdacs": gdacs, "/500": broken}.items():
        a.router.add_get(path, h)
    runner = web.AppRunner(a, shutdown_timeout=0.1)
    loop.run_until_complete(runner.setup())
    site = web.TCPSite(runner, "127.0.0.1", 0)
    loop.run_until_complete(site.start())
    url = f"http://127.0.0.1:{runner.addresses[0][1]}"

    def config(srcs, **top):
        path = tmp_path / "config.yaml"
        path.write_text(json.dumps({"user_agent": "test (a@b.c)", "database": str(tmp_path / "r.db"),
                                        "sources": srcs, **top}))
        return settings.load(path)

    config.url, config.app, config.loop = url, a, loop
    yield config
    loop.run_until_complete(runner.cleanup())
    loop.close()


def all_sources(url):
    return {
        "wikipedia": {"type": "wikipedia", "url": f"{url}/wiki"},
        "bluesky": {"type": "bluesky", "url": f"{url}/bsky?collections=app.bsky.feed.post"},
        "emsc": {"type": "emsc", "url": f"{url}/emsc"},
        "news": {"type": "rss", "feeds": {"Good": f"{url}/rss", "Bad": f"{url}/500"}},
        "polymarket": {"type": "polymarket", "url": f"{url}/markets"},
        "gdelt": {"type": "gdelt", "url": f"{url}/lastupdate.txt", "retention_hours": 10**6},
        "gdacs": {"type": "gdacs", "url": f"{url}/gdacs"},
        "nina": {"type": "json_api", "url": f"{url}/nina", "fields": {"key": "id", "text": "i18nTitle.de", "ts": "startDate"}},
        "dead": {"type": "json_api", "url": f"{url}/500"},
    }


# --- tests --------------------------------------------------------------------------------------

def test_every_source_reads_its_format(server):
    results = server.loop.run_until_complete(app.check(server(all_sources(server.url)), seconds=5))
    ok = {n: r[0] for n, r in results.items()}
    assert ok.pop("dead") is False
    assert all(ok.values()), results
    assert "ClientResponseError" in results["news"][2]["Bad"]


def test_collects_and_survives_failures(server, monkeypatch):
    monkeypatch.setattr(app, "FLUSH", 0.2)
    srcs = all_sources(server.url)
    for s in srcs.values():
        s["retention_hours"] = 10**6
    cfg = server(srcs)
    cfg["sources"]["news"]["interval"] = 1      # the settings file would refuse less than 30
    real_sleep = asyncio.sleep
    monkeypatch.setattr(app.asyncio, "sleep", lambda s: real_sleep(min(s, 1)))   # no 5 s backoff

    async def go():
        radar, stop = app.Radar(cfg), asyncio.Event()
        async with app.new_session(cfg) as session:
            tasks = [asyncio.create_task(radar.supervise(s)) for s in app.build(cfg, Net(session), radar)]
            writer = asyncio.create_task(radar.write(stop))
            await real_sleep(4)
            stop.set()
            await writer
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return radar

    radar = server.loop.run_until_complete(go())
    got = {}
    for r in radar.store.db.execute("SELECT source, key, text, url, ts FROM items"):
        got.setdefault(r["source"], []).append(dict(r))
    assert sorted(i["text"] for i in got["bluesky"]) == ["Hello from Izmir", "back again"]   # language filter + deletion
    assert server.app["cursors"][:2] == [None, "3"]                                          # resumed where it dropped
    assert len(got["wikipedia"]) == 2                                                        # bots, talk pages, fr dropped
    assert [i["text"] for i in got["emsc"]] == ["Earthquake (Erdbeben) magnitude 6.1, WESTERN TURKEY"]
    assert "Beben in Izmir & Umgebung. Viele Verletzte" in [i["text"] for i in got["news"]]
    assert len(got["news"]) == 2 and server.app["not_modified"]
    assert [i["text"] for i in got["polymarket"]] == ["Will X resign? Odds moved 18% to 35% within an hour"]
    assert [i["text"] for i in got["gdelt"]] == ["Beben in İzmir"]
    assert got["nina"][0]["ts"] == 1798444800
    assert [i["key"] for i in got["gdacs"]] == ["G1"]                                        # green ones are left out
    quake = json.loads(radar.store.db.execute("SELECT data FROM stories WHERE data LIKE '%magnitude 5.1%'").fetchone()[0])
    assert quake["event"] == [31.2, 104.1] and quake["title"] == "Earthquake, magnitude 5.1, China (20 million in 100km)"
    assert radar.health["dead"]["state"] == "retrying" and radar.health["dead"]["restarts"] >= 1
    assert all(h["state"] == "running" for n, h in radar.health.items() if n != "dead")


def test_expired_items_go_even_if_their_source_is_gone(tmp_path):
    s = Store(tmp_path / "a.db")
    s.save([(src, Item(key=str(age), text="x", ts=NOW - age * 3600)) for src in ("news", "removed") for age in (1, 60, 100)], [])
    s.cleanup({"news": NOW - 48 * 3600}, NOW - 72 * 3600)
    assert [tuple(r) for r in s.db.execute("SELECT source, key FROM items ORDER BY 1, 2")] == [("news", "1"), ("removed", "1"), ("removed", "60")]


def test_restart_does_not_count_twice(tmp_path):
    s, item = Store(tmp_path / "a.db"), Item(key="1", text="x", ts=NOW)
    assert len(s.save([("news", item), ("news", item)], [])) == 1
    assert Store(tmp_path / "a.db").save([("news", item)], []) == []


@pytest.mark.parametrize("source,message", [
    ({"type": "nope"}, "unknown type 'nope'"),
    ({"type": "rss", "feed": {}}, "unknown option feed"),
    ({"type": "rss", "kind": "x"}, "unknown kind 'x'"),
    ({"type": "json_api", "headers": {"key": "${NOT_SET_ANYWHERE}"}}, "NOT_SET_ANYWHERE"),
])
def test_config_mistakes_are_explained(server, source, message):
    with pytest.raises(settings.ConfigError, match=message):
        server({"s": source})


@pytest.mark.parametrize("names,message", [([], "no source is enabled"), (["typo"], "no enabled source named typo")])
def test_check_is_never_silent(server, names, message):
    with pytest.raises(settings.ConfigError, match=message):
        server.loop.run_until_complete(app.check(server({}), names))


def test_shipped_config_is_valid():
    text = (Path(__file__).parents[1] / "config.default.yaml").read_text().replace("you@example.com", "a@b.c")
    assert len(settings.parse(text)["sources"]) >= 15


def test_terms():
    t = terms("BREAKING: Schweres Erdbeben erschüttert Izmir! https://x.co/a @user.bsky.social #Izmir")
    assert {"schweres erdbeben", "erdbeben erschüttert", "izmir"} <= t
    assert not any("x.co" in w or "user" in w for w in t)


# --- detector, with simulated time --------------------------------------------------------------

KINDS = {"bluesky": "social", "wikipedia": "attention", "emsc": "records", "news": "news"}


def simulate(tmp_path, quake_news=0, wiki=True, records=False, watchlist=()):
    """26 quiet hours, then an earthquake. Returns the detector and the time it happened."""
    store, start = Store(tmp_path / "d.db"), 1_800_000_000 // 300 * 300
    d = detect.Detector(detect.DEFAULTS, store, KINDS, watchlist, start)
    n, quake = 0, start + 26 * 3600

    def feed(source, items):
        for s, i in store.save([(source, i) for i in items], []):
            d.add(s, i)

    for t in range(start, quake + 2 * 3600, 300):
        n += 1
        daily = 40 + (n % 7)
        feed("bluesky", [Item(key=f"{t}/{k}", ts=t + 1, author=f"p{k}", text="good coffee weather berlin") for k in range(daily)])
        feed("wikipedia", [Item(key=f"w{t}/{k}", ts=t + 1, author=f"e{k % 4}", text="Deaths in 2026") for k in range(6)])
        if t >= quake:
            feed("bluesky", [Item(key=f"q{t}/{k}", ts=t + 2, author=f"q{t}{k}", text=f"Huge earthquake Izmir felt {k}") for k in range(60)])
            if wiki and t >= quake + 600:
                feed("wikipedia", [Item(key=f"qw{t}/{k}", ts=t + 2, author=f"x{t}{k}", text="2026 Izmir earthquake") for k in range(4)])
            if records and t == quake + 300:
                feed("emsc", [Item(key="q", ts=t, text="Earthquake (Erdbeben) magnitude 6.1, WESTERN TURKEY")])
            if t == quake + 300:
                feed("news", [Item(key=f"n{k}", ts=t, outlet=f"o{k}", text="Strong earthquake hits Izmir") for k in range(quake_news)])
            if t == quake + 3600:
                feed("news", [Item(key="late", ts=t, outlet="late", text="Earthquake in Izmir: what we know")])
        d.step(t + 330)
    return d, store.load_alerts(0), quake


def test_two_kinds_make_an_alert_with_lead_time(tmp_path):
    _, alerts, quake = simulate(tmp_path)
    assert len(alerts) == 1, [(a["topic"], a["status"]) for a in alerts]
    a = alerts[0]
    assert a["status"] == "alert" and a["kinds"] == {"social", "attention"}
    assert "izmir" in a["topic"] or "earthquake" in a["topic"]
    assert 0 < a["ts"] - quake <= 1800
    assert (a["news_ts"] - a["ts"]) / 60 > 25        # ahead of the first article
    assert len(a["evidence"]) == 11 and {e["source"] for e in a["evidence"]} == {"bluesky", "wikipedia"}


def test_one_kind_alone_is_only_a_watch(tmp_path):
    _, alerts, _ = simulate(tmp_path, wiki=False)
    assert alerts and {a["status"] for a in alerts} == {"watch"}


def test_a_record_confirms_a_burst(tmp_path):
    _, alerts, _ = simulate(tmp_path, wiki=False, records=True)
    assert "alert" in {a["status"] for a in alerts}
    assert {"social", "records"} in [a["kinds"] for a in alerts]


def test_already_reported_is_covered(tmp_path):
    _, alerts, _ = simulate(tmp_path, quake_news=4)
    assert [a["status"] for a in alerts] == ["covered"]


def test_watchlist_alerts_on_its_own(tmp_path):
    d = detect.Detector(detect.DEFAULTS, Store(tmp_path / "d.db"), KINDS, ["Stromausfall"], NOW)
    d.add("emsc", Item(key="1", ts=NOW, text="Großflächiger Stromausfall in Köln", url="u"))
    assert [(a["status"], a["evidence"][0]["url"]) for a in d.recent] == [("alert", "u")]


def test_outage_and_replay_do_not_look_like_a_burst(tmp_path):
    store, start = Store(tmp_path / "d.db"), 1_800_000_000 // 300 * 300
    d = detect.Detector(detect.DEFAULTS, store, KINDS, [], start)
    for t in range(start, start + 30 * 3600, 300):
        down = start + 27 * 3600 <= t < start + 28 * 3600
        if not down:
            batch = [Item(key=f"{t}/{k}", ts=t + 1, author=f"p{k}", text="coffee weather berlin") for k in range(50)]
            if t == start + 28 * 3600:          # the server replays the missed hour in one go
                batch += [Item(key=f"r{k}", ts=t - 3000 + k, author=f"r{k}", text="coffee weather berlin") for k in range(600)]
            for s, i in store.save([("bluesky", i) for i in batch], []):
                d.add(s, i)
        d.step(t + 330)
    assert store.load_alerts(0) == []


def test_learned_baseline_survives_a_restart(tmp_path):
    d, _, _ = simulate(tmp_path)
    d.save()
    again = detect.Detector(detect.DEFAULTS, Store(tmp_path / "d.db"), KINDS, [], 1_800_200_000)
    assert again.steps == d.steps and again.means["social"]["coffee weather"] == pytest.approx(d.means["social"]["coffee weather"])
