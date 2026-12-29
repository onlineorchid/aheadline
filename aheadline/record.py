"""The track record: writes down what the program claimed, and checks later whether it came true.

Without this, impact and certainty are only rules. Three kinds of claims:
  signal   people suddenly talk about something   -> did at least three outlets report it within two days?
  effect   a story should move certain prices     -> did they move that way within a day, and within five days?
  story    a story is certain to X percent        -> is it well confirmed two days later?
"""
import json
import sqlite3
import statistics
import time

DAY = 86400


def everything(database, keep):
    """Every hour: what was expected goes into the database, and what was expected before is compared with what came."""
    from . import ahead, momentum, owners
    sure, now = {s["id"]: s["certainty"]["score"] for s in keep["stories"]}, time.time()
    db = sqlite3.connect(database, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        note(db, keep["stories"], keep["signals"], keep["signs"], now)
        check(db, keep["signs"], sure.get, now)
        momentum.note(db, keep["big"], now)
        owners.keep(db, keep["deals"])
        ahead.check(db, keep["signs"], now)
        ahead.store(db, keep["ahead"], now)
    finally:
        db.close()


def note(db, stories, signals, signs, now):
    """Remember new claims, each only once."""
    rows = []
    for a in signals:
        if a["status"] != "covered":
            rows.append((f"signal {a['id']}", a["ts"], "signal", a["topic"], a["certainty"]["score"], a["impact"]["score"], {"alert": a["id"], "status": a["status"]}))
    for s in stories:
        i, c = s["impact"], s["certainty"]["score"]
        if s["outlets"] >= 2 and now - s["first"] < 12 * 3600:
            rows.append((f"story {s['id']}", now, "story", s["title"], c, i["score"], {"story": s["id"], "outlets": s["outlets"]}))
        sharp = [x for x in i["expected"] if x["ticker"] in signs.quotes and now - signs.quotes[x["ticker"]]["ts"] < 4 * DAY]
        if i["theme"] and i["way"] and i["score"] >= 40 and c >= 40 and sharp and now - s["first"] < 2 * DAY:
            rows.append((f"effect {s['id']}", now, "effect", s["title"], c, i["score"], {"story": s["id"], "theme": i["theme"], "prices": [
                [x["ticker"], x["way"], signs.quotes[x["ticker"]]["price"]] for x in sharp[:4]]}))
    with db:
        db.executemany("INSERT OR IGNORE INTO claims(ref, ts, kind, title, certainty, impact, data) VALUES(?,?,?,?,?,?,?)",
                       [(*r[:6], json.dumps(r[6], ensure_ascii=False)) for r in rows])
        # A story that ends early leaves the time window, so its last certainty is kept with the claim.
        db.executemany("UPDATE claims SET data=json_set(data, '$.later', ?) WHERE ref=? AND checked IS NULL", [(s["certainty"]["score"], f"story {s['id']}") for s in stories])


def check(db, signs, certainty_of, now):
    """Look at claims that are old enough. certainty_of(story id): certainty now, or None."""
    done = []
    for c in db.execute("SELECT * FROM claims WHERE checked IS NULL AND ts<? ORDER BY ts LIMIT 400", (now - DAY,)).fetchall():
        d, age, result = json.loads(c["data"]), now - c["ts"], None
        if c["kind"] == "signal" and age >= 2 * DAY:
            a = db.execute("SELECT ts, news_ts, outlets FROM alerts WHERE id=?", (d["alert"],)).fetchone()
            if a:
                came = bool(a["news_ts"]) or len(json.loads(a["outlets"])) >= 3
                result = {"right": came, "lead": round((a["news_ts"] - a["ts"]) / 60) if a["news_ts"] else None}
        elif c["kind"] == "story" and age >= 2 * DAY:
            now_sure = certainty_of(d["story"]) or d.get("later")
            result = {"right": now_sure is not None and now_sure >= 80, "later": now_sure}
        elif c["kind"] == "effect" and age >= 5 * DAY:
            moves = []
            for ticker, way, price in d["prices"]:
                q = signs.quotes.get(ticker)
                if q and q["ts"] > c["ts"] + 3 * DAY and price:
                    moves.append((q["price"] / price - 1) * 100 * way)
            if moves:
                result = {"right": statistics.fmean(moves) > 0, "move": round(statistics.fmean(moves), 2)}
        if result is None and age > 10 * DAY:
            result = {"right": None}                    # cannot be decided any more, for example without prices
        if result is not None:
            done.append((now, json.dumps(result), c["id"]))
    with db:
        db.executemany("UPDATE claims SET checked=?, result=? WHERE id=?", done)
    return len(done)


def summary(db):
    """How often each kind was right, by certainty."""
    out = {k: {"open": 0, "checked": 0, "right": 0, "leads": [], "levels": {b: [0, 0] for b in ("0-39", "40-64", "65-84", "85+")}, "last": []} for k in ("signal", "story", "effect")}
    try:
        rows = db.execute("SELECT * FROM claims ORDER BY ts DESC LIMIT 20000").fetchall()
    except sqlite3.OperationalError:
        rows = []
    for c in rows:
        o = out[c["kind"]]
        if c["checked"] is None:
            o["open"] += 1
            continue
        r = json.loads(c["result"])
        if r["right"] is None:
            continue
        o["checked"] += 1
        o["right"] += r["right"]
        level = o["levels"]["85+" if c["certainty"] >= 85 else "65-84" if c["certainty"] >= 65 else "40-64" if c["certainty"] >= 40 else "0-39"]
        level[0] += 1
        level[1] += r["right"]
        if r.get("lead") is not None:
            o["leads"].append(r["lead"])
        if len(o["last"]) < 8:
            o["last"].append({"title": c["title"], "ts": c["ts"], "certainty": c["certainty"], **r})
    for o in out.values():
        leads = o.pop("leads")
        o["lead"] = round(statistics.median(leads)) if leads else None
    return out
