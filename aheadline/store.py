"""SQLite storage. One file, one writer."""
import json
import math
import sqlite3
import statistics
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS items(
  source TEXT, key TEXT, ts REAL, text TEXT, url TEXT, outlet TEXT,
  PRIMARY KEY(source, key)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS items_ts ON items(source, ts);
CREATE TABLE IF NOT EXISTS volume(source TEXT, hour INT, n INT, PRIMARY KEY(source, hour)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS baseline(kind TEXT, term TEXT, mean REAL, PRIMARY KEY(kind, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS health(
  source TEXT PRIMARY KEY, kind TEXT, state TEXT, last_item REAL, restarts INT, error TEXT);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY, ts REAL, topic TEXT, status TEXT, kinds TEXT, score REAL, terms TEXT,
  outlets TEXT, news_ts REAL, evidence TEXT);
CREATE INDEX IF NOT EXISTS alerts_ts ON alerts(ts);
CREATE TABLE IF NOT EXISTS stories(id INTEGER PRIMARY KEY, first REAL, last REAL, reach REAL, data TEXT);
CREATE INDEX IF NOT EXISTS stories_last ON stories(last);
CREATE TABLE IF NOT EXISTS prices(
  series TEXT, country TEXT, ts REAL, value REAL, low REAL, high REAL, PRIMARY KEY(series, country, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS vehicles(id TEXT PRIMARY KEY, checked REAL, info TEXT);
CREATE TABLE IF NOT EXISTS tracks(vehicle TEXT, ts REAL, lat REAL, lon REAL, PRIMARY KEY(vehicle, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS story_ai(id INTEGER PRIMARY KEY, ts REAL, articles INT, data TEXT);
CREATE TABLE IF NOT EXISTS briefings(ts REAL PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS llm_calls(day TEXT, job TEXT, model TEXT, input INT, output INT, calls INT, PRIMARY KEY(day, job, model));
CREATE TABLE IF NOT EXISTS quotes(ticker TEXT PRIMARY KEY, ts REAL, price REAL, currency TEXT, data TEXT, closes TEXT);
CREATE TABLE IF NOT EXISTS sensors(
  source TEXT, key TEXT, begin REAL, ts REAL, title TEXT, severity INT, certainty INT, country TEXT, lat REAL, lon REAL,
  value REAL, normal REAL, url TEXT, data TEXT, PRIMARY KEY(source, key));
CREATE TABLE IF NOT EXISTS feed_health(source TEXT, part TEXT, first REAL, last_try REAL, last_ok REAL, newest REAL, gap REAL, fails INT, since REAL, error TEXT,
  PRIMARY KEY(source, part));
CREATE TABLE IF NOT EXISTS archive(story INTEGER PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS claims(id INTEGER PRIMARY KEY, ref TEXT UNIQUE, ts REAL, kind TEXT, title TEXT, certainty INT, impact INT, data TEXT, checked REAL, result TEXT);
CREATE TABLE IF NOT EXISTS fixes(story INTEGER PRIMARY KEY, ts REAL, data TEXT, title TEXT);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, ts REAL, story INT, drawn INT, wrong TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS sent(ref TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS notes(source TEXT, key TEXT, first REAL, ts REAL, data TEXT, PRIMARY KEY(source, key)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS notes_ts ON notes(ts);
CREATE TABLE IF NOT EXISTS gauges(source TEXT, key TEXT, ts REAL, data TEXT, PRIMARY KEY(source, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pulse(hour INT, topic INT, data TEXT, PRIMARY KEY(hour, topic)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS pulse_topic ON pulse(topic, hour);
CREATE TABLE IF NOT EXISTS forecasts(
  id INTEGER PRIMARY KEY, ref TEXT UNIQUE, made REAL, due REAL, kind TEXT, title TEXT, p REAL, base REAL, data TEXT, checked REAL, result TEXT);
CREATE INDEX IF NOT EXISTS forecasts_due ON forecasts(checked, due);
CREATE TABLE IF NOT EXISTS stakes(
  owner TEXT, owned TEXT, share REAL, kind TEXT, since TEXT, source TEXT, ts REAL, url TEXT, PRIMARY KEY(owner, owned, source)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS deals(story INTEGER PRIMARY KEY, ts REAL, data TEXT);
CREATE TABLE IF NOT EXISTS kin(story INTEGER PRIMARY KEY, ts REAL, data TEXT);
CREATE TABLE IF NOT EXISTS searched(day INT, place TEXT, term TEXT, n INT, PRIMARY KEY(place, term, day)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS searched_day ON searched(day);
CREATE TABLE IF NOT EXISTS things(id TEXT PRIMARY KEY, kind TEXT, name TEXT, country TEXT, lat REAL, lon REAL, data TEXT, source TEXT, ts REAL) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS things_kind ON things(kind);
CREATE TABLE IF NOT EXISTS links(a TEXT, b TEXT, kind TEXT, weight REAL, source TEXT, ts REAL, PRIMARY KEY(a, b, kind)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS links_b ON links(b, kind);
CREATE VIRTUAL TABLE IF NOT EXISTS story_search USING fts5(title, more, tokenize="unicode61 remove_diacritics 2");
DROP TABLE IF EXISTS llm_usage;
"""


def changes(closes, price, ts, zone=0):
    """How a price moved. closes: [(day number, closing price), ...], oldest first."""
    today = int((ts + zone) // 86400)
    past = [(d, c) for d, c in closes if d < today]
    out = {"zone": zone, "recent": past[-15:]}
    for name, back in (("d1", 0), ("w1", 7), ("m1", 30), ("m6", 182), ("y1", 365)):
        then = [c for d, c in past if d <= today - back]
        if not then and past and past[0][0] <= today - back + 8:    # the year started on a holiday
            then = [past[0][1]]
        out[name] = round((price / then[-1] - 1) * 100, 2) if then and then[-1] else None
    # A jump by exactly 2, 3, 5 or 10 times is nearly always a stock split that the price does not know yet, not news.
    if past and past[-1][1] > 0 and price > 0:
        jump = max(price / past[-1][1], past[-1][1] / price)
        if jump >= 1.9 and any(abs(jump / n - 1) < 0.04 for n in (2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 40, 50, 100)):
            out["odd"] = True
    steps = [math.log(b[1] / a[1]) for a, b in zip(past[-61:], past[-60:]) if a[1] > 0 and b[1] > 0]
    out["usual"] = round(statistics.pstdev(steps) * 100, 3) if len(steps) >= 15 else None     # a normal daily move in percent
    return out


def _like(word):
    # SQLite ignores case for ASCII only, so let any character stand in for umlauts and the like.
    return "%" + "".join(c if c.isascii() and c.isalnum() else "_" for c in word) + "%"


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Calls come from worker threads, but never two at a time (see app.Radar._tick).
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;"
                              "PRAGMA cache_size=-32000; PRAGMA temp_store=MEMORY;" + SCHEMA)
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(items)")}
        for column in ("title TEXT", "story INT", "original TEXT"):          # databases from before the map existed
            if column.split()[0] not in have:
                self.db.execute(f"ALTER TABLE items ADD COLUMN {column}")
        if not self.db.execute("SELECT 1 FROM story_search LIMIT 1").fetchone():        # stories from before the archive could be searched
            with self.db:
                self.db.execute("INSERT INTO story_search(rowid, title, more) SELECT id, json_extract(data, '$.title'), '' FROM stories")
        self.db.execute("CREATE INDEX IF NOT EXISTS items_story ON items(story) WHERE story IS NOT NULL")

    def save(self, batch, retracted):
        """Insert a batch and return only the (source, item) pairs that were really new."""
        new, volume = [], {}
        with self.db:
            for source, i in batch:
                cur = self.db.execute("INSERT OR IGNORE INTO items(source,key,ts,text,url,outlet,title,original) "
                                      "VALUES(?,?,?,?,?,?,?,?)",
                                      (source, i.key, i.ts, i.text, i.url, i.outlet, i.title or None, (i.meta or {}).get("original")))
                if cur.rowcount:
                    new.append((source, i))
                    slot = (source, int(i.ts // 3600))
                    volume[slot] = volume.get(slot, 0) + 1
            self.db.executemany("DELETE FROM items WHERE source=? AND key=?", retracted)
            self.db.executemany("INSERT INTO volume VALUES(?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n",
                                [(s, h, n) for (s, h), n in volume.items()])
        return new

    # --- stories ------------------------------------------------------------------------------

    def set_stories(self, rows):
        with self.db:
            self.db.executemany("UPDATE items SET story=? WHERE source=? AND key=?", rows)

    def save_stories(self, rows):
        if rows:
            with self.db:
                self.db.executemany("INSERT OR REPLACE INTO stories VALUES(?,?,?,?,?)", [r[:5] for r in rows])
                if len(rows[0]) > 5:                # so that the archive can be searched
                    self.db.executemany("DELETE FROM story_search WHERE rowid=?", [r[:1] for r in rows])
                    self.db.executemany("INSERT INTO story_search(rowid, title, more) VALUES(?,?,?)", [(r[0], r[5], r[6]) for r in rows])

    def move_story(self, old, new):
        with self.db:
            self.db.execute("UPDATE items SET story=? WHERE story=?", (new, old))
            self.db.execute("DELETE FROM stories WHERE id=?", (old,))
            self.db.execute("DELETE FROM story_ai WHERE id=?", (old,))
            self.db.execute("DELETE FROM story_search WHERE rowid=?", (old,))
            self.db.execute("DELETE FROM deals WHERE story=?", (old,))
            self.db.execute("DELETE FROM kin WHERE story=?", (old,))
            self.db.execute("UPDATE OR IGNORE pulse SET topic=? WHERE topic=?", (new, old))
            self.db.execute("DELETE FROM pulse WHERE topic=?", (old,))
            self.db.execute("UPDATE forecasts SET data=json_set(data, '$.story', ?) WHERE checked IS NULL AND json_extract(data, '$.story')=?", (new, old))
            self.db.execute("UPDATE OR IGNORE fixes SET story=? WHERE story=?", (new, old))      # what you corrected stays with the headlines
            self.db.execute("DELETE FROM fixes WHERE story=?", (old,))
            kept = self.db.execute("SELECT data FROM archive WHERE story=?", (old,)).fetchone()
            if kept:
                self.db.execute("INSERT OR IGNORE INTO archive VALUES(?,?)", (new, kept[0]))

    def load_stories(self, since, limit=20000):
        return self.db.execute("SELECT * FROM stories WHERE last>=? ORDER BY last DESC LIMIT ?", (since, limit)).fetchall()

    def last_story_id(self):
        return self.db.execute("SELECT COALESCE(MAX(id), 0) FROM stories").fetchone()[0]

    def recent_titles(self, limit):
        return [r[0] for r in self.db.execute(
            "SELECT title FROM items WHERE story IS NOT NULL ORDER BY story DESC LIMIT ?", (limit,)) if r[0]]

    def drop_stories(self, before):
        with self.db:
            gone = self.db.execute("SELECT id FROM stories WHERE last<?", (before,)).fetchall()
            for table, column in (("stories", "id"), ("story_ai", "id"), ("archive", "story"), ("story_search", "rowid")):
                self.db.executemany(f"DELETE FROM {table} WHERE {column}=?", gone)
            self.db.execute("DELETE FROM sent WHERE ts<?", (before,))
            self.db.execute("DELETE FROM tracks WHERE ts<?", (before,))
            self.db.execute("DELETE FROM vehicles WHERE checked<?", (before,))
            self.db.execute("DELETE FROM briefings WHERE ts<?", (before,))
            self.db.execute("DELETE FROM prices WHERE ts<? AND series NOT LIKE 'day:%'", (time.time() - 1500 * 86400,))       # day: the long history of the markets, see cases.py
            self.db.execute("DELETE FROM prices WHERE series>='news:' AND series<'news;' AND ts<?", (time.time() - 60 * 86400,))
            self.db.execute("DELETE FROM sensors WHERE ts<?", (before,))
            self.db.execute("DELETE FROM gauges WHERE ts<?", (time.time() - 45 * 86400,))
            self.db.execute("DELETE FROM prices WHERE series>='own:' AND series<'own;' AND ts<?", (time.time() - 45 * 86400,))
            self.db.execute("DELETE FROM tracks WHERE vehicle LIKE 'mil|%' AND ts<?", (time.time() - 36 * 3600,))
            self.db.execute("DELETE FROM vehicles WHERE id LIKE 'mil|%' AND checked<?", (time.time() - 72 * 3600,))
            self.db.execute("DELETE FROM quotes WHERE ts<?", (time.time() - 30 * 86400,))

    # --- prices, ships and planes ---------------------------------------------------------------

    def save_prices(self, rows):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO prices VALUES(?,?,?,?,?,?)", rows)

    def save_feed_health(self, rows, known):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO feed_health VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
            gone = [tuple(r) for r in self.db.execute("SELECT source, part FROM feed_health") if tuple(r) not in known]
            self.db.executemany("DELETE FROM feed_health WHERE source=? AND part=?", gone)

    def load_feed_health(self):
        return self.db.execute("SELECT * FROM feed_health").fetchall()

    # --- archive --------------------------------------------------------------------------------

    def keep_headlines(self, cutoffs, most=12):
        """Before articles expire, save the best headlines of every story, so that it can still be read in a year."""
        found = {}
        for source, cutoff in cutoffs.items():
            for r in self.db.execute("SELECT story, COALESCE(title, text) AS t, url, outlet, ts, original FROM items WHERE source=? AND ts<? AND story IS NOT NULL", (source, cutoff)):
                found.setdefault(r["story"], []).append([r["t"][:200], r["url"], r["outlet"], int(r["ts"]), r["original"]])
        with self.db:
            for story, rows in found.items():
                old = self.db.execute("SELECT data FROM archive WHERE story=?", (story,)).fetchone()
                unique = {}
                for r in (json.loads(old[0]) if old else []) + sorted(rows, key=lambda r: r[3]):
                    unique.setdefault(r[0].lower()[:60], r)
                self.db.execute("INSERT OR REPLACE INTO archive VALUES(?,?)", (story, json.dumps(list(unique.values())[:most], ensure_ascii=False)))

    def add_counts(self, rows):
        with self.db:
            self.db.executemany("INSERT INTO prices VALUES(?,?,?,?,NULL,NULL) ON CONFLICT DO UPDATE SET value=value+excluded.value", rows)

    def save_quotes(self, rows):
        with self.db:
            for ticker, price, ts, currency, zone, closes in rows:
                old = self.db.execute("SELECT closes FROM quotes WHERE ticker=?", (ticker,)).fetchone()
                days = {**(dict(json.loads(old[0])) if old else {}), **dict(closes)}
                kept = sorted(days.items())[-420:]          # Bitcoin has 365 prices a year
                self.db.execute("INSERT OR REPLACE INTO quotes VALUES(?,?,?,?,?,?)", (
                    ticker, ts, price, currency, json.dumps(changes(kept, price, ts, zone)), json.dumps(kept, separators=(",", ":"))))

    def save_sensors(self, rows):
        with self.db:
            for source, r in rows:
                old = self.db.execute("SELECT begin, severity FROM sensors WHERE source=? AND key=?", (source, r["key"])).fetchone()
                if old and not old["severity"] and r["severity"]:       # it was normal in the meantime, so this is a new event
                    old = None
                self.db.execute("INSERT OR REPLACE INTO sensors VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    source, r["key"], old[0] if old else r.get("begin", r["ts"]), r["ts"], r["title"], r["severity"], r["certainty"],
                    r.get("country"), r.get("lat"), r.get("lon"), r.get("value"), r.get("normal"), r.get("url"),
                    json.dumps(r.get("data") or {}, ensure_ascii=False)))

    def save_notes(self, rows):
        """Small facts with a life of their own: what people search for, the state of a cloud service, a hacked company."""
        with self.db:
            self.db.executemany("INSERT INTO notes VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET ts=excluded.ts, data=excluded.data",
                                [(source, key, ts, ts, json.dumps(data, ensure_ascii=False)) for source, key, ts, data in rows])
            # On which days a search or an article was popular in a country. A word that is back every other day is no news.
            self.db.executemany("INSERT INTO searched VALUES(?,?,?,?) ON CONFLICT DO UPDATE SET n=MAX(n, excluded.n)",
                                [(int(data.get("day") or ts // 86400), data["geo"], data["term"].lower()[:120], data.get("n") or 0)
                                 for source, key, ts, data in rows if source in ("google_trends", "wiki_views") and data.get("geo") and data.get("term")])

    def save_stakes(self, rows):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO stakes(owner, owned, share, kind, since, url, source, ts) VALUES(?,?,?,?,?,?,?,?)", [(*r, time.time()) for r in rows])

    def save_gauges(self, rows):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO gauges VALUES(?,?,?,?)", [(source, key, ts, json.dumps(data, ensure_ascii=False)) for source, key, ts, data in rows])

    def notes(self, source):
        return {r["key"]: json.loads(r["data"]) for r in self.db.execute("SELECT key, data FROM notes WHERE source=?", (source,))}

    def save_tracks(self, rows):
        with self.db:
            for vehicle, info, lat, lon, ts in rows:
                old = self.db.execute("SELECT info FROM vehicles WHERE id=?", (vehicle,)).fetchone()
                info = {**(json.loads(old[0]) if old else {}), **{k: v for k, v in info.items() if v not in (None, "", [])}}
                self.db.execute("INSERT OR REPLACE INTO vehicles VALUES(?,?,?)", (vehicle, ts, json.dumps(info, ensure_ascii=False)))
                if lat is not None:
                    self.db.execute("INSERT OR REPLACE INTO tracks VALUES(?,?,?,?)", (vehicle, ts, round(lat, 4), round(lon, 4)))

    def cleanup(self, cutoffs, others):
        """Delete expired items. `others` is the limit for sources that were switched off or removed."""
        with self.db:
            now = time.time()
            self.db.execute("DELETE FROM notes WHERE ts<?", (now - 60 * 86400,))
            self.db.execute("DELETE FROM searched WHERE day<?", (int(now // 86400) - 60,))
            self.db.execute("DELETE FROM pulse WHERE hour<?", (int(now // 3600) - 35 * 24,))
            self.db.execute("DELETE FROM forecasts WHERE made<?", (now - 400 * 86400,))
            self.db.execute("DELETE FROM deals WHERE ts<?", (now - 400 * 86400,))
            self.db.execute(f"DELETE FROM items WHERE source NOT IN ({','.join('?' * len(cutoffs))}) AND ts<?", (*cutoffs, others))
            for source, cutoff in cutoffs.items():
                self.db.execute("DELETE FROM items WHERE source=? AND ts<?", (source, cutoff))

    def find(self, sources, words, since, limit):
        """The newest items that contain any of the words. A rough filter; the caller looks closer."""
        if not sources or not words:
            return []
        return self.db.execute(
            f"SELECT source, ts, text, url, outlet FROM items WHERE source IN ({','.join('?' * len(sources))}) "
            f"AND ts>=? AND ({' OR '.join(['text LIKE ?'] * len(words))}) ORDER BY ts DESC LIMIT ?",
            (*sources, since, *map(_like, words), limit)).fetchall()

    def save_alert(self, a):
        row = (a["ts"], a["topic"], a["status"], json.dumps(sorted(a["kinds"])), a["score"],
               json.dumps(a["terms"], ensure_ascii=False), json.dumps(a["outlets"], ensure_ascii=False),
               a["news_ts"], json.dumps(a["evidence"], ensure_ascii=False))
        with self.db:
            if a.get("id"):
                self.db.execute("UPDATE alerts SET ts=?,topic=?,status=?,kinds=?,score=?,terms=?,outlets=?,"
                                "news_ts=?,evidence=? WHERE id=?", (*row, a["id"]))
            else:
                a["id"] = self.db.execute("INSERT INTO alerts(ts,topic,status,kinds,score,terms,outlets,"
                                          "news_ts,evidence) VALUES(?,?,?,?,?,?,?,?,?)", row).lastrowid

    def load_alerts(self, since):
        out = []
        for r in self.db.execute("SELECT * FROM alerts WHERE ts>=? ORDER BY ts", (since,)):
            a = dict(r)
            for f in ("kinds", "terms", "outlets", "evidence"):
                a[f] = json.loads(a[f])
            a["kinds"] = set(a["kinds"])
            out.append(a)
        return out

    def save_baseline(self, means, steps):
        with self.db:
            self.db.execute("DELETE FROM baseline")
            self.db.executemany("INSERT INTO baseline VALUES(?,?,?)",
                                ((k, t, m) for k, d in means.items() for t, m in d.items()))
            self.db.execute("INSERT OR REPLACE INTO meta VALUES('steps',?)", (json.dumps(steps),))

    def load_baseline(self):
        means = {}
        for kind, term, mean in self.db.execute("SELECT * FROM baseline"):
            means.setdefault(kind, {})[term] = mean
        row = self.db.execute("SELECT value FROM meta WHERE key='steps'").fetchone()
        return means, json.loads(row[0]) if row else {}

    def save_health(self, rows):
        with self.db:
            self.db.execute("DELETE FROM health")
            self.db.executemany("INSERT INTO health VALUES(?,?,?,?,?,?)", rows)
