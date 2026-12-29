"""Version 1.0: the front door, staying alive, pages that are ready, honest statistics."""
import asyncio
import json
import math
import random
import sqlite3
import ssl
import time

import aiohttp
import pytest
from aiohttp import web as aioweb

from aheadline.config import ConfigError
from aheadline import VERSION, app, door, keep, momentum, ready, usual
from aheadline.core import Item
from aheadline.store import Store
from test_web import signed_in, site  # noqa: F401


# --- the front door -------------------------------------------------------------------------------------

def test_signing_out_ends_the_session_on_the_server(signed_in):  # noqa: F811
    old = signed_in.client.cookie_jar.filter_cookies("http://127.0.0.1")["session"].value
    assert signed_in("GET", "/api/system")[0] == 200 and signed_in("POST", "/api/logout", json={})[0] == 200
    signed_in.client.cookie_jar.clear()
    assert signed_in("GET", "/api/system", headers={"Cookie": f"session={old}"})[0] == 401            # a stolen cookie is worthless now
    assert old not in open("data/sessions.json").read()


def test_sessions_are_listed_and_can_be_ended(signed_in):  # noqa: F811
    other = signed_in.service and door.Sessions(signed_in.service.cfg["database"])
    assert len(other.all) == 1
    mine = signed_in("GET", "/api/sessions")[1]["sessions"]
    assert len(mine) == 1 and mine[0]["mine"]
    cookie = signed_in.client.cookie_jar.filter_cookies("http://127.0.0.1")["session"].value
    signed_in.client.cookie_jar.clear()
    signed_in("POST", "/api/login", json={"password": "correct horse"})
    assert len(signed_in("GET", "/api/sessions")[1]["sessions"]) == 2
    assert signed_in("POST", "/api/sessions/end", json={})[0] == 200
    left = signed_in("GET", "/api/sessions")[1]["sessions"]
    signed_in.client.cookie_jar.clear()
    assert len(left) == 1 and left[0]["mine"] and signed_in("GET", "/api/system", headers={"Cookie": f"session={cookie}"})[0] == 401


def test_a_new_password_signs_out_everybody_else(signed_in):  # noqa: F811
    cookie = signed_in.client.cookie_jar.filter_cookies("http://127.0.0.1")["session"].value
    assert signed_in("POST", "/api/password", json={"old": "correct horse", "new": "battery staple"})[0] == 200
    assert signed_in("GET", "/api/system")[0] == 200
    signed_in.client.cookie_jar.clear()
    assert signed_in("GET", "/api/system", headers={"Cookie": f"session={cookie}"})[0] == 401
    assert signed_in("POST", "/api/login", json={"password": "battery staple"})[0] == 200


def test_many_guesses_at_once_do_not_slip_through(site):  # noqa: F811
    door.set_password(site.service.cfg["database"], "correct horse")

    async def crowd():
        async def one():
            async with site.client.post("/api/login", json={"password": "no"}, headers={"X-Aheadline": "1"}) as r:
                return r.status
        return await asyncio.gather(*(one() for _ in range(14)))
    got = asyncio.get_event_loop().run_until_complete(crowd())
    assert got.count(401) == 5 and got.count(429) == 9


def test_requests_from_other_sites_are_refused(signed_in):  # noqa: F811
    assert signed_in("GET", "/api/system", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert signed_in("GET", "/api/system", headers={"Sec-Fetch-Site": "same-origin"})[0] == 200
    head = signed_in("GET", "/")[2]
    assert "require-trusted-types-for 'script'" in head["Content-Security-Policy"] and head["Cross-Origin-Opener-Policy"] == "same-origin"


def test_old_passwords_are_saved_better_after_the_next_sign_in(tmp_path):
    db, salt = tmp_path / "x.db", bytes(16)
    door.write_private(tmp_path / "web.json", {"salt": salt.hex(), "hash": door._hash("correct horse", salt, 1).hex(), "secret": "old"})
    assert not door.right(db, "wrong") and "rounds" not in door.stored(db)
    assert door.right(db, "correct horse") and door.stored(db)["rounds"] == door.ROUNDS and door.right(db, "correct horse")
    for bad in ("short", "password", "aaaaaaaaaa"):
        with pytest.raises(ConfigError):
            door.set_password(db, bad)


def test_encrypted_connection_and_the_way_there(site):  # noqa: F811
    service = site.service
    port = service.cfg["web"]["port"]
    service.cfg["web"] |= {"https": True, "https_port": port + 1 if port < 65000 else port - 1}
    context, mark = door.certificate(service.cfg["database"])
    assert mark.count(":") == 31 and door.certificate(service.cfg["database"])[1] == mark              # made once, then kept
    import os
    import stat
    assert stat.S_IMODE(os.stat("data/tls/key.pem").st_mode) == 0o600

    async def go():
        from aheadline import web
        for r in service.site or ():
            await r.cleanup()
        a = web._forward(service.cfg["web"]["https_port"])
        runner = aioweb.AppRunner(a)
        await runner.setup()
        await aioweb.TCPSite(runner, "127.0.0.1", 0).start()
        http = runner.addresses[0][1]
        trust = ssl.create_default_context(cafile="data/tls/cert.pem")
        b = aioweb.Application()
        b.router.add_get("/", lambda r: aioweb.Response(text=str(r.secure)))
        secure = aioweb.AppRunner(b)
        await secure.setup()
        await aioweb.TCPSite(secure, "127.0.0.1", 0, ssl_context=context).start()
        async with aiohttp.ClientSession() as s:
            async with s.get(f"http://127.0.0.1:{http}/x", allow_redirects=False) as r:
                there = r.status, r.headers["Location"]
            async with s.get(f"https://localhost:{secure.addresses[0][1]}/", ssl=trust) as r:
                text = await r.text()
        await runner.cleanup()
        await secure.cleanup()
        return there, text
    there, text = asyncio.get_event_loop().run_until_complete(go())
    assert there == (307, f"https://127.0.0.1:{service.cfg['web']['https_port']}/") and text == "True"


# --- staying alive -----------------------------------------------------------------------------------------

def test_one_odd_item_does_not_stop_the_others(signed_in, monkeypatch):  # noqa: F811
    radar, now, real = signed_in.service.radar, time.time(), signed_in.service.radar.stories.add

    def odd(item):
        if "boom" in item.title:
            raise KeyError("odd")
        return real(item)
    monkeypatch.setattr(radar.stories, "add", odd)
    items = [("news", Item(key=t, text=t, title=t, ts=now, outlet="A", url="https://x.y", meta={"weight": 3})) for t in ("boom goes the parser today", "Flood in Lagos leaves hundreds homeless")]
    radar._tick(items, [], now, False, False)
    assert len(radar.stories.active) == 1


def test_jobs_start_again():
    seen = []

    async def job():
        seen.append(1)
        if len(seen) < 3:
            raise KeyError("x")
        return "done"
    assert asyncio.run(keep.forever("test", job, first=0.01)) == "done" and len(seen) == 3


def test_no_answer_is_larger_than_we_can_carry():
    async def go():
        async def big(request):
            r = aioweb.StreamResponse(headers={"Content-Encoding": "gzip"})
            await r.prepare(request)
            import gzip
            await r.write(gzip.compress(b"0" * 5_000_000))                  # five kilobytes that swell up to five megabytes
            return r

        async def away(request):
            raise aioweb.HTTPFound("http://192.168.1.1/admin")
        a = aioweb.Application()
        a.router.add_get("/big", big)
        a.router.add_get("/away", away)
        runner = aioweb.AppRunner(a)
        await runner.setup()
        await aioweb.TCPSite(runner, "127.0.0.1", 0).start()
        try:
            async with app.new_session({"user_agent": "x"}) as s:
                async with s.get(f"http://127.0.0.1:{runner.addresses[0][1]}/big") as r:
                    with pytest.raises(keep.TooMuch):
                        await keep.read(r, 1_000_000)
        finally:
            await runner.cleanup()
    asyncio.run(go())


def test_a_site_cannot_send_us_into_the_home_network():
    from types import SimpleNamespace as N
    from yarl import URL
    step = lambda a, b: app._no_way_home(None, None, N(url=URL(a), response=N(headers={"Location": b})))
    for target in ("http://192.168.178.1/", "http://localhost:8080/api", "http://router/", "http://10.0.0.5/x", "http://[::1]/"):
        with pytest.raises(aiohttp.ClientError):
            asyncio.run(step("https://news.example.com/feed", target))
    asyncio.run(step("https://news.example.com/feed", "/feed/new"))

    async def disguised():                                                  # a public name that points to the router
        loop = asyncio.get_running_loop()

        async def look(host, port, **k):
            return [(2, 1, 6, "", ("192.168.178.1", 0))]
        loop.getaddrinfo = look
        await step("https://news.example.com/feed", "https://cdn.example.org/x")
    with pytest.raises(aiohttp.ClientError):
        asyncio.run(disguised())
    asyncio.run(step("http://ollama.local/feed", "http://192.168.178.20/feed"))       # inside the home network that is fine


def test_a_damaged_database_is_replaced_by_its_copy(tmp_path):
    db = tmp_path / "data" / "radar.db"
    s = Store(db)
    s.save_prices([("x", "DE", 1.0, 2.0, None, None)] + [(f"s{n}", "DE", float(n), 1.0, None, None) for n in range(4000)])
    s.db.close()
    assert keep.inspect(db) == "" and keep.backup(db, None) > 0 and keep.backup(db, None) == 0           # once a week is enough
    with open(db, "r+b") as f:                                              # the power went off while something was written
        f.seek(4096)
        f.write(b"\xff" * 60_000)
    note = keep.inspect(db)
    assert "damaged" in note and "is in use now" in note
    assert sqlite3.connect(db).execute("SELECT value FROM prices WHERE series='x'").fetchone() == (2.0,)
    assert keep.state(db)["broken"] and keep.state(db)["copy"]
    keep.done(db)
    assert not (tmp_path / "data" / "running").exists()


# --- pages that are ready ----------------------------------------------------------------------------------

def test_nobody_waits_twice():
    made = []

    def make(hours, view):
        made.append((hours, view))
        time.sleep(0.05)
        return {"n": len(made)}, {"k": len(made)}, {"n": len(made)}

    async def go():
        r = ready.Ready(make)
        a, b = await asyncio.gather(r.get(6), r.get(6))
        assert a is b and len(made) == 1                                    # two tabs, one calculation
        r.entries[6, ""] = a._replace(at=a.at - 100)                        # a little old: given out at once, renewed behind the scenes
        start = time.perf_counter()
        assert (await r.get(6)).data == {"n": 1} and time.perf_counter() - start < 0.02 and r.wake.is_set()
        assert r._next(time.time()) == (6, "")
        await r._build((6, ""))
        assert (await r.get(6)).data == {"n": 2}
        r.clear()                                                           # something was corrected: never show the old one again
        assert (await r.get(6)).data == {"n": 3}
        for h in (1, 2, 3, 4):
            await r.get(h)
        assert len(r.entries) == ready.MOST
        r.used, now = {}, time.time()                                       # what is only fetched in advance does not keep the Pi busy
        r.entries = {(72, ""): a._replace(at=now - 700)}
        r.wake.clear()
        await r.get(72, quiet=True)
        assert not r.wake.is_set() and r._next(now + 1) is None
        await r.get(72)
        assert r.wake.is_set() and r._next(now + 1) == (72, "")
    asyncio.run(go())


def test_the_page_is_sent_only_if_it_is_new(signed_in):  # noqa: F811
    status, first, headers = signed_in("GET", "/api/overview?hours=24")
    assert status == 200 and "stories" in first and "views" in first and "ahead" not in first
    status, body, _ = signed_in("GET", "/api/overview?hours=24", headers={"If-None-Match": headers["ETag"]})
    assert status == 304 and not body


# --- honest statistics --------------------------------------------------------------------------------------

def _noise(days, cv, rng, now):
    s, day = math.sqrt(math.log(1 + cv * cv)), [rng.gauss(0, 1) for _ in range(days + 2)]
    return [(now - d * 86400 - h * 3600, 100 * math.exp(s * (0.9 * day[d] + 0.44 * rng.gauss(0, 1)))) for d in range(days + 1, -1, -1) for h in range(23, -1, -1)]


def test_noise_is_rarely_called_unusual():
    rng, now, wrong, found, n = random.Random(5), 1798500000, 0, 0, 0
    for days in (4, 7, 21):
        for cv in (0.1, 0.2, 0.35):
            for _ in range(120):
                rows = _noise(days, cv, rng, now)
                u = usual.usual(rows[:-1], now)
                wrong += usual.level(rows[-1][1], u["usual"], u["spread"])[0] >= 2
                found += cv < 0.3 and usual.level(rows[-1][1] * 0.25, u["usual"], u["spread"])[0] >= 2
                n += 1
    assert wrong / n < 0.02 and found / (n * 2 / 3) > 0.85


def test_a_topic_that_always_comes_in_gusts_is_not_rising():
    now = 1798500000
    hour, flows = now // 3600, {now // 3600 - h: 300 for h in range(60)}
    calm = {hour - h: 1 for h in range(3, 50)} | {hour - 1: 5, hour: 4}
    gusts = {hour - h: 9 for h in range(4, 50, 9)} | {hour - 1: 9}
    assert momentum.gain(calm, flows, now)[3] > 2 > momentum.gain(gusts, flows, now)[3]
    assert momentum.bursts(gusts, flows, hour - 3) > 2 * momentum.bursts(calm, flows, hour - 3)


# --- has this happened before? ------------------------------------------------------------------------------

def _story(title, countries, group, goods=()):
    return {"id": 1, "title": title, "countries": countries, "group": group, "topic": "", "supply": [{"id": g} for g in goods]}


def test_the_list_of_cases_is_sound():
    from aheadline import cases, supply
    known = cases.known()
    assert len(known) > 110 and all(c["goods"] == [g for g in c["goods"] if g in supply.things()] and c["places"] and c["kind"] in cases.NAMES for c in known)
    assert [c["day"] for c in known] == sorted(c["day"] for c in known) and len({c["title"] for c in known}) == len(known)


def test_similar_cases():
    from aheadline import cases
    first = lambda *a: [c["title"] for c in cases.similar(_story(*a))]
    hormuz = first("Iran closes Strait of Hormuz, oil tankers turn back", ["IR"], "conflict", ["oil", "gas"])
    assert "closes the Strait of Hormuz" in hormuz[0] and any("Stena Impero" in t for t in hormuz[:3])
    assert "Hualien" in " ".join(first("Earthquake of magnitude 7 hits Taiwan, chip plants halted", ["TW"], "nature", ["chips"])[:2])
    assert "Bangladesh" in first("Curfew in Dhaka after protests, garment factories shut", ["BD"], "power", ["clothes"])[0]
    for nothing in (("Train drivers' strike hits Germany", ["DE"], "power"), ("Bayern strike late to beat Dortmund", ["DE"], "culture"), ("Minister visits Hamburg", ["DE"], "power"), ("Suicide car bomb hits bus in Baghdad", ["IQ"], "conflict")):
        assert first(*nothing) == []


def test_a_strike_is_not_always_a_strike():
    from aheadline import cases
    kinds = lambda t, g="conflict": cases.kinds(_story(t, [], g))
    assert kinds("US strikes Havana port, drones destroyed") == ["war"] and kinds("Port of Rotterdam: strike halts container terminals", "power") == ["port"]
    assert kinds("Dock workers strike in Rotterdam delays containers for a third day") == ["port"] and kinds("Militants killed in air strike after car bomb") == []
    assert cases.look(None, {**_story("Iran closes Strait of Hormuz", ["IR"], "conflict"), "impact": {"score": 12}}) is None      # a small story has no large precedents


def test_what_followed_is_told_from_chance():
    from aheadline import cases
    rng, days, found = random.Random(3), [d for d in range(16100, 20600) if (d + 3) % 7 < 5], [{"day": d} for d in range(16500, 20300, 380)]

    def walk(jump):
        p, out, soon = 100.0, [], {d + k for c in found for d in [c["day"]] for k in range(0, 5)}
        for d in days:
            p *= 1 + rng.gauss(0.0002, 0.012) + (jump if d in soon else 0)
            out.append((d, p))
        return out
    wrong = sum(x["clear"] for _ in range(40) for x in cases.followed({"BZ=F": walk(0), "GC=F": walk(0), "^VIX": walk(0)}, found))
    assert wrong <= 6                                                       # of 360 comparisons with nothing in them
    real = cases.summary(cases.followed({"BZ=F": walk(0.012), "GC=F": walk(0)}, found))
    assert [x["ticker"] for x in real] == ["BZ=F"] and real[0]["median"] > 2 and real[0]["up"] > 0.8 and real[0]["n"] == 10
    assert cases.followed({"BZ=F": walk(0.02)}, found[:3]) == []             # three cases prove nothing


def test_what_if():
    from aheadline import whatif
    ask = whatif.options()
    assert {"TW", "CN"} <= {c["id"] for c in ask["countries"]} and any("Hormuz" in r["name"] for r in ask["routes"])
    r = whatif.run("country", "TW", 100, {}, ("phones",))
    assert r["first"][0]["gone"] >= 50 and any(x["id"] == "phones" and x["mine"] and len(x["path"]) == x["steps"] + 1 for x in r["later"]) and r["firms"]
    assert any(x["others"] for x in whatif.run("country", "CN", 100, {})["first"]) and next(f for f in whatif.run("country", "TW", 100, {"2330.TW": "TSMC"})["firms"] if "TSM" in f["ticker"] or f["ticker"] == "2330.TW")["way"] == -2
    half = whatif.run("country", "TW", 50, {})
    assert half["first"][0]["gone"] < r["first"][0]["gone"] and whatif.run("country", "NR", 100, {}) is None
    route = whatif.run("route", next(x["id"] for x in ask["routes"] if "Hormuz" in x["name"]), 100, {})
    assert {"oil", "gas"} <= {x["id"] for x in route["first"]} and "IR" in route["where"] and all(x["gone"] is None for x in route["first"])


def test_cases_and_what_if_reach_the_page(signed_in):  # noqa: F811
    radar, now = signed_in.service.radar, time.time()
    day0, rng = int(now // 86400), random.Random(1)
    radar.store.save_prices([(f"day:{t}", "", (day0 - d) * 86400.0, 100 + 10 * math.sin(d / 40) + rng.random(), None, None) for t in ("BZ=F", "^GSPC") for d in range(3000)])
    radar._tick([("news", Item(key=str(n), text=t, title=t, ts=now - 60, outlet=f"Paper {n}", url=f"https://x.y/{n}", meta={"weight": 3})) for n, t in enumerate(
        ["Iran closes Strait of Hormuz, oil tankers turn back"] * 4)], [], now, False, True)
    s = signed_in("GET", "/api/overview?hours=24")[1]["stories"][0]
    b = signed_in("GET", f"/api/story/{s['id']}")[1]["seen_before"]
    assert len(b["cases"]) >= 4 and b["history"] and b["tested"] == 2 and "Sea route blocked or attacked" in b["kinds"]
    w = signed_in("GET", "/api/whatif?kind=route&what=6")[1]
    assert w["title"] == "Strait of Hormuz" and w["now"][0]["id"] == s["id"] and w["before"]["cases"]
    assert signed_in("GET", "/api/whatif")[1]["things"] and signed_in("GET", "/api/whatif?kind=x&what=6")[0] == 400


# --- meaning ---------------------------------------------------------------------------------------------------

def test_a_match_needs_a_clear_lead():
    from aheadline.meaning import certain, numbers
    assert certain(0.75, 0.35, "x", "y") > 0.8 > certain(0.75, 0.05, "x", "y")             # close to many stories is close to none
    assert certain(0.4, 0.4, "x", "y") == 0 and numbers("２１ killed, 1 hurt, 3,5 km") == {"21", "3.5"}
    assert certain(0.6, 0.2, "Взрыв: 21 погибший", "Blast kills 21") > certain(0.6, 0.2, "Взрыв: 40 погибших", "Blast kills 21")


def test_foreign_outlets_join_by_meaning(signed_in, monkeypatch):  # noqa: F811
    radar, now = signed_in.service.radar, time.time()
    radar._tick([("news", Item(key=str(n), text="Flood in Lagos leaves hundreds homeless", title="Flood in Lagos leaves hundreds homeless", ts=now - 60, outlet=f"Paper {n}", url="https://x.y", meta={"weight": 2})) for n in range(3)], [], now, False, True)
    m, asked = radar.meaning, []
    monkeypatch.setattr(m, "on", lambda: True)
    foreign = Item(key="ru1", text="Наводнение в Лагосе", title="Наводнение в Лагосе", ts=now, outlet="lenta.ru", url="https://lenta.ru/1", meta={"lang": "ru", "hold": True, "weight": 1})
    radar.add("news", foreign)
    radar.add("news", Item(key="ru2", text="Погода в Туле", title="Погода в Туле", ts=now, outlet="tula.ru", url="https://tula.ru/1", meta={"lang": "ru", "hold": True, "weight": 1}))
    assert len(m.queue) == 2 and not radar.batch

    async def ask(op, timeout=0, **job):
        asked.append(op)
        story = next(iter(radar.stories.active))
        return {"sync": 1, "match": [[story, 0.93], [None, 0.2]], "kin": {str(story): {"old": [], "cases": {"3": 0.6}}}}[op]
    monkeypatch.setattr(m, "_ask", ask)
    asyncio.get_event_loop().run_until_complete(m.round(radar.adopt, radar._too_old))
    radar._tick([], [], time.time(), False, True)
    s = next(iter(radar.stories.active.values()))
    assert asked == ["sync", "match", "kin"] and s.foreign == {"ru": 1} and "lenta.ru" in s.outlets and s.title.startswith("Flood")
    page = signed_in("GET", f"/api/story/{s.id}")[1]
    assert page["foreign"] == [{"language": "Russian", "n": 1}] and any("Наводнение" in a["title"] for a in page["listed"])
    assert radar.store.db.execute("SELECT data FROM kin").fetchone()


def test_only_the_published_model_is_accepted(tmp_path):
    import hashlib
    from aheadline import meaning
    words = json.dumps({"model": {"vocab": [["<s>", 0], ["<pad>", 0], ["</s>", 0], ["<unk>", 0], ["▁", -5.0], ["▁flood", -6.0], ["▁in", -3.0], ["s", -4.0]]}}).encode()

    async def go():
        a = aioweb.Application()
        a.router.add_get("/{n}", lambda r: aioweb.Response(body=words))
        runner = aioweb.AppRunner(a)
        await runner.setup()
        await aioweb.TCPSite(runner, "127.0.0.1", 0).start()
        hub, m = f"http://127.0.0.1:{runner.addresses[0][1]}/", meaning.Meaning(tmp_path / "x.db")
        for size, mark in ((len(words), "0" * 64), (len(words) - 1, hashlib.sha256(words).hexdigest())):
            with pytest.raises(ValueError):
                await m.install(hub, {"tokenizer.json": ("t", size, mark)})
            assert not m.folder.exists() and not m.installed()
        await runner.cleanup()
    if meaning.available():
        asyncio.run(go())
    folder = tmp_path / "p"
    folder.mkdir()
    (folder / "tokenizer.json").write_bytes(words)
    meaning.Pieces.convert(folder)
    assert meaning.Pieces(folder)("floods in") != meaning.Pieces(folder)("Floods") and meaning.Pieces(folder)("flood in") == [0, 5, 6, 2] and meaning.Pieces(folder)("floods") == [0, 5, 7, 2]


def test_a_country_without_any_ship_is_not_forgotten():
    from aheadline.sources.port_countries import PortCountries
    seen = {}

    class Sink:
        def gauge(self, name, key, ts, data): seen[key] = data
        def prices(self, *a): pass
        def note(self, *a): pass
        def sense(self, *a): pass
    p = PortCountries("ports", {}, None, Sink())

    async def total(first, last):
        if first == "2023-01-01":
            return {"KWT": 365 * 20, "DEU": 365 * 90}
        return {"KWT": 364 * 3, "DEU": 364 * 88} if time.mktime(time.strptime(last, "%Y-%m-%d")) - time.mktime(time.strptime(first, "%Y-%m-%d")) > 300 * 86400 else {"DEU": 7 * 89}
    p._sum = total

    async def go():
        from aheadline import arcgis
        real = arcgis.ask

        async def ask(*a, **k):
            return {"features": [{"attributes": {"d": time.strftime("%Y-%m-%d", time.gmtime(time.time() - 9 * 86400))}}]}
        arcgis.ask = ask
        try:
            await p.poll()
        finally:
            arcgis.ask = real
    asyncio.run(go())
    assert seen["KW"]["value"] == 0 and seen["KW"]["level"] == 3 and seen["KW"]["usual"] == 20 and "2023" in seen["KW"]["title"] and "lasted" in seen["KW"]["text"] and not seen["DE"]["level"]


def test_an_update_changes_only_the_three_dead_feeds(tmp_path):
    from aheadline import config
    path = tmp_path / "config.yaml"
    path.write_text("version: 9\nuser_agent: 'newsradar/0.9 (anna@example.org)'\nsources:\n  mine:\n    type: rss\n    feeds:\n      Turkey: {url: 'https://www.hurriyetdailynews.com/rss', country: TR}\n"
                    "      Thai: {url: 'https://www.bangkokpost.com/rss/data/topstories.xml', country: TH}\n      Star: {url: 'https://www.thedailystar.net/frontpage/rss.xml', country: BD}\n      Other: https://example.com/rss\n", encoding="utf-8")
    config.upgrade(path, "config.default.yaml")
    cfg = config.load(path)
    feeds = {n: f["url"] if isinstance(f, dict) else f for n, f in cfg["sources"]["mine"]["feeds"].items()}
    assert feeds == {"Turkey": "https://www.hurriyetdailynews.com/rss/news", "Thaiger": "https://thethaiger.com/feed", "Other": "https://example.com/rss"}
    assert cfg["version"] == 12 and cfg["user_agent"] == f"aheadline/{VERSION} (anna@example.org)" and cfg["meaning"] == {"enabled": False} and cfg["web"]["https"] is False
