"""The board of the view Cyber & Tech: which big services work, which holes attackers use, whom the gangs name."""
import json
import re
from collections import Counter
from functools import cache

from . import analyse
from .listings import key, short

RETAIL = re.compile(r"retail|e-?commerce|consumer|fashion|apparel|textile", re.I)


@cache
def _exact():
    """{the plain name of a company: ticker}, only where the whole name fits. 'Delta Dental' is not Delta."""
    return {k: t for t, c in analyse.companies().items() for a in (c["n"], *c["a"]) if len(k := key(short(a))) > 3 and a not in c["w"]}


def board(db, now, follow=()):
    notes = {}
    for r in db.execute("SELECT source, key, first, ts, data FROM notes WHERE source IN ('cloud_status', 'exploited', 'ransomware') AND ts>=? ORDER BY ts DESC LIMIT 6000", (now - 35 * 86400,)):
        notes.setdefault(r["source"], []).append({**json.loads(r["data"]), "first": r["first"], "ts": r["ts"]})
    services = [{**x, "level": x["level"] if now - x["ts"] < 5400 else None} for x in notes.get("cloud_status", ())]
    services.sort(key=lambda x: (-(x["level"] or 0), -x["weight"], x["name"]))
    names = analyse.companies()
    holes = [{k: x[k] for k in ("id", "maker", "product", "name", "text", "due", "ransom", "url", "ts")} for x in notes.get("exploited", ()) if now - x["ts"] < 21 * 86400]
    victims, week = notes.get("ransomware", []), 7 * 86400
    fresh, older = [v for v in victims if now - v["ts"] < week], [v for v in victims if week <= now - v["ts"] < 5 * week]
    weeks = min(4, max(0, (now - min((v["ts"] for v in victims), default=now)) / week - 1))
    old, sectors = Counter(v["sector"] for v in older), Counter(v["sector"] for v in fresh if v["sector"])
    for v in fresh:
        v["ticker"] = _exact().get(key(short(v["name"])), "")
        v["company"], v["retail"] = names.get(v["ticker"], {}).get("n", ""), bool(RETAIL.search(v["sector"]))
    known = sorted((v for v in fresh if v["ticker"] or v["retail"]), key=lambda v: (v["ticker"] not in follow, not v["ticker"], -v["ts"]))
    return {"services": services, "holes": holes[:30], "ransom": {
        "week": len(fresh), "usual": round(len(older) / weeks) if weeks >= 1 else None, "sectors": [{"name": s, "n": n, "usual": round(old[s] / weeks, 1) if weeks >= 1 else None} for s, n in sectors.most_common(6)],
        "gangs": Counter(v["gang"] for v in fresh).most_common(4), "victims": [{k: v[k] for k in ("name", "gang", "country", "sector", "url", "ts", "ticker", "company", "retail")} for v in known[:14]]} if victims else None}
