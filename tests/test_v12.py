"""Version 1.2: nobody waits. Pages are calculated in a process of their own and lie ready, and a click costs next to nothing."""
import asyncio
import gzip
import json
import sqlite3
import time
from pathlib import Path

import pytest

from aheadline import desk, hands, llm, owners, ready, shelf, web
from aheadline.shelf import Answer, Shelf

from test_extras import fake, full, news  # noqa: F401
from test_v7 import gather
from test_web import signed_in, site  # noqa: F401

ROOT = Path(__file__).parent.parent
PAPERS = ("Reuters", "BBC", "AP", "DW", "NHK", "AFP", "CNBC", "Guardian")


# --- the shelf -----------------------------------------------------------------------------------------------

def page(n, at=None, window="24|"):
    return Answer(200, "application/json", gzip.compress(json.dumps({"n": n}).encode()), f'"{n}"', {"at": at or time.time(), "window": window})


def number(answer):
    return json.loads(gzip.decompress(answer.body))["n"]


def test_what_lies_ready_is_given_out_at_once(tmp_path):
    asked, slow = [], [0]

    async def ask(path, mark, quiet=False):
        asked.append((path, mark, quiet))
        await asyncio.sleep(slow[0])
        return Answer(304, "", b"", mark, {"at": time.time()}) if mark == f'"{ask.n}"' else page(ask.n)
    ask.n = 1

    async def go():
        s = Shelf(ask, tmp_path / "pages.gz")
        a, b = await asyncio.gather(s.get("/api/vitals"), s.get("/api/vitals"))
        assert number(a[0]) == number(b[0]) == 1 and len(asked) == 1        # two tabs, one question
        await s.get("/api/vitals")
        assert len(asked) == 1                                              # a moment ago is good enough
        s.sheets["/api/vitals"].checked -= 60
        assert not (await s.get("/api/vitals"))[3] and asked[-1][1] == '"1"' and s.sheets["/api/vitals"].checked > time.time() - 5
        ask.n, slow[0] = 2, 0.6                                             # the desk is busy
        s.sheets["/api/vitals"].checked -= 60
        start = time.perf_counter()
        answer, _, old, coming = await s.get("/api/vitals")
        assert number(answer) == 1 and coming and not old and time.perf_counter() - start < 0.4
        await asyncio.sleep(0.6)
        answer, _, _, coming = await s.get("/api/vitals")
        assert number(answer) == 2 and not coming
        ask.n = 3
        s.wrong()                                                           # you corrected something, so the old one is wrong and worth a longer wait
        assert number((await s.get("/api/vitals"))[0]) == 3
        s.save()
        assert oct((tmp_path / "pages.gz").stat().st_mode)[-3:] == "600"

        slow[0] = 5
        again = Shelf(ask, tmp_path / "pages.gz")                           # the program starts again
        start = time.perf_counter()
        answer, at, old, coming = await again.get("/api/vitals")
        assert number(answer) == 3 and old and coming and time.time() - at < 10 and time.perf_counter() - start < 0.4
        for t in again.jobs.values():
            t.cancel()
        for broken in (b"broken", (tmp_path / "pages.gz").read_bytes().replace(shelf.VERSION.encode(), b"0.1", 1)):
            (tmp_path / "pages.gz").write_bytes(broken)
            assert not Shelf(ask, tmp_path / "pages.gz").sheets
    asyncio.run(go())


def test_the_shelf_stays_small_and_renews_only_what_is_used():
    async def ask(path, mark, quiet=False):
        seen.append((path, quiet))
        return page(1, window="72|" if "supply" in path else "24|")
    seen = []

    async def go():
        s = Shelf(ask)
        for n in range(shelf.MOST + 20):
            await s.get(f"/api/story/{n}")
        for p in ("/api/ahead", "/api/supply", "/api/vitals"):
            await s.get(p)
        assert len(s.sheets) <= shelf.MOST and "/api/ahead" in s.sheets and "/api/story/0" not in s.sheets
        s.sheets["/api/vitals"].used -= 4 * 3600                            # nobody looked for hours
        seen.clear()
        await s.renew("24|")
        assert seen == [("/api/ahead", True)]                               # no stories, no other window, nothing forgotten
    asyncio.run(go())


def test_an_error_of_the_desk_does_not_empty_the_page():
    async def ask(path, mark, quiet=False):
        if ask.bad:
            raise OSError("gone")
        return page(1)
    ask.bad = False

    async def go():
        s = Shelf(ask)
        await s.get("/api/ahead")
        ask.bad = True
        s.sheets["/api/ahead"].checked = 0
        assert number((await s.get("/api/ahead"))[0]) == 1
        with pytest.raises(OSError):
            await s.get("/api/vitals")
    asyncio.run(go())


# --- the process that calculates -------------------------------------------------------------------------------

@pytest.fixture
def busy(full, fake):  # noqa: F811
    """The web server together with a real process that calculates."""
    gather(full, fake)
    news(full.service.radar, *((o, "Floods in Bangladesh stop garment factories in Gazipur") for o in PAPERS), *((o, "Iran closes Strait of Hormuz to oil tankers after attack") for o in PAPERS))
    service, run = full.service, fake["run"]
    service.desk = desk.Desk(service)

    async def begin():
        service.job = asyncio.create_task(service.desk.run())
        await asyncio.wait_for(service.desk.up.wait(), 30)
    run(begin())
    full.run = run
    yield full
    service.job.cancel()
    run(asyncio.gather(service.job, return_exceptions=True))
    assert service.desk.process is None and service.desk.folder is None


PAGES = ["overview?hours=24&view=", "ahead", "vitals", "ships", "investors", "supply", "supply/clothes", "whatif", "whatif?kind=route&what=6&loss=100", "money", "money?t=ZAL.DE", "coverage", "companies?q=sap", "web?hours=24&view=&center=&most=30&least=0&hide=",
         "web/hidden?hours=24&view=", "web/find?hours=24&q=iran", "energy", "accuracy", "record", "briefings"]


def test_every_page_is_the_same_from_the_desk(busy):
    """What the other process says must not differ from what the program itself would say."""
    def plain(d):
        if isinstance(d, dict):
            return {k: plain(v) for k, v in d.items() if k not in ("now", "at", "ts", "coming", "saved", "live", "score", "certainty", "rank", "all", "sectors")}        # the list of companies grows during other tests
        return [plain(x) for x in d] if isinstance(d, list) else d
    far, near = {}, {}
    for p in PAGES:
        status, far[p], headers = busy("GET", "/api/" + p)
        assert status == 200 and headers["ETag"] and "X-Desk" not in headers, p
        assert busy("GET", "/api/" + p, headers={"If-None-Match": headers["ETag"]})[0] == 304, p
    story = next(s["id"] for s in far[PAGES[0]]["stories"] if "Hormuz" in s["title"])
    far["story"] = busy("GET", f"/api/story/{story}")[1]
    here, busy.service.desk = busy.service.desk, None
    for p in PAGES:
        near[p] = busy("GET", "/api/" + p)[1]
    near["story"] = busy("GET", f"/api/story/{story}")[1]
    busy.service.desk = here
    for p in far:
        a, b = plain(far[p]), plain(near[p])
        assert (a.keys() == b.keys() if isinstance(a, dict) else len(a) == len(b)) and (a == b or p.startswith(("overview", "ahead", "vitals", "web", "briefings", "story"))), p
    assert [s["title"] for s in far[PAGES[0]]["stories"]] == [s["title"] for s in near[PAGES[0]]["stories"]] and far["story"]["listed"] == near["story"]["listed"]


def test_the_desk_does_not_go_on_the_internet_and_knows_no_secret():
    text = (ROOT / "aheadline/desk.py").read_text()
    child = text[:text.index("# --- the side of Aheadline")]
    assert "load_key" not in child and "ClientSession" not in child and "TCPSite" not in child


def test_changes_reach_the_desk(busy):
    first = busy("GET", "/api/overview?hours=24&view=")[1]
    s = next(s for s in first["stories"] if "Hormuz" in s["title"])
    assert s["country"] == "IR"
    assert busy("POST", "/api/check", json={"story": s["id"], "wrong": {"country": "OM"}})[0] == 200
    again = busy("GET", "/api/overview?hours=24&view=")[1]
    assert next(x for x in again["stories"] if x["id"] == s["id"])["country"] == "OM"
    assert busy("POST", "/api/settings", json={"op": "stocks", "values": ["ZAL.DE", "SAP.DE"]})[0] == 200
    assert [x["ticker"] for x in busy("GET", "/api/overview?hours=24&view=")[1]["stocks"][:2]] in (["ZAL.DE", "SAP.DE"], ["SAP.DE", "ZAL.DE"])


def test_the_model_gets_its_material_from_the_desk(busy):
    service, run = busy.service, busy.run
    for name, more in (("unread", {"most": 5}), ("converging", {}), ("outlook", {}), ("choice", {"view": ""}), ("brief", {}), ("related", {"story": 0, "country": "IR", "theme": "Oil supply"}), ("facts_of", {"page": "world", "look": {}}), ("messages", {"have": [], "today": 0})):
        far = run(llm.figured(service, name, **more))
        here, service.desk = service.desk, None
        near = run(llm.figured(service, name, **more))
        service.desk = here
        assert type(far) is type(near) and len(far) == len(near), name
    run(llm.figured(service, "record_all"))
    db = sqlite3.connect(service.cfg["database"])
    assert db.execute("SELECT COUNT(*) FROM forecasts").fetchone()[0] + db.execute("SELECT COUNT(*) FROM pulse").fetchone()[0] > 0


def test_the_desk_starts_again_and_the_page_goes_on(busy):
    path = "/api/overview?hours=24&view="
    first = busy("GET", path)[1]
    busy.service.desk.process.kill()
    busy.run(asyncio.sleep(0.2))
    status, d, _ = busy("GET", path)
    assert status == 200 and [s["id"] for s in d["stories"]] == [s["id"] for s in first["stories"]]

    async def up():
        for _ in range(100):
            await asyncio.sleep(0.1)
            if busy.service.desk.up.is_set():
                return True
    assert busy.run(up())
    assert busy("GET", "/api/supply/oil")[0] == 200
    busy.service.desk.broken = True                                         # it does not stay up at all: slower, but complete
    assert busy("GET", path)[0] == 200


def test_a_slow_page_starts_with_the_shorter_picture():
    async def go():
        make = lambda h, v: ({"n": h}, {"k": h}, {"n": h})
        r = ready.Ready(make, patient=True)
        assert r.meanwhile(72) is None                                      # nothing there yet at all
        await r.get(24)
        short = r.meanwhile(72)
        assert short.data == {"n": 24} and r.wake.is_set() and r._next(time.time()) == (72, "")
        await r._build((72, ""))
        assert r.meanwhile(72) is None and (await r.get(72)).data == {"n": 72}
        assert ready.Ready(make).meanwhile(72) is None
    asyncio.run(go())


# --- reading what the sources send ------------------------------------------------------------------------------

RSS = """<rss version="2.0"><channel><title>x</title><ttl>30</ttl>{}</channel></rss>""".format("".join(
    f"<item><title>Oil tanker {n} &amp;amp; crew leave the port</title><link>https://example.org/{n}</link><guid>g{n}</guid><description>&lt;p&gt;Text {n}&lt;/p&gt;</description><pubDate>Mon, 28 Dec 2026 {n % 24:02}:00:00 GMT</pubDate></item>" for n in range(400)))


def test_reading_in_a_process_of_its_own():
    async def go():
        plain = await hands.turn("feed", RSS.encode(), weight=2)
        hands.hands = hands.Hands()
        try:
            far = await hands.turn("feed", RSS.encode(), weight=2)
            assert far == plain and len(far["items"]) == 400 and far["ttl"] == "30" and far["items"][3]["title"] == "Oil tanker 3 & crew leave the port" and far["items"][3]["text"].endswith("Text 3") and far["items"][0]["meta"]["weight"] == 2
            assert len(await hands.turn("json", json.dumps([*range(1000)]).encode())) == 1000                # comes back in pieces
            with pytest.raises(ValueError, match="JSONDecodeError"):
                await hands.turn("json", b"{")
            hands.hands.process.kill()                                      # the next one starts it again
            await hands.hands.process.wait()
            assert (await hands.turn("feed", RSS.encode()))["items"] and hands.hands.failed == 0
            results = await asyncio.gather(*(hands.turn("json", json.dumps(n).encode()) for n in range(20)))
            assert results == [*range(20)]
        finally:
            await hands.hands.stop()
            hands.hands = None
    asyncio.run(go())


# --- how long things take ---------------------------------------------------------------------------------------

def test_the_owners_list_may_grow():
    """Once, every row was compared with every other: with some thousand owners, each click took seconds."""
    def took(n):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE stakes(owner, owned, share, kind, since, source, ts, url)")
        db.executemany("INSERT INTO stakes VALUES(?,?,?,?,?,?,?,?)", [(f"Holding {i}", f"T{i % 900}", 5.0, "stake", None, "wikidata", 1, None) for i in range(n)])
        owners.load(db)
        start = time.process_time()
        assert len(owners.load(db)) >= n
        return time.process_time() - start
    assert took(12000) < 8 * max(took(3000), 0.004)


def test_opening_a_story_does_not_load_the_world(full, fake):  # noqa: F811
    gather(full, fake)
    news(full.service.radar, *((o, "Iran closes Strait of Hormuz to oil tankers after attack") for o in PAPERS))
    service = full.service
    i = next(s["id"] for s in full("GET", "/api/overview?hours=24")[1]["stories"] if "Hormuz" in s["title"])
    web._story(service.cfg["database"], service.cfg, service.radar.stories.stocks, i)
    said, real = [], web._read

    def listen(database):
        db = real(database)
        db.set_trace_callback(said.append)
        return db
    web._read = listen
    try:
        assert web._story(service.cfg["database"], service.cfg, service.radar.stories.stocks, i)
    finally:
        web._read = real
    whole = [q for q in said if any(t in q for t in ("FROM stakes", "FROM gauges", "FROM sensors", "FROM quotes", "FROM story_ai")) and "WHERE id" not in q and "COUNT(*)" not in q]
    assert not whole and len(said) < 25, whole


def test_files_of_the_page_are_kept_by_the_browser(site):  # noqa: F811
    text = site("GET", "/")[1]
    src = text.split('type="module" src="')[1].split('"')[0]
    status, _, headers = site("GET", src)
    assert status == 200 and "immutable" in headers["Cache-Control"] and web._edition() in src
    assert "immutable" not in site("GET", "/static/app.js")[2]["Cache-Control"] and site("GET", "/")[2]["Cache-Control"] == "no-cache"
    assert "immutable" not in site("GET", "/static/000000000000/app.js")[2]["Cache-Control"]
    for f in (ROOT / "aheadline/static").glob("*.js"):
        assert '"/static/' not in f.read_text(encoding="utf-8"), f"{f.name} asks for a file under an address that changes"
