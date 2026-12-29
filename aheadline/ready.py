"""Keeps the pictures of the world ready, from which all pages are made, so that nobody waits for a calculation.

The overview of a time window takes a Pi some seconds. So the last result is given out at once, and a new one is made in the
background while somebody is looking. This runs in the process that calculates, see desk.py.
"""
import asyncio
import gzip
import hashlib
import json
import logging
import re
import sqlite3
import time
from collections import namedtuple

FRESH, OLD = 45, 7200           # seconds: good enough without a second thought, and too old to be given out
LOOKING, MOST = 900, 3          # seconds after which nobody is looking any more, and how many windows are kept: a Pi has little memory
log = logging.getLogger("web")
Entry = namedtuple("Entry", "at data keep packed mark took")
NOW = re.compile(rb'"now":\d+(?:\.\d+)?')


def dump(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def mark(*parts):
    return '"' + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:24] + '"'


def pack(text):
    """(compressed, fingerprint). The time of making it is left out of the fingerprint: a page that says the same is the same."""
    raw = text if isinstance(text, bytes) else text.encode()
    return gzip.compress(raw, 5, mtime=0), '"' + hashlib.sha256(NOW.sub(b"", raw, 1)).hexdigest()[:24] + '"'


def pause(hours):
    """How long a picture is good enough. A look at three days or a month changes slowly, and takes longest."""
    return FRESH if hours < 24 else 90 if hours == 24 else 600 if hours <= 72 else 1800


class Ready:
    def __init__(self, make, touched=lambda: 0.0, patient=False, tell=lambda what, key: None):
        """make(hours, view) -> (data, keep, what goes to the page), runs in a thread. touched(): when a language model last wrote something that the pages show.
        patient: give out the last picture although something newer is on its way. tell("begin" or "end", key): so that others know."""
        self.make, self.touched, self.patient, self.tell = make, touched, patient, tell
        self.entries, self.used, self.webs, self.building = {}, {}, {}, None
        self.lock, self.wake, self.version = asyncio.Lock(), asyncio.Event(), 0

    def clear(self):
        """Something was corrected or set differently: the old results are wrong, not only old."""
        self.version += 1
        self.entries.clear()
        self.webs.clear()

    def _due(self, key, e, now):
        return now - e.at > pause(key[0]) or e.at < self.touched()

    def meanwhile(self, hours):
        """A shorter window for a page that also makes sense with it, while the longer one is not there yet. Starts the calculation of the longer one."""
        if not self.patient or (hours, "") in self.entries or not (short := next((e for (h, v), e in self.entries.items() if h == 24 and not v), None)):
            return None
        self.used[hours, ""] = time.time()
        self.wake.set()
        return short

    async def get(self, hours, view="", enough=OLD, quiet=False):
        """The picture of a window. enough: seconds up to which an old one will do. quiet: nobody looks at it, so it need not be kept fresh for that."""
        key, now = (hours, view), time.time()
        self.used[key] = max(self.used.get(key, 0), now - LOOKING) if quiet else now
        e = self.entries.get(key)
        if not e or now - e.at > enough or not self.patient and e.at < self.touched():      # the model has just written what somebody waits for
            return await self._build(key)
        if self._due(key, e, now) and not quiet:
            self.wake.set()
        return e

    async def web(self, hours, view, build, quiet=False):
        """The web of connections that belongs to a window, made when somebody asks for it."""
        e = await self.get(hours, view, quiet=quiet)
        have = self.webs.get((hours, view))
        if not have or have[0] != e.at:
            have = self.webs[hours, view] = e.at, asyncio.create_task(asyncio.to_thread(build, e.keep))
            for old in [k for k in self.webs if k != (hours, view)][:-1]:       # only the last two
                del self.webs[old]
        return await asyncio.shield(have[1])

    async def _build(self, key):
        async with self.lock:                       # two open tabs share one calculation
            e = self.entries.get(key)
            if e and time.time() - e.at < FRESH and e.at >= self.touched():
                return e
            start, version, self.building = time.time(), self.version, key
            self.tell("begin", key)
            try:
                data, keep, page = await asyncio.to_thread(self.make, *key)
                packed, fingerprint = await asyncio.to_thread(lambda: pack(dump(page)))
            finally:
                self.building = None
                self.tell("end", key)
            e = Entry(start, data, keep, packed, fingerprint, time.time() - start)
            if version == self.version:
                self.entries[key] = e
                for old in sorted(self.entries, key=lambda k: self.used.get(k, 0))[:-MOST]:
                    del self.entries[old]
                    self.webs.pop(old, None)
            return e

    def _next(self, now):
        """Which window needs a new calculation, if any."""
        for key in sorted(self.used, key=self.used.get, reverse=True)[:MOST]:
            e, looking = self.entries.get(key), now - self.used[key] < LOOKING
            if e is None:
                if looking:
                    return key
            elif looking and self._due(key, e, now) or now - e.at > max(1200, 2 * pause(key[0])):
                return key
        return None

    async def run(self, start=((24, ""),)):
        """In the background: whoever opens a page next should find it ready. start: the windows to begin with."""
        for n, key in enumerate(start):
            self.used.setdefault(key, time.time() - n)
        while True:
            self.used = {k: t for k, t in self.used.items() if time.time() - t < 6 * 3600 or k == max(self.used, key=self.used.get)}
            key, rest = self._next(time.time()), 20
            if key:
                try:
                    e = await self._build(key)
                    rest = max(1, 3 * e.took) if self._next(time.time()) else 20         # this process never works more than a quarter of the time
                except (sqlite3.Error, OSError, ValueError) as error:
                    log.warning("the page could not be prepared: %s: %s", type(error).__name__, error)
                    rest = 60
            self.wake.clear()
            if any(k not in self.entries for k, t in self.used.items() if time.time() - t < 60):
                rest = min(rest, 0.5)               # somebody waits for it
            await asyncio.sleep(min(rest, 3))
            try:
                await asyncio.wait_for(self.wake.wait(), max(0.1, rest - 3))
            except TimeoutError:
                pass
