"""Ship calls and goods in 91 important ports, against their usual, from IMF PortWatch (satellite data, about a week old)."""
import re
import time
from collections import defaultdict

from .. import arcgis, usual
from ..core import PollSource, parse_time

# ISO3 code, name (part of it is enough), name shown, country, latitude, longitude, why it matters
PORTS = [x.split("|") for x in """NLD|rotterdam|Rotterdam|NL|51.95|4.1|Europe's largest port
BEL|antwerp|Antwerp|BE|51.3|4.3|Europe's second largest container port
DEU|hamburg|Hamburg|DE|53.5|9.95|Germany's largest port
DEU|bremerhaven|Bremerhaven|DE|53.57|8.55|Cars and containers for Germany
DEU|wilhelmshaven|Wilhelmshaven|DE|53.6|8.13|Germany's deep-water port
FRA|le havre|Le Havre|FR|49.48|0.12|Main container port of France
GBR|felixstowe|Felixstowe|GB|51.95|1.32|Main container port of Britain
GBR|southampton|Southampton|GB|50.9|-1.42|Containers and cruise ships
ESP|valencia|Valencia|ES|39.45|-0.32|Main port of the western Mediterranean
ESP|algeciras|Algeciras|ES|36.13|-5.43|Transfer port at Gibraltar
ESP|barcelona|Barcelona|ES|41.35|2.16|
ITA|genoa|Genoa|IT|44.4|8.9|Northern Italy's gate to the sea
ITA|gioia tauro|Gioia Tauro|IT|38.45|15.9|Transfer port of the Mediterranean
ITA|trieste|Trieste|IT|45.63|13.77|Oil and goods for Central Europe
GRC|piraeus|Piraeus|GR|37.94|23.62|Gate to south-east Europe
POL|gdansk|Gdansk|PL|54.4|18.7|Main port of Poland
ROU|constanta|Constanta|RO|44.15|28.65|Grain from Ukraine and Romania
TUR|ambarli|Istanbul Ambarli|TR|40.97|28.68|Clothes from Turkey leave here
TUR|mersin|Mersin|TR|36.8|34.64|Clothes and food from Turkey
TUR|izmir|Izmir|TR|38.44|27.15|Clothes and cotton from Turkey
EGY|port said|Port Said|EG|31.25|32.33|Northern end of the Suez Canal
MAR|tanger|Tanger Med|MA|35.88|-5.5|Clothes and cars for Europe
TUN|rades|Tunis Rades|TN|36.8|10.27|Clothes from Tunisia
ISR|haifa|Haifa|IL|32.82|35.0|
RUS|novorossiysk|Novorossiysk|RU|44.7|37.8|Russian oil and grain
RUS|primorsk|Primorsk|RU|60.35|28.7|Russian oil through the Baltic
RUS|ust-luga|Ust-Luga|RU|59.7|28.4|Russian oil and coal through the Baltic
UKR|odesa,odessa|Odesa|UA|46.5|30.75|Ukraine's grain
ARE|jebel ali|Jebel Ali, Dubai|AE|25.0|55.05|Hub of the Gulf
ARE|fujairah|Fujairah|AE|25.18|56.37|Oil and fuel outside the Strait of Hormuz
SAU|jeddah,jiddah|Jeddah|SA|21.47|39.17|Largest port of the Red Sea
SAU|ras tanura|Ras Tanura|SA|26.65|50.17|Largest oil port of Saudi Arabia
QAT|ras laffan|Ras Laffan|QA|25.9|51.58|Liquefied gas from Qatar
IRN|bandar abbas|Bandar Abbas|IR|27.14|56.2|Main port of Iran
IRN|khark,kharg|Kharg Island|IR|29.23|50.32|Iran's oil exports
OMN|salalah|Salalah|OM|16.95|54.0|Transfer port near the Red Sea
PAK|karachi|Karachi|PK|24.83|66.98|Textiles from Pakistan
IND|mundra|Mundra|IN|22.74|69.7|Largest private port of India
IND|jawaharlal,nhava|Mumbai Nhava Sheva|IN|18.95|72.95|Clothes and goods from India
LKA|colombo|Colombo|LK|6.95|79.84|Transfer port and clothes from Sri Lanka
BGD|chittagong,chattogram|Chattogram|BD|22.3|91.8|Nearly all clothes from Bangladesh
MMR|yangon|Yangon|MM|16.77|96.17|Clothes from Myanmar
THA|laem chabang|Laem Chabang|TH|13.08|100.88|
KHM|sihanoukville|Sihanoukville|KH|10.64|103.5|Clothes and shoes from Cambodia
VNM|cat lai,ho chi minh,cai mep|Ho Chi Minh City|VN|10.76|106.78|Clothes, shoes and electronics from Vietnam
VNM|haiphong,hai phong|Haiphong|VN|20.86|106.7|Electronics and clothes from Vietnam
MYS|port klang,klang|Port Klang|MY|3.0|101.35|
MYS|tanjung pelepas|Tanjung Pelepas|MY|1.36|103.55|Transfer port at Singapore
SGP|singapore|Singapore|SG|1.25|103.8|Largest transfer port of the world
IDN|tanjung priok,jakarta|Jakarta|ID|-6.1|106.88|Shoes and clothes from Indonesia
PHL|manila|Manila|PH|14.6|120.95|
CHN|shanghai|Shanghai|CN|30.9|121.9|Largest container port of the world
CHN|ningbo|Ningbo|CN|29.93|121.85|Third largest container port of the world
CHN|shenzhen,yantian,shekou|Shenzhen|CN|22.5|113.95|Electronics and clothes from southern China
CHN|guangzhou|Guangzhou|CN|22.7|113.6|Clothes and goods from southern China
CHN|qingdao|Qingdao|CN|36.05|120.25|
CHN|tianjin,xingang|Tianjin|CN|38.98|117.8|Port of Beijing
CHN|xiamen|Xiamen|CN|24.45|118.03|
HKG|hong kong|Hong Kong|HK|22.33|114.12|
TWN|kaohsiung|Kaohsiung|TW|22.57|120.3|Largest port of Taiwan
KOR|busan,pusan|Busan|KR|35.08|128.85|Main port of Korea
JPN|yokohama|Yokohama|JP|35.43|139.67|
USA|los angeles|Los Angeles|US|33.74|-118.27|Largest container port of the US
USA|long beach|Long Beach|US|33.75|-118.2|Second largest container port of the US
USA|new york|New York|US|40.67|-74.05|Largest port of the US east coast
USA|savannah|Savannah|US|32.1|-81.13|
USA|houston|Houston|US|29.73|-95.1|Oil and chemicals
CUB|havana,la habana|Havana|CU|23.13|-82.33|Main port of Cuba
CUB|mariel|Mariel|CU|23.0|-82.75|Containers for Cuba
VEN|jose,puerto la cruz|Jose|VE|10.1|-64.85|Venezuela's oil exports
BRA|santos|Santos|BR|-23.96|-46.3|Soy, sugar and coffee
PER|chancay|Chancay|PE|-11.58|-77.27|
ZAF|durban|Durban|ZA|-29.88|31.02|Largest port of southern Africa
AUS|port hedland|Port Hedland|AU|-20.31|118.58|Iron ore
PRT|leixoes,leixões|Leixões, Porto|PT|41.18|-8.7|Clothes and shoes from northern Portugal
BRA|itajai,itajaí,navegantes|Itajaí|BR|-26.9|-48.66|Clothes and meat from southern Brazil
BRA|pecem,pecém,fortaleza|Fortaleza|BR|-3.54|-38.8|Clothes and shoes from north-eastern Brazil
IND|chennai|Chennai|IN|13.1|80.3|Clothes and cars from southern India
IND|tuticorin,thoothukudi|Tuticorin|IN|8.75|78.2|Knitwear from Tiruppur
IDN|semarang,tanjung emas|Semarang|ID|-6.95|110.42|Clothes from central Java
IDN|surabaya,tanjung perak|Surabaya|ID|-7.2|112.73|Shoes from eastern Java
VNM|da nang,danang|Da Nang|VN|16.08|108.22|Clothes from central Vietnam
EGY|alexandria,el dekheila,dekheila|Alexandria|EG|31.18|29.87|Clothes and cotton from Egypt
MAR|casablanca|Casablanca|MA|33.61|-7.6|Clothes from Morocco
KEN|mombasa|Mombasa|KE|-4.05|39.65|Clothes from Kenya and Ethiopia
MDG|toamasina,tamatave|Toamasina|MG|-18.15|49.42|Clothes from Madagascar
MUS|port louis|Port Louis|MU|-20.15|57.49|Clothes from Mauritius
GTM|quetzal|Puerto Quetzal|GT|13.92|-90.78|Clothes for the US from Guatemala
HND|cortes,cortés|Puerto Cortés|HN|15.84|-87.95|Clothes for the US from Honduras
MEX|altamira|Altamira|MX|22.48|-97.88|Mexico's gulf coast
MEX|manzanillo|Manzanillo|MX|19.07|-104.3|Mexico's largest container port""".splitlines()]
FIELDS = "date,portid,portname,ISO3,portcalls,import,export"


def plain(name):
    return re.sub(r"[^a-z ]", " ", name.lower())


def pick(rows):
    """{our index: portid}. Of several terminals with a fitting name the busiest one counts."""
    best = {}
    for r in rows:
        for n, (iso, names, *_) in enumerate(PORTS):
            if r["ISO3"] == iso and any(re.search(rf"\b{re.escape(plain(x))}", plain(r["portname"])) for x in names.split(",")):
                calls = r.get("n") or 0
                if n not in best or calls > best[n][1]:
                    best[n] = (r["portid"], calls)
    return {n: port for n, (port, _) in best.items()}


class Ports(PollSource):
    kind = "data"
    defaults = {"interval": 43200, "wait": [], "url": "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/FeatureServer/0/query"}

    async def poll(self):
        now, day = time.time(), lambda back: time.strftime("%Y-%m-%d", time.gmtime(time.time() - back * 86400))
        kept = await self.recall()
        base = kept.get("base", (0, {}))[1]
        if now - base.get("at", 0) > 21 * 86400 or base.get("of") != len(PORTS):    # the usual numbers: the average of a year, calculated by the service itself
            isos = ",".join(f"'{i}'" for i in sorted({p[0] for p in PORTS}))
            stats = '[{"statisticType":"avg","onStatisticField":"portcalls","outStatisticFieldName":"n"},{"statisticType":"avg","onStatisticField":"import","outStatisticFieldName":"goods_in"},{"statisticType":"avg","onStatisticField":"export","outStatisticFieldName":"goods_out"}]'
            found = await arcgis.rows(self, self.opt["url"], page=2000, most=3, wait=self.opt["wait"], where=f"ISO3 IN ({isos}) AND date >= DATE '{day(400)}' AND date < DATE '{day(35)}'", groupByFieldsForStatistics="portid,portname,ISO3", outStatistics=stats)
            ports = pick(found)
            if len(ports) < 10:
                raise ValueError("the list of ports could not be read")
            by_id = {r["portid"]: r for r in found}
            base = {"at": now, "name": "usual values", "of": len(PORTS), "ports": {str(n): [i, by_id[i]["n"], by_id[i].get("goods_in"), by_id[i].get("goods_out")] for n, i in ports.items()}}
            self.note("base", base)
        ids = {v[0]: (int(n), v[1:]) for n, v in base["ports"].items()}
        rows, wanted, fields = [], list(ids), FIELDS
        for n in range(0, len(wanted), 40):
            ask = lambda fields, n=n: arcgis.rows(self, self.opt["url"], most=3, wait=self.opt["wait"], where=f"portid IN ({','.join(repr(i) for i in wanted[n:n + 40])}) AND date >= DATE '{day(42)}'", outFields=fields, orderByFields="date DESC")
            try:
                rows += await ask(fields)
            except arcgis.Busy:
                raise
            except RuntimeError:                    # the weight of the goods is nice to have, the ships are what counts
                fields = "date,portid,portname,ISO3,portcalls"
                rows += await ask(fields)
        days = defaultdict(dict)
        for r in rows:
            if r.get("portcalls") is not None:
                days[r["portid"]][parse_time(r["date"])] = (r["portcalls"], (r.get("import") or 0) + (r.get("export") or 0))
        if not days:
            raise ValueError("no port calls in the answer")
        total = defaultdict(int)
        for d in days.values():
            for t, (n, _) in d.items():
                total[t] += n
        normal = sorted(total.values())[len(total) // 2]
        late = {t for t in sorted(total)[-3:] if len(total) > 10 and total[t] < 0.6 * normal}      # counted only in part so far
        for i, d in days.items():
            order = sorted((t for t in d if t not in late), reverse=True)
            if len(order) < 7:
                continue
            number, (calls, goods_in, goods_out) = ids[i]
            _, _, name, cc, lat, lon, why = PORTS[number]
            now7, goods, was = sum(d[t][0] for t in order[:7]) / 7, sum(d[t][1] for t in order[:7]) / 7, (goods_in or 0) + (goods_out or 0)
            level, way = usual.ratio(now7, calls)
            level = min(level, 2 if calls < 12 else 3) if calls >= 5 else 0       # in a small port one ship more or less is chance
            self.gauge(i, "port", name, round(now7, 1), min(level, 1) if way > 0 else level, way, round(calls, 1), unit="ships a day", title=f"Port of {name}: {now7:.0f} ships a day, usual are {calls:.0f}", certainty=85, ts=order[0] + 86400, country=cc, lat=float(lat), lon=float(lon),
                       trend=[d[t][0] for t in sorted(d) if t not in late][-42:], goods=round(goods / was, 2) if was > 1000 else None, about=why, kind="measured", url="https://portwatch.imf.org/", valid=30 * 86400,
                       text=(f"{why}. " if why else "") + ("Fewer ships arrive than usual. Strikes, storms, sanctions or fighting are typical reasons." if way < 0 else "More ships than usual."), theme="Shipping routes" if level >= 2 else None)
