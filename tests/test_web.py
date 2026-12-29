"""Settings files and the web page, including the things that must not work."""
import asyncio
import json
import os
import stat

import aiohttp
import pytest

from aheadline import app, config, door, web
from aheadline.core import Item

V1 = """# my notes
user_agent: "newsradar/0.1 (anna@example.org)"
database: data/radar.db
watchlist: [Siemens]
sources:
  wikipedia: {type: wikipedia, languages: [en, de, fr]}
  news:
    type: rss
    kind: news
    interval: 300
    feeds:
      BBC: https://feeds.bbci.co.uk/news/world/rss.xml
      My blog: https://blog.example/feed
  gdelt: {type: gdelt, enabled: false, retention_hours: 48}
  mine: {type: json_api, url: "https://api.example/x"}
"""
DEFAULT = os.path.join(os.path.dirname(__file__), "..", "config.default.yaml")


def test_upgrade_keeps_what_is_yours(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(V1)
    assert "updated" in config.upgrade(path, DEFAULT)
    cfg = config.load(path)
    assert "anna@example.org" in cfg["user_agent"] and cfg["watchlist"] == ["Siemens"]
    assert cfg["sources"]["wikipedia"]["languages"] == ["en", "de", "fr"]
    assert cfg["sources"]["my_news"]["feeds"] == {"My blog": "https://blog.example/feed"}   # known feeds move to their group
    assert cfg["sources"]["mine"]["url"] and cfg["sources"]["gdelt"]["enabled"] is True       # needed for worldwide news
    assert (tmp_path / "config.yaml.bak").read_text() == V1
    assert config.upgrade(path, DEFAULT) == "is up to date"


def test_editing_keeps_comments_and_refuses_mistakes(tmp_path):
    path = tmp_path / "config.yaml"
    config.upgrade(path, DEFAULT, "a@b.de")
    config.edit(path, config.change_for("put_feed", {"source": "news_asia", "name": "Dawn", "url": "https://dawn.example/rss", "country": "pk"}))
    config.edit(path, config.change_for("switch", {"source": "gdelt", "enabled": False}))
    text = path.read_text()
    assert "# articles from thousands of outlets" in text and "# --- worldwide ---" in text
    cfg = config.load(path)
    assert cfg["sources"]["news_asia"]["feeds"]["Dawn"] == {"url": "https://dawn.example/rss", "country": "PK"}
    assert cfg["sources"]["gdelt"]["enabled"] is False
    for op, data, message in (
            ("put_feed", {"source": "news_us", "name": "X", "url": "https://dawn.example/rss"}, "already in the list as 'Dawn'"),
            ("put_feed", {"source": "news_us", "name": "X", "url": "file:///etc/passwd"}, "not a web address"),
            ("put_feed", {"source": "nope", "name": "X", "url": "https://x.y"}, "no source 'nope'"),
            ("regions", {"values": {"europe": 9}}, "from 0 to 2"),
            ("put_source", {"source": "gdelt", "options": {"type": "gdelt", "interval": 1}}, "from 30"),
            ("nonsense", {}, "unknown change")):
        with pytest.raises(config.ConfigError, match=message):
            config.edit(path, config.change_for(op, data))
    assert path.read_text() == text                     # nothing half saved


def test_file_mistakes_name_the_line():
    with pytest.raises(config.ConfigError, match="line 4"):
        config.parse("# note\nuser_agent: 'x (a@b.c)'\nsources: [\nfoo: }")


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The real web server around a Service that does not collect anything."""
    monkeypatch.chdir(tmp_path)
    port = config.free_port.__globals__["socket"].socket()
    port.bind(("127.0.0.1", 0))
    number = port.getsockname()[1]
    port.close()
    (tmp_path / "config.yaml").write_text(f"# keep me\nversion: 2\nuser_agent: 'x (a@b.c)'\nweb: {{port: {number}, host: 127.0.0.1}}\n"
                                          "stocks: {follow: [SAP.DE]}\nsources:\n  news: {type: rss, feeds: {}}\n")
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def begin():
        service = app.Service("config.yaml")
        service.radar = app.Radar(service.cfg)
        service.reloads = 0
        service.reload = lambda: setattr(service, "reloads", service.reloads + 1)
        return service, await web.start(service), aiohttp.ClientSession(f"http://127.0.0.1:{number}", cookie_jar=aiohttp.CookieJar(unsafe=True))

    service, runner, client = loop.run_until_complete(begin())

    def call(method, path, headers=None, **kw):
        async def go():
            async with client.request(method, path, headers={"X-Aheadline": "1"} if headers is None else headers, **kw) as r:
                body = await (r.json() if "json" in r.content_type else r.text())
                if isinstance(body, dict) and "X-State" in r.headers:       # as the page does it
                    body |= json.loads(r.headers["X-State"])
                return r.status, body, r.headers
        return loop.run_until_complete(go())

    call.service, call.client, call.app = service, client, runner[0].app
    yield call
    loop.run_until_complete(client.close())
    for r in runner:
        loop.run_until_complete(r.cleanup())
    loop.close()


def test_locked_until_signed_in(site):
    assert site("GET", "/api/hello")[1] == {"password_set": False, "signed_in": False, "imprint": "", "privacy": ""}
    for path in ("overview", "settings", "system", "meta", "story/1"):
        assert site("GET", "/api/" + path)[0] == 401
    for path in ("settings", "test", "reconnect", "password"):
        assert site("POST", "/api/" + path, json={})[0] == 401
    assert "No password is set" in site("POST", "/api/login", json={"password": "x"})[1]["error"]
    door.set_password(site.service.cfg["database"], "correct horse")
    assert stat.S_IMODE(os.stat("data/web.json").st_mode) == 0o600 and "correct" not in open("data/web.json").read()
    assert site("POST", "/api/login", json={"password": "wrong"})[0] == 401
    status, _, headers = site("POST", "/api/login", json={"password": "correct horse"})
    assert status == 200 and "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
    assert site("GET", "/api/system")[0] == 200
    assert site("POST", "/api/settings", headers={}, json={"op": "watchlist", "values": ["x"]})[0] == 403     # from another website
    site.client.cookie_jar.clear()
    assert site("GET", "/api/system", headers={"Cookie": "session=99999999999.abc"})[0] == 401                 # forged


def test_guessing_is_slowed_down(site):
    door.set_password(site.service.cfg["database"], "correct horse")
    assert [site("POST", "/api/login", json={"password": "no"})[0] for _ in range(6)] == [401] * 5 + [429]
    assert site("POST", "/api/login", json={"password": "correct horse"})[0] == 429


def test_only_page_files_are_served(site):
    assert "Aheadline" in site("GET", "/")[1]
    assert "default-src 'none'" in site("GET", "/")[2]["Content-Security-Policy"]
    for path in ("/static/..%2Fapp.py", "/static/%2e%2e/web.py", "/static/nothing.js", "/config.yaml", "/data/web.json"):
        assert site("GET", path)[0] == 404


@pytest.fixture
def signed_in(site):
    door.set_password(site.service.cfg["database"], "correct horse")
    site("POST", "/api/login", json={"password": "correct horse"})
    return site


def test_stories_reach_the_page(signed_in):
    import time
    radar, now = signed_in.service.radar, time.time()
    items = [("news", Item(key=t, text=t, title=t, ts=now - 60, outlet=o, url="https://x.y/" + o, meta={"weight": 3})) for o, t in (
        ("A", "SAP cuts jobs in Walldorf, Germany"), ("B", "SAP to cut 3,000 jobs in Germany"), ("C", "<b>Flood</b> in Lagos leaves hundreds homeless"))]
    radar._tick(items, [], now, True, True)
    status, d, _ = signed_in("GET", "/api/overview?hours=24")
    assert status == 200 and d["total"] == 2 and set(d["countries"]) == {"DE", "NG"}
    assert d["stocks"][0]["ticker"] == "SAP.DE" and d["stocks"][0]["named"] == 1 and d["stocks"][0]["followed"]
    status, s, _ = signed_in("GET", f"/api/story/{d['stocks'][0]['stories'][0]['id']}")
    assert status == 200 and {a["outlet"] for a in s["listed"]} == {"A", "B"}
    assert signed_in("GET", "/api/story/5")[0] == 404


def test_settings_from_the_page(signed_in):
    ok = lambda **d: signed_in("POST", "/api/settings", json=d)
    assert ok(op="put_feed", source="news", name="X", url="https://x.y/rss")[0] == 200 and signed_in.service.reloads == 1
    assert ok(op="regions", values={"africa": 0.3})[0] == 200 and signed_in.service.reloads == 1      # no need to reconnect
    assert signed_in.service.cfg["regions"]["africa"] == 0.3
    assert open("config.yaml").read().startswith("# keep me")
    text = open("config.yaml").read()
    status, body, _ = ok(op="config_file", text=text.replace("type: rss", "type: rs"))
    assert status == 400 and "unknown type 'rs'" in body["error"] and open("config.yaml").read() == text
    assert ok(op="themes_file", text="Tea: 1")[0] == 400
    assert signed_in("POST", "/api/password", json={"old": "nope", "new": "battery staple"})[0] == 400
    assert signed_in("POST", "/api/password", json={"old": "correct horse", "new": "short"})[0] == 400
    assert signed_in("POST", "/api/password", json={"old": "correct horse", "new": "battery staple"})[0] == 200
    assert signed_in("GET", "/api/system")[0] == 200


def test_secrets_are_not_shown(signed_in, monkeypatch):
    monkeypatch.setenv("MY_KEY", "s3cret-value")
    signed_in("POST", "/api/settings", json={"op": "put_source", "source": "api", "new": True, "options": {
        "type": "json_api", "url": "https://x.y/z", "headers": {"Authorization": "Bearer ${MY_KEY}"}}})
    body = str(signed_in("GET", "/api/settings")[1])
    assert "${MY_KEY}" in body and "s3cret-value" not in body
