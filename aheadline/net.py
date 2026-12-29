"""How Aheadline behaves towards the sites it reads: one name, few requests, and it waits when it is asked to.

Every request of a source goes through a Line. The Line picks the way (directly, or through your WireGuard tunnel)
and the Manners decide whether it is polite to ask at all right now. That protects your address better than any
proxy: sites block those who ask too often or ignore a no.
"""
import asyncio
import ipaddress
import random
import time
from contextlib import asynccontextmanager
from email.utils import parsedate_to_datetime

import aiohttp
from yarl import URL

AT_ONCE, GAP = 3, 0.4       # requests to one site: at the same time, and seconds between two starts
SLOW = {"opendata.adsb.fi": (1, 1.4), "api.open-meteo.com": (1, 2), "archive-api.open-meteo.com": (1, 5), "verkehr.autobahn.de": (2, 0.8)}      # what these services ask for
NO = {401, 402, 403, 404, 410, 451}


class Waiting(aiohttp.ClientResponseError):
    """Not asked at all, because the site said no or "too much" a short while ago. Looks like that first answer."""

    def __str__(self):
        return f"{super().__str__()}, next try {self.when}"

    @classmethod
    def after(cls, info, status, message, until):
        e = cls(info, (), status=status, message=message)
        e.when = time.strftime("%H:%M" if until - time.time() < 20 * 3600 else "%d.%m. %H:%M", time.localtime(until))
        return e


class TunnelDown(aiohttp.ClientConnectionError):
    pass


class Site:
    def __init__(self, host=""):
        at_once, self.gap = SLOW.get(host, (AT_ONCE, GAP))
        self.slots, self.next, self.no = asyncio.Semaphore(at_once), 0.0, None      # no: (until, how often, info, status, message)
        self.day, self.asked, self.refused = 0, 0, 0


def is_local(host):
    if not host or host == "localhost" or host.endswith((".local", ".localhost", ".lan", ".home", ".internal")) or "." not in host and ":" not in host:
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return False


def retry_after(value, now):
    """Seconds from a Retry-After header, which holds a number or a date. None if there is none."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - now)
        except (ValueError, TypeError):
            return None


class Manners:
    """What we know about each site. Lives as long as the program, also when settings change."""

    def __init__(self):
        self.sites, self.pages = {}, {}         # host: Site, address: (until, how often, info, status, message)

    def site(self, host):
        s, today = self.sites.get(host) or self.sites.setdefault(host, Site(host)), int((time.time() - time.timezone) // 86400)
        if s.day != today:
            s.day, s.asked, s.refused = today, 0, 0
        return s

    def forget(self, address=None):
        """Ask again at once: after "Reconnect", a new key, or a test by hand."""
        host = URL(address).host if address else None
        for h, s in self.sites.items():
            if host in (None, h):
                s.no = None
        self.pages = {a: x for a, x in self.pages.items() if host and URL(a).host != host}

    @asynccontextmanager
    async def turn(self, url, patient=False):
        """Wait for our turn at this site, or raise Waiting. patient: rather wait up to five minutes than give up."""
        url, now = URL(url), time.time()
        site = self.site(url.host or "")
        while patient and site.no and 0 < site.no[0] - now <= 300:
            await asyncio.sleep(site.no[0] - now + random.uniform(0.1, 2))
            now = time.time()
        for no in (site.no, self.pages.get(str(url))):
            if no and now < no[0]:
                raise Waiting.after(*no[2:], no[0])
        async with site.slots:
            if not is_local(url.host):
                start = max(time.monotonic(), site.next)
                site.next = start + site.gap
                await asyncio.sleep(start - time.monotonic())
            site.asked += 1
            yield

    def note(self, url, r):
        """Remember what the site answered."""
        site, page, now, status = self.site(URL(url).host or ""), str(URL(url)), time.time(), r.status
        if status < 400:
            site.no = None if not site.no or now > site.no[0] else site.no
            self.pages.pop(page, None)
            return
        wish = retry_after(r.headers.get("Retry-After"), now)
        if (status == 429 or status == 503 and wish is not None) and not is_local(URL(url).host):         # the whole site wants a pause
            n = site.no[1] + 1 if site.no and now - site.no[0] < 6 * 3600 else 0
            pause = min(86400, max(wish or 0, 120 * 2 ** min(n, 8)))
            site.no, site.refused = (now + pause, n, r.request_info, status, r.reason or ""), site.refused + 1
        else:
            old = self.pages.get(page)
            n = old[1] + 1 if old else 0
            # A no is a no. We ask again now and then, in case it was a mistake: after 1, 3, 9 and then every 24 hours.
            # What is missing may only be late, so we look again soon, but not forever. Problems of the site pass by themselves.
            pause = (60, 300, 3600, 21600, 86400)[min(n, 4)] if status in (404, 410) else min(24 * 3600, 3600 * 3 ** min(n, 3)) if status in NO else min(3600, 30 * 2 ** min(n, 7))
            site.refused += status in NO
            self.pages[page] = now + pause * random.uniform(0.95, 1.05), n, r.request_info, status, r.reason or ""
            if len(self.pages) > 3000:
                self.pages = {a: x for a, x in self.pages.items() if x[0] > now}

    def summary(self, most=8):
        """What we asked for since midnight."""
        rows = [(h, s) for h in list(self.sites) if not is_local(h) and (s := self.site(h)).asked]
        rows.sort(key=lambda x: -x[1].asked)
        return {"requests": sum(s.asked for _, s in rows), "sites": len(rows), "refused": sum(s.refused for _, s in rows),
                "most": [{"site": h, "asked": s.asked, "refused": s.refused} for h, s in rows[:most]]}


class Net:
    """All connections of the sources."""

    def __init__(self, session, manners=None, tunnel=None, direct=(), when_down="pause", force=None):
        self.session, self.manners, self.tunnel = session, manners or Manners(), tunnel
        self.direct, self.when_down, self.force = {d.lower() for d in direct}, when_down, force      # force: "tunnel" or "home", for tests

    def line(self, source=""):
        return Line(self, source)

    async def way(self, source, url):
        """Extra arguments for aiohttp that lead through the tunnel, or nothing."""
        host = (URL(url).host or "").lower()
        if not self.tunnel or self.force == "home" or is_local(host):
            return {}
        if self.force != "tunnel" and (source.lower() in self.direct or any(host == d or host.endswith("." + d) for d in self.direct if "." in d)):
            return {}
        if await self.tunnel.ready():
            return self.tunnel.proxy
        if self.when_down == "direct" and self.force != "tunnel":
            return {}
        raise TunnelDown("Needs the WireGuard tunnel, which is not connected. It goes on by itself as soon as the tunnel is back")


class Line:
    """What a source gets as its `session`: the same get() and ws_connect() as aiohttp."""

    def __init__(self, net, source):
        self.net, self.source = net, source

    @asynccontextmanager
    async def get(self, url, patient=False, **kw):
        way = await self.net.way(self.source, url)
        asked = URL(url).update_query(kw["params"]) if kw.get("params") else url
        async with self.net.manners.turn(asked, patient), self.net.session.get(url, **kw, **way) as r:
            self.net.manners.note(asked, r)
            yield r

    @asynccontextmanager
    async def ws_connect(self, url, **kw):
        way = await self.net.way(self.source, url)
        async with self.net.manners.turn(url):
            ws = await self.net.session.ws_connect(url, **kw, **way)
        async with ws:
            yield ws
