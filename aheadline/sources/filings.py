"""Who bought more than five percent of a US-listed company, from the filings at the SEC (13D: wants to have a say, 13G: does not).

The law asks for them within days, so this is often the first official trace of an investor. No key; the SEC only wants to know who asks.
"""
import re
import time

import feedparser

from .. import analyse
from ..core import PollSource, parse_time
from ..hands import turn
from .ownership import words

ENTRY = re.compile(r"^(?:SCHEDULE|SC)\s+(13[DG])(?:/A)?\s+-\s+(.+?)\s+\((\d{6,10})\)\s+\((Subject|Filed by)\)", re.I)
PLACE = re.compile(r"/data/(\d+)/(\d{18}|[\d-]{20})")
PERCENT = re.compile(r"<(?:\w+:)?(?:percentOfClass|classPercent|percentOfClassRepresented)[^>]*>\s*([\d.]+)", re.I)


def pairs(entries):
    """{filing number: {form, subject, by, cik, ts, url}}. Each filing appears twice in the list, once for either side."""
    out = {}
    for e in entries:
        m, place = ENTRY.match(e.get("title", "")), PLACE.search(e.get("link", ""))
        if not m or not place:
            continue
        number = place[2].replace("-", "")
        f = out.setdefault(number, {"form": m[1].upper(), "ts": parse_time(e.get("updated")) or time.time(), "url": e.get("link")})
        if m[4].lower() == "subject":
            f.update(subject=m[2], cik=m[3].lstrip("0"))
        else:
            f["by"] = m[2]
    return {k: f for k, f in out.items() if f.get("subject") and f.get("by")}


def digest(body):
    feed = feedparser.parse(body)
    if feed.bozo and not feed.entries:
        raise ValueError("not a readable list")
    return pairs(feed.entries)


def tidy(name):
    return " ".join(w if len(w) <= 3 and w not in ("INC", "LTD", "THE", "AND") else w.capitalize() for w in name.replace("/", " ").split()) if name.isupper() else name


class Filings(PollSource):
    kind = "data"
    defaults = {"interval": 1800, "most": 8, "list": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=SCHEDULE+{form}&count=100&output=atom", "file": "https://www.sec.gov/Archives/edgar/data/{cik}/{number}/primary_doc.xml"}

    def __init__(self, *args):
        super().__init__(*args)
        self.names, self.seen = {}, set()
        for t, c in analyse.companies().items():
            if "." not in t:
                for n in (c["n"], *c["a"]):
                    self.names.setdefault(frozenset(words(n)), t)

    async def poll(self):
        done, bad = 0, 0
        for form in ("13D", "13G"):
            try:
                found = await turn("filings", await self.get(self.opt["list"].format(form=form)))
            except Exception as e:
                self.problems[form] = f"{type(e).__name__}: {e}"[:200]
                bad += 1
                continue
            self.problems.pop(form, None)
            self.parts.ok(form)
            for number, f in found.items():
                ticker = self.names.get(frozenset(words(f["subject"])))
                if number in self.seen or not ticker or done >= self.opt["most"]:
                    continue
                self.seen.add(number)
                done += 1
                try:
                    found = PERCENT.findall((await self.get(self.opt["file"].format(cik=f["cik"], number=number))).decode("utf-8", "replace"))
                except Exception:
                    found = []                      # the filing itself is what counts
                share = max((float(x) for x in found if 0 < float(x) <= 100), default=None)
                by = tidy(f["by"])[:80]
                self.stake(by, ticker, share, "stake", time.strftime("%Y-%m-%d", time.gmtime(f["ts"])), f["url"])
                self.note(number, {"name": f"{by} in {analyse.companies()[ticker]['n']}", "ticker": ticker, "by": by, "share": share, "form": f["form"], "url": f["url"], "at": f["ts"]}, f["ts"])
            self.ready.set()
        if bad == 2:
            raise RuntimeError("; ".join(self.problems.values())[:300])
