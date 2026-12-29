"""Reads, checks and changes config.yaml. Changes keep your comments and a backup of the old file."""
import io
import os
import re
import shutil
import socket
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from . import VERSION, analyse, detect, licences, sources, views
from .core import KINDS
from .translate import LANGUAGES

RESERVED = {"type", "enabled", "kind", "retention_hours", "on_map"}
LLM = {"enabled": False, "provider": "anthropic", "url": "", "model": "", "language": "English", "improve": True, "situation": True, "analysis": True, "stories": True, "every_minutes": 10,
       "briefings": [7, 18], "daily_tokens": 300000, "price_input": None, "price_output": None}
WIREGUARD = {"enabled": False, "when_down": "pause", "direct": []}       # keys and server are in data/wireguard.json
ALERTS = {"enabled": False, "url": "", "min_impact": 60, "min_certainty": 65, "most_a_day": 6, "quiet": [22, 7], "only_view": ""}
PROVIDERS = ("anthropic", "openai", "xai", "google", "mistral", "openrouter", "ollama", "custom")
TOPIC_WEIGHTS = {"conflict": 1.0, "disaster": 1.0, "politics": 1.0, "economy": 1.0, "cyber": 1.0, "tech": 0.9,
                 "health": 0.9, "crime": 0.5, "culture": 0.2, "other": 0.5}
PLACEHOLDER = "you@example.com"     # stood in the settings before version 1.1
CONTACT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://[\w.-]+(?::\d+)?(?:/[\w./~%?=&#-]*)?")
V2_SOURCES = """gdelt gdelt_other_languages news_us news_europe news_china news_asia news_middle_east news_latin_america news_africa
    news_markets disasters earthquakes warnungen cert_bund sec_filings bluesky wikipedia hacker_news polymarket""".split()   # may have been deleted
V3_SOURCES = """news_energy news_transport news_security news_institutions power_prices home_energy fuel_prices fred flights ships cisa""".split()
V4_SOURCES = "stock_prices sea_passages internet_outages space_weather air_emergencies".split()
V5_SOURCES = "news_fashion news_local gas_storage".split()
V7_SOURCES = "news_cyber cloud_status ransomware listings exploited google_trends bluesky_trends mastodon_links".split()
V9_SOURCES = "port_countries rivers_world trains agenda ownership filings wiki_views news_more_countries".split()
V11_SOURCES = "telecom investors".split()
V8_SOURCES = "ports airspace military_flights fleet airports_us weather reservoirs rivers rail motorways".split()
# Feeds that version 3 added to groups which already existed. Everything else that is new has a group of its own.
ADDED = {"news_us": ["Axios", "The Hill"], "news_europe": ["Meduza", "Moscow Times", "Notes from Poland"],
         "news_asia": ["Nikkei Asia", "The Diplomat", "Straits Times", "Dawn"], "news_latin_america": ["Rio Times"],
         "news_africa": ["Premium Times", "Daily Maverick"]}


class ConfigError(Exception):
    pass


def _number(where, value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ConfigError(f"{where} must be a number from {low} to {high}, not '{value}'")
    return value


def _url(where, value):
    if not isinstance(value, str) or not re.match(r"(?:https?|wss?)://[^\s/]+", value):
        raise ConfigError(f"{where}: '{value}' is not a web address")


def contact_of(cfg):
    """The contact that the person has set, also from the settings of versions before 1.1, where it was part of user_agent. '' if there is none."""
    value = str(cfg.get("contact") or "").strip()
    if not value and (m := re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", str(cfg.get("user_agent", "")))):
        value = m[0]
    if value and not CONTACT.fullmatch(value):
        raise ConfigError(f"contact: '{value}' is neither an email address nor a web address")
    return "" if value == PLACEHOLDER else value


def parse(text, path="config.yaml", expand=True):
    """Text to a complete, checked configuration. Raises ConfigError with a readable message."""
    def env(m):
        if not expand:
            return "x"
        if m[1] not in os.environ:
            raise ConfigError(f"{path} uses ${{{m[1]}}}, but that environment variable is not set")
        return os.environ[m[1]]

    body = "\n".join("" if line.lstrip().startswith("#") else line for line in text.splitlines())
    try:
        cfg = YAML(typ="safe").load(re.sub(r"\$\{(\w+)\}", env, body)) or {}
    except YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise ConfigError(f"{path} is not valid YAML" + (f", line {mark.line + 1}" if mark else "")
                          + f": {getattr(e, 'problem', None) or e}") from None
    if not isinstance(cfg, dict):
        raise ConfigError(f"{path} must contain settings, not just text")
    cfg["contact"] = contact_of(cfg)
    cfg["user_agent"] = f"aheadline/{VERSION}" + (f" ({cfg['contact']})" if cfg["contact"] else "")

    types = sources.available()
    for key in ("sources", "web", "regions", "topics", "stocks", "detector", "llm", "views", "translate", "alerts", "wireguard", "meaning"):
        if not isinstance(cfg.get(key) or {}, dict):
            raise ConfigError(f"'{key}' must be a block of settings")
        cfg[key] = cfg.get(key) or {}
    for name, s in cfg["sources"].items():
        if not isinstance(s, dict) or s.get("type") not in types:
            kind = s.get("type") if isinstance(s, dict) else s
            raise ConfigError(f"source '{name}': unknown type '{kind}', available: {', '.join(types)}")
        cls = types[s["type"]]
        s.setdefault("enabled", True)
        s.setdefault("kind", cls.kind)
        s.setdefault("retention_hours", 6 if s["kind"] == "social" else 72)
        s.setdefault("on_map", s["kind"] in ("news", "records"))
        if (s["kind"] == "data") != (cls.kind == "data"):
            raise ConfigError(f"source '{name}': kind '{s['kind']}' does not fit the type '{s['type']}'")
        if s["kind"] not in KINDS:
            raise ConfigError(f"source '{name}': unknown kind '{s['kind']}', available: {', '.join(KINDS)}")
        _number(f"source '{name}': retention_hours", s["retention_hours"], 1, 10**7)
        unknown = set(s) - RESERVED - set(cls.defaults)
        if unknown:
            raise ConfigError(f"source '{name}': unknown option {', '.join(sorted(unknown))}; "
                              f"'{s['type']}' accepts {', '.join(cls.defaults)}")
        for option, default in cls.defaults.items():
            if option not in s:
                continue
            where, value = f"source '{name}': {option}", s[option]
            if isinstance(default, bool) or isinstance(default, (list, dict)):
                if not isinstance(value, type(default)) and not (default == {} and value is None):
                    raise ConfigError(f"{where} must be a {'yes or no' if isinstance(default, bool) else 'list' if isinstance(default, list) else 'block'}")
            elif isinstance(default, (int, float)):
                _number(where, value, 30 if option == "interval" else -10**9, 10**9)
            elif option == "url":
                _url(where, value)
        for outlet, feed in (s.get("feeds") or {}).items():
            _url(f"feed '{outlet}'", feed.get("url") if isinstance(feed, dict) else feed)
            country = feed.get("country") if isinstance(feed, dict) else None
            if country and country not in analyse.countries():
                raise ConfigError(f"feed '{outlet}': '{country}' is not a two-letter country code")
            if isinstance(feed, dict) and feed.get("topic") and feed["topic"] not in analyse.TOPICS:
                raise ConfigError(f"feed '{outlet}': topic '{feed['topic']}' is not one of {', '.join(analyse.TOPICS)}")
            if isinstance(feed, dict) and feed.get("lang") and feed["lang"] != "en" and feed["lang"] not in LANGUAGES:
                raise ConfigError(f"feed '{outlet}': language '{feed['lang']}' is not one of en, {', '.join(LANGUAGES)}")
        if s["type"] == "rss" and not s.get("feeds"):
            s["feeds"] = {}

    given = cfg["detector"]
    unknown = set(given) - set(detect.DEFAULTS)
    if unknown:
        raise ConfigError(f"detector: unknown option {', '.join(sorted(unknown))}")
    cfg["detector"] = {}
    for k, default in detect.DEFAULTS.items():
        value = given.get(k, default)
        if isinstance(default, dict):
            value = {**default, **(value or {})}
            for option in value:
                _number(f"detector: {k}: {option}", value[option], 1, 10**6)
        elif not isinstance(default, bool):
            _number(f"detector: {k}", value, 0, 10**6)
        cfg["detector"][k] = value

    for region, value in cfg["regions"].items():
        if region not in analyse.REGIONS:
            raise ConfigError(f"unknown region '{region}', available: {', '.join(analyse.REGIONS)}")
        _number(f"region '{region}'", value, 0, 2)
    cfg["regions"] = {**dict.fromkeys(analyse.REGIONS, 1.0), **cfg["regions"]}
    for topic, value in cfg["topics"].items():
        if topic not in TOPIC_WEIGHTS:
            raise ConfigError(f"unknown topic '{topic}', available: {', '.join(TOPIC_WEIGHTS)}")
        _number(f"topic '{topic}'", value, 0, 2)
    cfg["topics"] = {**TOPIC_WEIGHTS, **cfg["topics"]}
    cfg["watchlist"] = [str(w) for w in cfg.get("watchlist") or []]
    stocks = cfg["stocks"]
    if not isinstance(stocks.get("follow") or [], list) or not isinstance(stocks.get("extra") or {}, dict):
        raise ConfigError("stocks: follow must be a list and extra a block")
    cfg["stocks"] = {"follow": [str(t) for t in stocks.get("follow") or []], "extra": stocks.get("extra") or {}}
    cfg["web"] = {"enabled": True, "host": "0.0.0.0", "port": 8080, "https": False, "https_port": 8443, "public": "", "shared": False, "imprint": "", "privacy": "", **cfg["web"]}
    for key in ("port", "https_port"):
        _number(f"web: {key}", cfg["web"][key], 1, 65535)
    if not isinstance(cfg["web"]["https"], bool) or cfg["web"]["https"] and cfg["web"]["port"] == cfg["web"]["https_port"]:
        raise ConfigError("web: https must be true or false, and the two ports must differ")
    web = cfg["web"]
    if web["public"] and not re.fullmatch(r"(?=.{4,253}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", str(web["public"])):
        raise ConfigError("web: public must be a name such as radar.example.org, without https and without a port")
    if not isinstance(web["shared"], bool):
        raise ConfigError("web: shared must be true or false")
    for key in ("imprint", "privacy"):
        if web[key]:
            _url(f"web: {key}", web[key])
    if web["public"]:                               # a proxy with a real certificate stands in front, nobody else gets in directly
        web["host"], web["https"] = "127.0.0.1", False
    for s in cfg["sources"].values() if web["shared"] or web["public"] else ():
        if s["enabled"] and licences.private(s["type"]):
            s["enabled"], s["paused"] = False, "only for private use"
    cfg["views"] = views.parse(cfg["views"], ConfigError)
    codes = cfg["translate"].get("languages") or []
    if not isinstance(codes, list) or set(codes) - set(LANGUAGES) or set(cfg["translate"]) - {"languages"}:
        raise ConfigError(f"translate: languages must be a list from {', '.join(LANGUAGES)}")
    cfg["translate"] = {"languages": codes}
    if set(cfg["meaning"]) - {"enabled"} or not isinstance(cfg["meaning"].get("enabled", False), bool):
        raise ConfigError("meaning: only enabled, true or false")
    cfg["meaning"] = {"enabled": False, **cfg["meaning"]}
    cfg["archive_days"] = cfg.get("archive_days") or 0
    _number("archive_days", cfg["archive_days"], 0, 36500)
    if set(cfg["alerts"]) - set(ALERTS):
        raise ConfigError(f"alerts: unknown option {', '.join(sorted(set(cfg['alerts']) - set(ALERTS)))}")
    a = cfg["alerts"] = {**ALERTS, **cfg["alerts"]}
    if a["url"]:
        _url("alerts: url", a["url"])
    for key, high in (("min_impact", 100), ("min_certainty", 100), ("most_a_day", 50)):
        _number(f"alerts: {key}", a[key], 0, high)
    if not isinstance(a["quiet"], list) or len(a["quiet"]) != 2 or not all(isinstance(h, int) and 0 <= h <= 23 for h in a["quiet"]):
        raise ConfigError("alerts: quiet must be two hours, for example [22, 7]")
    if a["only_view"] and a["only_view"] not in cfg["views"]:
        raise ConfigError(f"alerts: there is no view '{a['only_view']}'")
    w = cfg["wireguard"] = {**WIREGUARD, **cfg["wireguard"]}
    if set(w) - set(WIREGUARD) or w["when_down"] not in ("pause", "direct") or not isinstance(w["enabled"], bool) or not isinstance(w["direct"], list):
        raise ConfigError("wireguard: accepts enabled (yes or no), when_down (pause or direct) and direct (a list of sources or sites)")
    w["direct"] = [str(x).strip().lower() for x in w["direct"] if str(x).strip()]
    llm = cfg["llm"]
    if set(llm) - set(LLM):
        raise ConfigError(f"llm: unknown option {', '.join(sorted(set(llm) - set(LLM)))}")
    llm = cfg["llm"] = {**LLM, **llm}
    if llm["provider"] not in PROVIDERS:
        raise ConfigError(f"llm: unknown provider '{llm['provider']}', available: {', '.join(PROVIDERS)}")
    if llm["url"]:
        _url("llm: url", llm["url"])
    _number("llm: every_minutes", llm["every_minutes"], 5, 1440)
    _number("llm: daily_tokens", llm["daily_tokens"], 0, 10**9)
    for key in ("price_input", "price_output"):
        if llm[key] is not None:
            _number(f"llm: {key}", llm[key], 0, 10000)
    if not isinstance(llm["briefings"], list) or not all(isinstance(h, int) and 0 <= h <= 23 for h in llm["briefings"]):
        raise ConfigError("llm: briefings must be a list of hours from 0 to 23")
    for key in ("model", "language"):
        llm[key] = str(llm[key] or "")[:100]
    cfg["database"] = str(cfg.get("database") or ("data/radar.db" if Path("data/radar.db").exists() else "data/aheadline.db"))     # the first name, up to 1.3
    return cfg


def load(path):
    try:
        return parse(Path(path).read_text(encoding="utf-8"), str(path))
    except FileNotFoundError:
        raise ConfigError(f"{path} not found. Run `bash setup.sh` in the Aheadline folder first") from None


# --- changing the file ------------------------------------------------------------------------------

def _editor():
    y = YAML()
    y.preserve_quotes, y.width = True, 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def write(path, text):
    """Check first, keep a backup, then replace the file in one step so it is never half written."""
    parse(text, "config.yaml")
    path = Path(path)
    if path.exists():
        shutil.copy2(path, path.with_suffix(".yaml.bak"))
    tmp = path.with_suffix(".yaml.new")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def edit(path, change):
    """Apply change(document) to config.yaml, keeping comments and layout."""
    y = _editor()
    doc = y.load(Path(path).read_text(encoding="utf-8"))
    change(doc)
    out = io.StringIO()
    y.dump(doc, out)
    write(path, out.getvalue())


def _name(text):
    name = re.sub(r"[^\w\-. ]+", "", str(text or "")).strip()
    if not name or len(name) > 60:
        raise ConfigError("please enter a name (letters, digits, spaces, up to 60 characters)")
    return name


def change_for(op, d):
    """The edits the web interface offers. Returns a function for edit()."""
    def source(doc):
        name = str(d.get("source", ""))
        if name not in (doc.get("sources") or {}):
            raise ConfigError(f"there is no source '{name}'")
        return doc["sources"][name]

    def switch(doc):
        source(doc)["enabled"] = bool(d["enabled"])

    def put_source(doc):
        options = d.get("options")
        if not isinstance(options, dict):
            raise ConfigError("the source needs options")
        name = _name(d.get("source")).replace(" ", "_")
        if d.get("new") and name in (doc.get("sources") or {}):
            raise ConfigError(f"there is already a source '{name}'")
        old = doc.setdefault("sources", {}).get(name)
        if old is None:
            doc["sources"][name] = options
        else:
            for k in [k for k in old if k not in options]:
                del old[k]
            for k, v in options.items():
                if old.get(k) != v:
                    old[k] = v

    def drop_source(doc):
        source(doc)
        del doc["sources"][str(d["source"])]

    def put_feed(doc):
        s, name, url = source(doc), _name(d.get("name")), str(d.get("url", "")).strip()
        if s.get("feeds") is None:
            s["feeds"] = {}
        for other in doc["sources"].values():
            for n, f in (other.get("feeds") or {}).items():
                if (f.get("url") if isinstance(f, dict) else f) == url and (n != name or other is not s):
                    raise ConfigError(f"this address is already in the list as '{n}'")
        more = {k: v for k, v in (("country", str(d.get("country") or "").upper()), ("lang", str(d.get("lang") or "").lower())) if v}
        s["feeds"][name] = {"url": url, **more} if more else url

    def move_feed(doc):
        feeds, name, url = source(doc).get("feeds") or {}, d.get("name"), str(d.get("url", "")).strip()
        if name not in feeds:
            raise ConfigError(f"there is no feed '{name}'")
        if isinstance(feeds[name], dict):
            feeds[name]["url"] = url
        else:
            feeds[name] = url

    def drop_feeds(doc):
        feeds = source(doc).get("feeds") or {}
        for name in d.get("names", []):
            feeds.pop(name, None)

    def words(key, limit=200):
        values = [str(w).strip() for w in d.get("values", []) if str(w).strip()]
        if len(values) > limit:
            raise ConfigError(f"at most {limit} entries")
        return list(dict.fromkeys(values))

    def weights(key):
        def do(doc):
            if doc.get(key) is None:
                doc[key] = {}
            for name, value in d["values"].items():
                doc[key][name] = round(float(value), 2)
        return do

    def stocks(doc):
        if doc.get("stocks") is None:
            doc["stocks"] = {}
        doc["stocks"]["follow"] = [t.upper() for t in words("follow")]

    def sensitivity(doc):
        if doc.get("detector") is None:
            doc["detector"] = {}
        for k, v in d["values"].items():
            group, _, option = k.partition(".")
            if option:
                if doc["detector"].get(group) is None:
                    doc["detector"][group] = {}
                doc["detector"][group][option] = v
            else:
                doc["detector"][group] = v

    def watchlist(doc):
        doc["watchlist"] = words("watchlist")

    def llm(doc):
        if doc.get("llm") is None:
            doc["llm"] = {}
        for k, v in d["values"].items():
            if k not in LLM:
                raise ConfigError(f"unknown option '{k}'")
            doc["llm"][k] = v

    def put_view(doc):
        name = str(d["name"]).strip()[:40]
        if not name or name == "Everything":
            raise ConfigError("the view needs a name of its own")
        if doc.get("views") is None:
            doc["views"] = {}
        if d.get("was") and d["was"] != name:
            doc["views"].pop(d["was"], None)
        doc["views"][name] = d["view"]

    def drop_view(doc):
        (doc.get("views") or {}).pop(d["name"], None)

    def translate(doc):
        doc["translate"] = {"languages": list(d["languages"])}

    def alerts(doc):
        doc["alerts"] = {**(doc.get("alerts") or {}), **d["values"]}

    def wireguard(doc):
        doc["wireguard"] = {**(doc.get("wireguard") or {}), **{k: v for k, v in d["values"].items() if k in WIREGUARD}}

    def contact(doc):
        email = str(d.get("email", "")).strip()
        if email and not CONTACT.fullmatch(email):
            raise ConfigError("that is neither an email address nor a web address")
        doc["contact"] = email

    def archive(doc):
        doc["archive_days"] = int(d["days"])

    def https(doc):
        doc.setdefault("web", {})["https"] = bool(d.get("on"))

    def meaning(doc):
        doc["meaning"] = {"enabled": bool(d.get("on"))}

    changes = {"https": https, "meaning": meaning, "move_feed": move_feed, "put_view": put_view, "drop_view": drop_view, "translate": translate, "alerts": alerts, "wireguard": wireguard, "contact": contact, "archive": archive, "llm": llm, "switch": switch, "put_source": put_source, "drop_source": drop_source, "put_feed": put_feed,
               "drop_feeds": drop_feeds, "watchlist": watchlist, "regions": weights("regions"),
               "topics": weights("topics"), "stocks": stocks, "sensitivity": sensitivity}
    if op not in changes:
        raise ConfigError(f"unknown change '{op}'")
    return changes[op]


def free_port(path):
    """If something else already uses the port, move to the next free one. Returns the port."""
    wanted = load(path)["web"]["port"]
    for port in range(wanted, wanted + 50):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
            except OSError:
                continue
        if port != wanted:
            def move(doc):
                doc.setdefault("web", {})["port"] = port
            edit(path, move)
        return port
    raise ConfigError(f"no free port between {wanted} and {wanted + 49}")


def _bare(node):
    """Without comments, because those belong to the place where the node was."""
    if hasattr(node, "ca"):
        node.ca.items.clear()
        node.ca.comment = None
    for child in node.values() if isinstance(node, dict) else node if isinstance(node, list) else ():
        _bare(child)
    return node


def _extend(path, y, old, new):
    """From version 2 on: your file stays as it is, only what is new is added."""
    known = [n for version, names in ((2, V2_SOURCES), (3, V3_SOURCES), (4, V4_SOURCES), (5, V5_SOURCES), (7, V7_SOURCES), (8, V8_SOURCES), (9, V9_SOURCES), (11, V11_SOURCES)) if version <= old["version"] for n in names]
    _bare(new)
    urls = {f.get("url") if isinstance(f, dict) else f for s in old["sources"].values() for f in (s.get("feeds") or {}).values()}
    fresh = lambda f: (f.get("url") if isinstance(f, dict) else f) not in urls
    for group, names in ADDED.items() if old["version"] == 2 else ():
        if group in old["sources"] and old["sources"][group].get("feeds"):
            for n in names:
                if n not in old["sources"][group]["feeds"] and fresh(new["sources"][group]["feeds"][n]):
                    old["sources"][group]["feeds"][n] = new["sources"][group]["feeds"][n]
    added = [n for n in new["sources"] if n not in old["sources"] and n not in known]
    for n in added:
        source = new["sources"][n]
        if source.get("feeds"):
            for f in [f for f, v in source["feeds"].items() if not fresh(v)]:
                del source["feeds"][f]
        old["sources"][n] = source
        old["sources"].yaml_set_comment_before_after_key(n, before="\n" + (f"--- new in version {new['version']} ---\n" if n == added[0] else ""), indent=2)
    if "llm" not in old:
        old.insert(list(old).index("sources"), "llm", new["llm"])
        old.yaml_set_comment_before_after_key("llm", before="A language model is optional. Set it up in the browser under Settings.")
    for key, about in (("views", "Views change the order of stories, never what is collected. Edit them under Settings, Views."),
                       ("translate", "Languages that are translated on this computer. Switch them on under Settings, Translation."),
                       ("meaning", "Understands what headlines mean in 100 languages, on this computer. Switch it on under Settings, Translation."),
                       ("archive_days", "How long stories are kept. 0 means forever."),
                       ("wireguard", "Sources can go through your own WireGuard server. Set it up under Settings, Connection.")):
        if key not in old:
            old.insert(list(old).index("sources"), key, new[key])
            old.yaml_set_comment_before_after_key(key, before="\n" + about)
    if old["version"] < 7:
        _cyber(old, new)
    if old["version"] < 8:
        _vital(old, new)
    if old["version"] < 10:
        _dead(old)
    old["version"] = new["version"]
    if "contact" not in old:
        old.insert(1, "contact", contact_of(old), comment="told to the sites that are read, see Settings, Connection")
    old.pop("user_agent", None)                     # the program says itself what it is
    out = io.StringIO()
    y.dump(old, out)
    write(path, out.getvalue())
    return "updated; the previous version is config.yaml.bak"


def _dead(old):
    """Version 10: three feeds of version 9 turned out to be dead, moved or for paying readers only. Only exactly those addresses are changed."""
    for s in old["sources"].values():
        for name, f in list(((s or {}).get("feeds") or {}).items()):
            url = f.get("url") if isinstance(f, dict) else f
            if url == "https://www.hurriyetdailynews.com/rss":
                f["url"] = "https://www.hurriyetdailynews.com/rss/news"
            elif url == "https://www.bangkokpost.com/rss/data/topstories.xml":
                del s["feeds"][name]
                s["feeds"].setdefault("Thaiger", {"url": "https://thethaiger.com/feed", "country": "TH"})
            elif url == "https://www.thedailystar.net/frontpage/rss.xml":
                del s["feeds"][name]


def _vital(old, new):
    """Version 8: planes come from another service, views show the new blocks, and the model reads new stories sooner."""
    for s in old["sources"].values():
        if s and s.get("type") in ("flights", "air_emergencies") and "url" in s:
            del s["url"]                            # the address of the service used before
    before = {"Investing": ["effects", "stocks", "talk", "links"], "Cyber & Tech": ["cyber", "effects", "talk", "links", "stocks"], "Fashion retail": ["effects", "talk", "links", "world", "stocks"]}
    for name, v in (old.get("views") or {}).items():
        if v and list(v.get("blocks") or []) == before.get(name) and name in new["views"]:
            v["blocks"] = new["views"][name]["blocks"]
    if old["llm"] and old["llm"].get("every_minutes") == 60:
        old["llm"]["every_minutes"] = 10            # 60 was the default; now it only reads what is new or has changed


def _cyber(old, new):
    """Version 7: cyber became a subject of its own, and the view Tech became Cyber & Tech."""
    name, wanted, views_ = "Cyber & Tech", new["views"]["Cyber & Tech"], old.get("views") or {}
    for v in views_.values():
        if v and v.get("topics") and "cyber" not in v["topics"] and "tech" in v["topics"]:
            v["topics"]["cyber"] = v["topics"]["tech"]
    if name not in views_ and "Tech" in views_:
        at, mine = list(views_).index("Tech"), views_["Tech"] or {}
        for key in ("words", "stocks", "themes"):   # what you added stays
            mine[key] = [*wanted[key], *(x for x in mine.get(key) or [] if x not in wanted[key])]
        mine["blocks"] = ["cyber", *(b for b in mine.get("blocks") or wanted["blocks"] if b != "cyber")]
        mine["topics"] = {**(mine.get("topics") or {}), "cyber": wanted["topics"]["cyber"]}
        if mine["topics"].get("tech") == 1.9:
            mine["topics"]["tech"] = wanted["topics"]["tech"]
        del views_["Tech"]
        views_.insert(at, name, mine)
        if (old.get("alerts") or {}).get("only_view") == "Tech":
            old["alerts"]["only_view"] = name
    for v in views_.values():
        if v and v.get("blocks") and "talk" not in v["blocks"]:
            v["blocks"].insert(min(2, len(v["blocks"])), "talk")
    known = {f["url"]: f["topic"] for f in new["sources"]["news_cyber"]["feeds"].values()}
    known.update({"https://www.bleepingcomputer.com/feed/": "cyber", "https://therecord.media/feed/": "cyber"})
    for s in old["sources"].values():
        for n, f in list((s.get("feeds") or {}).items()):
            url = f.get("url") if isinstance(f, dict) else f
            if url in known and not (isinstance(f, dict) and f.get("topic")):
                s["feeds"][n] = {**(f if isinstance(f, dict) else {"url": f}), "topic": known[url]}


def upgrade(path, default, email=None):
    """Create config.yaml, or bring an older one to the current version while keeping your own entries."""
    path, y = Path(path), _editor()
    doc = y.load(Path(default).read_text(encoding="utf-8"))
    old = y.load(path.read_text(encoding="utf-8")) if path.exists() else None
    if old and old.get("version", 1) >= doc["version"]:
        return "is up to date"
    if old and old.get("version", 1) >= 2:
        return _extend(path, y, old, doc)
    if old:
        email = email or contact_of(old)
        for key in ("watchlist", "detector", "database"):
            if old.get(key):
                doc[key] = old[key]
        known = {(f.get("url") if isinstance(f, dict) else f)
                 for s in doc["sources"].values() for f in (s.get("feeds") or {}).values()}
        for name, s in (old.get("sources") or {}).items():
            mine = {n: f for n, f in (s.get("feeds") or {}).items()
                    if (f.get("url") if isinstance(f, dict) else f) not in known}
            if name in doc["sources"]:
                for option, value in s.items():
                    if option not in ("feeds", "enabled", "type", "kind"):
                        doc["sources"][name][option] = value
                doc["sources"][name].get("feeds", {}).update(mine)
            elif s.get("type") != "rss":
                doc["sources"][name] = s
            elif mine:
                s["feeds"] = mine
                doc["sources"][f"my_{name}" if name == "news" else name] = s
    if email:
        doc["contact"] = email
    out = io.StringIO()
    y.dump(doc, out)
    write(path, out.getvalue())
    return "updated; the previous version is config.yaml.bak" if old else "created"
