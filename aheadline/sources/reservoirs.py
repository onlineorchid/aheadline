"""How full reservoirs are, against the average of the same week in earlier years: Spain by river basin, and Norway (no key)."""
import time
from collections import defaultdict

from .. import arcgis, usual
from ..core import PollSource, parse_time

# Where the basins of the Spanish bulletin lie. Part of the name is enough; "" stands for the whole country.
BASINS = {"": ("Spain, all reservoirs", 40.2, -3.6), "guadalquivir": ("Guadalquivir (Seville, Córdoba)", 37.7, -5.0), "segura": ("Segura (Murcia)", 38.2, -1.5), "júcar": ("Júcar (Valencia)", 39.4, -1.0), "ebro": ("Ebro (Zaragoza)", 41.7, -0.6), "tajo": ("Tajo (Madrid)", 40.1, -4.5),
          "duero": ("Duero (Valladolid)", 41.7, -4.8), "guadiana": ("Guadiana (Extremadura)", 38.9, -5.8), "mediterránea andaluza": ("Málaga, Almería", 36.9, -4.0), "internas de cataluña": ("Barcelona and Girona", 41.9, 2.3), "guadalete": ("Cádiz (Guadalete, Barbate)", 36.6, -5.7)}
PV = {"NO": ("Norway, all water reservoirs", 61.0, 8.5)}


def shares(rows):
    """{(basin, year): (water, capacity)}, without reservoirs that serve electricity only."""
    out = defaultdict(lambda: [0.0, 0.0])
    water = [r for r in rows if "consuntivo" in str(r.get("Uso") or "").lower()]
    for r in water or rows:
        if not r.get("total"):
            continue
        for basin in ("", str(r.get("ambito_nombre") or "").lower()):
            out[basin, int(r["boletin_anyo"])][0] += r.get("water") or 0
            out[basin, int(r["boletin_anyo"])][1] += r["total"]
    return out


class Reservoirs(PollSource):
    kind = "data"
    defaults = {"interval": 43200, "wait": [], "url": "https://services-eu1.arcgis.com/RvnYk1PBUJ9rrAuT/arcgis/rest/services/Embalses_Total/FeatureServer/0/query", "norway": "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk"}

    async def poll(self):
        problems = 0
        for name, work in (("Spain", self._spain), ("Norway", self._norway)):
            try:
                await work()
                self.problems.pop(name, None)
                self.ready.set()
            except arcgis.Busy as e:
                self.problems[name] = str(e)
                problems += 1
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError) as e:
                self.problems[name] = f"{type(e).__name__}: {e}"[:200]
                problems += 1
        if problems == 2:
            raise RuntimeError("; ".join(self.problems.values()))

    async def _spain(self):
        last = (await arcgis.ask(self, self.opt["url"], self.opt["wait"], where="1=1", outFields="fecha,boletin_num,boletin_anyo", orderByFields="fecha DESC", resultRecordCount=1))["features"][0]["attributes"]
        week, year = int(last["boletin_num"]), int(last["boletin_anyo"])
        stats = '[{"statisticType":"sum","onStatisticField":"agua_actual","outStatisticFieldName":"water"},{"statisticType":"sum","onStatisticField":"agua_total","outStatisticFieldName":"total"}]'
        rows = await arcgis.rows(self, self.opt["url"], wait=self.opt["wait"], page=2000, where=f"boletin_num = {week} AND boletin_anyo >= {year - 10}", groupByFieldsForStatistics="ambito_nombre,boletin_anyo,Uso", outStatistics=stats)
        found = shares(rows)
        for part, (name, lat, lon) in BASINS.items():
            basin = next((b for b, _ in found if b and part in b), None) if part else ""
            if basin is None or (basin, year) not in found:
                continue
            percent = {y: 100 * w / c for (b, y), (w, c) in found.items() if b == basin and c}
            before = [v for y, v in percent.items() if y < year]
            normal = sum(before) / len(before) if len(before) >= 3 else None
            water, room = found[basin, year]
            self._one(f"es {part or 'all'}", name, percent[year], normal, "ES", lat, lon, parse_time(last["fecha"]), [percent[y] for y in sorted(percent)], "years", f"{water:,.0f} of {room:,.0f} million cubic metres, for drinking water and fields", "https://www.miteco.gob.es/es/agua/temas/evaluacion-de-los-recursos-hidricos/boletin-hidrologico.html", 6 if part else 0)

    async def _norway(self):
        now = {(r["omrType"], r["omrnr"]): r for r in await self.get_json(f"{self.opt['norway']}/HentOffentligDataSisteUke")}["NO", 0]
        usual_ = next(r for r in await self.get_json(f"{self.opt['norway']}/HentOffentligDataMinMaxMedian") if r["omrType"] == "NO" and r["omrnr"] == 0 and r["iso_uke"] == now["iso_uke"])
        median = usual_.get("medianFyllingsGrad") or usual_.get("medianFyllingsgrad")
        name, lat, lon = PV["NO"]
        self._one("no all", name, 100 * now["fyllingsgrad"], 100 * median, "NO", lat, lon, parse_time(now["dato_Id"]), None, "", "Nearly all of Norway's electricity comes from this water, and Germany, Britain and the Netherlands are connected", "https://www.nve.no/energi/analyser-og-statistikk/magasinstatistikk/", 0, "Power grids and storage")

    def _one(self, key, name, percent, normal, cc, lat, lon, ts, trend, trend_unit, about, url, small, theme=None):
        level, way = usual.ratio(percent, normal, (0.85, 0.68, 0.5), (9, 9, 9))
        if percent < 20:
            level, way = max(level, 2), -1
        text = "Less water than usual at this time of year. Restrictions for fields, industry and households become likelier." if way < 0 and level else "Enough water for the time of year."
        self.gauge(key, "water", name, round(percent), level, way, None if normal is None else round(normal), unit="% full", title=f"{name}: {percent:.0f}% full" + (f", usual in this week are {normal:.0f}%" if normal is not None else ""), certainty=93, ts=ts or time.time(), country=cc, lat=lat, lon=lon,
                   trend=trend and [round(x, 1) for x in trend], trend_unit=trend_unit, about=about, text=text, theme=theme if level >= 2 else None, kind="reported", url=url, valid=21 * 86400)
