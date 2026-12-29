"""Who owns whom, from Wikidata (free, public domain). Once a week, for the companies of the built-in list, your own first.

Volunteers keep Wikidata, with a source for most entries, so a stake counts as reported and may be a year or two old.
"""
import asyncio
import re
import time

from .. import analyse
from ..core import PollSource

ASK = """SELECT ?t ?cLabel ?how ?xLabel ?share ?since WHERE {
  VALUES ?t { %s }
  ?c p:P414 ?l . ?l pq:P249 ?t .
  { ?c p:P127 ?s . ?s ps:P127 ?x . BIND("owner" AS ?how) } UNION { ?c p:P749 ?s . ?s ps:P749 ?x . BIND("parent" AS ?how) }
  UNION { ?c p:P1830 ?s . ?s ps:P1830 ?x . BIND("owns" AS ?how) } UNION { ?c p:P355 ?s . ?s ps:P355 ?x . BIND("daughter" AS ?how) }
  FILTER NOT EXISTS { ?s pq:P582 ?end } FILTER NOT EXISTS { ?s wikibase:rank wikibase:DeprecatedRank } FILTER NOT EXISTS { ?x wdt:P576 ?gone }
  OPTIONAL { ?s pq:P1107 ?share } OPTIONAL { ?s pq:P580 ?a } OPTIONAL { ?s pq:P585 ?b }
  BIND(COALESCE(?b, ?a) AS ?since)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,de,fr,mul". }
} LIMIT 4000"""
PLAIN = re.compile(r"[^a-z0-9]+")
LEGAL = {"inc", "corp", "corporation", "company", "co", "plc", "ag", "se", "sa", "nv", "ltd", "limited", "group", "holding", "holdings", "the", "and", "spa", "asa", "ab", "gmbh", "kgaa", "de", "of", "international"}


def words(name):
    return {w for w in PLAIN.split(name.lower()) if len(w) > 1 and w not in LEGAL}


def spellings(ticker):
    """How Wikidata may write a ticker: without the exchange, and in Hong Kong without zeros."""
    base = ticker.rpartition(".")[0] if re.search(r"\.[A-Z]{1,2}$", ticker) else ticker
    return {base, base.lstrip("0")} if ticker.endswith(".HK") else {base, base.replace("-", " "), base.replace("-", ".")}


class Ownership(PollSource):
    kind = "data"
    defaults = {"interval": 3600, "batch": 40, "pause": 20, "again": 14, "url": "https://query.wikidata.org/sparql"}

    def __init__(self, *args):
        super().__init__(*args)
        self.asked = None

    async def poll(self):
        """A few questions an hour, so that the whole list takes less than a day."""
        known, now = analyse.companies(), time.time()
        if self.asked is None:
            self.asked = {t: at for t, at in (await self.recall()).get("asked", (0, {}))[1].get("at", {}).items()}
        order = [t for t in dict.fromkeys([*self.wanted("stock"), *known]) if t in known and now - self.asked.get(t, 0) > self.opt["again"] * 86400]
        for n in range(0, min(len(order), 4 * self.opt["batch"]), self.opt["batch"]):
            if n:
                await asyncio.sleep(self.opt["pause"])
            batch = order[n:n + self.opt["batch"]]
            data = await self.get_json(self.opt["url"], params={"query": ASK % " ".join(f'"{x}"' for t in batch for x in sorted(spellings(t)))}, headers={"Accept": "application/sparql-results+json"}, timeout=90)
            for row in self.read(data, batch, known):
                self.stake(*row)
            self.asked.update(dict.fromkeys(batch, now))
            self.note("asked", {"name": "ownership", "at": self.asked})
            self.ready.set()

    @staticmethod
    def read(data, batch, known):
        """(owner, owned, share in percent, kind, since, address). Companies of our list appear with their ticker."""
        by_word, tickers = {}, {}
        for t in batch:
            for x in spellings(t):
                by_word.setdefault(x, []).append(t)
        for t, c in known.items():
            for n in (c["n"], *c["a"]):
                tickers.setdefault(n.lower(), t)
        out = {}
        for b in data.get("results", {}).get("bindings", []):
            v = {k: x.get("value", "") for k, x in b.items()}
            name, other = v.get("cLabel", ""), v.get("xLabel", "")
            # The same letters mean different companies on different exchanges, so the name must fit too.
            t = next((t for t in by_word.get(v.get("t"), ()) if any(words(name) & words(n) for n in (known[t]["n"], *known[t]["a"]))), None)
            if not t or not other or re.fullmatch(r"Q\d+", other):
                continue
            other = tickers.get(other.lower(), other)[:80]
            try:
                share = float(v["share"]) if v.get("share") else None
                share = None if share is None else round(share * 100 if share <= 1 else share, 1)
            except ValueError:
                share = None
            if other == t or share is not None and not 0 < share <= 100:
                continue
            up = v.get("how") in ("owner", "parent")
            key = (other, t) if up else (t, other)
            old = out.get(key)
            if old is None or share is not None and old[2] is None:
                out[key] = (*key, share, "group" if v.get("how") in ("parent", "daughter") else "stake", v.get("since", "")[:10] or None, None)
        return list(out.values())
