"""How the shops do: prices of clothes and shoes, and how much is sold (Eurostat, monthly, no key).

Eurostat no longer publishes what clothes shops alone sell, so the volume is that of all shops without food and fuel.
"""
import statistics
import time
from collections import defaultdict

from ..core import PollSource
from ..hands import turn

LANDS = {"DE": "Germany", "EU27_2020": "European Union", "FR": "France", "IT": "Italy", "ES": "Spain", "NL": "Netherlands", "PL": "Poland", "AT": "Austria", "BE": "Belgium", "SE": "Sweden"}


def digest(body, part):
    """{country: {month: value}} of one table."""
    import json
    from ..jsonstat import cells
    out = defaultdict(dict)
    for at, v in cells(json.loads(body)):
        if at.get("geo") in LANDS and at.get("unit") == part:
            out[at["geo"]][at["time"]] = v
    return out


def judge(values):
    """The latest value against the two years before: (level, way, usual)."""
    *past, last = values
    past = past[-24:]
    if len(past) < 12:
        return 0, 0, None
    middle = statistics.median(past)
    spread = max(1.4826 * statistics.median(abs(v - middle) for v in past), 0.8)
    gap = last - middle
    return sum(abs(gap) >= t * spread and abs(gap) >= p for t, p in ((2, 1.5), (3, 2.5), (4.5, 5))), (gap > 0) - (gap < 0), round(middle, 1)


class ShopDemand(PollSource):
    kind = "data"
    defaults = {"interval": 43200, "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"}

    async def poll(self):
        since = time.strftime("%Y-%m", time.gmtime(time.time() - 1200 * 86400))
        base, good = {"format": "JSON", "lang": "EN", "sinceTimePeriod": since}, 0
        for name, table, unit, params, work in (("Prices", "prc_hicp_minr", "RCH_A", {"coicop18": "CP03", "unit": "RCH_A"}, self._prices),
                                                ("Sales", "sts_trtu_m", "I21", {"indic_bt": "VOL_SLS", "nace_r2": "G47_NFOOD_X_G473", "s_adj": "CA", "unit": "I21"}, self._sales)):
            try:
                text = await self.get(f"{self.opt['url']}/{table}", params={**base, **params}, timeout=180)
                found = await turn("shops", text, part=unit)
                if not found:
                    raise ValueError("no numbers in the answer")
                work(found)
                good += 1
                self.problems.pop(name, None)
                self.ready.set()
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError) as e:
                self.problems[name] = f"{type(e).__name__}: {e}"[:200]
        if not good:
            raise RuntimeError("; ".join(self.problems.values()))

    def _say(self, key, geo, name, months, title, text, unit, url):
        level, way, usual = judge(list(months.values()))
        value, last = list(months.values())[-1], time.strftime("%B", time.strptime(list(months)[-1], "%Y-%m"))
        self.gauge(f"{key} {geo}", "demand", name, round(value, 1), level, way, usual, tell=3, unit=unit, country=None if geo[:2] == "EU" else geo, title=title.format(land=LANDS[geo], month=last, more="more" if value >= 0 else "less", n=abs(value)), certainty=90, valid=70 * 86400, kind="reported",
                   text=text, trend=[round(v, 1) for v in list(months.values())[-36:]], url=url)

    def _prices(self, found):
        for geo, months in found.items():
            self._say("prices", geo, f"Prices of clothes and shoes, {LANDS[geo]}", dict(sorted(months.items())), "Clothes and shoes in {land} cost {n:.1f}% {more} in {month} than a year before",
                      "Falling prices often mean full warehouses and early discounts.", "% against a year before", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table")

    def _sales(self, found):
        for geo, months in found.items():
            year = {m: (v / months[b] - 1) * 100 for m, v in sorted(months.items()) if months.get(b := f"{int(m[:4]) - 1}{m[4:]}")}
            if year:
                self._say("sales", geo, f"Shop sales without food, {LANDS[geo]}", year, "Shops in {land} sold {n:.1f}% {more} in {month} than a year before, without food and fuel",
                          "Prices are taken out, so it shows how much is bought. Clothes are part of it.", "% against a year before", "https://ec.europa.eu/eurostat/databrowser/view/sts_trtu_m/default/table")
