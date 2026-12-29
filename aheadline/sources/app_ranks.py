"""Which shopping apps people load right now: places in Apple's list of the 100 most loaded free apps (Apple Marketing Tools, no key).

How much a fashion shop sells is known months later. How many people load its app shows the next morning, so the place in the list
is a stand-in for interest. It is not a number of customers: discounts and advertising move it too.
"""
import asyncio
import json
import re
import time

from .. import usual
from ..core import PollSource

ALONE = r"%s(?=\s*(?:$|[:|,–—-]))"         # ordinary words count only if the name ends there
# name of the app as Apple writes it (start of the name), name shown, listed company behind it
APPS = [(re.compile(rf"^(?:{p})\b", re.I), n, t) for p, n, t in (
    ("vinted", "Vinted", ""), ("zalando(?! (?:lounge|priv))", "Zalando", "ZAL.DE"), ("zalando lounge|zalando priv", "Zalando Lounge", "ZAL.DE"), ("about you", "ABOUT YOU", "ZAL.DE"), ("shein", "SHEIN", ""), ("temu", "Temu", "PDD"), ("aliexpress", "AliExpress", "BABA"),
    ("h&m", "H&M", "HM-B.ST"), ("zara", "ZARA", "ITX.MC"), ("bershka", "Bershka", "ITX.MC"), ("pull ?& ?bear", "Pull&Bear", "ITX.MC"), ("c&a", "C&A", ""), ("primark", "Primark", "ABF.L"), ("uniqlo", "Uniqlo", "9983.T"), (ALONE % "mango", "Mango", ""), ("asos", "ASOS", "ASC.L"),
    ("nike(?! (?:run|training))|snkrs", "Nike", "NKE"), ("adidas(?! running)|confirmed", "adidas", "ADS.DE"), (ALONE % "puma", "PUMA", "PUM.DE"), ("jd sports", "JD Sports", "JD.L"), ("foot locker", "Foot Locker", "DKS"), ("snipes", "SNIPES", ""), ("tk maxx|tj ?maxx", "TK Maxx", "TJX"),
    ("deichmann", "DEICHMANN", ""), ("otto", "OTTO", ""), ("bonprix", "bonprix", ""), ("kik", "KiK", ""), ("breuninger", "Breuninger", ""), ("tommy hilfiger", "Tommy Hilfiger", "PVH"), ("calvin klein", "Calvin Klein", "PVH"), (ALONE % "next", "Next", "NXT.L"), ("marks (?:&|and) spencer|m&s", "Marks & Spencer", "MKS.L"),
    ("new look", "New Look", ""), ("boohoo|debenhams", "Debenhams", "DEBS.L"), ("depop", "Depop", ""), ("whatnot", "Whatnot", ""), ("kleinanzeigen", "Kleinanzeigen", ""), ("ebay", "eBay", "EBAY"), ("amazon shopping|amazon(?! (?:prime|music|alexa|photos|flex))", "Amazon", "AMZN"), (ALONE % "shop", "Shop", "SHOP"),
    ("klarna", "Klarna", "KLAR"), ("decathlon", "Decathlon", ""), ("lululemon", "lululemon", "LULU"), (ALONE % "gap", "Gap", "GAP"), ("old navy", "Old Navy", "GAP"), ("levi", "Levi's", "LEVI"), ("abercrombie|hollister", "Abercrombie & Hollister", "ANF"), ("american eagle", "American Eagle", "AEO"), ("pepco", "Pepco", ""), (ALONE % "action", "Action", "III.L"),
    ("s\\.oliver", "s.Oliver", ""), ("hugo boss", "Hugo Boss", "BOSS.DE"), ("best secret|bestsecret", "BestSecret", ""), ("veepee|vente-priv", "Veepee", ""), ("macy", "Macy's", "M"), ("nordstrom", "Nordstrom", ""), (ALONE % "target", "Target", "TGT"), ("walmart", "Walmart", "WMT"), ("ikea", "IKEA", ""))]
LANDS = {"de": "Germany", "at": "Austria", "ch": "Switzerland", "gb": "United Kingdom", "fr": "France", "it": "Italy", "es": "Spain", "nl": "Netherlands", "pl": "Poland", "us": "United States"}


def read(data):
    """{name of the shop: place} of one country."""
    out = {}
    for place, x in enumerate(data["feed"]["results"], 1):
        name = next((n for find, n, _ in APPS if find.search(str(x.get("name") or "").strip())), "")
        if name:
            out.setdefault(name, place)
    return out


class AppRanks(PollSource):
    kind = "data"
    defaults = {"interval": 14400, "pause": 3, "countries": list(LANDS), "url": "https://rss.marketingtools.apple.com/api/v2/{cc}/apps/top-free/100/apps.json"}

    async def poll(self):
        now, ranks = time.time(), {}
        for n, cc in enumerate(self.opt["countries"]):
            if n:
                await asyncio.sleep(self.opt["pause"])
            try:
                ranks[cc] = read(json.loads(await self.get(self.opt["url"].format(cc=cc))))
                self.problems.pop(cc.upper(), None)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError) as e:
                self.problems[cc.upper()] = f"{type(e).__name__}: {e}"[:200]
        if not ranks:
            raise RuntimeError("; ".join(self.problems.values()))
        kept = {k: v for k, (_, v) in (await self.recall()).items()}
        seen, tickers = {*kept.get("apps", {}).get("names", ()), *(a for r in ranks.values() for a in r)}, {n: t for _, n, t in APPS}
        self.note("apps", {"name": "apps seen", "names": sorted(seen)}, now)
        home = next(iter(ranks))
        for app in sorted(seen):
            there = {cc: r[app] for cc, r in ranks.items() if app in r}
            reach = round(sum(101 - p for p in there.values()) / len(ranks), 1)        # 100: first place everywhere, 0: nowhere among the first 100
            u = usual.usual(await self.history("own:apps", app), now, hourly=False)
            self.prices([("own:apps", app, now // 3600 * 3600, reach, None, None)])
            level, way = usual.level(reach, u["usual"], u["spread"], floor=6.0)
            best = sorted(there.items(), key=lambda x: (x[0] != home, x[1]))
            said = ", ".join(f"{LANDS.get(cc, cc.upper())} {p}" for cc, p in best[:4]) or "nowhere among the first 100"
            if reach or u["usual"]:
                self.gauge(app, "demand", f"App of {app}", reach, level, way, None if u["usual"] is None else round(u["usual"], 1), tell=3, unit="points", title=f"App of {app}: place in the list of most loaded apps: {said}" + (f", {'more' if way > 0 else 'fewer'} people load it than usual" if level else ""), certainty=70, kind="estimated",
                           text="More people load the app than usual. Advertising, a big sale or a trend are typical reasons." if way > 0 else "Fewer people load the app than usual." if level else "The place in the list stands in for interest in the shop. 100 points would be first place everywhere.", days=u["days"], need=u["need"], valid=86400, theme=None, url="https://apps.apple.com",
                           extra={"ranks": there, **({"ticker_of": tickers[app], "service": "this app"} if tickers.get(app) else {})})
        self.ready.set()
