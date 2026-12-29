"""Families, people, family offices and capital firms: who they are, who stands behind them and what they hold.

This knowledge changes slowly. data/investors.txt is the start, and the source `investors` renews it once a quarter: stakes from
Wikidata, and for investors who must report in the USA the complete list of their American shares from the SEC (form 13F).
"""
import functools
import json
import re
from pathlib import Path
from urllib.parse import quote

KINDS = {"family office": "Family offices", "family": "Families", "person": "People", "holding": "Holding companies", "private equity": "Private equity", "venture capital": "Venture capital", "hedge fund": "Hedge funds",
         "asset manager": "Asset managers", "sovereign fund": "States and state funds", "pension fund": "Pension funds", "foundation": "Foundations"}
ONE = {"family office": "Family office", "family": "Family", "person": "Investor", "holding": "Holding company", "private equity": "Private equity firm", "venture capital": "Venture capital firm", "hedge fund": "Hedge fund", "asset manager": "Asset manager",
       "sovereign fund": "State or state fund", "pension fund": "Pension fund", "foundation": "Foundation"}
# Investors that are listed themselves, and names that say the same in other words
LISTED = {"BRK-B": "Berkshire Hathaway", "9984.T": "SoftBank Group", "0700.HK": "Tencent Holdings", "PRX.AS": "Prosus and Naspers", "FRAS.L": "Frasers Group (Mike Ashley)", "IEP": "Icahn Enterprises", "BLK": "BlackRock", "STT": "State Street", "BX": "Blackstone",
          "KKR": "KKR", "APO": "Apollo", "CG": "Carlyle", "TPG": "TPG", "BN": "Brookfield", "EXO.AS": "Exor", "INVE-B.ST": "Investor AB (Wallenberg)", "GBLB.BR": "Groupe Bruxelles Lambert", "AMUN.PA": "Amundi", "EQT.ST": "EQT", "2020.HK": "Anta Sports"}
SAME = {"Persson family (Ramsbury)": "Ramsbury Invest", "Qatar (state fund)": "Qatar Investment Authority", "Qatar Holding": "Qatar Investment Authority", "Nike family (Swoosh LLC)": "Swoosh (Knight family)", "Novo Nordisk Foundation": "Novo Holdings", "France (state)": "Bpifrance and APE",
        "Italy (state)": "CDP (Italy)", "The Vanguard Group": "Vanguard", "Vanguard Group": "Vanguard", "Fidelity Investments": "Fidelity", "Public Investment Fund": "PIF", "Germany": "Germany (state)", "Fmr Llc": "Fidelity", "FMR LLC": "Fidelity", "Porsche SE": "PAH3.DE", "Porsche Automobil Holding": "PAH3.DE",
        "Apollo Global Management": "Apollo", "Kreditanstalt für Wiederaufbau": "KfW", **LISTED}
ABOUT = re.compile(r"\b(?:stake|shares?|invest\w*|fund|buys?|sells?|bought|sold|billion|million|deal|takeover|bid|owner|acqui\w+|portfolio|hedge|private equity|backed|holding|anteil\w*|beteiligung|übern\w+|milliarden|investor\w*)\b", re.I)


@functools.cache
def known():
    """{name: {kind, country, behind, about, holds: [(what, share)], link, wikidata, sec, find}}"""
    out = {}
    for line in (Path(__file__).parent / "data" / "investors.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line[0] == "#":
            continue
        name, kind, cc, behind, about, holds, page, wikidata, sec, names = (x.strip() for x in line.split("|"))
        stakes = [(what.strip(), None if share == "?" else float(share)) for h in holds.split(";") if h.strip() and h.strip() != "?" for what, _, share in [h.strip().rpartition(" ")]]
        words = [w.strip() for w in names.split(";") if w.strip()]
        clear, vague = [w for w in words if w[0] != "~"], [w[1:] for w in words if w[0] == "~"]
        out[name] = {"name": name, "kind": kind, "country": cc, "behind": behind, "about": about, "holds": stakes, "link": page if page.startswith("http") else "https://en.wikipedia.org/wiki/" + quote(page.replace(" ", "_"), safe="_(),.'&"),
                     "wikidata": wikidata, "sec": sec, "clear": re.compile(rf"(?<![\w&])(?:{'|'.join(map(re.escape, clear))})(?![\w&])", re.I) if clear else None,
                     "vague": re.compile(rf"(?<![\w&])(?:{'|'.join(map(re.escape, vague))})(?![\w&])") if vague else None}
    return out


@functools.lru_cache(4096)
def named(text):
    """The investors that a headline names. Names that are also normal words count only next to words about money."""
    return tuple(n for n, x in known().items() if x["clear"] and x["clear"].search(text) or x["vague"] and ABOUT.search(text) and x["vague"].search(text))


@functools.lru_cache(20000)
def canonical(owner):
    """The name that this list uses for an owner, so that 'BlackRock, Inc.' and 'BlackRock' are one."""
    if owner in known() or owner in SAME:
        return SAME.get(owner, owner)
    hits = [n for n, x in known().items() if x["clear"] and (m := x["clear"].match(owner)) and len(owner) - m.end() <= 24]
    return hits[0] if len(hits) == 1 else owner


def starter():
    return [{"owner": n, "owned": what, "share": share, "kind": "family" if x["kind"] in ("family", "family office", "person") else "state" if x["kind"] == "sovereign fund" else "stake", "source": "starter", "since": None, "url": x["link"]}
            for n, x in known().items() for what, share in x["holds"]]


def reports(db):
    """What the quarterly check found: {name: {at, period, url, total, count, top: [{name, ticker, value, weight, before}]}} from the SEC, and when Wikidata was asked."""
    funds, asked = {}, {}
    for r in db.execute("SELECT key, ts, data FROM notes WHERE source='investors'"):
        kind, _, name = r["key"].partition(":")
        if kind == "13f" and name in known():
            funds[name] = json.loads(r["data"])
        elif kind == "asked":
            asked = json.loads(r["data"]).get("at", {})
    return funds, asked


def public(name, funds=None, asked=None):
    x = known()[name]
    return {k: x[k] for k in ("name", "kind", "country", "behind", "about", "link")} | {"wikidata": f"https://www.wikidata.org/wiki/{x['wikidata']}" if x["wikidata"] else "", "report": (funds or {}).get(name), "checked": (asked or {}).get(name)}
