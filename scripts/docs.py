"""Keeps the reference parts of the documentation in step with the program.

    python scripts/docs.py            writes THIRD_PARTY.md and fills the marked parts of docs/*.md
    python scripts/docs.py --check    only says whether something is out of date (the tests do the same)

A marked part begins with <!-- made: name --> and ends with <!-- end: name -->. What stands between them is made here from the
code, so please change it there. Everything else in docs/ is written by hand.
"""
import ast
import inspect
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ruamel.yaml  # noqa: E402

from aheadline import door, licences, sources, store, web  # noqa: E402

# Addresses in the source files that are only links for the reader. The program itself never goes there.
LINKS = {"bsky.app", "nvd.nist.gov", "purl.org", "www.marinetraffic.com", "www.windy.com", "globe.adsb.fi", "adsb.fi", "polymarket.com", "portwatch.imf.org", "www.belgiantrain.be", "www.sbb.ch", "portalpasazera.pl",
         "www.bdz.bg", "www.ns.nl", "www.renfe.com", "www.sncf-voyageurs.com", "www.vr.fi", "www.swpc.noaa.gov", "ioda.inetintel.cc.gatech.edu", "www.miteco.gob.es", "www.nve.no", "global-flood.emergency.copernicus.eu",
         "www.w3.org", "azure.status.microsoft", "status.salesforce.com", "www.autobahn.de", "www.wikidata.org", "www.ransomware.live", "apps.apple.com"}
ALSO = {"air_emergencies": {"opendata.adsb.fi"}, "airspace": {"opendata.adsb.fi"}, "military_flights": {"opendata.adsb.fi"}, "flights": {"opendata.adsb.fi"}}       # the address stands in planes.py
KEYS = {"gas_storage": "free key"}
PACE = {"investors": "once a quarter for each", "ownership": "every two weeks for each company", "stock_prices": "every 30 minutes, only what somebody looks at or follows", "flights": "10 minutes, only planes in stories"}
ABOUT = {"warnungen": "Civil protection warnings in Germany (NINA)", "hacker_news": "What programmers discuss right now (Hacker News)"}
# What each table is for, and how long its rows stay. The tests make sure that none is missing.
TABLES = {
    "items": ("What came in: headlines, posts, edits, filings. Raw material for stories and early signals", "6 to 72 hours, depending on the source; headlines of a story move to `archive`"),
    "stories": ("One row per story: place, topic, companies, certainty, impact, headlines, state", "for good, or as long as set under Storage"),
    "archive": ("The best headlines of older stories", "like the story"),
    "story_search": ("Full-text index over titles and words of all stories (SQLite FTS5)", "like the story"),
    "story_ai": ("What a language model wrote about a story", "like the story"),
    "kin": ("Similar older stories, found by meaning", "30 days"),
    "deals": ("Takeovers and stakes recognised in headlines", "400 days"),
    "pulse": ("Standing of the biggest topics, hour by hour. Basis of Rising and of the forecasts", "35 days"),
    "forecasts": ("Every chance that was given, when it is due and what came of it", "400 days"),
    "claims": ("What was claimed about certainty, signals and prices, and the result of the later check", "for good"),
    "fixes": ("Your corrections", "like the story"),
    "reviews": ("Stories you judged, drawn by chance or while reading. Basis of the accuracy", "for good"),
    "alerts": ("Early signals with their evidence", "until you delete them"),
    "volume": ("Items per source and hour, to notice silence", "with the early signals"),
    "baseline": ("How often a word usually appears, per kind of source", "renewed constantly"),
    "searched": ("What was searched for, per day and country, to recognise routine", "60 days"),
    "notes": ("Records that are not stories: searches, exploited holes, calendars, listings, travel warnings", "60 days"),
    "sensors": ("Readings that deserve attention, with usual value, severity and certainty", "as long as stories"),
    "gauges": ("The latest value of everything that is measured, with its usual value and trend", "45 days"),
    "prices": ("Time series: energy, daily closing prices, counts of articles, own counts", "about four years; own counts 45 days, article counts 60 days; the long daily series stay"),
    "quotes": ("Latest prices of stocks, currencies and indices", "30 days"),
    "vehicles": ("Ships and planes that a story names or that sent an emergency code", "as long as stories; military 72 hours"),
    "tracks": ("Their positions", "as long as stories; military 36 hours"),
    "stakes": ("Who owns how much of whom, with the source", "renewed; about every two weeks or once a quarter"),
    "things": ("Your own places, their regions, brands and owners", "until you remove them"),
    "links": ("What ties these things together, with a weight", "until you remove them"),
    "briefings": ("Briefings", "as long as stories"),
    "llm_calls": ("Tokens per day, job and model. Basis of the daily limit and the cost", "for good, a few rows a day"),
    "health": ("State of each source", "current"),
    "feed_health": ("State of each single feed, across restarts", "current"),
    "sent": ("Which developments already caused a message to the phone", "as long as stories"),
    "meta": ("Small facts about the database itself", "current"),
}


def row(*cells):
    return "| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in cells) + " |"


def every(seconds):
    if not seconds:
        return "live"
    for size, one, many in ((604800, "week", "weeks"), (86400, "day", "days"), (3600, "hour", "hours"), (60, "minute", "minutes")):
        if seconds >= size:
            n = seconds / size
            return f"every {one}" if n == 1 else f"{n:g} {many}"
    return f"{seconds} seconds"


def settings():
    return ruamel.yaml.YAML(typ="safe").load((ROOT / "config.default.yaml").read_text(encoding="utf-8"))


def hosts(text):
    return set(re.findall(r"(?:https?|wss)://([a-z0-9.-]+\.[a-z]{2,})", str(text)))


def made_sources():
    cfg, out = settings()["sources"], [row("Source", "What it reads", "Hosts", "How often", "Use"), row(*["---"] * 5)]
    for name, cls in sorted(sources.available().items()):
        if name in ("rss", "json_api"):
            continue
        text = Path(inspect.getsourcefile(cls)).read_text(encoding="utf-8")
        about = (inspect.getdoc(inspect.getmodule(cls)) or "").split("\n\n")[0].replace("\n", " ")
        mine = {n: s for n, s in cfg.items() if s["type"] == name}
        where = (hosts(text) - LINKS | ALSO.get(name, set()) | {h for s in mine.values() for v in s.values() for h in hosts(v)}) or {str(x) for s in mine.values() for x in s.get("servers", cls.defaults.get("servers", []))}
        use = licences.USES[licences.SOURCES[name][0]] if name in licences.SOURCES else ""
        out.append(row(f"`{name}`", re.split(r"(?<=[a-z)])\. (?!Louis)", about)[0].rstrip("."), ", ".join(sorted(where)), PACE.get(name) or every(cls.defaults.get("refresh") or cls.defaults.get("interval")) + (f", {KEYS[name]}" if name in KEYS else ""), use))
    for name, s in cfg.items():
        if s["type"] == "json_api":
            out.append(row(f"`{name}`", ABOUT.get(name, "A web service that returns a list") + ", read by the general type `json_api`", ", ".join(sorted(hosts(s["url"]))), every(s.get("interval", 300)), licences.USES[licences.SOURCES["json_api"][0]] if "json_api" in licences.SOURCES else ""))
    return out


def made_feeds():
    out = [row("Group", "Feeds", "How often", "Hosts"), row(*["---"] * 4)]
    for name, s in settings()["sources"].items():
        if s["type"] == "rss":
            urls = [f["url"] if isinstance(f, dict) else f for f in s["feeds"].values()]
            out.append(row(f"`{name}`" + ("" if s.get("enabled", True) else " (off)"), len(urls), every(s.get("interval", 300)), ", ".join(sorted({h.removeprefix("www.") for h in hosts(urls)}))))
    return out


def handlers():
    text = Path(web.__file__).read_text(encoding="utf-8")
    about = {n.name: (ast.get_docstring(n) or "").split("\n")[0] for n in ast.parse(text).body if isinstance(n, ast.AsyncFunctionDef)}
    first = text[text.index('pages = {"/api/overview"'):]
    found = [("GET", p, h) for p, h in re.findall(r'"(/api/[^"]+)": (\w+)', first[:first.index("return [")])] + [(m.upper(), p, h) for m, p, h in re.findall(r'web\.(get|post)\("([^"]+)", (\w+)\)', text)]
    plain = lambda p: re.sub(r"\{(\w+):[^/]*\}(?=/|$)", r"{\1}", p.replace("\\\\", "\\"))
    return [(m, plain(p), h, about.get(h, "")) for m, p, h in found]


def made_routes():
    out = [row("Method", "Address", "What it does", "Who"), row(*["---"] * 4)]
    for method, path, _, about in sorted(handlers(), key=lambda x: (x[1].startswith("/api/"), x[1], x[0])):
        example = re.sub(r"\{\w+\}", "1", path)
        who = "everybody" if path in web.OPEN or not path.startswith("/api/") else "you and guests" if door.GUEST.fullmatch(example) and (method == "GET" or path in web.SAFE) else "you"
        out.append(row(method, f"`{path}`", about, who))
    return out


def tables():
    """As the program really makes them, with the columns that were added later."""
    with tempfile.TemporaryDirectory() as folder:
        s = store.Store(Path(folder) / "x.db")
        try:
            names = [n for n, in s.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'story_search_%'")]
            return {n: [r[1] for r in s.db.execute(f"PRAGMA table_info({n})")] for n in names}
        finally:
            s.db.close()


def made_tables():
    return [row("Table", "Columns", "What is in it", "How long"), row(*["---"] * 4)] + [row(f"`{t}`", ", ".join(f"`{c}`" for c in columns), *TABLES[t]) for t, columns in sorted(tables().items(), key=lambda x: list(TABLES).index(x[0]))]


def made_modules():
    out = [row("File", "What it does"), row("---", "---")]
    for f in sorted((ROOT / "aheadline").glob("*.py")):
        if f.name != "__init__.py":
            about = (ast.get_docstring(ast.parse(f.read_text(encoding="utf-8"))) or "").split("\n\n")[0].replace("\n", " ")
            out.append(row(f"`{f.name}`", about.removeprefix("Command line: ")))
    return out


PARTS = {"sources": made_sources, "feeds": made_feeds, "routes": made_routes, "tables": made_tables, "modules": made_modules}


def files():
    """Everything that is made: path -> text."""
    out = {ROOT / "THIRD_PARTY.md": licences.document()}
    for f in sorted((ROOT / "docs").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        for name in re.findall(r"<!-- made: (\w+) -->", text):
            begin, end = f"<!-- made: {name} -->", f"<!-- end: {name} -->"
            head, rest = text.split(begin, 1)
            text = "\n".join([head + begin, *PARTS[name](), end]) + rest.split(end, 1)[1]
        out[f] = text
    return out


if __name__ == "__main__":
    old = [f for f, text in files().items() if not f.exists() or f.read_text(encoding="utf-8") != text]
    if "--check" in sys.argv:
        print("\n".join(f"out of date: {f.relative_to(ROOT)}" for f in old) or "everything is current")
        sys.exit(bool(old))
    for f, text in files().items():
        if f in old:
            f.write_text(text, encoding="utf-8")
            print("written:", f.relative_to(ROOT))
