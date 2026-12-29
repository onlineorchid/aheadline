"""What families, family offices and capital firms own, renewed once a quarter: from Wikidata, and from form 13F at the SEC.

Whoever manages more than 100 million dollars in American shares must publish the list 45 days after each quarter. No key; the
SEC asks for a contact, which comes from the settings. A quarter means about 250 small requests, spread over some hours.
"""
import asyncio
import re
import time
import xml.etree.ElementTree as ET
from collections import defaultdict

from .. import analyse, investors
from ..core import PollSource
from ..hands import turn
from .ownership import spellings, words

ASK = """SELECT ?i ?cLabel ?t ?share ?since WHERE {
  VALUES ?i { %s }
  { ?c p:P127 ?s . ?s ps:P127 ?i . } UNION { ?i p:P1830 ?s . ?s ps:P1830 ?c . } UNION { ?i p:P355 ?s . ?s ps:P355 ?c . }
  FILTER NOT EXISTS { ?s pq:P582 ?end } FILTER NOT EXISTS { ?s wikibase:rank wikibase:DeprecatedRank } FILTER NOT EXISTS { ?c wdt:P576 ?gone }
  OPTIONAL { ?s pq:P1107 ?share } OPTIONAL { ?s pq:P580 ?a } OPTIONAL { ?s pq:P585 ?b }
  OPTIONAL { ?c p:P414 ?l . ?l pq:P249 ?t . FILTER NOT EXISTS { ?l pq:P582 ?left } }
  BIND(COALESCE(?b, ?a) AS ?since)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,de,fr,mul". }
} LIMIT 3000"""


# What the SEC writes behind a name and nobody says: classes of shares, places of registration, "new" after a change of form.
TAIL = {"NEW", "DEL", "COM", "INC", "CORP", "CO", "LTD", "PLC", "LLC", "LP", "SA", "NV", "AG", "SE", "CL", "SHS", "ADR", "ADS", "SPONSORED", "SPON", "THE", "DE", "N", "V", "A", "B", "C", "/DE/", "HLDGS", "HLDG", "GROUP", "GRP", "COS", "TR"}

SMALL = {"OF", "AND", "FOR", "THE", "IN", "ON", "DE"}


def plain(issuer):
    words_ = issuer.replace(".", "").split()
    while len(words_) > 1 and words_[-1].upper() in TAIL:
        words_.pop()
    return " ".join(w.lower() if n and w.upper() in SMALL else w if len(w) <= 3 and w.isupper() else w.capitalize() for n, w in enumerate(words_))[:60]


def holdings(body):
    """[(issuer, value in dollars, shares)] of a 13F table, the same issuer added up, options left out."""
    out = defaultdict(lambda: [0.0, 0.0])
    for row in ET.fromstring(body).iter():
        if row.tag.rpartition("}")[2] != "infoTable":
            continue
        v = {e.tag.rpartition("}")[2]: (e.text or "").strip() for e in row.iter()}
        if v.get("putCall"):
            continue
        try:
            value, shares = float(v.get("value") or 0), float(v.get("sshPrnamt") or 0)
        except ValueError:
            continue
        x = out[v.get("nameOfIssuer", "")]
        x[0] += value
        x[1] += shares
    return sorted(((n, v, s) for n, (v, s) in out.items() if n and v > 0), key=lambda x: -x[1])


class Investors(PollSource):
    kind = "data"
    defaults = {"interval": 3600, "again": 80, "batch": 15, "most": 6, "pause": 10, "wikidata": "https://query.wikidata.org/sparql",
                "sec": "https://data.sec.gov/submissions/CIK{cik:0>10}.json", "files": "https://www.sec.gov/Archives/edgar/data/{cik}/{number}/{name}"}

    def __init__(self, *args):
        super().__init__(*args)
        self.asked, self.names, self.tried = None, {}, {}
        for t, c in analyse.companies().items():
            if "." not in t:
                for n in (c["n"], *c["a"]):
                    self.names.setdefault(frozenset(words(n)), t)

    async def poll(self):
        """A few every hour until all are done, then nothing for a quarter."""
        now = time.time()
        if self.asked is None:
            self.asked = dict((await self.recall()).get("asked", (0, {}))[1].get("at", {}))
        due = [n for n in investors.known() if now - self.asked.get(n, 0) > self.opt["again"] * 86400 and now - self.tried.get(n, 0) > 86400]      # what failed gets another chance tomorrow
        group = [n for n in due if investors.known()[n]["wikidata"]][:self.opt["batch"]] or due[:self.opt["batch"]]
        if group:
            await self._stakes([n for n in group if investors.known()[n]["wikidata"]])
            for n in [n for n in group if investors.known()[n]["sec"]][:self.opt["most"]]:
                await asyncio.sleep(self.opt["pause"])
                try:
                    await self._report(n)
                    self.problems.pop(n, None)
                except Exception as e:
                    self.problems[n], self.tried[n] = f"{type(e).__name__}: {e}"[:200], now
            done = [n for n in group if not investors.known()[n]["sec"]] + [n for n in group if investors.known()[n]["sec"]][:self.opt["most"]]
            self.asked.update({n: now for n in done if self.tried.get(n) != now})
            self.note("asked", {"name": "investors", "at": self.asked})
        self.ready.set()

    async def _stakes(self, names):
        if not names:
            return
        by = {investors.known()[n]["wikidata"]: n for n in names}
        data = await self.get_json(self.opt["wikidata"], params={"query": ASK % " ".join(f"wd:{q}" for q in by)}, headers={"Accept": "application/sparql-results+json"}, timeout=90)
        for row in self.read(data, by):
            self.stake(*row)

    @staticmethod
    def read(data, by):
        """(owner, owned, share, kind, since, address). At most 40 for one owner, those with a ticker or a share first."""
        tickers, spelled = {}, defaultdict(list)
        for t, c in analyse.companies().items():
            for n in (c["n"], *c["a"]):
                tickers.setdefault(n.lower(), t)
            for x in spellings(t):
                spelled[x].append(t)
        out = defaultdict(dict)
        for b in data.get("results", {}).get("bindings", []):
            v = {k: x.get("value", "") for k, x in b.items()}
            name, q = v.get("cLabel", ""), v.get("i", "").rpartition("/")[2]
            if q not in by or not name or re.fullmatch(r"Q\d+", name):
                continue
            t = tickers.get(name.lower()) or next((t for t in spelled.get(v.get("t"), ()) if words(name) & words(analyse.companies()[t]["n"])), None)
            try:
                share = float(v["share"]) if v.get("share") else None
                share = None if share is None else round(share * 100 if share <= 1 else share, 1)
            except ValueError:
                share = None
            if share is not None and not 0 < share <= 100:
                continue
            old = out[by[q]].get(t or name[:80])
            if old is None or share is not None and old[2] is None:
                out[by[q]][t or name[:80]] = (by[q], t or name[:80], share, "group" if share is None or share > 50 else "stake", v.get("since", "")[:10] or None, f"https://www.wikidata.org/wiki/{q}")
        return [r for rows in out.values() for r in sorted(rows.values(), key=lambda r: (r[1] not in analyse.companies(), r[2] is None, -(r[2] or 0)))[:40]]

    async def _report(self, name):
        cik = investors.known()[name]["sec"]
        about = await self.get_json(self.opt["sec"].format(cik=cik))
        x = investors.known()[name]
        if not (words(about.get("name", "")) & words(f"{name} {x['behind']} {x['link'].rpartition('/')[2].replace('_', ' ')}")):      # a wrong number would show a stranger's shares
            raise ValueError(f"the SEC knows number {cik} as {about.get('name', '')[:60]}")
        r = about["filings"]["recent"]
        lists = [(r["reportDate"][i], r["filingDate"][i], r["accessionNumber"][i].replace("-", "")) for i, form in enumerate(r["form"]) if form == "13F-HR"][:2]
        if not lists or time.time() - time.mktime(time.strptime(lists[0][1], "%Y-%m-%d")) > 400 * 86400:
            self.note(f"13f:{name}", {"name": name, "at": lists[0][1] if lists else "", "none": True})
            return
        tables = [await self._table(cik, number) for _, _, number in lists]
        total, before = sum(v for _, v, _ in tables[0]) or 1, {frozenset(words(n)): s for n, _, s in tables[1]} if len(tables) > 1 else {}
        top = []
        for issuer, value, shares in tables[0][:25]:
            key = frozenset(words(issuer))
            was, ticker = before.get(key), self.names.get(key) or self.names.get(frozenset(words(plain(issuer))))
            top.append({"name": analyse.companies()[ticker]["n"] if ticker else plain(issuer), "ticker": ticker, "value": round(value), "weight": round(100 * value / total, 1),
                        "change": None if not before else "new" if was is None else round(100 * (shares / was - 1)) if was else None})
        now = {frozenset(words(n)) for n, _, _ in tables[0]}
        self.note(f"13f:{name}", {"name": name, "period": lists[0][0], "at": lists[0][1], "total": round(total), "count": len(tables[0]), "top": top, "gone": [plain(n) for n, _, _ in tables[1][:25] if frozenset(words(n)) not in now][:6] if len(tables) > 1 else [],
                                  "url": self.opt["files"].format(cik=cik, number=lists[0][2], name="")})

    async def _table(self, cik, number):
        """The list of shares lies in a file whose name everybody chooses freely."""
        index = await self.get_json(self.opt["files"].format(cik=cik, number=number, name="index.json"))
        names = [f["name"] for f in index["directory"]["item"] if f["name"].lower().endswith(".xml") and f["name"].lower() != "primary_doc.xml"]
        if not names:
            raise LookupError("no list of shares in this filing")
        return await turn("holdings", await self.get(self.opt["files"].format(cik=cik, number=number, name=names[0]), timeout=90))
