"""Runs every enabled source side by side, feeds the detector and the stories, and serves the web page."""
import asyncio
import gc
import json
import logging
import shutil
import signal
import sqlite3
import sys
import time
from collections import Counter, deque
from logging.handlers import RotatingFileHandler
from pathlib import Path

import aiohttp
from yarl import URL

from . import config, detect, hands, health, keep, notify, sources
from .analyse import Stocks
from .config import ConfigError
from .core import Item
from .desk import Desk
from .impact import MARKETS
from .llm import Assistant, figured, load_keys
from .meaning import Meaning
from .net import Manners, Net, is_local
from .store import Store
from .stories import Stories
from .translate import KNOWN, Translator
from .tunnel import Tunnel

FLUSH = 5               # seconds between database writes
STEP = 0.4              # seconds between the starts of two sources
log = logging.getLogger("aheadline")
load_config = config.load


def build(cfg, net, sink):
    types = sources.available()
    return [types[s["type"]](name, {k: v for k, v in s.items() if k not in config.RESERVED}, net.line(name), sink)
            for name, s in cfg["sources"].items() if s["enabled"]]


async def _no_way_home(session, context, params):
    """A site on the internet must not send us to a device in your home network."""
    target = params.url.join(URL(params.response.headers.get("Location") or params.response.headers.get("URI") or "", encoded=True))
    if not target.host or target.host == params.url.host or is_local(params.url.host):
        return
    try:                                            # a name that looks public may still point to 192.168.x.x
        found = [] if is_local(target.host) else await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(target.host, None), 5)
    except (OSError, TimeoutError):
        found = []                                  # through a tunnel, names may only be known on the other side
    if is_local(target.host) or any(is_local(a[4][0]) for a in found):
        raise aiohttp.InvalidURL(target, "the site forwards to an address in the home network")


def new_session(cfg):
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(_no_way_home)
    return aiohttp.ClientSession(headers={"User-Agent": cfg["user_agent"]}, trace_configs=[trace])


def themes_file(cfg):
    return Path(cfg["database"]).parent / "themes.yaml"


class Radar:
    """Collects items from all sources and hands them to the store, the detector and the stories."""

    def __init__(self, cfg, before=None):
        self.cfg = cfg
        self.kinds = {n: s["kind"] for n, s in cfg["sources"].items() if s["enabled"]}
        self.on_map = {n for n in self.kinds if cfg["sources"][n]["on_map"]}
        self.store = before.store if before else Store(cfg["database"])
        self.detector = (detect.Detector(cfg["detector"], self.store, self.kinds, cfg["watchlist"], time.time())
                         if cfg["detector"]["enabled"] else None)
        if self.detector and before and before.detector:
            self.detector.adopt(before.detector)
        stocks = Stocks(cfg["stocks"]["extra"], themes_file(cfg))
        stocks.learn(self.store.notes("listings"))
        self.stories = before.stories if before else Stories(self.store, stocks, file=Path(cfg["database"]).parent / "words.gz")
        self.stories.stocks = stocks
        self.batch, self.retracted, self.price_rows, self.track_rows, self.quote_rows, self.sensor_rows, self.note_rows, self.gauge_rows, self.stake_rows = [], [], [], [], [], [], [], [], []
        self.on_story = before.on_story if before else {"plane": [], "ship": [], "stock": []}
        self.looked = before.looked if before else {}          # {ticker: when somebody looked at it}
        self.same, self.found = [], []              # from the LLM: stories that are one, ships and flights in stories
        self.translator = before.translator if before else Translator(cfg["database"])
        self.translator.wanted = set(cfg["translate"]["languages"])
        self.meaning = before.meaning if before else Meaning(cfg["database"])
        self.meaning.wanted, self.adopted = cfg["meaning"]["enabled"], []        # adopted: (source, item, story), matched by meaning
        # What we know about every feed. It survives restarts, so "failing for 3 days" is true.
        self.parts = before.parts if before else {}
        if not before:
            for r in self.store.load_feed_health():
                p = self.parts.setdefault(r["source"], health.Parts(r["source"]))
                dict.__setitem__(p, r["part"], health.Part(*[r[k] for k in ("first", "last_try", "last_ok", "newest", "gap", "fails", "since", "error")]))
        self.seen = before.seen if before else Counter()       # articles per hour, source and feed
        kept = before.health if before else {}
        self.health = {n: {"state": "starting", "last_item": kept.get(n, {}).get("last_item"), "restarts": 0,
                           "error": "", "problems": {}} for n in self.kinds}

    def parts_of(self, source):
        return self.parts.setdefault(source, health.Parts(source))

    def counts(self):
        """Articles of the last 24 hours by (source, feed)."""
        first, out = time.time() // 3600 - 23, Counter()
        for (hour, source, part), n in self.seen.items():
            if hour >= first:
                out[source, part] += n
        return out

    def add(self, source, item: Item):
        if source not in self.health:
            return
        self.health[source]["last_item"] = now = time.time()
        meta = item.meta or {}
        lang, news = meta.get("lang"), self.cfg["sources"][source]["type"] == "rss"
        if not news:
            self.parts_of(source).of("").newest = now
        if lang and lang not in ("en",) and "original" not in meta:
            if self.translator.wants(lang):
                return self.translator.put(source, item, patient=not news)
            if meta.get("hold") and lang not in KNOWN:
                if self.meaning.on():               # nobody here can read it, but maybe say which story it belongs to
                    self.meaning.put(source, item)
                return
        self.accept(source, item)

    def accept(self, source, item):
        if source in self.health:
            self.batch.append((source, item))

    def adopt(self, source, item, story):
        if source in self.health:
            self.adopted.append((source, item, story))

    def secret(self, name):
        return load_keys(self.cfg["database"]).get(name, "")

    def _known(self, pairs):
        """Which of these (source, key) are stored already? Called from a thread of its own."""
        db = sqlite3.connect(f"file:{self.cfg['database']}?mode=ro", uri=True, timeout=30)
        try:
            return {p for p in pairs if db.execute("SELECT 1 FROM items WHERE source=? AND key=?", p).fetchone()}
        finally:
            db.close()

    def _too_old(self, source, item):
        return source not in self.kinds or bool(item.ts) and item.ts < time.time() - self.cfg["sources"][source]["retention_hours"] * 3600

    def retract(self, source, key):
        self.retracted.append((source, key))

    def prices(self, source, rows):
        self.price_rows += rows
        self.health[source]["last_item"] = time.time()

    def track(self, source, row):
        self.track_rows.append(row)
        self.health[source]["last_item"] = time.time()

    def quote(self, source, row):
        self.quote_rows.append(row)
        self.health[source]["last_item"] = time.time()

    def sense(self, source, row):
        self.sensor_rows.append((source, row))
        self.health[source]["last_item"] = time.time()

    def note(self, source, key, ts, data):
        self.note_rows.append((self.cfg["sources"][source]["type"], key, ts, data))
        self.health[source]["last_item"] = time.time()

    def gauge(self, source, key, ts, data):
        self.gauge_rows.append((source, key, ts, data))
        self.health[source]["last_item"] = time.time()

    def stake(self, source, row):
        self.stake_rows.append((*row, {"ownership": "wikidata", "investors": "wikidata", "filings": "sec"}.get(self.cfg["sources"][source]["type"], source)))
        self.health[source]["last_item"] = time.time()

    def _ask(self, sql, args):
        db = sqlite3.connect(f"file:{self.cfg['database']}?mode=ro", uri=True, timeout=30)
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()

    def history(self, series, place, since):
        """For sources that compare a reading with its past. Called from a thread of its own."""
        return self._ask("SELECT ts, value FROM prices WHERE series=? AND country=? AND ts>=? ORDER BY ts", (series, place, since))

    def recall(self, source):
        return {key: (ts, json.loads(data)) for key, ts, data in self._ask("SELECT key, ts, data FROM notes WHERE source=?", (self.cfg["sources"][source]["type"],))}

    def regions(self):
        """The regions of your own places, for sources that measure there. The largest first."""
        rows = self._ask("SELECT id, name, country, lat, lon, (SELECT COUNT(*) FROM links WHERE b=things.id AND kind='lies in') FROM things WHERE kind='region' AND source='plants'", ())
        return sorted((dict(zip(("id", "name", "country", "lat", "lon", "n"), r)) for r in rows), key=lambda r: (-r["n"], r["id"]))

    def places(self):
        """Your own places as [(id, name, country, latitude, longitude, region), ...]."""
        return self._ask("SELECT t.id, t.name, t.country, t.lat, t.lon, l.b FROM things t JOIN links l ON l.a=t.id AND l.kind='lies in' WHERE t.kind='plant' AND t.source='plants'", ())

    def look_at(self, tickers):
        """Somebody has these companies on the screen, so their prices come first."""
        now = time.time()
        self.looked = {t: at for t, at in self.looked.items() if now - at < 1800} | dict.fromkeys(tickers, now)

    def wanted(self, kind):
        if kind != "stock":
            return self.on_story[kind]
        looked = sorted(self.looked, key=self.looked.get, reverse=True)[:60]
        return list(dict.fromkeys([*looked, *MARKETS, *self.cfg["stocks"]["follow"], *self.on_story["stock"]]))

    async def supervise(self, source, wait=0.0):
        """Keep one source running. A failure here never touches the others. wait: seconds until it starts, so that not all start at once."""
        await asyncio.sleep(wait)
        h, wait = self.health[source.name], 5
        h["problems"] = source.problems
        while True:
            started = time.monotonic()
            try:
                h["state"] = "running"
                await source.run()
                wait, pause = 5, 1                  # a normal end: just reconnect
            except Exception as e:
                if time.monotonic() - started > 600:
                    wait = 5
                h.update(state="retrying", restarts=h["restarts"] + 1, error=f"{type(e).__name__}: {e}"[:300])
                source.parts.fail("", h["error"])   # writes the log, but not the same line every five minutes
                pause, wait = wait, min(wait * 2, 300)
            await asyncio.sleep(pause)

    def _tick(self, batch, retracted, now, hourly, minutely):
        rows, self.price_rows = self.price_rows, []
        if rows:
            self.store.save_prices(rows)
        for name, save in (("track_rows", self.store.save_tracks), ("quote_rows", self.store.save_quotes), ("sensor_rows", self.store.save_sensors), ("note_rows", self.store.save_notes), ("gauge_rows", self.store.save_gauges), ("stake_rows", self.store.save_stakes)):
            rows = getattr(self, name)
            setattr(self, name, [])
            if rows:
                save(rows)
                if name == "note_rows" and (new := {key: data for kind, key, _, data in rows if kind == "listings"}):
                    self.stories.stocks.learn(new)
        while self.same:
            self.stories.unite(*self.same.pop())
        while self.found:
            self.stories.add_vehicle(*self.found.pop())
        old = {n: now - self.cfg["sources"][n]["retention_hours"] * 3600 for n in self.kinds}
        new = self.store.save([(s, i) for s, i in batch if i.ts > old[s]], retracted)
        placed = []
        for source, item in new:
            if item.meta and "note" in item.meta and source in self.health:     # what people look for, in words we can read
                key, data = item.meta["note"]
                self.note(source, key, item.ts, {**data, "text": item.text[:500], "original": item.meta.get("original", "")})
            try:
                if source in self.on_map and (story := self.stories.add(item)):
                    placed.append((story, source, item.key))
                if self.detector:
                    self.detector.add(source, item)
            except Exception:                       # one odd headline must not cost us the others
                log.exception("skipped an item of %s: %s", source, item.text[:100])
        hour = now // 3600
        for source, item in new:
            self.seen[hour, source, item.outlet if self.cfg["sources"][source]["type"] == "rss" else ""] += 1
        adopted, self.adopted = self.adopted, []
        if adopted:
            where = {(s, i.key): story for s, i, story in adopted}
            for source, item in self.store.save([(s, i) for s, i, _ in adopted if s in old and i.ts > old[s]], []):
                if self.stories.adopt(story := where[source, item.key], item):
                    placed.append((story, source, item.key))
        if placed:
            self.store.set_stories(placed)
        self.stories.flush(now)
        if self.detector:
            self.detector.step(now)
        if minutely:
            self.on_story = self.stories.on_story(now)
            if counts := self.stories.counts(now):
                self.store.add_counts(counts)
            self.store.save_health([(n, self.kinds[n], h["state"], h["last_item"], h["restarts"], h["error"])
                                    for n, h in self.health.items()])
            self.store.save_feed_health([(s, n, p.first, p.last_try, p.last_ok, p.newest, p.gap, p.fails, p.since, p.error)
                                         for s, parts in self.parts.items() if s in self.cfg["sources"] for n, p in parts.items()
                                         if not n or self.cfg["sources"][s]["type"] != "rss" or n in self.cfg["sources"][s].get("feeds", {})],
                                        {(s, n) for s in self.cfg["sources"] for n in ("", *self.parts.get(s, ()))
                                         if not n or self.cfg["sources"][s]["type"] != "rss" or n in self.cfg["sources"][s].get("feeds", {})})
        if hourly:
            self.seen = Counter({k: n for k, n in self.seen.items() if k[0] > hour - 26})
            self.store.keep_headlines(old)
            self.store.cleanup(old, now - 72 * 3600)
            days = self.cfg["archive_days"] or 36500
            if shutil.disk_usage(Path(self.cfg["database"]).resolve().parent).free < 1.5e9:
                log.warning("less than 1.5 GB free on the disk, so stories older than 30 days are deleted")
                days = min(days, 30)
            self.store.drop_stories(now - days * 86400)
            if self.detector:
                self.detector.save()
            self.stories.remember()

    async def write(self, stop, pulse=None):
        pulse, self.failed = pulse or keep.Pulse(), 0
        minute, hour = float("-inf"), time.monotonic()
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), FLUSH)
            except TimeoutError:
                pass
            t, last = time.monotonic(), stop.is_set()
            minutely, hourly = t - minute >= 60 or last, t - hour >= 3600 or last
            minute, hour = t if minutely else minute, t if hourly else hour
            batch, self.batch = self.batch, []
            retracted, self.retracted = self.retracted, []
            try:
                await asyncio.to_thread(self._tick, batch, retracted, time.time(), hourly, minutely)
                self.failed = 0
            except sqlite3.OperationalError as e:   # locked, or the disk is full: keep what we have and try again
                self.failed += 1
                log.error("could not save, trying again: %s", e)
                self.batch, self.retracted = (batch + self.batch)[-20000:], retracted + self.retracted
                if self.failed > 60:
                    raise
            except sqlite3.DatabaseError:           # damaged: stop, so that the next start can repair it
                raise
            except Exception:
                self.failed += 1
                log.exception("a step of the main job failed")
                if self.failed > 20:
                    raise
            pulse.beat()


class LogBuffer(logging.Handler):
    """The last lines of the log, for the System page."""

    def __init__(self):
        super().__init__(logging.INFO)
        self.lines, self.count = deque(maxlen=1000), 0
        self.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s  %(name)s: %(message)s", "%d.%m. %H:%M:%S"))

    def emit(self, record):
        self.count += 1
        self.lines.append((self.count, record.levelname, self.format(record)))


class Service:
    """The program as a whole: starts the radar, restarts it when settings change."""

    def __init__(self, path):
        self.path = Path(path)
        self.cfg = config.load(path)
        self.radar: Radar | None = None
        self.halt, self.stopping = asyncio.Event(), False
        self.assistant = Assistant()
        self.started, self.log = time.time(), LogBuffer()
        self.manners, self.tunnel, self.speed = Manners(), Tunnel(self.cfg["database"]), health.Speed()
        self.pages, self.mark, self.site, self.pulse, self.desk = None, "", [], keep.Pulse(), None        # set by the web server; desk: the process that calculates
        folder = Path(self.cfg["database"]).parent
        folder.mkdir(parents=True, exist_ok=True)
        for line in health.recent_log(self.cfg["database"], 400):      # so that the page shows what happened before the restart
            self.log.count += 1
            level = next((x for x in ("WARNING", "ERROR", "CRITICAL") if f"  {x} " in line), "INFO")
            self.log.lines.append((self.log.count, level, line))
        self.file = RotatingFileHandler(folder / "aheadline.log", maxBytes=2_000_000, backupCount=4, encoding="utf-8")
        self.file.setFormatter(self.log.formatter)
        for handler in (self.log, self.file):
            logging.getLogger().addHandler(handler)

    def net(self, session, force=None, manners=None):
        """The way to the internet as the settings say. force: "home" or "tunnel", to compare the two."""
        w = self.cfg["wireguard"]
        return Net(session, manners or self.manners, self.tunnel if w["enabled"] or force == "tunnel" else None, w["direct"], w["when_down"], force)

    def reload(self):
        """Pick up new settings. Sources reconnect; everything learned so far stays."""
        self.halt.set()

    def stop(self):
        self.stopping = True
        self.halt.set()

    async def run(self):
        for s in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(s, self.stop)
        sys.setswitchinterval(0.001)                # whoever waits for an answer does not wait for a calculation in another thread to come to an end
        if self.cfg["web"]["enabled"]:
            from .web import start
            self.desk = Desk(self)
            self.site = await start(self)
        elif not any(s["enabled"] for s in self.cfg["sources"].values()):
            raise ConfigError("no source is enabled")
        helpers = [asyncio.create_task(self.pulse.run()), asyncio.create_task(self.speed.watch()), asyncio.create_task(keep.forever("the assistant", lambda: self.assistant.work(self)))]
        if self.desk:
            helpers.append(asyncio.create_task(keep.forever("the preparation of the pages", self._pages)))
        hands.hands = hands.Hands()
        try:
            while not self.stopping:
                self.halt.clear()
                await self._session()
                if not self.stopping:
                    try:
                        self.cfg = config.load(self.path)
                        log.info("settings changed, reconnecting")
                    except ConfigError as e:
                        log.error("keeping the previous settings: %s", e)
        finally:
            for h in helpers:
                h.cancel()
            await asyncio.gather(*helpers, return_exceptions=True)
            await self.tunnel.stop()
            await hands.hands.stop()
            if self.desk:
                await asyncio.to_thread(self.desk.shelf.save)
                await self.desk.stop()
            for r in self.site:
                await r.cleanup()
        log.info("stopped cleanly")

    async def _pages(self):
        await self.desk.run()
        while self.radar is None:                   # the process that calculates does not stay up, so this one has to do it
            await asyncio.sleep(0.2)
        await self.pages.run()

    async def open_again(self):
        """The web server with new settings: another port, or encrypted."""
        from .web import start
        await asyncio.sleep(0.5)                    # let the answer reach the browser first
        before = self.cfg["web"]
        for r in self.site:
            await r.cleanup()
        try:
            self.site = await start(self)
        except ConfigError as e:                    # back to what worked
            log.error("%s", e)
            self.cfg = {**self.cfg, "web": {**before, "https": False}}
            self.site = await start(self)

    async def _session(self):
        first, radar = self.radar is None, await asyncio.to_thread(Radar, self.cfg, self.radar)
        self.radar = radar
        if first:                                   # what is loaded now stays, so Python need not look through it again and again
            gc.collect()
            gc.freeze()
            gc.set_threshold(20000, 20, 40)
        await self.tunnel.apply(self.cfg["wireguard"]["enabled"])
        async with new_session(self.cfg) as session:
            running = build(self.cfg, self.net(session), radar)
            log.info("collecting from %s", ", ".join(s.name for s in running) or "nothing: every source is off")
            await asyncio.to_thread(radar.stories.study)
            tasks = [asyncio.create_task(radar.supervise(s, i * STEP)) for i, s in enumerate(sorted(running, key=lambda s: radar.kinds.get(s.name) != "news"))]
            tasks += [asyncio.create_task(keep.forever(name, job)) for name, job in (
                ("the translation", lambda: radar.translator.run(radar.accept, radar._known, radar._too_old)), ("the hourly line in the log", self._diary), ("the search for meaning", lambda: radar.meaning.run(radar.adopt, radar._too_old, lambda: radar.translator.process is not None)), ("the track record", self._watch), ("the weekly copy", self._copies))]
            try:
                await radar.write(self.halt, self.pulse)
            finally:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)


    async def _watch(self):
        """Every hour the track record, every five minutes a look whether something deserves a message to the phone."""
        await asyncio.sleep(120)
        done = 0.0
        while True:
            try:
                c = self.cfg["alerts"]
                if time.monotonic() - done > 3600 or not done:          # one day, as the page shows it, without a view: what we write down must not depend on taste
                    done = time.monotonic()
                    await figured(self, "record_all")
                if c["enabled"] and c["url"]:
                    await self._messages(c)
            except (sqlite3.Error, OSError, ValueError, aiohttp.ClientError, TimeoutError) as e:
                log.warning("track record or messages: %s: %s", type(e).__name__, e)
            await asyncio.sleep(300)

    async def _messages(self, c):
        def sent(add=None):
            db = sqlite3.connect(self.cfg["database"], timeout=30)
            try:
                with db:
                    if add:
                        db.execute("INSERT OR REPLACE INTO sent VALUES(?,?)", (add, time.time()))
                rows = db.execute("SELECT ref, ts FROM sent").fetchall()
                return [r for r, _ in rows], sum(ts > time.time() - 86400 for _, ts in rows)
            finally:
                db.close()
        have, today = await asyncio.to_thread(sent)
        for m in await figured(self, "messages", 24, c["only_view"], have=have, today=today):
            await notify.send(c, m["title"], m["text"], m["high"])
            await asyncio.to_thread(sent, f"story {m['id']}")
            log.info("message sent: %s", m["title"][:100])

    async def _copies(self):
        """Once a week, at night, a copy of the database."""
        while True:
            await asyncio.sleep(1800)
            if 2 <= time.localtime().tm_hour < 6 and (size := await asyncio.to_thread(keep.backup, self.cfg["database"], self.path)):
                log.info("copied the database, %s MB", size // 10**6)

    async def _diary(self):
        """A line in the log shortly after the start and then every hour, so that the log shows what is going on."""
        await asyncio.sleep(300)
        while True:
            h, total = health.overview(self), sum(self.radar.counts().values())
            bad = [health.label(r["source"], r["part"]) for r in h["parts"] if r["state"] in ("failing", "never")]
            log.info("%s of %s feeds and sources work, %s articles in 24 h%s", h["summary"]["working"], sum(n for s, n in h["summary"].items() if s != "off"), total,
                     f". Not working: {', '.join(bad[:12])}{' and more' if len(bad) > 12 else ''}" if bad else "")
            await asyncio.sleep(3600)


async def compare(service):
    """Try every source from home and through the tunnel, and tell where it makes a difference. Changes nothing."""
    cfg, limit, out = service.cfg, asyncio.Semaphore(10), []
    if not await service.tunnel.ready():
        raise ConfigError("The tunnel is not connected, so there is nothing to compare.")
    async with new_session(cfg) as session:
        ways = {w: service.net(session, w, Manners()) for w in ("home", "tunnel")}

        async def feed(source, name, url):
            answer = {}
            for way, net in ways.items():
                try:
                    async with limit, net.line().get(url, timeout=aiohttp.ClientTimeout(total=25)) as r:
                        await r.content.read(1000)
                        answer[way] = "" if r.status < 400 else f"error {r.status}"
                except (aiohttp.ClientError, TimeoutError, ValueError) as e:
                    answer[way] = health.explain(f"{type(e).__name__}: {e}")
            out.append({"source": source, "part": name, "site": URL(url).host or "", **answer})

        async def other(name):
            answer = {}
            for way in ways:
                ok, text, _ = (await check(cfg, [name], 25, lambda s, way=way: service.net(s, way, Manners())))[name]
                answer[way] = "" if ok else health.explain(text) or text
            out.append({"source": name, "part": "", "site": URL(cfg["sources"][name].get("url") or "").host or "", **answer})
        todo = []
        for name, s in cfg["sources"].items():
            if s["enabled"]:
                todo += [feed(name, n, f["url"] if isinstance(f, dict) else f) for n, f in s["feeds"].items()] if s["type"] == "rss" else [other(name)]
        await asyncio.gather(*todo)
    out.sort(key=lambda r: (r["source"], r["part"]))
    return {"tried": len(out), "both": sum(not r["home"] and not r["tunnel"] for r in out), "neither": sum(bool(r["home"] and r["tunnel"]) for r in out),
            "only_home": [r for r in out if not r["home"] and r["tunnel"]], "only_tunnel": [r for r in out if r["home"] and not r["tunnel"]]}


async def run(path):
    await Service(path).run()


class _Collect:
    """Stands in for Radar while checking sources: remembers items, stores nothing."""

    def __init__(self):
        self.items = {}

    def add(self, source, item):
        self.items.setdefault(source, []).append(item)

    def retract(self, source, key):
        pass

    def prices(self, source, rows):
        for series, country, _, value, _, _ in rows:
            self.add(source, Item(key="", text=f"{series} {country} {value:.2f}".replace("  ", " ")))

    def track(self, source, row):
        info = row[1]
        route = " to ".join(str(a["code"]) for a in info.get("route", []))
        self.add(source, Item(key="", text=f"{row[0].split('|')[1]} {route or info.get('destination', '')}".strip()))

    def quote(self, source, row):
        self.add(source, Item(key="", text=f"{row[0]} {row[1]:.2f} {row[3]}, {len(row[5])} days"))

    def sense(self, source, row):
        self.add(source, Item(key="", text=row["title"]))

    def note(self, source, key, ts, data):
        self.add(source, Item(key="", text=str(data.get("name") or data.get("n") or data.get("term") or key)))

    def gauge(self, source, key, ts, data):
        self.add(source, Item(key="", text=f"{data['name']} {data['value']}"))

    def stake(self, source, row):
        self.add(source, Item(key="", text=f"{row[0]} holds {row[2] or '?'}% of {row[1]}"))

    def wanted(self, kind):                                     # a daily flight and two stocks, to see that it works
        return {"plane": ["plane|DLH400"], "stock": ["SAP.DE", "BZ=F"]}.get(kind, [])


async def check(cfg, only=None, seconds=30, net=None):
    """Try each source once against the real service. Returns {name: (ok, message, problems)}. net: turns a session into the way to the internet."""
    sink = _Collect()

    async def one(source):
        task, ready = asyncio.create_task(source.run()), asyncio.create_task(source.ready.wait())
        await asyncio.wait({task, ready}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
        got = sink.items.get(source.name, [])
        if ready.done() or got:
            await asyncio.sleep(0.5)            # collect a few more for the sample
        failed = task.exception() if task.done() and not task.cancelled() else None
        task.cancel(), ready.cancel()
        await asyncio.gather(task, ready, return_exceptions=True)
        got = sink.items.get(source.name, [])
        if failed and not source.ready.is_set():
            return False, f"{type(failed).__name__}: {failed}", source.problems
        if not source.ready.is_set():
            return False, f"no answer within {seconds}s", source.problems
        sample = f', e.g. "{got[0].text[:70]}"' if got else " (connected, nothing to report right now)"
        return True, f"{len(got)} items{sample}", source.problems

    async with new_session(cfg) as session:
        todo = [s for s in build(cfg, net(session) if net else Net(session), sink) if not only or s.name in only]
        for s in todo:
            s.parts.quiet = True
        if not todo:
            raise ConfigError(f"no enabled source named {', '.join(only)}" if only else
                              "no source is enabled; is config.yaml complete?")
        results = await asyncio.gather(*(one(s) for s in todo))
    return dict(zip((s.name for s in todo), results))
