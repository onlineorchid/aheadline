"""How much water the large rivers of all continents carry, against the same weeks of twelve earlier years, and what the model expects.

From the GloFAS model of the Copernicus emergency service through Open-Meteo (no key, free for private use). It is a model fed with
measured rain, not a gauge in the water, so a reading counts as derived. In return every river of the world is treated alike.
"""
import asyncio
import statistics
from datetime import date, timedelta

from ..core import PollSource

# name, place, countries, latitude, longitude, why it matters
RIVERS = [
    ("Rhine", "Cologne", "DE NL CH FR", 50.94, 6.97, "Europe's most important waterway for coal, oil and chemicals"), ("Danube", "Budapest", "HU AT SK RS", 47.50, 19.05, "Waterway and water power from Austria to the Black Sea"),
    ("Danube", "Galati", "RO BG UA MD", 45.42, 28.05, "Grain from Ukraine and Romania goes down here"), ("Elbe", "Magdeburg", "DE CZ", 52.13, 11.65, "Waterway to Hamburg"), ("Po", "Piacenza", "IT", 45.06, 9.70, "Waters northern Italy's fields and factories"),
    ("Loire", "Angers", "FR", 47.40, -0.88, "Cools several French nuclear power plants"), ("Rhone", "Avignon", "FR", 43.95, 4.80, "Water power and cooling for nuclear plants in France"), ("Ebro", "Zaragoza", "ES", 41.66, -0.87, "Waters a large part of Spain's fields"),
    ("Guadalquivir", "Seville", "ES", 37.52, -5.98, "Olives and vegetables of Andalusia"), ("Vistula", "Warsaw", "PL", 52.24, 21.03, "Cools power plants in Poland"), ("Dnipro", "Zaporizhzhia", "UA", 47.87, 35.10, "Water power and cooling in Ukraine"),
    ("Volga", "Volgograd", "RU", 48.70, 44.52, "Russia's main waterway, with much water power"), ("Mississippi", "Memphis", "US", 35.13, -90.08, "Half of the US grain exports go down here on barges"), ("Mississippi", "St. Louis", "US", 38.63, -90.18, "The upper end of the grain route to the sea"),
    ("Ohio", "Louisville", "US", 38.27, -85.76, "Coal, steel and chemicals go by barge"), ("Columbia", "The Dalles", "US", 45.61, -121.15, "Water power for the northwest of the US and its data centres"), ("Fraser", "Hope", "CA", 49.38, -121.45, "Floods here cut Vancouver off from the rest of Canada"),
    ("Amazon", "Manaus", "BR", -3.15, -59.95, "The only road to Manaus and its factories"), ("Madeira", "Porto Velho", "BR", -8.75, -63.92, "Soy exports and water power"), ("Parana", "Rosario", "AR PY", -32.93, -60.62, "Argentina's soy, wheat and corn leave here"),
    ("Parana", "Itaipu", "BR PY", -25.45, -54.59, "One of the largest power plants of the world"), ("Magdalena", "Barrancabermeja", "CO", 7.06, -73.87, "Oil and goods to Colombia's coast"), ("Orinoco", "Ciudad Bolivar", "VE", 8.14, -63.54, "Iron ore and bauxite from Venezuela"),
    ("Nile", "Khartoum", "SD EG", 15.85, 32.55, "Nearly all the water of Sudan and Egypt"), ("Blue Nile", "Roseires", "SD ET", 11.60, 34.38, "Below Ethiopia's large dam"), ("Niger", "Niamey", "NE ML", 13.51, 2.11, "Water for Niger and Mali"),
    ("Niger", "Lokoja", "NG", 7.80, 6.74, "Floods here hit much of Nigeria"), ("Senegal", "Bakel", "SN ML MR", 14.90, -12.46, "Rice fields of Senegal and Mauritania"), ("Congo", "Kinshasa", "CD CG", -4.30, 15.30, "The main road of a country with few roads"),
    ("Zambezi", "Victoria Falls", "ZM ZW", -17.90, 25.83, "Feeds the Kariba dam, which powers Zambia's copper mines"), ("Orange", "Upington", "ZA", -28.45, 21.25, "Water for farms and mines of South Africa"), ("Tigris", "Baghdad", "IQ", 33.32, 44.38, "Drinking water and fields of Iraq"),
    ("Euphrates", "Haditha", "IQ SY", 34.14, 42.37, "Water and power for Syria and Iraq"), ("Indus", "Sukkur", "PK", 27.69, 68.87, "Pakistan's cotton and rice depend on it"), ("Ganges", "Patna", "IN", 25.62, 85.15, "Water for 400 million people"),
    ("Godavari", "Rajahmundry", "IN", 17.00, 81.77, "Rice from southern India"), ("Brahmaputra", "Bahadurabad", "BD IN", 25.15, 89.70, "When it floods, Bangladesh and its textile mills stand under water"), ("Irrawaddy", "Mandalay", "MM", 21.95, 96.02, "Main waterway of Myanmar"),
    ("Mekong", "Vientiane", "LA TH", 17.96, 102.60, "Water power for Thailand and Laos"), ("Mekong", "Phnom Penh", "KH VN", 11.60, 104.94, "Rice of Cambodia and Vietnam"), ("Chao Phraya", "Nakhon Sawan", "TH", 15.70, 100.13, "Its flood of 2011 stopped the world's hard disk makers"),
    ("Red River", "Hanoi", "VN", 21.05, 105.85, "Fields and factories around Hanoi"), ("Yangtze", "Wuhan", "CN", 30.58, 114.29, "China's most important waterway"), ("Yangtze", "Yichang", "CN", 30.69, 111.28, "Below the Three Gorges dam"),
    ("Yellow River", "Zhengzhou", "CN", 34.90, 113.65, "Waters the wheat of northern China"), ("Xi", "Wuzhou", "CN", 23.47, 111.30, "Upstream of the factories of the Pearl River delta"), ("Amur", "Khabarovsk", "RU CN", 48.50, 135.03, "Border river with regular floods"),
    ("Murray", "Mildura", "AU", -34.18, 142.17, "Waters Australia's cotton, wine and fruit")]
YEARS, BEHIND, AHEAD, REACH = range(2010, 2022), 30, 12, 0.06


def judge(value, past):
    """(level, way, usual) of today's flow against the same weeks of earlier years."""
    if value is None or len(past) < 60:
        return 0, 0, None
    past = sorted(past)
    usual, low, high = statistics.median(past), past[len(past) // 20], past[-len(past) // 20 - 1]
    x = value / usual if usual else 1.0
    if value < low and x <= 0.75:
        return 3 if value < past[0] and x <= 0.4 else 2 if value < past[0] and x <= 0.6 else 1, -1, usual
    if value > high and x >= 1.4:
        return 3 if value > 1.3 * past[-1] and x >= 2.5 else 2 if value > past[-1] and x >= 1.8 else 1, 1, usual
    return 0, (x > 1) - (x < 1), usual


class RiversWorld(PollSource):
    kind = "data"
    defaults = {"interval": 21600, "pause": 40, "url": "https://flood-api.open-meteo.com/v1/flood"}

    def __init__(self, *args):
        super().__init__(*args)
        self.kept = None

    async def _ask(self, spots, **params):
        data = await self.get_json(self.opt["url"], params={"latitude": ",".join(f"{a:.3f}" for a, _ in spots), "longitude": ",".join(f"{b:.3f}" for _, b in spots), "daily": "river_discharge", **params}, timeout=120)
        data = data if isinstance(data, list) else [data]
        if len(data) != len(spots) or "daily" not in data[0]:
            raise ValueError(str(data[0].get("reason") if isinstance(data[0], dict) else "unexpected answer")[:200])
        return [d["daily"]["river_discharge"] for d in data]

    async def poll(self):
        if self.kept is None:
            self.kept = {k: v for k, (_, v) in (await self.recall()).items()}
        spots = await self._places()
        now = await self._ask(spots, past_days=BEHIND, forecast_days=AHEAD)
        self._show(spots, now)
        self.ready.set()
        if await self._learn(spots):
            self._show(spots, now)

    async def _places(self):
        """The model has cells of five kilometres. Around each city we look once for the cell in which the large river runs."""
        kept = self.kept.get("cells", {})
        if kept.get("n") == len(RIVERS):
            return [tuple(x) for x in kept["at"]]
        around = [(a, b) for a in (-REACH, 0, REACH) for b in (-REACH, 0, REACH)]
        best = [(-1.0, r[3], r[4]) for r in RIVERS]
        for a, b in around:
            flows = await self._ask([(r[3] + a, r[4] + b) for r in RIVERS], past_days=1, forecast_days=1)
            for n, f in enumerate(flows):
                top = max((x for x in f if x is not None), default=-1)
                if top > best[n][0]:
                    best[n] = (top, RIVERS[n][3] + a, RIVERS[n][4] + b)
            await asyncio.sleep(self.opt["pause"])
        self.kept["cells"] = {"name": "river cells", "n": len(RIVERS), "at": [[a, b] for _, a, b in best]}
        self.note("cells", self.kept["cells"])
        return [(a, b) for _, a, b in best]

    async def _learn(self, spots):
        """The same weeks of earlier years, one year per question. Good for a month."""
        today, done = date.today(), False
        for year in YEARS:
            old = self.kept.get(f"usual {year}")
            if old and old["n"] == len(RIVERS) and 0 <= (today - date.fromisoformat(old["today"])).days <= 20:
                continue
            await asyncio.sleep(self.opt["pause"])
            try:
                middle = date(year, today.month, min(today.day, 28))
                flows = await self._ask(spots, start_date=(middle - timedelta(days=10)).isoformat(), end_date=(middle + timedelta(days=30)).isoformat())
            except Exception as e:
                self.problems["earlier years"] = f"{type(e).__name__}: {e}"[:200]
                return done
            self.kept[f"usual {year}"] = {"name": "usual flow", "n": len(RIVERS), "today": today.isoformat(), "q": [[None if x is None else float(f"{x:.3g}") for x in f] for f in flows]}
            self.note(f"usual {year}", self.kept[f"usual {year}"])
            done = True
        self.problems.pop("earlier years", None)
        return done

    def _past(self, n, shift):
        """All values of river n in earlier years, a week around the same day. shift: days from today."""
        out = []
        for year in YEARS:
            if k := self.kept.get(f"usual {year}"):
                at = 10 + (date.today() - date.fromisoformat(k["today"])).days + shift
                out += [x for x in k["q"][n][max(0, at - 7):at + 8] if x is not None]
        return out

    def _show(self, spots, flows):
        for n, ((river, place, ccs, *_, why), (lat, lon), flow) in enumerate(zip(RIVERS, spots, flows)):
            value = next((x for x in reversed(flow[:BEHIND + 1]) if x is not None), None)
            if value is None or value < 5:
                continue                            # no river in this cell
            level, way, usual = judge(value, self._past(n, 0))
            future = [(judge(x, self._past(n, k)), x, k) for k, x in enumerate(flow[BEHIND + 1:BEHIND + 8], 1) if x is not None]
            later = max(future, key=lambda f: (f[0][0], f[2] * -1), default=None)
            shown = float(f"{value:.3g}")
            part = f", {100 * value / usual:.0f}% of the usual" if usual else ""
            more = {}
            if later and later[0][0] > level:
                more["next"] = {"level": later[0][0], "way": later[0][1], "days": later[2], "value": float(f"{later[1]:.3g}")}
            self.gauge(f"{river} {place}", "river", f"{river}, {place}", round(shown), level, way, None if usual is None else round(float(f"{usual:.3g}")), tell=3, unit="m³/s", title=f"{river} at {place}: {shown:,.0f} m³/s{part}", certainty=70,
                       country=ccs.split()[0], lat=lat, lon=lon, about=why, trend=[x for x in flow[:BEHIND + 8]], ahead=7, kind="derived", valid=30 * 3600, url="https://global-flood.emergency.copernicus.eu/", extra={"countries": ccs.split()},
                       days=len([y for y in YEARS if f"usual {y}" in self.kept]), need=5, theme="Shipping routes" if level >= 2 and river in ("Rhine", "Mississippi", "Danube", "Yangtze", "Parana") else None,
                       text=f"{why}. " + ("Much less water than at this time in earlier years: barges load less, water power and harvests suffer." if way < 0 and level else "Much more water than usual: floods are possible." if level else "Flows as usual."), **more)
