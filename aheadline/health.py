"""Is a source really working? Keeps the facts per feed, turns them into a state and a plain reason, and writes the report."""
import asyncio
import json
import logging
import os
import platform
import re
import shutil
import sqlite3
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from . import VERSION, fixes

log = logging.getLogger("health")
QUIET = {"investors", "telecom", "filings", "ownership", "wiki_views", "agenda", "cloud_status", "exploited", "ransomware", "listings", "emsc", "gdacs", "air_emergencies", "polymarket", "space_weather", "internet_outages"}     # no news is normal here
ORDER = ("failing", "never", "silent", "paused", "starting", "working", "off")
NAMES = {"failing": "Failing", "never": "Never worked", "silent": "Silent", "paused": "Paused", "starting": "Starting", "working": "Working", "off": "Off"}


@dataclass(slots=True)
class Part:
    """One feed, or a source as a whole (name '')."""
    first: float = 0.0          # when we first tried
    last_try: float = 0.0
    last_ok: float = 0.0        # last useful answer
    newest: float = 0.0         # date of the newest article or reading
    gap: float = 0.0            # usual time between two articles
    fails: int = 0              # in a row
    since: float = 0.0          # failing since
    error: str = ""


class Parts(dict):
    """{name: Part} of one source. Logs when something breaks or recovers, not every single time."""

    def __init__(self, source):
        super().__init__()
        self.source, self.burst, self.quiet = source, {}, False

    def _log(self, level, name, reason, text):
        """If 39 countries fail for the same reason, three lines are enough."""
        if self.quiet:                              # only a test
            return
        start, n = self.burst.get(reason, (0.0, 0))
        start, n = (start, n + 1) if time.time() - start < 600 else (time.time(), 1)
        self.burst[reason] = start, n
        if n <= 3:
            log.log(level, "%s: %s", label(self.source, name), text)
        elif n == 4:
            log.log(level, "%s: the same for more parts, see the System page", self.source)

    def of(self, name):
        if name not in self:
            self[name] = Part(first=time.time())
        return self[name]

    def ok(self, name="", newest=0.0, gap=0.0):
        p, now = self.of(name), time.time()
        if p.fails:
            self._log(logging.INFO, name, "again", f"answers again after {span(now - p.since)}")
        p.last_try = p.last_ok = now
        p.fails, p.error, p.since = 0, "", 0.0
        p.newest, p.gap = max(p.newest, min(newest or 0.0, now)), gap or p.gap

    def fail(self, name, error):
        p, now, error = self.of(name), time.time(), " ".join(str(error).split()).removeprefix("TunnelDown: ")[:300]
        if not p.fails:
            p.since = now
        if not p.fails or explain(p.error) != explain(error):
            self._log(logging.WARNING, name, explain(error), error if explain(error) == error else f"{explain(error)} ({error})")
        p.last_try, p.fails, p.error = now, p.fails + 1, error


class Problems(dict):
    """What sources use: problems[part] = error, problems.pop(part) when it works again."""

    def __init__(self, parts):
        super().__init__()
        self.parts = parts

    def __setitem__(self, name, error):
        super().__setitem__(name, error)
        self.parts.fail(name, error)

    def pop(self, name, default=None):
        self.parts.ok(name)
        return super().pop(name, default)


def label(source, part):
    return f"{part} ({source})" if part else source


def span(seconds):
    m = seconds / 60
    return f"{m:.0f} min" if m < 100 else f"{m / 60:.0f} h" if m < 2880 else f"{m / 1440:.0f} days"


def _code(error):
    return next((int(m) for m in re.findall(r"\b([45]\d\d)\b", error)), 0)


def explain(error):
    """What an error means and what helps, in one sentence."""
    e, code = re.sub(r"\bssl:\w+", "", error.lower()), _code(error)       # "ssl:default" is part of every failed connection
    if not e:
        return ""
    if error.startswith("Needs "):
        return error
    if "tollbit" in e or code == 402:
        return "The site wants money from automated readers. Better remove it"
    if code in (404, 410):
        return "This address no longer exists. Look for a new one"
    if code in (401, 403):
        return "The site refuses automated readers. That is their decision, so better remove it"
    if code == 429 or "too many" in e:
        return "Too many requests. It usually works again by itself"
    if code >= 500:
        return "The site itself has a problem. Usually temporary"
    if e in ("not found", "no data"):
        return "The service does not know this name. Check the spelling"
    if "name or service" in e or "getaddrinfo" in e or "dns" in e or "no address" in e:
        return "The site cannot be found. Either the address is wrong or the Pi has no internet"
    if "timeout" in e:
        return "The site did not answer in time. Usually temporary"
    if "certificate" in e or "ssl" in e:
        return "The secure connection failed. The site has a wrong certificate, or the clock of the Pi is wrong"
    if "not a readable feed" in e or "expecting value" in e or "jsondecode" in e or "no feed" in e:
        return "The address answers, but not with a feed. Look for a new one"
    if "redirect" in e:
        return "The site forwards in circles. Look for a new address"
    if "cannot connect" in e or "connection" in e or "disconnected" in e or "refused" in e:
        return "The connection broke. Usually temporary"
    if code >= 400:
        return "The site rejected the request"
    return "Something unexpected happened"


def state(part, news, stream, now, started):
    """(state, reason) of one part. news: articles are expected regularly. stream: something every few minutes."""
    if part is None or not part.last_try:
        return "starting", "Not tried yet"
    if part.fails:
        reason = explain(part.error)
        if part.error.startswith("Needs "):
            return "paused", part.error
        if "next try" in part.error and _code(part.error) not in (401, 402, 403, 404, 410, 451):       # a no stays a no, also while we do not ask
            return "paused", f"{reason}. Next try {part.error.rsplit('next try ', 1)[1]}" if "Waiting: " in part.error else part.error[:1].upper() + part.error[1:]
        if not part.last_ok:
            return ("never", reason) if part.fails > 1 or now - part.first > 600 else ("starting", "First try failed, trying again")
        return "failing", reason
    if stream and now - max(part.newest, started) > 900:
        return "silent", "Connected, but nothing has arrived for 15 minutes"
    if news and part.newest and now - part.newest > max(36 * 3600, 8 * part.gap):
        return "silent", f"Answers, but the newest article is {span(now - part.newest)} old. The site may have stopped this feed"
    if news and not part.newest:
        return "working", "Answers, but without dates or articles so far"
    return "working", ""


def overview(service):
    """Everything the page shows about sources, worst first."""
    radar, cfg, now, rows = service.radar, service.cfg, time.time(), []
    counts = radar.counts() if radar else {}
    for name, s in cfg["sources"].items():
        parts = radar.parts.get(name) if radar else None
        common = {"source": name, "type": s["type"], "kind": s["kind"]}
        stream = s["type"] in ("bluesky", "wikipedia")
        blank = {"last_ok": 0, "last_try": 0, "newest": 0, "since": 0, "error": "", "gap": 0}
        facts = lambda p: blank if p is None else {k: getattr(p, k) for k in blank}
        if s["type"] == "rss":
            for feed, f in s.get("feeds", {}).items():
                p, url = parts.get(feed) if parts else None, f["url"] if isinstance(f, dict) else f
                st, why = ("off", "") if not s["enabled"] else state(p, s["kind"] == "news", False, now, service.started)
                if st in ("working", "starting") and radar and (f.get("lang") if isinstance(f, dict) else None) and (wait := radar.translator.waiting(f["lang"])):
                    st, why = "paused", wait
                rows.append({**common, **facts(p), "part": feed, "url": url, "state": st, "why": why, "items": counts.get((name, feed), 0)})
            continue
        p = parts.get("") if parts else None
        st, why = ("off", "") if not s["enabled"] else state(p, False, stream, now, service.started)
        broken = [n for n, x in (parts or {}).items() if n and x.fails]
        if st == "working" and broken:
            total = sum(1 for n in parts if n)
            why = f"{len(broken)} of {total} parts without answer: {', '.join(broken[:8])}"
            if len(broken) >= max(3, 0.8 * total) or "Yahoo" in broken:
                st, why = "failing", explain(parts[broken[0]].error) + ". " + why
                if "next try" in parts[broken[0]].error:
                    st = "paused"
        if st == "working" and not why and s["type"] in QUIET and not counts.get((name, ""), 0):
            why = "Answers. Nothing to report at the moment"
        rows.append({**common, **facts(p), "part": "", "url": s.get("url", ""), "state": st, "why": why, "items": counts.get((name, ""), 0),
                     "error": (p.error if p else "") or "; ".join(f"{n}: {parts[n].error}" for n in broken[:3])})
    rows.sort(key=lambda r: (ORDER.index(r["state"]), r["source"], r["part"]))
    summary = {s: sum(r["state"] == s for r in rows) for s in ORDER}
    tried = [r for r in rows if r["last_try"]]
    offline = len(tried) > 5 and all(r["error"] and now - r["last_ok"] > 300 for r in tried)
    return {"now": now, "summary": summary, "bad": summary["failing"] + summary["never"], "offline": offline, "parts": rows}


# --- how fast it answers ------------------------------------------------------------------------------

class Speed:
    """How long answers take and how long the program is held up, so that "it feels slow" can be looked up."""

    def __init__(self):
        self.answers, self.held, self.made = deque(maxlen=600), deque(maxlen=900), {}

    def note(self, path, seconds):
        self.answers.append((re.sub(r"/\d+", "/…", path.removeprefix("/api/")), seconds))

    async def watch(self):
        """Every two seconds: does this program get its turn at once?"""
        while True:
            start = time.monotonic()
            await asyncio.sleep(2)
            self.held.append(max(0.0, time.monotonic() - start - 2))

    def summary(self):
        part = lambda rows, share: round(sorted(rows)[min(len(rows) - 1, int(len(rows) * share))] * 1000) if rows else None
        times = [t for _, t in self.answers]
        return {"n": len(times), "middle": part(times, 0.5), "slow": part(times, 0.95), "worst": [[p, round(t * 1000)] for p, t in sorted(self.answers, key=lambda x: -x[1])[:5]],
                "held": part(self.held, 0.99), "made": [{"window": w, "seconds": round(s, 1), "ts": ts} for w, (s, ts) in sorted(self.made.items(), key=lambda x: -x[1][1])[:4]]}

    def text(self):
        s = self.summary()
        return [f"SPEED  {s['n']} answers, middle {s['middle']} ms, 95% within {s['slow']} ms, the program was held up for at most {s['held']} ms (99%). Slowest: " + ", ".join(f"{p} {t} ms" for p, t in s["worst"]),
                "PICTURES  " + (", ".join(f"{x['window'].partition('|')[0]} h: {x['seconds']} s" for x in s["made"]) or "made in the main program")] if s["n"] else []


# --- the report -------------------------------------------------------------------------------------

def clean(text):
    """Take out what is nobody's business: mail addresses, network addresses, keys."""
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[mail]", text)
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[address]", text)
    text = re.sub(r"(?i)((?:key|token|secret|password|auth\w*|sig\w*)[=:\s]+)[^\s&\"']{6,}", r"\1[hidden]", text)
    return re.sub(r"\b(?:sk|pk|xai|gsk)-[\w-]{8,}", "[hidden]", text)


def recent_log(database, lines=150, only_problems=False, hours=168):
    path, out = Path(database).parent / "aheadline.log", []
    for f in sorted(path.parent.glob("aheadline.log*"), key=lambda f: f.stat().st_mtime):
        if time.time() - f.stat().st_mtime < hours * 3600:
            out += f.read_text(encoding="utf-8", errors="replace").splitlines()
    if only_problems:
        out = [x for x in out if re.search(r"  (?:WARNING|ERROR|CRITICAL) ", x) or x.startswith((" ", "Traceback"))]
    return out[-lines:]


def report(cfg, live=None, browser=""):
    """A text to send when something is wrong. Without mail address, keys, password, watchlist and stocks."""
    now, database = time.time(), cfg["database"]
    out = [f"Aheadline {VERSION}, report of {time.strftime('%Y-%m-%d %H:%M %Z')}", ""]
    try:
        out.append(f"{Path('/proc/device-tree/model').read_text().strip(chr(0))}, ")
    except OSError:
        out.append("")
    mem = {k: int(v.split()[0]) // 1024 for k, _, v in (x.partition(":") for x in Path("/proc/meminfo").read_text().splitlines()) if v.split()}
    disk = shutil.disk_usage(Path(database).resolve().parent)
    size = sum(f.stat().st_size for f in Path(database).parent.glob(Path(database).name + "*"))
    out[-1] += (f"{platform.system()} {platform.release()} {platform.machine()}, Python {platform.python_version()}, load {os.getloadavg()[1]:.2f}, "
                f"memory {mem.get('MemAvailable')} of {mem.get('MemTotal')} MB free, disk {disk.free // 10**9} of {disk.total // 10**9} GB free, database {size // 10**6} MB")
    if live:
        out.append(f"running for {span(now - live.started)}")
        h = overview(live)
        rows, summary = h["parts"], h["summary"]
        if h["offline"]:
            out.append("NOTHING answers: the Pi seems to be offline")
    else:
        rows, summary = _saved(cfg, now)
        out.append("the program does not answer, this is the last saved state")
    out += ["", "SOURCES  " + ", ".join(f"{n} {NAMES[s].lower()}" for s, n in summary.items() if n), ""]
    for r in rows:
        if r["state"] in ("working", "off") and not r["why"]:
            continue
        since = f", for {span(now - r['since'])}" if r["since"] else ""
        good = f"last answer {span(now - r['last_ok'])} ago" if r["last_ok"] else "no answer so far"
        out.append(f"{NAMES[r['state']].upper():<13} {label(r['source'], r['part'])}{since}, {good}: {r['why']}")
        if r["error"] and r["error"] != r["why"]:
            out.append(f"{'':<14}{r['error']}")
        if r["state"] not in ("working", "starting") and r["url"]:
            out.append(f"{'':<14}{r['url']}")
    if live:
        q, t = live.manners.summary(15), live.tunnel
        out += ["", *live.speed.text(), *([f"BROWSER  {browser}"] if browser else []), f"REQUESTS today  {q['requests']} to {q['sites']} sites, {q['refused']} refused. Most: " + ", ".join(f"{x['site']} {x['asked']}" for x in q["most"]),
                f"TUNNEL  {t.state if cfg['wireguard']['enabled'] else 'not used'}" + (f", {t.text}" if cfg["wireguard"]["enabled"] and t.text else "")]
    out += ["", *_checked(database)]
    works = [label(r["source"], r["part"]) + (f" {r['items']}" if r["items"] else "") for r in rows if r["state"] == "working"]
    out += ["", f"WORKING ({len(works)}, articles in 24 h): " + ", ".join(works), "",
            f"SETTINGS  version {cfg.get('version')}, language model {'on, ' + cfg['llm']['provider'] + ' ' + cfg['llm']['model'] if cfg['llm']['enabled'] else 'off'}, "
            f"translation {', '.join(cfg['translate']['languages']) or 'off'}, archive {cfg['archive_days'] or 'unlimited'} days", "",
            "PROBLEMS OF THE LAST 7 DAYS", *(recent_log(database, 200, True) or ["none"]), "", "LAST LINES OF THE LOG", *recent_log(database, 80)]
    text = "\n".join(out)
    mine = {*cfg["stocks"]["follow"], *(t for v in cfg["views"].values() for t in v["stocks"])}
    for t in sorted(mine, key=len, reverse=True):
        text = re.sub(r"(?<![\w.^=-])" + re.escape(t) + r"(?![\w=-])", "[stock]", text) if len(t) > 1 else text
    if cfg["alerts"]["url"]:
        text = text.replace(cfg["alerts"]["url"], "[phone]").replace(cfg["alerts"]["url"].rstrip("/").rsplit("/", 1)[-1], "[phone]")
    server = live.tunnel.load().get("endpoint", "").rpartition(":")[0] if live else ""
    return clean(text.replace(server, "[server]") if len(server) > 3 else text) + "\n"


def _checked(database):
    """How often Aheadline was right when you looked, and what you corrected. That shows which rules need work."""
    try:
        db = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=10)
        try:
            a, wrong = fixes.accuracy(db), fixes.last(db)
        finally:
            db.close()
    except sqlite3.Error:
        return []
    out = [f"CHECKED BY HAND  {a['n']} stories by chance: " + ", ".join(f"{p['name'].lower()} {p['right']} of {p['n']}" for p in a["parts"].values())] if a["n"] else ["CHECKED BY HAND  nothing yet"]
    return out + [f"{'':<14}{x['title'][:110]}: was {json.dumps(x['was'], ensure_ascii=False)}, corrected to {json.dumps(x['now'], ensure_ascii=False)}" for x in wrong]


def _saved(cfg, now):
    rows = []
    try:
        db = sqlite3.connect(f"file:{cfg['database']}?mode=ro", uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        for r in db.execute("SELECT * FROM feed_health"):
            s = cfg["sources"].get(r["source"])
            if s and s["enabled"] and (r["part"] or s["type"] != "rss"):
                p = Part(r["first"], r["last_try"], r["last_ok"], r["newest"], r["gap"], r["fails"], r["since"], r["error"])
                st, why = state(p, s["kind"] == "news", False, now, 0)
                rows.append({**dict(r), "state": st, "why": why, "items": 0, "url": ""})
        db.close()
    except sqlite3.Error:
        pass
    rows.sort(key=lambda r: (ORDER.index(r["state"]), r["source"], r["part"]))
    return rows, {s: sum(r["state"] == s for r in rows) for s in ORDER}
