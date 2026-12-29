"""Follow the money: who owns whom, who buys whom, and which stocks really move together.

Three kinds of knowledge, each with its origin:
  reported   stakes from Wikidata and from filings at the US stock exchange supervision (SEC), and deals that headlines report
  starter    data/owners.json, a short list of well-known owners with rounded shares, until the sources above have delivered
  measured   how two stocks moved together in the last months, calculated from their prices
"""
import functools
import json
import math
import re
import sqlite3
from pathlib import Path

from . import investors
from .impact import certainty_of_story

RANK = {"sec": 3, "wikidata": 2, "starter": 1}
KIND = {"stake": "holds a stake in", "group": "owns", "state": "holds", "family": "controls", "parent": "owns"}


@functools.cache
def starter():
    rows = json.loads((Path(__file__).parent / "data/owners.json").read_text(encoding="utf-8"))
    more = investors.starter()
    have = {(r["owner"], r["owned"]) for r in more}
    old = [{"owner": investors.canonical(a), "owned": b, "share": share, "kind": kind, "source": "starter", "since": None, "url": None} for a, b, share, kind in rows]
    return more + [r for r in old if (r["owner"], r["owned"]) not in have]


def load(db):
    """All known stakes; for the same pair the better source wins."""
    best = {(r["owner"].lower(), r["owned"].lower()): r for r in starter()}
    ours = {}                                       # company: the owners that the starter list names, to find the same one under a longer name
    for owner, owned in best:
        ours.setdefault(owned, set()).add(owner)
    try:
        rows = [dict(r) for r in db.execute("SELECT owner, owned, share, kind, since, source, url FROM stakes")]
    except sqlite3.OperationalError:
        rows = []
    for r in sorted(rows, key=lambda r: RANK.get(r["source"], 0)):
        r["owner"] = investors.canonical(r["owner"])
        key = (r["owner"].lower(), r["owned"].lower())
        old = best.get(key)
        if r["source"] != "starter":                # Porsche SE is Porsche Automobil Holding
            first = key[0].split()[0] if key[0].strip() else ""
            for o in [o for o in ours.get(key[1], ()) if o != key[0] and len(first) > 3 and o.split()[0] == first]:
                x = best[o, key[1]]
                if x["share"] is None or r["share"] is None or abs(x["share"] - r["share"]) <= 5:
                    del best[o, key[1]]
                    ours[key[1]].discard(o)
            ours.get(key[1], set()).discard(key[0])     # from now on it comes from the better source
        best[key] = {**r, "share": r["share"] if r["share"] is not None else old["share"] if old else None}
    return list(best.values())


_kept = {}


def web(db, names):
    """The web of stakes, read again only after something was added. The list changes a few times a day, but every page needs it."""
    try:
        mark = tuple(db.execute("SELECT COUNT(*), MAX(ts) FROM stakes").fetchone())
    except sqlite3.OperationalError:
        mark = None
    where = db.execute("PRAGMA database_list").fetchone()[2]
    if where not in _kept or _kept[where][0] != (mark, id(names), len(names)):
        _kept.clear()
        _kept[where] = (mark, id(names), len(names)), Money(load(db), names)
    return _kept[where][1]


class Money:
    """The web of stakes, for quick questions."""

    def __init__(self, stakes, names):
        self.stakes, self.names, self.up, self.down = stakes, names, {}, {}
        for r in stakes:
            self.up.setdefault(r["owned"], []).append(r)
            self.down.setdefault(r["owner"], []).append(r)
        for rows in (*self.up.values(), *self.down.values()):
            rows.sort(key=lambda r: -(r["share"] or 1))

    def holds(self, t):
        """What a company or an investor owns. Some investors are listed companies themselves."""
        return [*self.down.get(t, ()), *(self.down.get(investors.LISTED[t], ()) if t in investors.LISTED else ())]

    def label(self, x):
        return self.names.get(x, x)

    def _row(self, r, other):
        return {"id": other, "name": self.label(other), "ticker": other if other in self.names else None, "share": r["share"], "kind": r["kind"], "source": r["source"], "since": r["since"], "url": r["url"]}

    def of(self, t, most=8):
        """Owners and holdings of one company."""
        return {"owners": [self._row(r, r["owner"]) for r in self.up.get(t, ())][:most], "owns": [self._row(r, r["owned"]) for r in self.holds(t)][:most + 6]}

    def touched(self, tickers, least=10):
        """Listed companies that also feel it when something happens to these: big owners and big holdings."""
        out = {}
        for t in tickers:
            for r in self.up.get(t, ()):
                if r["owner"] in self.names and r["owner"] not in tickers and (r["share"] or 0) >= least:
                    out.setdefault(r["owner"], f"{self.label(r['owner'])} holds about {r['share']:.0f}% of {self.label(t)}")
            for r in self.holds(t):
                if r["owned"] in self.names and r["owned"] not in tickers and (r["share"] or 0) >= least:
                    out.setdefault(r["owned"], f"{self.label(t)} holds about {r['share']:.0f}% of {self.label(r['owned'])}")
        return [{"ticker": t, "name": self.label(t), "why": why} for t, why in out.items()][:6]

    def between(self, a, b):
        """How two companies are tied by ownership, or None: directly, or through the same owner."""
        for r in self.holds(a):
            if r["owned"] == b:
                return f"{self.label(a)} {KIND.get(r['kind'], 'holds a stake in')} {self.label(b)}" + (f" (about {r['share']:.0f}%)" if r["share"] else "")
        shared = {r["owner"] for r in self.up.get(a, ())} & {r["owner"] for r in self.up.get(b, ())}
        return f"{self.label(sorted(shared)[0])} has a large stake in both" if shared else None


# --- deals in headlines -------------------------------------------------------------------------------

BUY = re.compile(r"^(?P<a>.{2,70}?)\s+(?:(?:to|will|agrees? to|set to|plans? to|wants? to|in talks to|nears? deal to|close to|considers?|could|may|has|completes?|closes)\s+)*"
                 r"(?P<v>buys?|buying|bought|acquires?|acquiring|acquired|take ?over|takes over|taking over|snaps up|acquisition of|takeover of|purchase of|übernimmt|kauft|will .{0,20}übernehmen)\s+(?P<b>.{2,90})$", re.I)
STAKE = re.compile(r"^(?P<a>.{2,70}?)\s+(?:(?:to|will|agrees? to|set to|plans? to|in talks to|has|is)\s+)*"
                   r"(?P<v>takes?|buys?|acquires?|builds?|raises?|increases?|lifts?|ups|cuts?|sells?|reduces?|trims?|exits?|holds?|discloses?|reveals?|baut|erhöht|verkauft|kauft|hält|senkt|übernimmt)\s+(?:(?:a|an|its|his|her|the|new|einen|seinen|seine|ihre|eine)\s+)*"
                   r"(?P<w>(?:[\w.,-]+(?:%| percent| prozent)?\s+){0,4}?(?:stake|holding|shareholding|anteil|beteiligung|anteile))\s+(?:(?:in|of|at|an|von|bei|to|on)\s+)?(?P<b>.{2,90})$", re.I)
SHARE = re.compile(r"(\d{1,2}(?:[.,]\d+)?)\s?(?:%|percent|per cent|prozent)", re.I)
MONEY = re.compile(r"(?:(US\$|\$|€|£|¥)\s?(\d+(?:[.,]\d+)?)\s?(billion|bln|bn|million|mln|mn|m|trillion|b)\b|(\d+(?:[.,]\d+)?)\s?(billion|bln|bn|million|mln|milliarden|mrd\.?|millionen|mio\.?)\s?(dollars?|euros?|pounds?|yen))", re.I)
OPEN = re.compile(r"\b(?:to|talks|nears?|plans?|consider\w*|could|may|wants?|offers?|bids?|will|agrees?|set to|gespräche|will|plant)\b", re.I)
SELL = re.compile(r"sell|cut|reduc|trim|exit|verkauf|senkt", re.I)
JUNK = re.compile(r"\b(?:time|lead|shares? (?:slide|fall)|home|house|ticket|gold|bitcoin|crypto|weapons?|drones?|oil|gas|jets?|missiles?|control of|power|back|fewer|more|less|new|bid|offer|licen[cs]es?|aircraft|planes?|ships?|chips?|stocks?|bonds?|time|coal|wheat|land)\b", re.I)


def money(text):
    """The amount a headline names, as text."""
    m = MONEY.search(text)
    if not m:
        return ""
    sign, a, unit, b, unit2, currency = m.groups()
    big = (unit or unit2).lower()
    word = "trillion" if big.startswith("tr") else "billion" if big[0] == "b" or big.startswith(("mill", "mrd")) and big.startswith(("milliard", "mrd")) else "million"
    if sign:
        return f"{sign.replace('US', '')}{a} {word}"
    return f"{b} {word} {currency.lower()}"


TURNED = re.compile(r"^(?P<b>[^:]{2,40}): (?P<a>.{2,60}?) (?P<v>.*\b(?:stake|holding|anteil|beteiligung)\b.*)$", re.I)


def deal(title, stocks):
    """{buyer, target, share, amount, open, kind} if the headline reports a purchase or a stake and we know one of the companies."""
    if (m := TURNED.match(title)) and any(not why for why in stocks.find(m["b"]).values()):       # "Commerzbank: UniCredit raises its stake to 35 percent"
        rest = re.split(r"\b(?:stake|holding|anteil|beteiligung)\b", m["v"], maxsplit=1, flags=re.I)
        title = f"{m['a']} {rest[0]}stake in {m['b']}{rest[1]}"
    for kind, pattern in (("stake", STAKE), ("buy", BUY)):
        m = pattern.match(title)
        if not m:
            continue
        a, b = m["a"].strip(" ,:'\"“”‘’"), re.sub(r"^\d+(?:[.,]\d+)? ?(?:%|pct|percent) (?:of|in) |\s*\([^)]*\)?$", "", re.split(r"\s+(?:for|in|from|amid|after|as|despite|für|von|nach)\s+|[,;|–—]|:\s", m["b"])[0].strip(" .'\"“”‘’"))
        left, right = [t for t, why in stocks.find(a).items() if not why], [t for t, why in stocks.find(b).items() if not why]
        if re.search(r"['’]s$", a) or kind == "buy" and re.match(r"\d|(?:takeover )?(?:bid|offer)\b", b, re.I):        # "eBay's buy of ...", "to buy 45 aircraft"
            continue
        if not (left or right) or kind == "buy" and not right and (JUNK.search(b) or not b[:1].isupper() and not b[:1].isdigit()) or len(b) < 2 or re.match(r"\d+(?:[.,]\d+)? ?(?:%|percent|prozent)", b, re.I):
            continue
        share = SHARE.search(m["w"]) or SHARE.search(title[m.end("w"):]) if kind == "stake" else SHARE.search(m["b"])
        return {"buyer": left[0] if left else a[-60:], "target": right[0] if right else b[:60], "share": float(share[1].replace(",", ".")) if share else None, "amount": money(title),
                "open": bool(OPEN.search(title[:m.end("v")])), "sells": kind == "stake" and bool(SELL.match(m["v"])), "kind": kind}
    return None


def deals(found, stocks, names):
    """The deals among the current stories."""
    out = []
    for s in found:
        if s["group"] == "other" or s["topic"] in ("culture", "crime") or not stocks:
            continue
        d = next((x for t in (s["raw"]["title"], *(p[1] for p in reversed(s["raw"].get("past", [])))) if (x := deal(t, stocks))), None)
        if d:
            out.append({**d, "story": s["id"], "title": s["title"], "ts": s["first"], "outlets": s["outlets"], "certainty": s["certainty"]["score"] if "certainty" in s else certainty_of_story(s)["score"],
                        "buyer_name": names.get(d["buyer"], d["buyer"]), "target_name": names.get(d["target"], d["target"])})
    return sorted(out, key=lambda d: -(d["outlets"] ** 0.5 * d["certainty"]))[:40]


def keep(db, found):
    with db:
        db.executemany("INSERT INTO deals VALUES(?,?,?) ON CONFLICT DO UPDATE SET data=excluded.data", [(d["story"], d["ts"], json.dumps(d, ensure_ascii=False)) for d in found])


def filings(db, now, most=40):
    """The newest reports of large stakes at the SEC: [{name, ticker, by, share, form, url, at}]."""
    try:
        rows = [json.loads(r[0]) for r in db.execute("SELECT data FROM notes WHERE source='filings' AND ts>=? ORDER BY ts DESC LIMIT ?", (now - 30 * 86400, most))]
    except sqlite3.OperationalError:
        return []
    return [r for r in rows if r.get("ticker")]


def last(db, now, most=60):
    try:
        return [json.loads(r[0]) for r in db.execute("SELECT data FROM deals WHERE ts>=? ORDER BY ts DESC LIMIT ?", (now - 60 * 86400, most))]
    except sqlite3.OperationalError:
        return []


# --- which stocks move together --------------------------------------------------------------------------

def together(db, ticker, names, days=120, most=8):
    """Stocks and raw materials that moved like this one, with the general market taken out. [{ticker, name, r, days}]
    r is the correlation of daily changes. It shows that two prices react to the same things, not that one moves the other."""
    rows = {r[0]: {d: c for d, c in json.loads(r[1])[-days - 5:] if c} for r in db.execute("SELECT ticker, closes FROM quotes")}
    base = _returns(rows.get("^GSPC", {}))
    mine = _returns(rows.get(ticker, {}))
    if len(mine) < 40:
        return []
    mine = _without(mine, base)
    out = []
    for t, closes in rows.items():
        if t == ticker or t.startswith("^") or t == "BTC-USD":
            continue
        other = _without(_returns(closes), base)
        days_ = mine.keys() & other.keys()
        if len(days_) >= 40:
            r = _corr([mine[d] for d in days_], [other[d] for d in days_])
            if abs(r) >= 0.35:
                out.append({"ticker": t, "name": names.get(t, t), "r": round(r, 2), "days": len(days_)})
    return sorted(out, key=lambda x: -abs(x["r"]))[:most]


def _returns(closes):
    days = sorted(closes)
    return {b: closes[b] / closes[a] - 1 for a, b in zip(days, days[1:]) if closes[a] and b - a <= 5}


def _without(mine, base):
    days = mine.keys() & base.keys()
    if len(days) < 30:
        return mine
    x, y = [base[d] for d in days], [mine[d] for d in days]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    var = sum((a - mx) ** 2 for a in x)
    beta = sum((a - mx) * (b - my) for a, b in zip(x, y)) / var if var else 0
    return {d: mine[d] - beta * base[d] for d in days}


def _corr(a, b):
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va, vb = sum((x - ma) ** 2 for x in a), sum((x - mb) ** 2 for x in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb) if va and vb else 0.0
