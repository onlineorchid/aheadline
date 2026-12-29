"""Ships per day through the most important straits and canals, from IMF PortWatch (satellite data, about a week old)."""
import time
from collections import defaultdict

from .. import arcgis
from ..core import PollSource, parse_time

# id: (name, usual ships a day 2019 to 2024, latitude, longitude)
PASSAGES = {
    1: ("Suez Canal", 54, 30.6, 32.3), 2: ("Panama Canal", 30, 9.1, -79.7), 3: ("Bosporus", 96, 41.1, 29.05),
    4: ("Bab el-Mandeb", 53, 12.6, 43.3), 5: ("Strait of Malacca", 196, 2.5, 101.4), 6: ("Strait of Hormuz", 89, 26.6, 56.4),
    7: ("Cape of Good Hope", 59, -35.0, 18.5), 8: ("Strait of Gibraltar", 131, 35.95, -5.5), 9: ("Strait of Dover", 166, 51.0, 1.45),
    10: ("Oresund", 49, 56.0, 12.7), 11: ("Taiwan Strait", 242, 24.5, 119.6), 12: ("Korea Strait", 225, 34.4, 129.4),
    28: ("Kerch Strait", 28, 45.3, 36.6)}

ABOUT = {
    1: "The short way between Asia and Europe. The detour around Africa takes one to two weeks longer", 2: "The short way between the Pacific and the east coast of the US", 3: "The only way out of the Black Sea, for grain and oil", 4: "The southern door to the Suez Canal, off Yemen",
    5: "The main way between the Indian Ocean and East Asia", 6: "The only way out of the Gulf by sea, for its oil and liquefied gas", 7: "The detour when ships avoid the Red Sea. More ships here often mean trouble there", 8: "The door between the Atlantic and the Mediterranean",
    9: "The way to Rotterdam, Antwerp and Hamburg", 10: "The way between the Baltic and the North Sea", 11: "The main way for ships between northern China, Korea or Japan and the south", 12: "Between Korea and Japan, the way to Busan", 28: "The way into the Sea of Azov, between Russia and Crimea"}


# The other fifteen that the IMF counts. Name and usual number of ships come from the service itself, the position from here.
MORE = {
    "tsugaru": (41.3, 140.5, "Between Japan's main islands, for ships between China, Korea and North America"), "luzon": (20.8, 121.0, "The way from southern China into the Pacific, east of Taiwan"),
    "lombok": (-8.6, 115.8, "The detour for ships too large for the Strait of Malacca, with ore from Australia"), "ombai": (-8.4, 125.3, "Between Indonesia and Timor, for ships from Australia"),
    "bohai": (38.3, 121.0, "The way to Tianjin and the ports of northern China"), "torres": (-10.2, 142.2, "Between Australia and New Guinea"), "sunda": (-5.9, 105.9, "Between Java and Sumatra, a second way into the Indian Ocean"),
    "makassar": (0.5, 118.5, "For coal from Borneo and ore from Australia"), "magellan": (-53.5, -70.9, "Around South America, used more when the Panama Canal has little water"), "yucatan": (21.8, -85.8, "Between Mexico and Cuba, the way to the oil ports of Texas"),
    "windward": (20.0, -73.9, "Between Cuba and Haiti, from the US east coast to the Panama Canal"), "mona": (18.3, -67.8, "Between the Dominican Republic and Puerto Rico"), "balabac": (7.6, 117.1, "Between the Philippines and Borneo"),
    "bering": (65.8, -168.9, "The entrance to the Arctic sea route"), "mindoro": (12.5, 120.5, "Through the Philippines, for large tankers")}


class SeaPassages(PollSource):
    kind = "data"
    defaults = {"interval": 21600, "wait": [], "url": "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Chokepoints_Data/FeatureServer/0/query"}

    def __init__(self, *args):
        super().__init__(*args)
        self.full = 0.0                             # when we loaded two months the last time
        self.all = dict(PASSAGES)

    async def _more(self):
        """Name, usual ships and place of the passages that are not in our own list. Asked once a month."""
        kept = (await self.recall()).get("more", (0, {}))[1]
        if time.time() - kept.get("at", 0) > 30 * 86400:
            stats = '[{"statisticType":"avg","onStatisticField":"n_total","outStatisticFieldName":"n"}]'
            found = await arcgis.rows(self, self.opt["url"], most=1, wait=self.opt["wait"], where="date >= DATE '2019-01-01' AND date < DATE '2025-01-01'", groupByFieldsForStatistics="portid,portname", outStatistics=stats)
            rows = {}
            for r in found:
                number, place = int("".join(c for c in str(r.get("portid")) if c.isdigit()) or 0), next((k for k in MORE if k in str(r.get("portname", "")).lower()), None)
                if number and number not in PASSAGES and place and (r.get("n") or 0) >= 5:
                    rows[str(number)] = [r["portname"], round(r["n"], 1), place]
            kept = {"at": time.time(), "name": "more passages", "rows": rows}
            self.note("more", kept)
        for number, (name, normal, place) in kept.get("rows", {}).items():
            self.all[int(number)] = (name, normal, *MORE[place][:2])
            ABOUT[int(number)] = MORE[place][2]

    async def poll(self):
        # The first time two months, after that only what may have changed. The service is shared by many.
        if len(self.all) == len(PASSAGES):
            try:
                await self._more()
            except arcgis.Busy:
                pass                                # next time
        back = 65 if time.time() - self.full > 7 * 86400 else 16
        since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - back * 86400))
        rows = await arcgis.rows(self, self.opt["url"], most=4, wait=self.opt["wait"], where=f"date >= DATE '{since}'", page=2000, outFields="date,portid,n_total,n_tanker", orderByFields="date DESC,portid")
        old = {}
        if back < 65:                               # what we have already
            for number in self.all:
                old[number] = {ts: (n, None) for ts, n in await self.history("strait", str(number), 65)}
        ships = defaultdict(dict, {n: dict(days) for n, days in old.items() if days})
        for r in rows:
            number = int("".join(c for c in str(r["portid"]) if c.isdigit()) or 0)
            if number in self.all and r.get("n_total") is not None:
                ships[number][parse_time(r["date"])] = (r["n_total"], r.get("n_tanker"))
        if not rows or not ships:
            raise ValueError("no ship counts in the answer")
        # The newest days are often counted only in part. That must not look like a blockade.
        total = {t: sum(days[t][0] for days in ships.values() if t in days) for t in {t for days in ships.values() for t in days}}
        late, normal = sorted(total)[-3:], sorted(total.values())[len(total) // 2]
        for t in [t for t in late if len(total) > 10 and total[t] < 0.6 * normal and max(total) - t < 3 * 86400]:
            for days in ships.values():
                days.pop(t, None)
        for number, days in ships.items():
            if not days:
                continue
            self.prices(("strait", str(number), ts, n, tankers, None) for ts, (n, tankers) in days.items() if tankers is not None or number not in old or ts not in old[number])
            name, usual_, lat, lon = self.all[number]
            order = sorted(days, reverse=True)
            mean = lambda part: sum(days[t][0] for t in part) / len(part) if part else None
            now, before = mean(order[:7]), mean(order[28:35])
            ratio, change = now / usual_, now / before - 1 if before else 0
            severity = 3 if ratio <= .35 else 2 if ratio <= .65 or change <= -.3 else 1 if ratio <= .8 or abs(change) >= .2 else 0
            if usual_ < 20:                         # with ten ships a day, a few more or less are chance
                severity = 0 if .5 < ratio < 1.6 else 1
            self.sense(f"strait {number}", f"{name}: {now:.0f} ships a day", severity, 90, value=round(now, 1), normal=usual_, lat=lat, lon=lon,
                       ts=order[0] + 86400, data={"strait": number, "change": round(change, 3), "tankers": round(
                           sum(days[t][1] or 0 for t in order[:7]) / len(order[:7]), 1)}, url="https://portwatch.imf.org/")
            level, way = (severity, -1) if now < usual_ else (severity, 1)
            self.gauge(str(number), "sea", name, round(now, 1), level, way, usual_, tell=9, unit="ships a day", title=f"{name}: {now:.0f} ships a day, usual are {usual_:.0f}", certainty=90, ts=order[0] + 86400, lat=lat, lon=lon, trend=[days[t][0] for t in sorted(days)][-60:],
                       change=round(change, 3), about=ABOUT[number], kind="measured",
                       text=f"{ABOUT[number]}. " + ("Ships avoid it or cannot use it." if way < 0 else "More ships than usual, perhaps because they avoid another route.") if level else "Ships pass as usual.", url="https://portwatch.imf.org/", valid=30 * 86400, extra={"strait": number})
        self.full = self.full if back < 65 else time.time()
