"""Ships that call at all ports of a country, for every country with a coast, against its own average of the last year (IMF PortWatch).

A crisis that lasts for months becomes "usual" if one only looks at the last year. So the year 2023 counts too: where far fewer
ships came in the last year than then, 2023 is the yardstick, and the page says that this state lasts.

One method for the whole world: the positions of all large ships from satellites, about a week late. It fills the places for
which the list of single ports has none.
"""
import time

from .. import analyse, arcgis, usual
from ..core import PollSource, parse_time


class PortCountries(PollSource):
    kind = "data"
    defaults = {"interval": 43200, "wait": [], "least": 5, "url": "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/FeatureServer/0/query"}

    async def _sum(self, first, last):
        """{ISO3: ships from the first to the last day}"""
        stats = '[{"statisticType":"sum","onStatisticField":"portcalls","outStatisticFieldName":"n"}]'
        rows = await arcgis.rows(self, self.opt["url"], page=1000, most=2, wait=self.opt["wait"], where=f"date >= DATE '{first}' AND date <= DATE '{last}'", groupByFieldsForStatistics="ISO3", outStatistics=stats)
        return {r["ISO3"]: r["n"] for r in rows if r.get("ISO3") and r.get("n") is not None}

    async def poll(self):
        day = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts))
        newest = await arcgis.ask(self, self.opt["url"], wait=self.opt["wait"], where="1=1", outStatistics='[{"statisticType":"max","onStatisticField":"date","outStatisticFieldName":"d"}]')
        value = next(iter((newest.get("features") or [{}])[0].get("attributes", {}).values()), None)
        end = parse_time(value) if value else 0
        if not end:
            raise ValueError("no newest day in the answer")
        end -= 3 * 86400                            # the newest days are counted only in part
        kept = (await self.recall()).get("base", (0, {}))[1]
        if time.time() - kept.get("at", 0) > 21 * 86400 or "then" not in kept:
            then = kept.get("then") or {k: round(n / 365, 2) for k, n in (await self._sum("2023-01-01", "2023-12-31")).items()}
            kept = {"at": time.time(), "name": "usual ships per country", "then": then, "n": {k: round(n / 365, 2) for k, n in (await self._sum(day(end - 400 * 86400), day(end - 36 * 86400))).items()}}
            self.note("base", kept)
        now, before = await self._sum(day(end - 6 * 86400), day(end)), await self._sum(day(end - 34 * 86400), day(end - 28 * 86400))
        if not now:
            raise ValueError("no ships in the answer")
        total = sum(now.values()) / 7 / max(1, sum(kept["n"].get(k, 0) for k in now))
        if total < 0.6:
            raise ValueError("the last week is counted only in part so far")
        three = {c["i3"]: cc for cc, c in analyse.countries().items() if c.get("i3")}
        for iso in kept["n"].keys() | kept["then"].keys():          # also those where no ship came at all
            n, cc, normal, then = now.get(iso, 0), three.get(iso), kept["n"].get(iso, 0), kept["then"].get(iso, 0)
            lasting = then >= self.opt["least"] and normal < 0.7 * then
            normal = then if lasting else normal
            if not cc or normal < self.opt["least"]:
                continue
            c, value = analyse.countries()[cc], n / 7
            level, way = usual.ratio(value, normal)
            level = min(level, 1) if way > 0 else min(level, 2) if normal < 12 else level
            old = before.get(iso, 0) / 7
            self.prices([("own:port_country", cc, end, round(value, 1), None, None)])
            self.gauge(cc, "port", f"All ports, {c['n']}", round(value, 1), level, way, round(normal, 1), unit="ships a day", title=f"Ports of {c['n']}: {value:.0f} ships a day, usual are {normal:.0f}" + (" (2023)" if lasting else ""), certainty=85, ts=end, country=cc, lat=c["lat"], lon=c["lon"],
                       change=round(value / old - 1, 2) if old >= 3 else None, kind="measured", url="https://portwatch.imf.org/", valid=12 * 86400, wide=True,
                       text="This has lasted for months: in the past year far fewer ships came than in 2023, which is the yardstick here." if lasting and level else "Fewer ships arrive in the whole country than usual. Strikes, storms, sanctions or fighting are typical reasons." if way < 0 and level else "More ships than usual." if level else "Ships arrive as usual.")
