"""How many clothes and shoes the EU buys from whom, and what it pays for a kilo (Eurostat, monthly, no key).

The official count of customs. It comes six to ten weeks late, so it is no early sign itself. It shows how much depends on a country, and
the price of a kilo shows where making clothes gets dearer or cheaper.
"""
import asyncio
import time
from collections import defaultdict

from .. import analyse, usual
from ..core import PollSource
from ..hands import turn

GOODS = {"61": "clothes", "62": "clothes", "64": "shoes"}         # chapters of the customs tariff: knitted, not knitted, shoes
EU = set("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split())
MOST = 30


def digest(body, good):
    """[[country, month, euros, kilos], ...]."""
    import json
    from ..jsonstat import cells
    rows = defaultdict(lambda: [0.0, 0.0])
    for at, v in cells(json.loads(body)):
        if at.get("indicators") in ("VALUE_EUR", "QUANTITY_KG") and len(at.get("partner", "")) == 2:
            rows[at["partner"], at["time"]][at["indicators"] == "QUANTITY_KG"] += v
    return [[cc, month, *v] for (cc, month), v in rows.items()]


class EuImports(PollSource):
    kind = "data"
    defaults = {"interval": 86400, "pause": 5, "url": "https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-059341"}

    async def poll(self):
        now, by = time.time(), defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
        since = time.strftime("%Y-%m", time.gmtime(now - 830 * 86400))
        for n, (code, good) in enumerate(GOODS.items()):
            if n:
                await asyncio.sleep(self.opt["pause"])
            text = await self.get(self.opt["url"], params={"format": "JSON", "lang": "EN", "freq": "M", "reporter": "EU27_2020", "product": code, "flow": "1", "sinceTimePeriod": since}, timeout=240)
            for cc, month, euros, kilos in await turn("imports", text, good=good):
                by[good, cc][month][0] += euros
                by[good, cc][month][1] += kilos
        known, months = analyse.countries(), sorted({m for x in by.values() for m in x})
        if not months:
            raise ValueError("no numbers in the answer")
        newest, year = months[-3:], lambda m: f"{int(m[:4]) - 1}{m[4:]}"
        for good in ("clothes", "shoes"):
            whole = {m: sum(x[m][0] for (g, cc), x in by.items() if g == good and cc in known and cc not in EU and m in x) for m in newest}
            latest = {cc: max(m for m in newest if m in x) for (g, cc), x in by.items() if g == good and cc in known and any(m in x for m in newest)}        # not every country is counted equally fast
            for cc in sorted(latest, key=lambda cc: -by[good, cc][latest[cc]][0])[:MOST]:
                x, last = by[good, cc], latest[cc]
                all_, name = whole[last], time.strftime("%B %Y", time.strptime(last, "%Y-%m"))
                euros, kilos = x[last]
                was = x.get(year(last))
                level, way = usual.ratio(euros, was[0], (0.8, 0.65, 0.45), (1.25, 1.5, 2.0)) if was and was[0] > 2e6 else (0, 0)
                kilo, once = euros / kilos if kilos else None, was[0] / was[1] if was and was[1] else None
                change = f", {abs(euros / was[0] - 1) * 100:.0f}% {'more' if euros > was[0] else 'less'} than a year before" if was and was[0] else ""
                self.gauge(f"{good} {cc}", "trade", f"{good.title()} from {known[cc]['n']}", round(euros / 1e6, 1), level, way, round(was[0] / 1e6, 1) if was else None, tell=9, unit="million euros a month", country=cc, lat=known[cc]["lat"], lon=known[cc]["lon"], certainty=95,
                           title=f"The EU bought {good} for {euros / 1e6:,.0f} million euros from {known[cc]['n']} in {name}{change}", valid=60 * 86400, kind="reported", url="https://ec.europa.eu/eurostat/databrowser/view/ds-059341/default/table",
                           text=(f"{kilo:.2f} euros a kilo" + (f", a year before {once:.2f}" if once else "") + ". " if kilo else "") + ("Trade inside the EU." if cc in EU or not all_ else f"{100 * euros / all_:.1f}% of all {good} the EU bought from outside."),
                           trend=[round(x[m][0] / 1e6, 1) if m in x else None for m in months[-26:]], extra={"good": good, "share": None if cc in EU or not all_ else round(100 * euros / all_, 1), "kilo": kilo and round(kilo, 2), "kilo_was": once and round(once, 2), "month": last})
        self.ready.set()
