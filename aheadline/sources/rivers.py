"""Water levels of the rivers that carry Germany's freight, against their average (PEGELONLINE of the federal waterways, no key)."""
import time

from ..core import PollSource, parse_time

# river: {station: (name shown, why it matters)}
GAUGES = {"RHEIN": {"KAUB": ("Rhine at Kaub", "The narrowest point for ships to Mannheim, Karlsruhe and Basel. Below 80 cm they can carry only part of their load"), "DUISBURG-RUHRORT": ("Rhine at Duisburg", "Europe's largest inland port"), "KÖLN": ("Rhine at Cologne", "Chemical and oil sites depend on it"),
                    "MAXAU": ("Rhine at Karlsruhe", "Refinery and inland port")},
          "ELBE": {"DRESDEN": ("Elbe at Dresden", "Freight and drinking water of Saxony"), "MAGDEBURG-STROMBRÜCKE": ("Elbe at Magdeburg", "Link between Hamburg and the Czech Republic")},
          "DONAU": {"PFELLING": ("Danube at Pfelling", "The shallowest stretch between the Rhine and the Black Sea")}, "ODER": {"FRANKFURT1 (ODER)": ("Oder at Frankfurt (Oder)", "Border river with Poland")}}


def judge(value, marks):
    """(level, way, what it means) from the official marks of the station."""
    low, mean, high, stop = marks.get("GlW") or marks.get("MNW"), marks.get("MW"), marks.get("M_I"), marks.get("HSW") or marks.get("M_II")
    if stop and value >= stop:
        return 3, 1, "Too high for ships: traffic is stopped."
    if high and value >= high:
        return 2, 1, "High water: ships must go slowly and keep to the middle."
    if low and value <= 0.55 * low:
        return 3, -1, "So low that hardly any freight gets through. Fuel, coal and chemicals become scarce and dear along the river."
    if low and value <= low:
        return 2, -1, "Low water: ships carry only part of their load, freight gets dearer."
    if low and mean and value <= low + 0.25 * (mean - low):
        return 1, -1, "Getting low: large ships already load less."
    return 0, (value > (mean or value)) - (value < (mean or value)), "Ships can pass normally."


class Rivers(PollSource):
    kind = "data"
    defaults = {"interval": 7200, "url": "https://www.pegelonline.wsv.de/webservices/rest-api/v2/stations.json"}

    async def poll(self):
        found = 0
        for river, stations in GAUGES.items():
            for s in await self.get_json(self.opt["url"], params={"waters": river, "includeTimeseries": "true", "includeCurrentMeasurement": "true", "includeCharacteristicValues": "true"}, timeout=90):
                name = str(s.get("shortname", "")).upper()
                row = next((t for t in s.get("timeseries", []) if t.get("shortname") == "W"), None)
                if name not in stations or not row or not row.get("currentMeasurement") or row.get("unit") != "cm":
                    continue
                shown, why = stations[name]
                value, ts = row["currentMeasurement"]["value"], parse_time(row["currentMeasurement"]["timestamp"])
                marks = {m["shortname"]: m["value"] for m in row.get("characteristicValues", []) if m.get("unit") == "cm"}
                level, way, text = judge(value, marks)
                past = await self.history("own:river", name, 40)
                self.prices([("own:river", name, time.time() // 21600 * 21600, value, None, None)])
                self.gauge(name, "river", shown, round(value), level, way, marks.get("MW"), unit="cm", title=f"{shown}: {value:.0f} cm" + (f", average {marks['MW']:.0f}" if marks.get("MW") else ""), certainty=97, ts=ts or time.time(), country="DE", lat=s.get("latitude"), lon=s.get("longitude"), trend=[v for _, v in past][-60:] + [value],
                           low=marks.get("GlW") or marks.get("MNW"), high=marks.get("M_I"), about=why, text=f"{text} {why}.", theme="Shipping routes" if level >= 2 else None, kind="measured", url="https://www.pegelonline.wsv.de/gast/start", valid=86400)
                found += 1
        if not found:
            raise ValueError("no water levels in the answer")
