"""What you correct by hand, and how often Aheadline was right when you looked.

A correction counts at once and stays, whatever the rules or a language model think. Only stories that Aheadline drew
by chance count for the accuracy: what you correct while reading is mostly wrong, so it would paint too dark a picture.
"""
import json
import math
import random
import sqlite3
import time

PARTS = {"place": "Place", "topic": "Subject", "companies": "Companies, ships and planes", "same": "One story, not several mixed"}


def _open(database):
    db = sqlite3.connect(database, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def load(db):
    """{story: {"country", "topic", "not": [ticker or ship, ...], "mixed"}}"""
    try:
        return {r[0]: json.loads(r[1]) for r in db.execute("SELECT story, data FROM fixes")}
    except sqlite3.OperationalError:                # a database from before version 0.6 that is only being read
        return {}


def save(database, story, title, wrong, drawn, was):
    """wrong: what you corrected. `was`: what Aheadline had said, for the report."""
    db = _open(database)
    try:
        with db:
            old = db.execute("SELECT data FROM fixes WHERE story=?", (story,)).fetchone()
            change = {k: v for k, v in wrong.items() if k in ("country", "topic", "not", "mixed")}
            if change:
                now = {**(json.loads(old[0]) if old else {}), **change}
                if old:
                    now["not"] = sorted({*json.loads(old[0]).get("not", ()), *change.get("not", ())})
                db.execute("INSERT OR REPLACE INTO fixes VALUES(?,?,?,?)", (story, time.time(), json.dumps(now), title))
            parts = [p for p, k in (("place", "country"), ("topic", "topic"), ("companies", "not"), ("same", "mixed")) if wrong.get(k) or k in ("country",) and k in wrong]
            if change or drawn:
                db.execute("INSERT INTO reviews(ts, story, drawn, wrong, data) VALUES(?,?,?,?,?)", (time.time(), story, int(drawn), json.dumps(parts),
                                                                                             json.dumps({"title": title, "was": was, "now": change}, ensure_ascii=False)))
    finally:
        db.close()


def undo(database, story):
    db = _open(database)
    try:
        with db:
            db.execute("DELETE FROM fixes WHERE story=?", (story,))
            db.execute("DELETE FROM reviews WHERE story=? AND drawn=0", (story,))
    finally:
        db.close()


def draw(db, now, hours=72):
    """A story by chance, one that you have not looked at yet."""
    done = {r[0] for r in db.execute("SELECT story FROM reviews WHERE drawn=1")}
    left = [r[0] for r in db.execute("SELECT id FROM stories WHERE last>=? AND reach>=2", (now - hours * 3600,)) if r[0] not in done]
    return random.choice(left) if left else None


def span(right, n):
    """The range in which the true share lies with 95% certainty (Wilson)."""
    if not n:
        return None
    p, z = right / n, 1.96
    middle, wide = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(100 * max(0, (middle - wide) / (1 + z * z / n))), round(100 * min(1, (middle + wide) / (1 + z * z / n)))]


def accuracy(db, since=0):
    """How often each part was right, in the stories drawn by chance."""
    rows = [json.loads(r[0]) for r in db.execute("SELECT wrong FROM reviews WHERE drawn=1 AND ts>=? ORDER BY ts DESC LIMIT 500", (since,))]
    n = len(rows)
    out = {p: {"name": name, "n": n, "right": (right := n - sum(p in r for r in rows)), "span": span(right, n)} for p, name in PARTS.items()}
    return {"n": n, "parts": out, "fixed": db.execute("SELECT COUNT(*) FROM fixes").fetchone()[0]}


def last(db, most=40):
    """The latest corrections, for the report: they show which rules need work."""
    try:
        return [json.loads(r[0]) for r in db.execute("SELECT data FROM reviews WHERE wrong!='[]' ORDER BY ts DESC LIMIT ?", (most,))]
    except sqlite3.OperationalError:
        return []
