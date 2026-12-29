"""The web page: dashboard, settings and system status, protected by a password.

Meant for your home network. It speaks plain HTTP, so do not expose the port to the internet.
"""
import asyncio
import gzip
import hashlib
import json
import logging
import os
import platform
import re
import secrets
import shutil
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

import aiohttp
from aiohttp import web
from yarl import URL

from . import ahead, analyse, app, cables, cases, config, converge, coverage, cyber, digest, door, energy, events, facts, fixes, fresh, graph, hands, health, impact, incidents, interest, investors, licences, llm, meaning, momentum, noise, notify, outage, owners, plants, planes, ready, record, seas, stories, supply, translate, tunnel, views, vitals, whatif
from .discover import find
from .net import Manners
from .config import ConfigError
from . import keep as keep_
from .sources import available

STATIC = Path(__file__).parent / "static"
OPEN = {"/api/login", "/api/hello"}
GUESTS, FEEDBACK = web.AppKey("guests", door.Guests), web.AppKey("feedback", door.Feedback)
SAFE = {"/api/logout", "/api/feedback", "/api/oops"}                       # the only things that guests may send
log = logging.getLogger("web")


# --- requests ---------------------------------------------------------------------------------------

@web.middleware
async def guard(request, handler):
    start = time.monotonic()
    try:
        return await _guarded(request, handler)
    finally:
        if request.path.startswith("/api/") and request.path not in ("/api/login", "/api/password", "/api/test") and "X-Quiet" not in request.headers:      # those are slow on purpose, or ask somebody else
            request.app[SERVICE].speed.note(request.path, time.monotonic() - start)


async def _guarded(request, handler):
    service = request.app[SERVICE]
    path = request.path
    if path.startswith("/api/") and (request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")
                                     or request.method == "POST" and request.headers.get("X-Aheadline") != "1"):
        return web.json_response({"error": "This request did not come from the page."}, status=403, headers=door.HEADERS)
    public = service.cfg["web"]["public"]
    if public and request.host.partition(":")[0].lower() not in (public, "127.0.0.1", "localhost"):
        return web.json_response({"error": "This name does not lead here."}, status=421, headers=door.HEADERS)
    if path.startswith("/api/") and path not in OPEN:
        if not request.app[SESSIONS].ok(_token(request)) or (number := request.app[SESSIONS].guest(_token(request))) and not request.app[GUESTS].valid(number):
            return web.json_response({"error": "Please sign in."}, status=401, headers=door.HEADERS)
        if number and (not door.GUEST.fullmatch(path) or request.method != "GET" and path not in SAFE):
            return web.json_response({"error": "Guests can look at everything here, but not change anything."}, status=403, headers=door.HEADERS)
    try:
        response = await handler(request)
    except web.HTTPException as e:
        response = e
    except (ConfigError, ValueError, llm.LLMError) as e:
        response = web.json_response({"error": str(e.args[0] if e.args else e)}, status=400)
    except Exception:
        log.exception("%s failed", path)
        response = web.json_response({"error": "Something went wrong. The System page shows the log."}, status=500)
    response.headers.update({**door.HEADERS, "X-Aheadline-Version": health.VERSION})
    if public:
        response.headers.update({"Strict-Transport-Security": "max-age=31536000", "X-Robots-Tag": "noindex, nofollow"})
    if isinstance(response, web.HTTPException):
        raise response
    return response


async def body(request):
    try:
        data = await request.json()
    except json.JSONDecodeError:
        raise ConfigError("the request was not readable") from None
    if not isinstance(data, dict):
        raise ConfigError("the request was not readable")
    return data


def reply(data):
    r = web.json_response(text=json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    r.headers["Cache-Control"] = "no-store"
    r.enable_compression()
    return r


# --- pages from the desk ----------------------------------------------------------------------------

def _note(request, **hints):
    """A hint that goes with the answer to the main program: what it should do because somebody looks at this page."""
    request["notes"] = {**request.get("notes", {}), **hints}


def shown(wrap):
    """The pages that are calculated from the data and change nothing. They are made in the process that calculates, see desk.py."""
    pages = {"/api/overview": overview, "/api/story/{id:\\d+}": story, "/api/vitals": vital_signs, "/api/ships": live_ships, "/api/ahead": next_day, "/api/investors": money_people, "/api/plants": own_places, "/api/plants/{id:region:[a-z0-9-]+}": own_places, "/api/supply": supply_chains, "/api/supply/{thing:\\w+}": supply_now,
             "/api/whatif": what_if, "/api/money": money, "/api/coverage": world_coverage, "/api/companies": companies, "/api/web": web_around, "/api/web/hidden": web_hidden, "/api/web/path": web_path, "/api/web/find": web_find,
             "/api/energy": energy_overview, "/api/energy/{series:\\w+}/{country:\\w\\w}": energy_history, "/api/check": draw_story, "/api/accuracy": accuracy, "/api/record": track_record, "/api/briefings": briefings}
    return [web.get(path, wrap(handler)) for path, handler in pages.items()]


def _from_desk(handler):
    """How the main program answers for such a page: from the shelf. Without the desk, it calculates by itself."""
    async def go(request):
        service, desk = request.app[SERVICE], request.app[SERVICE].desk
        if not desk or desk.broken:
            request["guest"] = bool(_guest(request))
            response = await handler(request)
            notes, old, coming = request.get("notes", {}), False, False
        else:
            asked = [p for p in request.query_string.split("&") if p and p.partition("=")[0] != "guest"] + (["guest=1"] if request.path.startswith("/api/web") and _guest(request) else [])
            path, quiet = request.path + ("?" + "&".join(sorted(asked)) if asked else ""), "X-Quiet" in request.headers
            try:
                if request.path == "/api/check":    # a story by chance is a different one every time
                    answer, old, coming = await desk.ask(path), False, False
                    at = answer.notes.get("at")
                else:
                    answer, at, old, coming = await desk.shelf.get(path, quiet)
            except (aiohttp.ClientError, TimeoutError, OSError):
                raise ConfigError("The pages are just being prepared. Please try again in a moment.") from None
            notes, coming = {**answer.notes, "at": at}, coming or desk.building is not None and desk.building == answer.notes.get("window")
            small = "gzip" in request.headers.get("Accept-Encoding", "")
            if answer.status == 200 and answer.mark and request.headers.get("If-None-Match") == answer.mark:
                response = web.Response(status=304, headers={"ETag": answer.mark})
            elif answer.status != 200 or small:
                response = web.Response(status=answer.status, body=answer.body, content_type=answer.kind, headers={"ETag": answer.mark, "Content-Encoding": "gzip"} if answer.mark else {})
            else:
                response = web.Response(body=await asyncio.to_thread(gzip.decompress, answer.body), content_type=answer.kind, headers={"ETag": answer.mark})
        if response.status in (200, 304):
            response.headers["X-State"] = json.dumps(_state(request, notes, old, coming))
        response.headers["Cache-Control"] = "no-store"
        return response
    return go


def _state(request, notes, old, coming):
    """What belongs to a page but is only known here and now: is a newer one coming, does the model write, does everything work?"""
    service, path, number = request.app[SERVICE], request.path, _guest(request)
    c, out, radar = service.cfg["llm"], {"at": notes.get("at"), **({"saved": notes.get("at")} if old else {}), **({"coming": True} if coming or notes.get("coming") else {})}, service.radar
    quiet = "X-Quiet" in request.headers
    if radar and notes.get("look") and not quiet:
        radar.look_at(notes["look"])
    if path == "/api/overview":
        on, writing = c["enabled"] and bool(c["model"]), False
        if on and not number and not quiet:         # what guests look at must not cost you anything
            service.assistant.seen[notes.get("view", "")] = time.time()             # the model writes only for views that somebody looks at
            if notes.get("wish") == "situation":
                writing = service.assistant.hurry(notes.get("view", ""))
        return out | {"writing": writing, "ai": on, "learning": _learning(service), "trouble": _overall(service)["bad"] + (service.tunnel.state in ("down", "error")), "views": list(service.cfg["views"])}
    if path == "/api/ahead" and notes.get("wish") == "ahead" and not number and not quiet:
        service.assistant.look_ahead(service)
    if path == "/api/vitals":
        out["sources"] = [{"name": p["source"], "type": p["type"], "on": p["state"] != "off", "state": p["state"], "why": p["why"][:160]} for p in _overall(service)["parts"] if p["type"] in VITAL and not p["part"]]
    if path == "/api/energy":
        out["sources"] = {n: {"state": h["state"], "error": h["error"][:160]} for n, h in (radar.health if radar else {}).items() if service.cfg["sources"].get(n, {}).get("type") in ("power_prices", "home_energy", "fuel_prices", "fred")}
    if path == "/api/briefings":
        out["error"] = service.assistant.error
    return out


def _overall(service):
    """The state of all sources, looked up again after some seconds."""
    return _shared("health", (id(service), id(service.radar), id(service.cfg)), lambda: health.overview(service), 5)


async def _inner(request, path):
    """The content of another page, for the main program itself."""
    service = request.app[SERVICE]
    if service.desk and not service.desk.broken:
        answer = await service.desk.ask(path, quiet=True)
        return json.loads(await asyncio.to_thread(gzip.decompress, answer.body) if answer.mark else answer.body)
    url = URL(path, encoded=True)
    return json.loads((await {"/api/web": web_around, "/api/web/hidden": web_hidden, "/api/plants": own_places}[url.path](_Inside(request.app, url.query))).body)


class _Inside(dict):
    """A question that the main program asks itself."""

    def __init__(self, app, query):
        super().__init__()
        self.app, self.query, self.headers = app, query, {"X-Quiet": "1"}


async def _renewed(request, settings=False):
    """Something was corrected or set differently: what was calculated before is wrong."""
    service = request.app[SERVICE]
    SHARED.clear()
    request.app[READY].clear()
    if service.desk and not service.desk.broken:
        await service.desk.renew(settings)


# --- sign in ----------------------------------------------------------------------------------------

def _in_public(request):
    return bool(request.app[SERVICE].cfg["web"]["public"])


def _cookie(request):
    """With a real certificate in front, the browser itself makes sure that this cookie never leaves this host and never goes unencrypted."""
    return "__Host-session" if _in_public(request) else "session"


def _token(request):
    return request.cookies.get(_cookie(request))


def _address(request):
    """Who is asking. Behind the proxy on this computer, the last address that it noted; what a stranger claims before that does not count."""
    if _in_public(request) and request.remote in ("127.0.0.1", "::1"):
        return request.headers.get("X-Forwarded-For", "").rpartition(",")[2].strip()[:45] or request.remote
    return request.remote


def _guest(request):
    return request.app[SESSIONS].guest(_token(request))


async def hello(request):
    """Is a password set, and are you signed in? The only thing that is told to strangers, besides an imprint."""
    c, sessions_, token = request.app[SERVICE].cfg, request.app[SESSIONS], _token(request)
    number = sessions_.guest(token)
    return reply({"password_set": bool(door.stored(c["database"])), "signed_in": sessions_.ok(token) and (not number or request.app[GUESTS].valid(number)), "imprint": c["web"]["imprint"], "privacy": c["web"]["privacy"]})


def _give_session(request, response, guest=None):
    until = request.app[GUESTS].all[guest]["until"] - time.time() if guest else door.LONGEST
    response.set_cookie(_cookie(request), request.app[SESSIONS].open(request.headers.get("User-Agent", ""), guest), max_age=int(min(until, door.LONGEST)), httponly=True, samesite="Strict", secure=request.secure or _in_public(request), path="/")
    return response


async def login(request):
    """Sign in with the password or an invitation. Answers with a session cookie."""
    doorman, ip, database = request.app[DOORMAN], _address(request), request.app[SERVICE].cfg["database"]
    password = str((await body(request)).get("password", ""))[:200]
    if not door.stored(database):
        raise ConfigError("No password is set yet. Run this on the Pi: .venv/bin/python -m aheadline password")
    async with doorman.one:                         # one after the other, so that many attempts at once cannot slip through
        if wait := doorman.wait(ip):
            return web.json_response({"error": f"Too many attempts. Try again in {wait} seconds."}, status=429)
        doorman.note(ip)
        guest = request.app[GUESTS].check(password) if door.CODE.fullmatch(password) else None
        fits = bool(guest) or await asyncio.to_thread(door.right, database, password)
    if not fits:
        log.warning("wrong password from %s", ip)
        return web.json_response({"error": "That password is not right."}, status=401)
    doorman.welcome(ip)
    log.info("%s signed in%s", "a guest" if guest else "you", "" if _in_public(request) else f" from {ip}")
    request.app[SESSIONS].end(_token(request))      # a new session for every sign-in
    return _give_session(request, reply({"ok": True}), guest)


async def logout(request):
    """End this session."""
    request.app[SESSIONS].end(_token(request))
    response = reply({"ok": True})
    response.headers["Clear-Site-Data"] = '"cache"'
    response.del_cookie(_cookie(request), path="/", secure=_in_public(request))
    return response


async def change_password(request):
    """Set a new password. All other sessions end."""
    data, database, doorman = await body(request), request.app[SERVICE].cfg["database"], request.app[DOORMAN]
    async with doorman.one:
        if wait := doorman.wait(_address(request)):
            raise ConfigError(f"Too many attempts. Try again in {wait} seconds.")
        doorman.note(_address(request))
        if not await asyncio.to_thread(door.right, database, str(data.get("old", ""))[:200]):
            raise ConfigError("The current password is not right.")
        doorman.welcome(_address(request))
        await asyncio.to_thread(door.set_password, database, str(data.get("new", ""))[:200])
    request.app[SESSIONS].all.clear()               # signs out every other browser
    return _give_session(request, reply({"ok": True}))


async def sessions(request):
    """Where you are signed in."""
    service = request.app[SERVICE]
    return reply({"sessions": request.app[SESSIONS].list(_token(request)), "secure": request.secure, "https": service.cfg["web"]["https"], "mark": service.mark})


async def guests(request):
    """The invitations, what guests wrote, and what sharing the page means for the sources."""
    c = request.app[SERVICE].cfg
    return reply({"guests": request.app[GUESTS].list(), "feedback": request.app[FEEDBACK].list(), "public": c["web"]["public"], "shared": c["web"]["shared"], "imprint": c["web"]["imprint"], "privacy": c["web"]["privacy"],
                  "private": sorted(n for n, s in c["sources"].items() if (s["enabled"] or s.get("paused")) and licences.private(s["type"]))})


async def guests_change(request):
    """Make or remove an invitation. The code is shown once."""
    data, all_ = await body(request), request.app[GUESTS]
    if data.get("op") == "invite":
        days = data.get("days")
        return reply({"code": all_.invite(str(data.get("name", "")), days if isinstance(days, int) else 0)})
    number = str(data.get("id", ""))
    all_.remove(number)
    request.app[SESSIONS].end_guest(number)
    return reply({"ok": True})


async def feedback(request):
    """A few words of a guest to the owner."""
    data, number = await body(request), _guest(request)
    request.app[FEEDBACK].add(request.app[GUESTS].all[number]["name"] if number else "you", str(data.get("text", "")), str(data.get("page", "")))
    return reply({"ok": True})


async def about(request):
    """Owner, licence, sources and software, with what each may be used for."""
    return reply(licences.table(request.app[SERVICE].cfg))


async def end_session(request):
    """Sign out one device, or all others."""
    which = (await body(request)).get("id")
    request.app[SESSIONS].end_other(_token(request), str(which) if which else None)
    return reply({"ok": True})


# --- dashboard --------------------------------------------------------------------------------------

def _read(database):
    db = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=20)
    db.row_factory = sqlite3.Row
    return db


async def meta(request):
    """What the page needs at the start: views, names, versions, which parts are switched on."""
    number = _guest(request)
    return reply({
        "views": [] if number else list(request.app[SERVICE].cfg["views"]), "guest": {"name": request.app[GUESTS].all[number]["name"], "until": request.app[GUESTS].all[number]["until"]} if number else None, "imprint": request.app[SERVICE].cfg["web"]["imprint"], "privacy": request.app[SERVICE].cfg["web"]["privacy"],
        "countries": {cc: {"n": c["n"], "lat": c["lat"], "lon": c["lon"], "r": c["r"]} for cc, c in analyse.countries().items()},
        "regions": analyse.REGIONS, "topics": {t: v[0] for t, v in analyse.TOPICS.items()} | {"other": "Other"},
        "names": {t: c["n"] for t, c in analyse.companies().items()}, "groups": analyse.GROUPS, "facts": facts.public(), "ai": not number and request.app[SERVICE].cfg["llm"]["enabled"] and bool(request.app[SERVICE].cfg["llm"]["model"]), "deep": request.app[SERVICE].cfg["llm"]["stories"], "plants": 0 if number else await asyncio.to_thread(plants.count, request.app[SERVICE].cfg["database"])})


def _story_of(terms, used):
    """Which story is this signal about? Two shared words, or one that hardly any story uses."""
    text = " ".join(w.title() for t in terms for w in t.split())
    votes, rare = defaultdict(int), set()
    for w in stories.tokens(text, "", analyse.locate(text)):
        for i in used.get(w, ()):
            votes[i] += 1
            if len(used[w]) <= 2 and not w.startswith("@"):
                rare.add(i)
    best = max(votes, key=votes.get, default=None)
    return best if best and (votes[best] >= 2 or best in rare) else None


def _ai(db, i=None):
    """What a language model wrote about stories. i: about this one only."""
    return {n: json.loads(data) for n, data in (db.execute("SELECT id, data FROM story_ai") if i is None else db.execute("SELECT id, data FROM story_ai WHERE id=?", (i,)))}


SHARED = {}                                         # what every single story needs, kept for a minute: {name: (until, for what, value)}


def _shared(name, of, make, seconds=60):
    """The result of make(), made again after a minute. Prices, readings and ships do not change between two clicks."""
    have = SHARED.get(name)
    if not have or have[0] < time.monotonic() or have[1] != of:
        SHARED[name] = have = time.monotonic() + seconds, of, make()
    return have[2]


def _vehicles(db, found, now, emergencies=()):
    """Ships and planes of these stories. Without a position they have no place on the map: where the story happens is not where the ship is."""
    first = {}
    for s in found:
        for key, name in s["vehicles"].items():
            first.setdefault(key, (s, name))
    for e in emergencies:                           # planes in distress are shown without any story too, usually long before there is one
        first.setdefault(e["id"], (None, incidents.words(e)))
    out = []
    for key, (s, name) in list(first.items())[:80]:
        kind = key.split("|")[0]
        row = db.execute("SELECT info FROM vehicles WHERE id=?", (key,)).fetchone()
        track = db.execute("SELECT ts, lat, lon FROM tracks WHERE vehicle=? AND ts>=? ORDER BY ts DESC LIMIT 200", (key, now - 3 * 86400)).fetchall()
        info, gap = json.loads(row["info"]) if row else {}, 2 * 3600 if kind == "plane" else 12 * 3600        # a longer gap means another flight or trip
        if e := info.get("emergency"):              # the flight that sent the code, not the one with the same number the day after
            end = (info.get("landed") or {}).get("ts") or e["since"] + 9 * 3600
            track = [p for p in track if e["since"] - 60 <= p[0] <= end + 600] or track
        trip = [tuple(p) for n, p in enumerate(track) if all(track[i][0] - track[i + 1][0] <= gap for i in range(n))]
        live = bool(trip) and now - trip[0][0] <= (900 if e else gap) and not info.get("landed")
        there = live or bool(trip and e)            # where an emergency ended stays on the map
        out.append({"id": key, "kind": kind, "name": name, "story": s["id"] if s else None, "title": s["title"] if s else "", "group": s["group"] if s else "", "live": live, "guess": bool(s and s.get("plane") == key),
                    "ts": trip[0][0] if there else None, "lat": trip[0][1] if there else None, "lon": trip[0][2] if there else None,
                    "track": [[lat, lon] for _, lat, lon in reversed(trip)] if there else [], "near": seas.find(" ".join([s["raw"]["title"], *(p[1] for p in s["raw"].get("past", []))])) if s and kind == "ship" and not there else None,
                    "looked": bool(row), "info": info})
    return out


def _planes(found, emergencies):
    """Give stories the plane we followed, if their headlines fit it."""
    names = {e["id"]: incidents.words(e) for e in emergencies}
    pairs = incidents.connect(found, emergencies)
    for s in found:
        if s["id"] in pairs:
            s["plane"] = pairs[s["id"]]
            s["vehicles"] = {**s["vehicles"], s["plane"]: names[s["plane"]]}


def _known_urls(db, urls):
    """{address: story} for articles that we have ourselves."""
    out, urls = {}, list(urls)
    for n in range(0, len(urls), 400):
        part = urls[n:n + 400]
        out.update(tuple(r) for r in db.execute(f"SELECT url, story FROM items WHERE story IS NOT NULL AND url IN ({','.join('?' * len(part))})", part))
    return out


def _public(s):
    """Without the parts that are only needed for calculating."""
    for k in ("raw", "ai", "words", "roots"):
        s.pop(k, None)
    return s


def supply_field(cfg, view=""):
    """The products that your views are about, such as clothes. Chains that end there are shown first."""
    chosen = [cfg["views"][view]] if view in cfg["views"] else cfg["views"].values()
    text = " , ".join(w for v in chosen for w in v.get("words", ()))
    return tuple(i for i in supply.named(text) if supply.things()[i]["k"] == "product") + (("clothes",) if "fashion" in text else ())


def _overview(database, cfg, stocks, hours, learning, view="", keep=None):
    """keep: a dict that receives the full stories, for the web of connections and the track record."""
    names = stocks.names if stocks else {}
    chosen = views.View(view, cfg["views"][view]) if view in cfg["views"] else None
    if chosen:
        cfg = {**cfg, "topics": {**cfg["topics"], **chosen.view["topics"]}}
    now, db = time.time(), _read(database)
    try:
        rows = db.execute("SELECT * FROM stories WHERE last>=? ORDER BY reach DESC LIMIT 2000", (now - hours * 3600,)).fetchall()
        alerts = db.execute("SELECT * FROM alerts WHERE ts>=? ORDER BY ts DESC LIMIT 200", (now - hours * 3600,)).fetchall()
        articles = db.execute("SELECT COALESCE(SUM(n),0) FROM volume WHERE hour>=? AND source IN (SELECT source FROM health "
                              "WHERE kind='news')", (int((now - hours * 3600) // 3600),)).fetchone()[0]
        ai, fixed = _ai(db), fixes.load(db)
        found = sorted((stories.summarise(r, now, cfg, ai.get(r["id"]), fixed.get(r["id"]), hours) for r in rows), key=lambda s: -s["score"])
        gauges, power, distress = vitals.load(db, now), vitals.forces(db, now), incidents.load(db, now)
        _planes(found[:500], distress)
        vehicles = _vehicles(db, found, now, distress)
        signs = impact.Context(db, stocks.effects if stocks else {}, names, now)
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='notes'").fetchone():
            db.execute("CREATE TEMP TABLE notes(source, key, first, ts, data)")         # right after an update, before the program has opened its database
        wanted = interest.load(db, now - min(72, max(24, hours)) * 3600)
        often = interest.habits(db, now)
        flows, before = momentum.flow(db, now), momentum.past(db, now, 48)
        holdings, filed = owners.web(db, names), owners.filings(db, now)
        own, measured = plants.load(db, names), plants.readings(db, now)
        have = ahead.known(db, now)
        urls = _known_urls(db, {r["url"] for r in wanted if r.get("url")})
        board, nets = cyber.board(db, now, cfg["stocks"]["follow"]), outage.load(db, now)
        note = digest.load_note(db, "ai_situation", view) if cfg["llm"]["enabled"] and cfg["llm"]["situation"] else None
        said = digest.load_note(db, "ai_signs", "") if cfg["llm"]["enabled"] else None
        outlook = digest.load_note(db, "ai_ahead", "") if cfg["llm"]["enabled"] else None
        outlook = outlook if outlook and now - outlook["ts"] < 8 * 3600 else None
        said = said if said and now - said["ts"] < 12 * 3600 else None
    finally:
        db.close()

    by_country, per_country, shown = {}, defaultdict(int), []
    for i, s in enumerate(found):
        cc = s["country"]
        if cc and s["group"] != "other":
            c = by_country.setdefault(cc, {"stories": 0, "articles": 0, "loose": {}})
            c["stories"] += 1
            c["articles"] += s["articles"]
            if s["lat"] is None:                    # somewhere in this country
                c["loose"][s["group"]] = c["loose"].get(s["group"], 0) + 1
        per_country[cc] += 1
        if i < 250 or per_country[cc] <= 5:     # the most important, plus something from everywhere
            shown.append(s)

    signals, used = [], defaultdict(set)
    for s in shown:
        for w in s["words"]:
            used[w].add(s["id"])
    for a in alerts:
        signals.append({"id": a["id"], "ts": a["ts"], "topic": a["topic"], "status": a["status"], "kinds": json.loads(a["kinds"]),
                        "score": a["score"], "outlets": json.loads(a["outlets"]), "news_ts": a["news_ts"], "story": _story_of(json.loads(a["terms"]), used),
                        "evidence": json.loads(a["evidence"])[:8]})
    talked = {s["story"] for s in signals if s["story"]}
    by_id = {s["id"]: signs.story(s) for s in shown}
    groups = events.group(shown)                    # stories about one development belong together
    topics = {}
    for g in groups:
        for s in g:
            s["about"] = g[0]["id"]
        if len(g) > 1:
            outlets = {o for s in g for o in s["raw"]["outlets"]}
            topics[g[0]["id"]] = {"stories": len(g), "outlets": len(outlets) + sum(s["raw"]["hidden"] for s in g), "articles": sum(s["articles"] for s in g)}
    if chosen:                                      # what fits the view comes first, nothing disappears
        for s in shown:
            s["match"] = chosen.why(s, names)
            s["score"] = round(s["score"] * (1 + len(s["match"])), 3)
        shown.sort(key=lambda s: (not s["match"], -s["score"]))
    follow = {*cfg["stocks"]["follow"], *(chosen.view["stocks"] if chosen else ())}
    for s in shown:
        s["quiet"] = noise.why_quiet(s, follow)
    looked = interest.build(wanted, shown, urls, stocks, names, [(n, views.View(n, v)) for n, v in cfg["views"].items()], often)
    asked = {x["story"]: x for x in looked if x["story"]}
    for s in shown:
        s["talked"] = s["id"] in talked
        if x := asked.get(s["id"]):
            s["wanted"] = {"from": x["from"], "places": x["places"], "terms": [t["term"] for t in x["terms"][:3]]}
            s["talked"] = s["talked"] or bool(x["from"].get("bluesky") or x["from"].get("mastodon"))
            if s["quiet"] and s["group"] != "other" and x["from"].get("google", 0) >= 20000:
                s["quiet"], x["quiet"] = "", ""
    noise.cap(groups, 110 if hours <= 24 else 150)
    outage.attach(board, outage.board(nets, shown, looked, now))
    hurt = cables.states(shown, signs.sensors)
    prefer = supply_field(cfg, view)
    for s in shown:
        if (hits := supply.hits(s, names, prefer)) and not s["quiet"]:
            s["supply"] = hits
    strained, later = supply.strain(shown, gauges, signs, prefer)
    for a in signals:
        signs.signal(a, by_id.get(a["story"]), stocks)
        a["outlets"] = len(a["outlets"])
    chains = signs.chains([s for s in shown if s["match"]] or shown if chosen else shown)
    joined = converge.build(shown, gauges, signs.sensors, looked, signals, names, now)
    joined = [{**x, "ai": (said or {}).get("signs", {}).get(x["country"], "")} for x in joined]
    news = fresh.build(shown, signs.sensors, signals, now)
    odd = vitals.unusual(gauges)
    big, rising = momentum.build(shown, groups, looked, signals, flows, now, before)
    dealt = owners.deals(found, stocks, names)
    next_day = ahead.build(have, {"gauges": gauges, "stories": shown, "signs": signs}, big, rising, strained, later, names, prefer, now)
    next_day["ai"] = outlook
    first = digest.situation({"stories": shown, "events": [[s["id"] for s in g] for g in groups], "interest": looked, "big": big, "view": bool(chosen)}, names, note, now)
    if keep is not None:
        keep.update(view=bool(chosen), gauges=gauges, forces=power, converging=joined, odd=odd, fresh=news, stories=[dict(s) for s in shown], signs=signs, interest=looked, cables=hurt, big=big, rising=rising, strained=strained, later=later, holdings=holdings, plants=own, readings=measured, deals=dealt, ahead=next_day, flows=flows, board=board, chains=chains, signals=signals, vehicles=vehicles, events=[[s["id"] for s in g] for g in groups])

    stocks, follow = {}, [*cfg["stocks"]["follow"], *(t for t in (chosen.view["stocks"] if chosen else ()) if t not in cfg["stocks"]["follow"])]
    for s in found:
        if s["topic"] == "culture":
            continue
        for ticker, why in s["stocks"].items():
            e = stocks.setdefault(ticker, {"ticker": ticker, "name": names.get(ticker, ticker), "named": 0, "themes": {}, "score": 0.0,
                                           "stories": []})
            e["score"] += s["score"] * (1 if not why else 0.35)
            if why:
                e["themes"][why] = e["themes"].get(why, 0) + 1
            else:
                e["named"] += 1
            e["stories"].append({"id": s["id"], "title": s["title"], "why": why})
            e.setdefault("_all", []).append(s)
    for t in follow:
        stocks.setdefault(t, {"ticker": t, "name": names.get(t, t), "named": 0, "themes": {}, "score": 0.0, "stories": []})
    ranked = sorted(stocks.values(), key=lambda e: (e["ticker"] not in follow, -e["score"]))
    known = analyse.companies()
    for e in ranked:                                # the stories that name the company come first, then those about its themes
        e["stories"] = sorted(e["stories"], key=lambda x: bool(x["why"]))[:12]
    for e in ranked[120:]:
        e.pop("_all", None)
    for e in ranked[:120]:
        signs.stock(e, [s for s in e.pop("_all", []) if "impact" in s])
        e["followed"], e["score"] = e["ticker"] in cfg["stocks"]["follow"], round(e["score"], 2)
        e["top"] = e["ticker"] in follow
        e["sector"] = known.get(e["ticker"], {}).get("s", "")
    sensors = [{k: x[k] for k in ("id", "source", "title", "severity", "certainty", "means", "theme", "country", "lat", "lon", "value", "normal", "ts", "begin", "url")}
               | {"passage": "strait" in x["data"], "gauge": x["data"].get("gauge"), "stories": _linked(x, shown)} for x in signs.sensors]
    for x in sensors:                               # a serious reading should not stand alone
        x["second"] = _second(x, by_id, signs)
    for s in shown:
        _public(s)
    return {"now": now, "hours": hours, "chains": chains, "sensors": sensors, "markets": signs.markets(), "stories": shown, "topics": topics, "total": len(found), "articles": articles, "countries": by_country, "view": view if chosen else "",
            "blocks": chosen.view["blocks"] if chosen and chosen.view["blocks"] else list(views.BLOCKS),
            "signals": signals, "interest": looked, "cables": hurt, "cyber": board, "situation": first, "converging": joined, "fresh": news, "odd": [vitals.brief(g) | {"theme": g.get("theme"), "trend": g.get("trend")} for g in odd], "forces": power, "stocks": ranked[:120], "vehicles": vehicles, "learning": learning,
            "big": [momentum.public(t) for t in big[:60]], "rising": [momentum.public(t) for t in rising], "ahead": next_day, "strain": [{"id": i, "name": supply.things()[i]["n"], **x} for i, x in sorted(strained.items(), key=lambda x: -x[1]["score"])][:12],
            "deals": dealt[:20], "filings": filed[:20]}


async def overview(request):
    """The heart of the page: topics, countries, big, rising, just in, searches and readings for a time window and a view."""
    service, view = request.app[SERVICE], request.query.get("view", "")
    hours, view = min(8760, max(1, int(request.query.get("hours", 24)))), view if view in service.cfg["views"] else ""
    e, c = await _ready(request, hours, view), service.cfg["llm"]
    if c["enabled"] and c["model"] and c["situation"] and not e.data["situation"]["by"] and len(e.data["stories"]) >= 5:
        _note(request, wish="situation")
    _note(request, view=view)
    if request.headers.get("If-None-Match") == e.mark:
        return web.Response(status=304, headers={"ETag": e.mark})
    return web.Response(body=e.packed, content_type="application/json", headers={"ETag": e.mark, "Content-Encoding": "gzip"})


def _learning(service):
    """Hours until the detector for sudden talk knows what is normal."""
    radar = service.radar
    if not radar or not radar.detector:
        return None
    need = service.cfg["detector"]["warmup_hours"]
    done = min((radar.detector.steps.get(k, 0) / 12 for k in radar.detector.volume_kinds), default=need)
    return round(max(0, need - done), 1)


def _make(service):
    def make(hours, view):
        keep = {}
        data = _overview(service.cfg["database"], service.cfg, service.radar.stories.stocks if service.radar else None, hours, None, view, keep)
        return data, keep, {k: v for k, v in data.items() if k not in ("ahead", "learning")}
    return make


async def _days(request):
    """The picture of three days, for pages that change slowly. Right after a start, the one of a day until it is there."""
    if short := request.app[READY].meanwhile(72):
        _note(request, at=short.at, window="72|", coming=True)
        return short
    return await _ready(request, 72)


async def _ready(request, hours, view=""):
    view = view if view in request.app[SERVICE].cfg["views"] else ""
    e = await request.app[READY].get(hours, view, quiet="X-Quiet" in request.headers)
    _note(request, at=e.at, window=f"{hours}|{view}")
    return e


async def _now(request, hours, view=""):
    return (await _ready(request, hours, view)).data


async def _web(request):
    """The web of connections for the current time window."""
    service, view = request.app[SERVICE], request.query.get("view", "")
    hours = min(720, max(1, int(request.query.get("hours", 72))))

    def build(keep):
        return graph.Web(keep["stories"], keep["signs"], keep["events"], keep["interest"], keep["cables"], keep["gauges"], keep["forces"], keep["holdings"], keep["plants"], plants.picture(keep))
    view = view if view in service.cfg["views"] else ""
    _note(request, window=f"{hours}|{view}")
    return await request.app[READY].web(hours, view, build, "X-Quiet" in request.headers)


async def web_around(request):
    """The web of connections, whole or around one thing."""
    w = await _web(request)
    center = request.query.get("center", "")
    hide = {k for k in request.query.get("hide", "").split(",") if k}
    if _hides(request):                    # which places matter to you is nobody else's business
        hide, center = hide | {"region"}, "" if PRIVATE.match(center) else center
    most, least = min(70, int(request.query.get("most", 30))), int(request.query.get("least", 0))
    return reply((w.around(center, most, hide, least) if center else None) or w.start(most, hide, least))       # without a centre: the whole picture


async def web_hidden(request):
    """Links between topics that do not look related."""
    w, service = await _web(request), request.app[SERVICE]
    links, c = await asyncio.to_thread(w.hidden), service.cfg["llm"]

    def note():
        db = _read(service.cfg["database"])
        try:
            return digest.load_note(db, "ai_links", _links_key(request))
        finally:
            db.close()
    found = await asyncio.to_thread(note) if c["enabled"] else None
    pairs = {f"{x['a']['id']}|{x['b']['id']}" for x in links[:14]}
    fits = bool(found) and len(pairs & set(found["links"])) >= 0.6 * len(pairs) and time.time() - found["ts"] < 12 * 3600
    return reply({"links": links, "analysis": found if fits else None, "ai": c["enabled"] and c["analysis"] and len(links) > 1})


def _links_key(request):
    return f"{request.query.get('view', '')}|{request.query.get('hours', 72)}"


async def web_analysis(request):
    """What the unexpected links could mean, in a few sentences by the language model."""
    service = request.app[SERVICE]
    if not service.cfg["llm"]["enabled"]:
        raise ConfigError("Switch on the language model in the settings first.")
    links = (await _inner(request, f"/api/web/hidden?{request.query_string}"))["links"]
    return _background(request, service.assistant.links(service, links, _links_key(request)))


async def web_path(request):
    """How two things are connected, step by step."""
    w, given = await _web(request), [i for i in request.query.get("way", "").split("|") if i]
    fits = len(given) > 1 and all(b in w.near.get(a, ()) for a, b in zip(given, given[1:]))
    way = given if fits else w.path(request.query.get("a", ""), request.query.get("b", ""))
    if way is None:
        raise ConfigError("One of the two is not part of the current time window.")
    if _hides(request) and any(PRIVATE.match(i) for i in way):
        way = []
    return reply({"way": way, "steps": w.explain(way), **w._part(set(way))} if way else {"way": [], "steps": [], "nodes": [], "edges": []})


async def web_find(request):
    """Find a thing in the web by its name."""
    found = (await _web(request)).search(request.query.get("q", "")[:80])
    return reply({"found": [x for x in found if not _hides(request) or not PRIVATE.match(x["id"])]})


PRIVATE = re.compile(r"(?:region|land):")


def _hides(request):
    """Is this for a guest? The main program says so to the desk, see _from_desk()."""
    return "guest" in request.query or request.get("guest", False)


VITAL = {"sea_passages", "ports", "ships", "airspace", "military_flights", "airports_us", "rail", "motorways", "reservoirs", "rivers", "weather", "fleet", "air_emergencies", "rivers_world", "port_countries", "trains", "currencies", "eu_imports", "shop_demand", "app_ranks", "own_regions", "heat_spots", "travel_advice"}


async def vital_signs(request):
    """Everything that is measured, with its usual value."""
    service = request.app[SERVICE]

    def work():
        db, now = _read(service.cfg["database"]), time.time()
        try:
            return {"now": now, "groups": vitals.GROUPS, "tabs": {k: [name, list(g)] for k, (name, g) in vitals.TABS.items()}, "gauges": [{**vitals.brief(g), **{k: g[k] for k in ("trend", "trend_unit", "ahead", "about", "items", "days", "need", "low", "high", "short", "change") if g.get(k) is not None}} for g in vitals.load(db, now)],
                    "forces": vitals.forces(db, now)}
        finally:
            db.close()
    return reply(await asyncio.to_thread(work))


async def next_day(request):
    """The page Next 24 hours. Always from the last day and without a view, so that forecasts stay comparable."""
    service, c = request.app[SERVICE], request.app[SERVICE].cfg["llm"]
    data = await _now(request, 24)
    page, ai = data["ahead"], c["enabled"] and bool(c["model"]) and c["situation"]
    if ai and page["topics"] and (not page["ai"] or time.time() - page["ai"]["ts"] > 3 * 3600):
        _note(request, wish="ahead")
    return reply(page | {"asked": ai})


async def supply_chains(request):
    """The map of materials and products, with what is under strain now."""
    service = request.app[SERVICE]
    names = service.radar.stories.stocks.names if service.radar else {}
    data = (await _days(request)).data
    strained = {x["id"]: x for x in data["strain"]}
    later = supply.later(strained)
    out = supply.chart(names, strained, later)

    def quotes():
        db = _read(service.cfg["database"])
        try:
            return {r["ticker"]: {"price": r["price"], "currency": r["currency"], **{k: v for k, v in json.loads(r["data"]).items() if k in ("d1", "w1", "m1")}} for r in db.execute("SELECT ticker, price, currency, data FROM quotes")}
        finally:
            db.close()
    have = await asyncio.to_thread(quotes)
    for t in out["things"]:
        t["quote"] = have.get(t["price"])
        t["name_price"] = impact.MARKETS[t["price"]][0] if t["price"] in impact.MARKETS else t["price"]
        t["firms"] = [f | {"quote": have.get(f["ticker"])} for f in t["firms"]]
    out["field"] = list(supply_field(service.cfg))
    out["stories"] = [{"id": s["id"], "title": s["title"], "things": [h["id"] for h in s["supply"]], "outlets": s["outlets"], "last": s["last"]} for s in data["stories"] if s.get("supply")][:120]
    return reply(out)


async def supply_now(request):
    """What matters for one material or product now, also from far up the chain."""
    thing = request.match_info["thing"]
    if thing not in supply.things():
        raise ConfigError("Unknown material or product.")
    keep = (await _days(request)).keep
    rows = await asyncio.to_thread(supply.touched_by, thing, [s for s in keep["stories"] if not s.get("quiet")])
    strain = keep["strained"].get(thing) or {}
    return reply({"id": thing, "now": rows, "readings": [w for w in strain.get("why", ()) if w["kind"] != "story"]})


async def money(request):
    """Who owns whom. With t: one company, its owners, its holdings, and the stocks that move with it. Without: the newest deals and filings."""
    service, t = request.app[SERVICE], request.query.get("t", "")
    names = service.radar.stories.stocks.names if service.radar else {}
    data, known = (await _days(request)).data, analyse.companies()

    def work():
        db = _read(service.cfg["database"])
        try:
            web_, now = owners.web(db, names), time.time()
            stakes = web_.stakes
            if not t:
                deals = {d["story"]: d for d in [*owners.last(db, now), *data["deals"]]}
                return {"deals": sorted(deals.values(), key=lambda d: -d["ts"])[:40], "filings": owners.filings(db, now), "known": len(stakes), "sources": dict(Counter(r["source"] for r in stakes)),
                        "investors": sorted(({"name": web_.label(o), "id": o, "n": len(r), "listed": sum(x["owned"] in names for x in r)} for o, r in web_.down.items() if sum(x["owned"] in names for x in r) >= 2), key=lambda x: -x["listed"])[:24]}
            q = db.execute("SELECT price, ts, currency, data FROM quotes WHERE ticker=?", (t,)).fetchone()
            things = supply.things()
            who = t if t in investors.known() else investors.LISTED.get(t)
            funds, asked = investors.reports(db) if who else ({}, {})
            return {"id": t, "investor": investors.public(who, funds, asked) if who else None, "name": web_.label(t), "ticker": t if t in names else None, **web_.of(t, 20), "together": owners.together(db, t, names) if t in names else [], "sector": known.get(t, {}).get("s", ""), "country": known.get(t, {}).get("c"),
                    "quote": {"price": q["price"], "ts": q["ts"], "currency": q["currency"], **{k: v for k, v in json.loads(q["data"]).items() if k in ("d1", "w1", "m1", "m6", "y1")}} if q else None,
                    "chain": [{"id": i, "name": x["n"], "way": x["firms"][t], "needs": [{"id": j, "name": things[j]["n"], "about": supply.about(j)} for j, _ in sorted(x["from"].items(), key=lambda y: -y[1])][:6]} for i, x in things.items() if t in x["firms"]],
                    "deals": [d for d in owners.last(db, now, 400) if t in (d["buyer"], d["target"])][:8]}
        finally:
            db.close()
    out = await asyncio.to_thread(work)
    if t:
        if out["investor"]:
            out["named"] = [{"id": s["id"], "title": s["title"]} for s in (await _days(request)).keep["stories"] if out["investor"]["name"] in investors.named(s["raw"]["title"])][:8]
        entry = next((x for x in data["stocks"] if x["ticker"] == t), None)
        out["stories"] = [{"id": s["id"], "title": s["title"]} for s in (entry or {}).get("stories", ())][:6]
        if t in names:
            _note(request, look=[t, *(o["ticker"] for o in [*out["owners"], *out["owns"]] if o["ticker"])])
    return reply(out)


async def money_people(request):
    """Families, family offices and capital firms with their listed holdings, and which of them are in the news."""
    service = request.app[SERVICE]
    names, keep = service.radar.stories.stocks.names if service.radar else {}, (await _days(request)).keep

    def work():
        db = _read(service.cfg["database"])
        try:
            money_, (funds, asked) = owners.web(db, names), investors.reports(db)
        finally:
            db.close()
        news = Counter(n for s in keep["stories"] for n in investors.named(s["raw"]["title"]))
        rows = []
        for n, x in investors.known().items():
            held = money_.down.get(n, [])
            report = funds.get(n) or {}
            rows.append({"name": n, "kind": x["kind"], "country": x["country"], "behind": x["behind"], "about": x["about"], "news": news[n], "n": len(held), "total": report.get("total"), "period": report.get("period"), "checked": asked.get(n),
                         "top": [{"name": money_.label(r["owned"]), "ticker": r["owned"] if r["owned"] in names else None, "share": r["share"]} for r in held[:6]] or [{"name": r["name"], "ticker": r["ticker"], "share": None} for r in report.get("top", [])[:6]]})
        return {"kinds": investors.KINDS, "rows": rows}
    return reply(await asyncio.to_thread(work))


async def own_places(request):
    """The regions with your own places, what happens around them, and who is behind them. Not for guests, see door.py."""
    service, keep = request.app[SERVICE], (await _days(request)).keep
    names, i = service.radar.stories.stocks.names if service.radar else {}, getattr(request, "match_info", {}).get("id")
    if i:
        found = await asyncio.to_thread(plants.region, keep, i, keep.get("holdings"), names, time.time())
        if not found:
            raise ConfigError("None of your places lie there.")
        return reply(found)
    return reply(await asyncio.to_thread(plants.page, keep, keep.get("holdings"), names, time.time()))


FILE = 40 * 2**20


async def add_places(request):
    """A file with places. It is read piece by piece, taken apart in the process that reads the sources, and not kept."""
    service, parts, size = request.app[SERVICE], [], 0
    async with request.app[LOCK]:
        async for part in request.content.iter_chunked(2**16):
            size += len(part)
            if size > FILE:
                raise ConfigError("This file is larger than 40 MB. Please split it: files can be added one after the other.")
            parts.append(part)
        found = await hands.turn("plants", b"".join(parts))
        if not found["rows"]:
            raise ConfigError("There is no place with a name, latitude and longitude in this file.")
        done = await asyncio.to_thread(plants.save, service.cfg["database"], found, request.query.get("add") == "1")
    await _renewed(request)
    log.info("places added: %s read, %s in total, in %s regions", done["read"], done["places"], done["regions"])
    return reply(done)


async def change_places(request):
    """Remove all your places."""
    data = await body(request)
    if data.get("op") != "clear":
        raise ConfigError("unknown request")
    async with request.app[LOCK]:
        await asyncio.to_thread(plants.clear, request.app[SERVICE].cfg["database"])
    await _renewed(request)
    return reply({"ok": True})


async def world_coverage(request):
    """How evenly the world is covered: which kinds of data arrive from which region."""
    service = request.app[SERVICE]
    keep = (await _ready(request, 24)).keep

    def work():
        db = _read(service.cfg["database"])
        try:
            return coverage.build(db, service.cfg, keep["gauges"], keep["stories"], time.time())
        finally:
            db.close()
    return reply(await asyncio.to_thread(work))


async def live_ships(request):
    """Ships in the Baltic Sea right now, for the map."""
    def work():
        db = _read(request.app[SERVICE].cfg["database"])
        try:
            return vitals.ships_live(db, time.time())
        finally:
            db.close()
    return reply(await asyncio.to_thread(work))


async def companies(request):
    """All companies we know, page by page, with prices for those on the screen."""
    service, q = request.app[SERVICE], request.query
    radar, words, sector, country = service.radar, q.get("q", "").lower().split(), q.get("sector", ""), q.get("country", "")
    at, most = max(0, int(q.get("at", 0))), 50
    known, names = analyse.companies(), radar.stories.stocks.names if radar else {}
    rows = []
    for t, n in names.items():
        c = known.get(t, {})
        if t in impact.MARKETS or sector and c.get("s", "") != sector or country and c.get("c", "") != country:
            continue
        text = f"{n} {t} {c.get('s', '')} {' '.join(c.get('a', []))}".lower()
        if all(w in text for w in words):
            rows.append((not (words and (n.lower().startswith(words[0]) or t.lower() == words[0])), n.lower(), t, n, c))
    rows.sort(key=lambda r: r[:2])
    page = rows[at:at + most]

    def quotes():
        db = _read(service.cfg["database"])
        try:
            return {r["ticker"]: {"price": r["price"], "ts": r["ts"], "currency": r["currency"], **{k: v for k, v in json.loads(r["data"]).items() if k in ("d1", "w1", "m1", "m6", "y1", "odd")}} for r in db.execute(
                f"SELECT ticker, ts, price, currency, data FROM quotes WHERE ticker IN ({','.join('?' * len(page))})", [r[2] for r in page])}
        finally:
            db.close()
    prices = await asyncio.to_thread(quotes)
    _note(request, look=[r[2] for r in page if time.time() - prices.get(r[2], {}).get("ts", 0) > 3600])
    follow = set(service.cfg["stocks"]["follow"])
    return reply({"total": len(rows), "all": len(names), "at": at, "rows": [{"ticker": t, "name": n, "sector": c.get("s", ""), "country": c.get("c", ""), "quote": prices.get(t), "followed": t in follow} for _, _, t, n, c in page],
                  "sectors": sorted({c.get("s") for t in names if (c := known.get(t)) and c.get("s")}), "countries": sorted({c.get("c") for t in names if (c := known.get(t)) and c.get("c")})})


async def analyse_story(request):
    """A closer look at one story by the language model, when somebody opens it."""
    service, i = request.app[SERVICE], int(request.match_info["id"])
    if not service.cfg["llm"]["enabled"]:
        raise ConfigError("Switch on the language model in the settings first.")
    stocks = service.radar.stories.stocks if service.radar else None
    s = await asyncio.to_thread(_story, service.cfg["database"], service.cfg, stocks, i)
    if not s:
        raise ConfigError("This story has been merged with another one.")
    return _background(request, service.assistant.story(service, s))


async def search(request):
    """Search all stories ever kept."""
    words = [w for w in "".join(c if c.isalnum() else " " for c in request.query.get("q", "")[:120]).split() if w]
    if not words:
        return reply({"stories": [], "total": 0})
    service = request.app[SERVICE]

    def work():
        db = _read(service.cfg["database"])
        try:
            query = " ".join(f'"{w}"*' for w in words)
            total = db.execute("SELECT COUNT(*) FROM story_search WHERE story_search MATCH ?", (query,)).fetchone()[0]
            rows = db.execute("SELECT s.* FROM story_search f JOIN stories s ON s.id=f.rowid WHERE story_search MATCH ? ORDER BY s.last DESC LIMIT 80", (query,)).fetchall()
            oldest = db.execute("SELECT MIN(first) FROM stories").fetchone()[0]
            fixed, out = fixes.load(db), []
            for r in rows:
                s = stories.summarise(r, time.time(), service.cfg, _ai(db, r["id"]).get(r["id"]), fixed.get(r["id"]))
                out.append({k: s[k] for k in ("id", "title", "country", "outlets", "first", "last", "group", "topic")})
            return {"stories": out, "total": total, "oldest": oldest}
        finally:
            db.close()
    found = await asyncio.to_thread(work)
    m = service.radar.meaning if service.radar else None
    if request.query.get("meaning") and m and m.on():
        try:
            near = dict(await m.search(request.query.get("q", "")))
        except RuntimeError as e:
            return reply(found | {"meaning": [], "trouble": str(e)})
        have = {s["id"] for s in found["stories"]}

        def more():
            db = _read(service.cfg["database"])
            try:
                ids = [i for i in near if i not in have][:60]
                rows = db.execute(f"SELECT * FROM stories WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall() if ids else []
                out = [stories.summarise(r, time.time(), service.cfg) for r in rows]
                return sorted(({k: s[k] for k in ("id", "title", "country", "outlets", "first", "last", "group", "topic")} | {"near": near[s["id"]]} for s in out), key=lambda s: -s["near"])[:30]
            finally:
                db.close()
        found["meaning"] = await asyncio.to_thread(more)
    return reply(found | {"can": bool(m and m.on())})


def _linked(x, shown):
    """The stories that belong to a measured signal: the same country, or the same theme."""
    if x["data"].get("plane"):
        hits = [s for s in shown if x["data"]["plane"] in s["vehicles"]]
    elif name := x["data"].get("service"):          # 'AWS outage', or a cyber story that names the company
        hits = [s for s in shown if (name.lower() in s["raw_title"].lower() or s["stocks"].get(x["data"]["ticker_of"]) == "") and analyse.down(s["raw_title"]) and s["last"] >= x["begin"] - 3600]
    elif x["country"]:
        hits = [s for s in shown if x["country"] == s["country"] and s["group"] != "other"]
    else:
        hits = [s for s in shown if x["theme"] and s["impact"]["theme"] == x["theme"]] if x["severity"] else []
    return [{"id": s["id"], "title": s["title"]} for s in sorted(hits, key=lambda s: -s["impact"]["score"])[:3]]


def _second(x, by_id, signs):
    """What else supports a reading: another method, an official closing price, or well reported stories. Empty if nothing does."""
    raw = next((s["data"] for s in signs.sensors if s["id"] == x["id"]), {})
    if len(raw.get("sensors", ())) > 1:
        return f"{len(raw['sensors'])} independent methods agree"
    if x["source"] == "markets" and (signs.quotes.get(raw.get("ticker"), {}).get("check") or {}).get("ok"):
        return "earlier prices from this source agree with the official ones"
    if x["source"] == "space_weather":
        return "several satellites and ground stations"
    good = [s for s in x["stories"] if by_id.get(s["id"], {}).get("certainty", {}).get("score", 0) >= 65]
    return f"well reported news fits: {good[0]['title']}" if good and x["source"] != "attention" else ""


def _story(database, cfg, stocks, i):
    names = stocks.names if stocks else {}
    db = _read(database)
    try:
        row = db.execute("SELECT * FROM stories WHERE id=?", (i,)).fetchone()
        if not row:
            return None
        articles = db.execute("SELECT title, text, url, outlet, source, ts, original FROM items WHERE story=? ORDER BY ts DESC LIMIT 400", (i,)).fetchall()
        old = db.execute("SELECT data FROM archive WHERE story=?", (i,)).fetchone()
        now = time.time()
        s = stories.summarise(row, now, cfg, _ai(db, i).get(i), fixes.load(db).get(i))
        others = db.execute("SELECT * FROM stories WHERE last>=? AND first>=? ORDER BY reach DESC LIMIT 300", (now - 72 * 3600, row["first"] - 86400)).fetchall() if incidents.AIR.search(s["raw_title"]) else []
        distress = incidents.load(db, now, 30 * 24) if others else []
        _planes([s, *(stories.summarise(r, now, cfg) for r in others if r["id"] != i)], distress)     # the plane goes to the story that fits best, here as on the map
        _shared("signs", (database, id(stocks)), lambda: impact.Context(db, stocks.effects if stocks else {}, names)).story(s)
        s["supply"] = supply.hits(s, names, supply_field(cfg))
        s["investors"] = [investors.public(n) for n in dict.fromkeys(n for title in [s["raw"]["title"], *(p[1] for p in s["raw"].get("past", [])[-3:])] for n in investors.named(title))][:3]
        s["touched"] = owners.web(db, names).touched([t for t, why in s["stocks"].items() if not why][:5])
        s["vehicles"] = _vehicles(db, [s], now)
        s["seen_before"] = _before(db, s, database)
        s["ai_text"] = digest.load_note(db, "ai_story", str(i))
        if s["country"] and s["group"] in ("conflict", "nature", "power") and now - s["last"] < 4 * 86400:
            gauges, fleet, planes_near = vitals.near((s["country"], s["lat"], s["lon"]), _shared("gauges", database, lambda: vitals.load(db, now)), _shared("forces", database, lambda: vitals.forces(db, now)) if s["group"] != "nature" else {"planes": [], "fleet": []}, planes.km)
            s["around"] = {"gauges": [vitals.brief(g) for g in gauges], "fleet": fleet, "planes": planes_near}
    finally:
        db.close()
    d, listed = json.loads(row["data"]), {}
    for a in articles:                              # agency copy appears under one headline in many places
        title, outlet = a["title"] or a["text"], a["outlet"] or a["source"]
        same = listed.setdefault(title.lower()[:90], {"title": title, "url": a["url"], "outlet": outlet, "ts": a["ts"], "original": a["original"], "also": set()})
        if outlet != same["outlet"]:
            same["also"].add(outlet)
    for title, url, outlet, ts, original in json.loads(old[0]) if old else ():
        listed.setdefault(title.lower()[:90], {"title": title, "url": url, "outlet": outlet, "ts": ts, "original": original, "also": set()})
    s["listed"] = [{**a, "also": len(a["also"])} for a in list(listed.values())[:60]]
    s["hours"] = d["hours"]
    s["foreign"] = [{"language": translate.LANGUAGES.get(k, k), "n": n} for k, n in sorted(d.get("foreign", {}).items(), key=lambda x: -x[1])]
    s["past"] = [{"ts": t, "title": title, "outlet": outlet, "url": url} for t, title, outlet, url in d.get("past", [])]
    _public(s)
    s["names"] = {t: names.get(t, t) for t in s["stocks"]}
    return s


def _before(db, s, database):
    """What happened when something like this happened before: from the list of cases, and from your own archive if the model for meaning runs."""
    if s["group"] in ("culture", "other"):
        return None
    try:
        row = db.execute("SELECT data FROM kin WHERE story=?", (s["id"],)).fetchone()
    except sqlite3.OperationalError:                # right after an update
        row = None
    kin = json.loads(row[0]) if row else {"old": [], "cases": {}}
    out = cases.look(db, s, {int(n): x for n, x in kin["cases"].items()}, str(Path(database).parent))
    ids = [i for i, _ in kin["old"]][:6]
    own = [{"id": r["id"], "title": json.loads(r["data"])["title"], "first": r["first"]} for r in db.execute(f"SELECT id, first, data FROM stories WHERE id IN ({','.join('?' * len(ids))})", ids)] if ids else []
    return {**(out or {"cases": [], "kinds": [], "followed": [], "tested": 0, "history": True, "least": cases.LEAST}), "own": sorted(own, key=lambda x: -x["first"])} if out or own else None


async def what_if(request):
    """What follows if a country, a sea route or a material drops out. Without a question: what one can ask."""
    service, q = request.app[SERVICE], request.query
    kind, what = q.get("kind", ""), q.get("what", "")[:40]
    if not kind:
        return reply(whatif.options())
    if kind not in ("country", "route", "thing"):
        raise ConfigError("Unknown question.")
    loss, names = min(100, max(10, int(q.get("loss", 100)))), service.radar.stories.stocks.names if service.radar else {}

    def work():
        found = whatif.run(kind, what, loss, names, supply_field(service.cfg))
        if not found:
            return {"title": "", "first": [], "later": [], "firms": [], "loss": loss}
        db = _read(service.cfg["database"])
        try:
            quotes = {r["ticker"]: json.loads(r["data"]).get("w1") for r in db.execute(f"SELECT ticker, data FROM quotes WHERE ticker IN ({','.join('?' * len(found['firms']))})", [f["ticker"] for f in found["firms"]])}
            for f in found["firms"]:
                f["w1"] = quotes.get(f["ticker"])
            return {**found, "loss": loss, "before": whatif.before(db, kind, what, found, str(Path(service.cfg["database"]).parent))}
        finally:
            db.close()
    out = await asyncio.to_thread(work)
    now = ((await _days(request)).data)["stories"]
    ids = {x["id"] for x in out["first"]}
    out["now"] = [{"id": s["id"], "title": s["title"], "outlets": s["outlets"]} for s in now if not s["quiet"] and (what in s["countries"][:2] if kind == "country" else ids & {h["id"] for h in s.get("supply", ())})][:6]
    return reply(out)


async def meaning_state(request):
    """The small model that compares headlines by meaning: installed, on, how much it knows."""
    service = request.app[SERVICE]
    m = service.radar.meaning
    return reply({"available": meaning.available(), "installed": await asyncio.to_thread(m.installed), "on": service.cfg["meaning"]["enabled"], "progress": m.progress, "waiting": len(m.queue), **m.stats})


async def meaning_switch(request):
    """Install the model if it is missing, switch it on or off, or remove it."""
    service, data = request.app[SERVICE], await body(request)
    on, m = bool(data.get("on")), service.radar.meaning

    async def work():
        if on and not m.installed():
            await m.install()
        if data.get("remove"):
            await m.stop()
            await asyncio.to_thread(m.remove)
        async with request.app[LOCK]:
            await asyncio.to_thread(config.edit, service.path, config.change_for("meaning", {"on": on}))
            service.cfg = config.load(service.path)
            m.wanted = on
        m.wake.set()
    return _background(request, work())


async def story(request):
    """One story with its headlines, evidence, companies, effects, similar cases and links."""
    service = request.app[SERVICE]
    stocks = service.radar.stories.stocks if service.radar else None
    i = int(request.match_info["id"])
    s = await asyncio.to_thread(_story, service.cfg["database"], service.cfg, stocks, i)
    if not s:
        return web.json_response({"error": "This story has been merged with another one. Refresh the page."}, status=404)
    for d in [e.data for e in sorted(request.app[READY].entries.values(), key=lambda e: -e.at)]:     # the other stories about the same development
        if mine := next((x for x in d["stories"] if x["id"] == i), None):
            if not s["supply"]:                     # another story about the same development may say which material it touches
                s["supply"] = next((x["supply"] for x in d["stories"] if x["about"] == mine["about"] and x.get("supply")), [])
            s["topic_now"] = next((t for t in d["big"] if i in t["ids"]), None)
            s["ahead"] = next((t for t in d["ahead"]["topics"] if s["topic_now"] and t["id"] == s["topic_now"]["id"]), None)
            s["same"] = [{k: x[k] for k in ("id", "title", "country", "outlets", "last", "group")} for x in d["stories"] if x["about"] == mine["about"] and x["id"] != i][:30]
            break
    return reply(s)


# --- corrections ------------------------------------------------------------------------------------

async def draw_story(request):
    """A story by chance to look at, with what Aheadline says about it."""
    service = request.app[SERVICE]

    def work():
        db = _read(service.cfg["database"])
        try:
            return fixes.draw(db, time.time())
        finally:
            db.close()
    i = await asyncio.to_thread(work)
    stocks = service.radar.stories.stocks if service.radar else None
    return reply({"story": await asyncio.to_thread(_story, service.cfg["database"], service.cfg, stocks, i) if i else None})


async def correct(request):
    """What you say about a story: all right, or what is wrong. Counts at once."""
    service, d = request.app[SERVICE], await request.json()
    stocks = service.radar.stories.stocks if service.radar else None
    if not isinstance(d.get("story"), int):
        raise ConfigError("Which story?")
    if d.get("undo"):
        await asyncio.to_thread(fixes.undo, service.cfg["database"], d["story"])
        await _renewed(request)
        return reply({"ok": True})
    s = await asyncio.to_thread(_story, service.cfg["database"], service.cfg, stocks, d["story"])
    if not s:
        raise ConfigError("This story has been merged with another one.")
    given, wrong = d.get("wrong") if isinstance(d.get("wrong"), dict) else {}, {}
    if "country" in given:
        if given["country"] and given["country"] not in analyse.countries():
            raise ConfigError("Unknown country.")
        wrong["country"] = given["country"] or ""
    if given.get("topic"):
        if given["topic"] not in analyse.TOPICS and given["topic"] != "other":
            raise ConfigError("Unknown subject.")
        wrong["topic"] = given["topic"]
    if isinstance(given.get("not"), list):
        wrong["not"] = [x for x in given["not"] if x in s["stocks"] or x in {v["id"] for v in s["vehicles"]}]
    if given.get("mixed"):
        wrong["mixed"] = True
    was = {"country": s["country"], "topic": s["topic"], "from": s["place"]["from"], "companies": [t for t, why in s["stocks"].items() if not why], "ships": [v["name"] for v in s["vehicles"]]}
    await asyncio.to_thread(fixes.save, service.cfg["database"], d["story"], s["raw_title"], wrong, bool(d.get("drawn")), was)
    await _renewed(request)
    return reply({"ok": True})


async def accuracy(request):
    """How often the program was right in the stories you checked, with the range of uncertainty."""
    def work():
        db = _read(request.app[SERVICE].cfg["database"])
        try:
            return fixes.accuracy(db)
        finally:
            db.close()
    return reply(await asyncio.to_thread(work))


# --- settings ---------------------------------------------------------------------------------------

def _settings_file(path):
    """The settings file, read again only after a change: taking it apart with all its comments takes a Pi a second."""
    return _shared("settings", (str(path), path.stat().st_mtime_ns, path.stat().st_size), lambda: _take_apart(path), 86400)


def _take_apart(path):
    text = path.read_text(encoding="utf-8")
    defaults = {t: {"kind": c.kind, "options": c.defaults, "about": (__import__(c.__module__, fromlist=["x"]).__doc__ or "").strip().split("\n")[0]} for t, c in available().items()}
    return text, config._editor().load(text), defaults


async def settings(request):
    """All settings, with secrets replaced by a mark."""
    service = request.app[SERVICE]
    text, raw, defaults = await asyncio.to_thread(_settings_file, service.path)
    health = service.radar.health if service.radar else {}
    themes = app.themes_file(service.cfg)
    themes = themes if themes.exists() else analyse.DATA / "themes.yaml"
    return reply({
        "sources": {n: dict(s) for n, s in (raw.get("sources") or {}).items()}, "types": defaults, "kinds": list(config.KINDS),
        "contact": service.cfg["contact"], "health": health, "watchlist": service.cfg["watchlist"], "regions": service.cfg["regions"], "topics": service.cfg["topics"],
        "follow": service.cfg["stocks"]["follow"], "detector": service.cfg["detector"], "config": text,
        "themes": themes.read_text(encoding="utf-8"),
        "views": service.cfg["views"], "blocks": views.BLOCKS, "archive_days": service.cfg["archive_days"], "alerts": service.cfg["alerts"],
        "languages": translate.LANGUAGES, "keys": {k: {"saved": bool(llm.load_keys(service.cfg["database"]).get(k)), "url": u} for k, u in llm.OTHER_KEYS.items()},
        "companies": {t: n for t, n in (service.radar.stories.stocks.names if service.radar else {}).items()}})


async def change(request):
    """Change settings. They are checked before they are saved, and the old file is kept."""
    service, data = request.app[SERVICE], await body(request)
    op = data.pop("op", "")
    async with request.app[LOCK]:
        if op == "config_file":
            await asyncio.to_thread(config.write, service.path, str(data.get("text", "")).replace("\r\n", "\n"))
        elif op == "themes_file":
            text = str(data.get("text", "")).replace("\r\n", "\n")
            try:
                analyse.parse_themes(text)
            except Exception as e:
                raise ConfigError(f"The themes were not saved: {e}") from None
            app.themes_file(service.cfg).write_text(text, encoding="utf-8")
        else:
            await asyncio.to_thread(config.edit, service.path, config.change_for(op, data))
        await _renewed(request, settings=True)
        if op in ("regions", "topics", "stocks", "llm", "put_view", "drop_view", "alerts", "archive"):        # these do not touch the sources
            service.cfg = config.load(service.path)
            if service.radar:
                service.radar.cfg = {**service.radar.cfg, "stocks": service.cfg["stocks"], "archive_days": service.cfg["archive_days"]}      # fetch the price of a new favourite at once
            return reply({"ok": True})
        if op == "https":
            service.cfg = config.load(service.path)
            asyncio.get_running_loop().create_task(service.open_again())
            return reply({"ok": True, "port": service.cfg["web"]["https_port" if service.cfg["web"]["https"] else "port"]})
        if op == "wireguard":                       # the page shows the new state at once, the sources follow within seconds
            service.cfg = config.load(service.path)
    service.reload()
    return reply({"ok": True})


async def test(request):
    """Try a source or a single feed right now, before you rely on it."""
    service, data = request.app[SERVICE], await body(request)
    if "url" in data:
        sources = {"test": {"type": "rss", "feeds": {"feed": data["url"]}}}
    elif "options" in data:
        sources = {"test": {k: v for k, v in data["options"].items() if k != "enabled"}}
    else:
        name = str(data.get("source"))
        if name not in service.cfg["sources"]:
            raise ConfigError(f"there is no source '{name}'")
        sources = {"test": {k: v for k, v in service.cfg["sources"][name].items() if k != "enabled"}}
    cfg = config.parse(json.dumps({"user_agent": service.cfg["user_agent"], "sources": sources}))
    known = str(data.get("source") or data.get("name") or "").lower()
    force = "home" if known and known in service.cfg["wireguard"]["direct"] else None
    ok, message, problems = (await app.check(cfg, seconds=20, net=lambda s: service.net(s, force, Manners())))["test"]
    if ok:                                          # it works again, so there is no reason to wait any longer
        for a in [data.get("url"), *(v for k, v in next(iter(cfg["sources"].values())).items() if k.endswith("url"))]:
            if a:
                service.manners.forget(str(a))
    if "url" in data and problems:
        ok, message = False, problems.get("feed", message)
    return reply({"ok": ok, "message": message, "problems": problems})


# --- energy -----------------------------------------------------------------------------------------

async def energy_overview(request):
    """Prices of electricity, gas and fuel per country, and the world market."""
    service = request.app[SERVICE]

    def work():
        db = _read(service.cfg["database"])
        try:
            return energy.overview(db, time.time())
        finally:
            db.close()
    return reply(await asyncio.to_thread(work))


async def energy_history(request):
    """One price in one country over time."""
    series, country = request.match_info["series"], request.match_info["country"].upper()
    if series not in energy.METRICS:
        raise web.HTTPNotFound()

    def work():
        db = _read(request.app[SERVICE].cfg["database"])
        try:
            return energy.history(db, series, country, time.time())
        finally:
            db.close()
    return reply(await asyncio.to_thread(work))


# --- language model ---------------------------------------------------------------------------------

def _background(request, coro):
    """A model may need minutes. The page asks for the result every other second."""
    jobs = request.app[JOBS]
    for old in [k for k, t in jobs.items() if t.done()][:-20]:
        del jobs[old]
    if sum(not t.done() for t in jobs.values()) >= 4:
        coro.close()
        raise ConfigError("Four requests are already running. Please wait for one of them.")
    name = secrets.token_hex(8)
    jobs[name] = asyncio.create_task(coro)
    if desk := request.app[SERVICE].desk:
        jobs[name].add_done_callback(lambda t: desk.shelf.recheck())
    return reply({"job": name})


async def job(request):
    """How far a long job is, and its result."""
    task = request.app[JOBS].get(request.match_info["id"])
    if not task:
        raise ConfigError("This request is gone, probably because the program restarted. Please try again.")
    if not task.done():
        return reply({"done": False})
    if e := task.exception():
        if not isinstance(e, (llm.LLMError, ConfigError)):
            log.error("background request failed", exc_info=e)
            raise ConfigError("Something went wrong. The System page shows the log.")
        raise e
    return reply({"done": True, "result": task.result()})


def _with(service, data):
    """Current settings plus what is in the form, so that you can test before you save."""
    given = {k: str(data[k]) for k in ("provider", "url", "model") if data.get(k) is not None}
    if given.get("provider", "openai") not in llm.PROVIDERS:
        raise ConfigError("unknown provider")
    return {**service.cfg, "llm": {**service.cfg["llm"], **given}}


async def llm_state(request):
    """The language model: provider, use today, cost, last error."""
    service = request.app[SERVICE]
    database = service.cfg["database"]
    saved = llm.load_keys(database)
    return reply({
        "providers": {p: {"name": name, "url": url, "key": key, "own": p in llm.OWN_ADDRESS, "saved": bool(saved.get(p)),
                          "env": env if env and os.environ.get(env) else ""} for p, (name, url, key, env) in llm.PROVIDERS.items()},
        "settings": service.cfg["llm"], "usage": await asyncio.to_thread(llm.usage, database), "error": service.assistant.error})


async def llm_key(request):
    """Save or remove the key of a provider. It is never sent back."""
    data = await body(request)
    key = str(data.get("key", "")).strip()
    if len(key) > 500 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ConfigError("That does not look like an API key.")
    service = request.app[SERVICE]
    await asyncio.to_thread(llm.save_key, service.cfg["database"], str(data.get("provider")), key)
    return reply({"ok": True})


async def llm_models(request):
    """The models that a provider offers."""
    service = request.app[SERVICE]
    return reply({"models": await service.assistant.models(_with(service, await body(request)))})


async def llm_estimate(request):
    """What the settings in the form would cost."""
    service, data = request.app[SERVICE], await body(request)
    given = {k: v for k, v in data.items() if k in config.LLM}
    c = config.parse(json.dumps({"user_agent": "x (a@b.c)", "sources": {}, "llm": {**{k: v for k, v in service.cfg["llm"].items()}, **given}}))["llm"]
    price = await service.assistant.prices.find(c)
    database = service.cfg["database"]
    seen, spent = await asyncio.to_thread(llm.average, database, c["model"]), await asyncio.to_thread(llm.this_month, database, c["model"])

    def rate():
        db = _read(database)
        try:
            row = db.execute("SELECT price FROM quotes WHERE ticker='EURUSD=X'").fetchone()
            return 1 / row["price"] if row and row["price"] else None
        finally:
            db.close()
    return reply(llm.estimate(c, price, seen, spent, await asyncio.to_thread(rate)))


async def llm_test(request):
    """One short question to the model, to see that it works."""
    service = request.app[SERVICE]
    return _background(request, service.assistant.test(_with(service, await body(request))))


async def llm_ask(request):
    """A question about what is on the page. Runs as a job."""
    service, d = request.app[SERVICE], await body(request)
    question, look = str(d.get("question", "")).strip()[:500], d.get("look") if isinstance(d.get("look"), dict) else {}
    if len(question) < 3:
        raise ConfigError("Please enter a question.")
    if not service.cfg["llm"]["enabled"]:
        raise ConfigError("Switch on the language model in the settings first.")
    look = {"page": str(look.get("page", ""))[:20], "view": str(look.get("view", ""))[:40], "words": str(look.get("words", ""))[:300], "story": look.get("story") if isinstance(look.get("story"), int) else None,
            "hours": look["hours"] if isinstance(look.get("hours"), int) and 0 < look["hours"] < 9000 else 24, "tickers": [str(t)[:12] for t in look.get("tickers") or []][:10] if isinstance(look.get("tickers"), list) else [],
            "history": [{"question": str(x.get("question", ""))[:500], "answer": str(x.get("answer", ""))[:1200]} for x in look.get("history") or [] if isinstance(x, dict)][-3:] if isinstance(look.get("history"), list) else []}
    if look["page"] == "energy":
        look["facts"] = {"energy": await asyncio.to_thread(_energy_facts, service)}
    elif look["page"] == "system":
        h = await asyncio.to_thread(health.overview, service)
        look["facts"] = {"feeds": {"summary": h["summary"], "not_working": [{"feed": p["part"] or p["source"], "why": p["why"]} for p in h["parts"] if p["state"] in ("failing", "never")][:30]}}
    elif look["page"] == "places":
        look["facts"] = {"places_of_the_person": plants.facts(await _inner(request, "/api/plants"))}
    elif look["page"] == "web":
        center, where = str(d["look"].get("center") or "")[:200], f"hours={min(720, max(24, look['hours']))}&view={quote(look['view'])}"
        near = await _inner(request, f"/api/web?{where}&most=24&center={quote(center)}") if center else None
        name = {n["id"]: n["name"] for n in (near or {"nodes": []})["nodes"]}
        look["facts"] = {"unexpected_links": [{"first": x["a"]["name"], "second": x["b"]["name"], "why": x["why"], "strength": x["strength"]} for x in (await _inner(request, f"/api/web/hidden?{where}"))["links"][:14]],
                         "connections_in_the_picture": [f"{name[e['a']]} - {name[e['b']]}: {e['why']}" for e in (near or {"edges": []})["edges"]][:60]}
    return _background(request, service.assistant.ask(service, question, look))


def _energy_facts(service):
    db = _read(service.cfg["database"])
    try:
        d = energy.overview(db, time.time())
    finally:
        db.close()
    known = analyse.countries()
    return {"world": [f"{w['name']}: {w['value']:.{w['digits']}f} {w['unit']}" for w in d["world"]],
            "countries": {m["name"]: [f"{known[cc]['n']} {c['value']:.{m['digits']}f} {m['unit']}" for cc, c in list(m["countries"].items())[:32] if cc in known] for m in d["metrics"].values() if m["countries"]}}


async def briefings(request):
    """The briefings written so far."""
    service = request.app[SERVICE]

    def work():
        db = _read(service.cfg["database"])
        try:
            rows = db.execute("SELECT ts, data FROM briefings ORDER BY ts DESC LIMIT 14").fetchall()
            ai, out = _ai(db), []
            for r in rows:
                b = {"ts": r["ts"], **json.loads(r["data"])}
                b.pop("snapshot", None)
                for part in b.get("sections", ()):
                    part["stories"] = [{"id": i, "title": (ai.get(i) or {}).get("title") or json.loads(found[0])["title"]} for i in part["stories"]
                                       if (found := db.execute("SELECT data FROM stories WHERE id=?", (i,)).fetchone())]
                out.append(b)
            return out
        finally:
            db.close()
    c = service.cfg["llm"]
    done = await asyncio.to_thread(work)
    keep, names = (await _ready(request, 24)).keep, service.radar.stories.stocks.names if service.radar else {}
    live = await asyncio.to_thread(lambda: digest.public(digest.digest(keep, service.cfg, names, llm.before(service.cfg["database"]))))
    return reply({"enabled": c["enabled"], "hours": c["briefings"], "briefings": done, "now": {"ts": time.time(), **live}})


async def write_briefing(request):
    """Write a briefing now. Runs as a job."""
    service = request.app[SERVICE]
    if not service.cfg["llm"]["enabled"]:
        raise ConfigError("Switch on the language model in the settings first.")
    return _background(request, service.assistant.briefing(service))


# --- health, log and report -------------------------------------------------------------------------

async def feed_health(request):
    """The true state of every feed, with the reason and a way to fix it."""
    return reply(await asyncio.to_thread(health.overview, request.app[SERVICE]))


async def log_lines(request):
    """New lines of the log since number `after`."""
    after, buffer = int(request.query.get("after", 0)), request.app[SERVICE].log
    return reply({"last": buffer.count, "lines": [[n, level, text] for n, level, text in list(buffer.lines) if n > after]})


async def report(request):
    """One text file for finding errors, without anything personal."""
    service = request.app[SERVICE]
    text = await asyncio.to_thread(health.report, service.cfg, service, re.sub(r"[^\w ,./:%-]", "", request.query.get("browser", ""))[:400])
    return web.Response(text=text, headers={"Content-Disposition": f'attachment; filename="aheadline-report-{time.strftime("%Y%m%d-%H%M")}.txt"', "Cache-Control": "no-store"})


async def discover(request):
    """Which feeds does this website offer?"""
    url = str((await body(request)).get("url", "")).strip()
    if "://" not in url:
        url = "https://" + url
    config._url("address", url)

    async def work():
        async with app.new_session(request.app[SERVICE].cfg) as session:
            return await find(request.app[SERVICE].net(session, manners=Manners()).line(), url)
    return _background(request, work())


async def save_secret(request):
    """Save a free key of a source, for example for gas storages."""
    data = await body(request)
    name, key = str(data.get("name")), str(data.get("key", "")).strip()
    if name not in llm.OTHER_KEYS or len(key) > 300 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ConfigError("That does not look like a key.")
    await asyncio.to_thread(llm.save_key, request.app[SERVICE].cfg["database"], name, key)
    request.app[SERVICE].manners.forget()           # an old "no" may have been about the old key
    return reply({"ok": True})


# --- the way to the internet ------------------------------------------------------------------------

async def tunnel_state(request):
    """The WireGuard tunnel: state, addresses, public key. No secrets."""
    s = request.app[SERVICE]
    return reply({**await asyncio.to_thread(s.tunnel.public), **s.cfg["wireguard"], "requests": s.manners.summary(),
                  "sources": [n for n, x in s.cfg["sources"].items() if x["enabled"]]})


async def tunnel_change(request):
    """Install the helper, make a key, save the server, or forget everything. Keys are never sent back."""
    s, d = request.app[SERVICE], await body(request)
    t, op = s.tunnel, d.get("op")
    if op == "install":
        async def work():
            try:
                await t.install()
            except (aiohttp.ClientError, TimeoutError) as e:
                raise ConfigError(f"The download did not work: {health.explain(f'{type(e).__name__}: {e}')}") from None
            return True
        return _background(request, work())
    if op == "key":
        await asyncio.to_thread(t.create_key)
    elif op == "address":
        await asyncio.to_thread(t.set_address, str(d.get("address", "")))
    elif op == "server":
        await asyncio.to_thread(t.set, {k: v for k, v in d.items() if isinstance(v, (str, bool))})
    elif op == "forget":
        await asyncio.to_thread(t.forget)
        if s.cfg["wireguard"]["enabled"]:
            await asyncio.to_thread(config.edit, s.path, config.change_for("wireguard", {"values": {"enabled": False}}))
            s.reload()
    else:
        raise ConfigError("unknown request")
    if op != "forget":
        await t.restart()
    return reply(await asyncio.to_thread(t.public))


async def tunnel_test(request):
    """Which address do the sites see, from home and through the tunnel?"""
    s, out = request.app[SERVICE], {}

    async def work():
        async with app.new_session(s.cfg) as session:
            for way in ("home", "tunnel"):
                try:
                    if way == "tunnel" and not await s.tunnel.ready():
                        raise ValueError(s.tunnel.text or "The tunnel is not connected.")
                    out[way] = await s.tunnel.where(session, way == "tunnel")
                except (aiohttp.ClientError, TimeoutError) as e:
                    out[way] = {"error": health.explain(f"{type(e).__name__}: {e}")}
                except ValueError as e:
                    out[way] = {"error": str(e)}
        return out
    return _background(request, work())


async def page_error(request):
    """Errors of the page itself, so that they are in the report."""
    text = " ".join(str((await body(request)).get("text", ""))[:400].split())
    OOPS[:] = [t for t in OOPS if time.time() - t < 3600]
    if text and len(OOPS) < 20:
        OOPS.append(time.time())
        logging.getLogger("page").warning("%s", text)
    return reply({"ok": True})


async def tunnel_compare(request):
    """Try every source from home and through the tunnel. Runs as a job."""
    return _background(request, app.compare(request.app[SERVICE]))


async def track_record(request):
    """What was claimed and what came of it."""
    def work():
        db = _read(request.app[SERVICE].cfg["database"])
        try:
            return record.summary(db)
        finally:
            db.close()
    return reply(await asyncio.to_thread(work))


async def test_alert(request):
    """Send a test message to the phone."""
    c = {**request.app[SERVICE].cfg["alerts"], "url": str((await body(request)).get("url", "")).strip()}
    config._url("address", c["url"])
    try:
        await notify.send(c, "Aheadline", "This is a test. Messages arrive.")
    except (OSError, asyncio.TimeoutError, __import__("aiohttp").ClientError) as e:
        raise ConfigError(f"The message could not be sent: {e or type(e).__name__}") from None
    return reply({"ok": True})


# --- translation ------------------------------------------------------------------------------------

async def translate_state(request):
    """Translation: installed languages, and which feeds wait for one."""
    service = request.app[SERVICE]
    t, feeds = service.radar.translator, defaultdict(list)
    for s in service.cfg["sources"].values():
        for n, f in s.get("feeds", {}).items():
            if isinstance(f, dict) and f.get("lang") and s["enabled"]:
                feeds[f["lang"]].append(n)
    have = await asyncio.to_thread(t.installed)
    return reply({"available": translate.available(), "languages": [
        {"code": c, "name": n, "feeds": feeds.get(c, []), "installed": c in have, "on": c in service.cfg["translate"]["languages"], "progress": t.progress.get(c),
         "waiting": len(t.queue.get(c, ())), "size": translate.size(t.folder / c) if c in have else 0, "done": t.stats[c]["n"], "skipped": t.stats[c]["skipped"], "error": t.stats[c]["error"],
         "speed": round(t.stats[c]["n"] / t.stats[c]["seconds"], 1) if t.stats[c]["seconds"] else None} for c, n in translate.LANGUAGES.items()]})


async def _languages(request, lang, on):
    service = request.app[SERVICE]
    codes = [c for c in service.cfg["translate"]["languages"] if c != lang] + ([lang] if on else [])
    async with request.app[LOCK]:
        await asyncio.to_thread(config.edit, service.path, config.change_for("translate", {"languages": codes}))
    service.reload()


async def translate_install(request):
    """Load or remove a language. Runs as a job."""
    service, lang = request.app[SERVICE], str((await body(request)).get("lang"))

    async def work():
        t = service.radar.translator
        if not translate.available():
            raise ConfigError("The packages for translation are missing. On the Pi, run: cd ~/aheadline && .venv/bin/python -m pip install -r requirements-translate.txt, then restart Aheadline.")
        if lang not in t.installed():
            await t.install(lang)
        await _languages(request, lang, True)
    return _background(request, work())


async def translate_switch(request):
    """Switch translation on or off."""
    data = await body(request)
    lang = str(data.get("lang"))
    if lang not in translate.LANGUAGES:
        raise ConfigError("unknown language")
    await _languages(request, lang, bool(data.get("on")))
    if data.get("remove"):
        await asyncio.to_thread(request.app[SERVICE].radar.translator.remove, lang)
    return reply({"ok": True})


async def translate_try(request):
    """Translate one sentence, to see how good it is."""
    data, t = await body(request), request.app[SERVICE].radar.translator
    lang, text = str(data.get("lang")), str(data.get("text", ""))[:300].strip()
    if lang not in t.installed() or not text:
        raise ConfigError("Install the language first, then enter a headline.")

    async def work():
        try:
            return (await t._ask(lang, [text]))[0]
        except RuntimeError as e:
            raise ConfigError(f"This did not work: {e}") from None
    return _background(request, work())


# --- system -----------------------------------------------------------------------------------------

def _first(path, default=""):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def _memory(pid):
    text = _first(f"/proc/{pid}/status")
    return int(text.split("VmRSS:")[1].split()[0]) * 1024 if "VmRSS:" in text else 0


def _system(service):
    database = service.cfg["database"]
    mem = {k: int(v.split()[0]) * 1024 for k, _, v in (l.partition(":") for l in _first("/proc/meminfo").splitlines()) if v.split()}
    temperature = _first("/sys/class/thermal/thermal_zone0/temp")
    disk = shutil.disk_usage(Path(database).resolve().parent)
    db = _read(database)
    try:
        counts = dict(db.execute("SELECT source, SUM(n) FROM volume WHERE hour>=? GROUP BY source", (time.time() // 3600 - 24,)).fetchall())
    finally:
        db.close()
    return {
        "model": _first("/proc/device-tree/model").strip("\0") or platform.machine(), "host": platform.node(),
        "python": platform.python_version(), "up": time.time() - service.started, "load": os.getloadavg()[0] / (os.cpu_count() or 1),
        "temperature": int(temperature) / 1000 if temperature.isdigit() else None,
        "memory": {"total": mem.get("MemTotal"), "free": mem.get("MemAvailable"), "own": sum(_memory(p) for p in [os.getpid(), *(x.process.pid for x in (service.desk, hands.hands) if x and x.process)])},
        "disk": {"total": disk.total, "free": disk.free}, "copy": keep_.state(database),
        "database": sum(f.stat().st_size for f in Path(database).parent.glob(Path(database).name + "*")),
        "speed": service.speed.summary(), "requests": service.manners.summary(), "tunnel": {"on": service.cfg["wireguard"]["enabled"], "state": service.tunnel.state, "text": service.tunnel.text},
        "sources": [{"name": n, "kind": service.radar.kinds[n], **h, "items": counts.get(n, 0)} for n, h in service.radar.health.items()]
        if service.radar else [], "version": health.VERSION}


async def system(request):
    """State of the program and the computer: memory, load, speed, processes, disk."""
    return reply(await asyncio.to_thread(_system, request.app[SERVICE]))


async def reconnect(request):
    """Connect all sources again, and forget that a site had refused."""
    request.app[SERVICE].manners.forget()
    request.app[SERVICE].reload()
    return reply({"ok": True})


# --- start ------------------------------------------------------------------------------------------

FILES = {}
TYPES = {".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".html": "text/html", ".svg": "image/svg+xml", ".woff2": "font/woff2"}


def _file(name):
    """(type, content, compressed content, fingerprint), read and compressed only once."""
    stamp = (STATIC / name).stat().st_mtime_ns
    if name not in FILES or FILES[name][0] != stamp:
        raw, kind = (STATIC / name).read_bytes(), TYPES.get(Path(name).suffix, "application/octet-stream")
        if name == "index.html":                    # the address of each file changes with its content, so a browser may keep it for good
            raw = raw.replace(b"/static/", f"/static/{_edition()}/".encode())
        FILES[name] = stamp, (kind, raw, gzip.compress(raw, 6) if "font" not in kind and "octet" not in kind else None, f'"{hashlib.sha256(raw).hexdigest()[:20]}"')
    return FILES[name][1]


def _edition():
    """A name for all files of the page together."""
    if "" not in FILES:
        FILES[""] = hashlib.sha256(b"".join(f.name.encode() + f.read_bytes() for f in sorted(STATIC.iterdir()) if f.is_file())).hexdigest()[:12]
    return FILES[""]


def _send(request, name, forever=False):
    # Not web.FileResponse with compression: it adds stray bytes to "not modified", which spoil the next answer on the same connection.
    kind, raw, small, mark = _file(name)
    headers = {"Cache-Control": "private, max-age=31536000, immutable" if forever else "no-cache", "ETag": mark, "Vary": "Accept-Encoding"}
    if mark in request.headers.get("If-None-Match", ""):
        return web.Response(status=304, headers=headers)
    if small and "gzip" in request.headers.get("Accept-Encoding", ""):
        return web.Response(body=small, content_type=kind, headers={**headers, "Content-Encoding": "gzip"}, charset=None if "font" in kind else "utf-8")
    return web.Response(body=raw, content_type=kind, headers=headers, charset=None if "font" in kind or "octet" in kind else "utf-8")


async def page(request):
    """The page itself, a single HTML file. Everything else is loaded by its scripts."""
    return _send(request, "index.html")


async def static(request):
    """Scripts, styles, fonts and maps of the page. With an edition in the address the browser may keep them for a year."""
    name, edition = request.match_info["name"], request.match_info.get("edition")
    if name not in NAMES:
        raise web.HTTPNotFound()
    return _send(request, name, edition == _edition())


NAMES = {f.name for f in STATIC.iterdir() if f.is_file()}
OOPS = []
SERVICE = web.AppKey("service", object)
DOORMAN = web.AppKey("doorman", door.Doorman)
SESSIONS = web.AppKey("sessions", door.Sessions)
READY = web.AppKey("ready", ready.Ready)
LOCK = web.AppKey("lock", asyncio.Lock)
JOBS = web.AppKey("jobs", dict)


async def start(service):
    await asyncio.to_thread(lambda: [_file(n) for n in NAMES])          # all files of the page are ready in memory
    a = web.Application(middlewares=[guard], client_max_size=2**20)
    a[SERVICE], a[DOORMAN], a[LOCK], a[JOBS], a[SESSIONS] = service, door.Doorman(), asyncio.Lock(), {}, door.Sessions(service.cfg["database"])
    a[GUESTS], a[FEEDBACK] = door.Guests(service.cfg["database"]), door.Feedback(service.cfg["database"])
    a[READY] = service.pages = service.pages or ready.Ready(_make(service), lambda: service.assistant.touched)         # only used without the desk
    a.add_routes([*shown(_from_desk),
        web.get("/", page), web.get("/static/{name}", static), web.get("/static/{edition:[0-9a-f]{12}}/{name}", static), web.get("/api/hello", hello), web.post("/api/login", login),
        web.post("/api/logout", logout), web.get("/api/guests", guests), web.post("/api/guests", guests_change), web.post("/api/feedback", feedback), web.get("/api/about", about), web.post("/api/password", change_password), web.get("/api/sessions", sessions), web.post("/api/sessions/end", end_session), web.get("/api/meta", meta),
        web.get("/api/tunnel", tunnel_state), web.post("/api/tunnel", tunnel_change), web.post("/api/tunnel/test", tunnel_test), web.post("/api/tunnel/compare", tunnel_compare), web.post("/api/oops", page_error),
        web.post("/api/plants/file", add_places), web.post("/api/plants", change_places), web.post("/api/check", correct), web.get("/api/settings", settings),
        web.post("/api/settings", change), web.post("/api/test", test), web.get("/api/system", system),
        web.post("/api/reconnect", reconnect), web.get("/api/llm", llm_state), web.post("/api/llm/key", llm_key),
        web.post("/api/llm/models", llm_models), web.post("/api/llm/test", llm_test), web.post("/api/llm/estimate", llm_estimate), web.post("/api/ask", llm_ask),
        web.get("/api/meaning", meaning_state), web.post("/api/meaning", meaning_switch), web.post("/api/story/{id:\\d+}/analysis", analyse_story), web.post("/api/web/analysis", web_analysis), web.get("/api/search", search), web.get("/api/health", feed_health), web.get("/api/log", log_lines), web.get("/api/report", report),
        web.post("/api/discover", discover), web.post("/api/key", save_secret), web.post("/api/alerts/test", test_alert),
        web.get("/api/translate", translate_state), web.post("/api/translate/install", translate_install), web.post("/api/translate/switch", translate_switch),
        web.post("/api/translate/try", translate_try), web.post("/api/briefing", write_briefing), web.get("/api/job/{id:\\w+}", job)])
    runner = web.AppRunner(a, access_log=None, shutdown_timeout=2)
    await runner.setup()
    w, runners = service.cfg["web"], [runner]
    host, port, context, service.mark = w["host"], w["port"], None, ""
    try:
        if w["https"]:
            port = w["https_port"]
            context, service.mark = await asyncio.to_thread(door.certificate, service.cfg["database"])
        await web.TCPSite(runner, host, port, ssl_context=context).start()
        if context:                                 # the old address leads to the encrypted one
            runners.append(web.AppRunner(_forward(port), access_log=None, shutdown_timeout=1))
            await runners[1].setup()
            await web.TCPSite(runners[1], host, port := w["port"]).start()
    except OSError as e:
        for r in runners:
            await r.cleanup()
        raise ConfigError(f"port {port} is not available ({e.strerror}); another program uses it, or Aheadline already runs. "
                          f"Change `port` under `web` in {service.path}") from None
    log.info("dashboard on http%s://%s.local:%s", "s" if context else "", platform.node(), w["https_port"] if context else port)
    if context:
        log.info("fingerprint of the certificate (SHA-256): %s", service.mark)
    if not door.stored(service.cfg["database"]):
        log.warning("no password set yet, so the page stays locked. Run: .venv/bin/python -m aheadline password")
    asyncio.get_running_loop().run_in_executor(None, _settings_file, service.path)
    return runners


def _forward(port):
    """Sends whoever comes without encryption to the same page with it."""
    async def go(request):
        name = request.host.rsplit(":", 1)[0] if request.host.count(":") == 1 else request.host
        if not name or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-[]:" for c in name):
            raise web.HTTPBadRequest()
        if request.path == "/api/hello":            # for the installer, which only wants to know whether we are there
            return web.json_response({"https": port})
        raise web.HTTPTemporaryRedirect(f"https://{name}:{port}/")
    a = web.Application(client_max_size=1024)
    a.router.add_route("*", "/{path:.*}", go)
    return a
