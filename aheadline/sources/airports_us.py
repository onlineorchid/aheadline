"""Delays, ground stops and closures at US airports, straight from the FAA (no key, public domain)."""
import re
import time
import xml.etree.ElementTree as ET

from .. import planes
from ..core import PollSource


def minutes(text):
    """'1 hour and 30 minutes' as 90."""
    return sum(int(n) * (60 if unit.lower().startswith("h") else 1) for n, unit in re.findall(r"(\d+)\s*(h|min)", text or "", re.I))


class AirportsUs(PollSource):
    kind = "data"
    defaults = {"interval": 600, "url": "https://nasstatus.faa.gov/api/airport-status-information"}

    def __init__(self, *args):
        super().__init__(*args)
        self.open = set()

    async def poll(self):
        found = {}
        for e in ET.fromstring(await self.get(self.opt["url"])).iter():
            code = e.findtext("ARPT")
            if not code or code not in planes.airports():
                continue
            why = " ".join((e.findtext("Reason") or "").split())
            if e.tag == "Program":
                row = (2, 120, "Ground stop", f"No plane may leave for it until {e.findtext('End_Time') or 'further notice'}")
            elif e.tag == "Airport" and e.find("Reopen") is not None:
                if re.search(r"NON-?SKED|NON-?SCHED|TRANSIENT|TRNG|GA\b|VTOL|EXC(?:EPT)?\b|PPR|ACFT", why, re.I):
                    continue                        # closed for private or military aircraft only
                row = (3, 240, "Closed", f"Until {e.findtext('Reopen')}")
            else:
                delay = e.findtext("Avg") or next((x.text for x in e.iter("Max")), "")
                n = minutes(delay)
                row = (2 if n >= 90 else 1 if n >= 30 else 0, n, "Delays", f"On average {delay}" if e.findtext("Avg") else f"Up to {delay}")
            if row[1] and (code not in found or row[:2] > found[code][:2]):
                found[code] = (*row, why)
        now = time.time()
        for code, (level, n, what, text, why) in found.items():
            _, city, cc, lat, lon, size = planes.airports()[code]
            reason = f"{why[:1].upper()}{why[1:80].lower()}" if len(why) < 90 else "See the FAA page"
            self.gauge(code, "airport", f"{city} ({code})", n, level if size == 2 else min(level, 1), 1, 0, unit="min", title=f"{city} airport ({code}): {what.lower()}, {text[:1].lower()}{text[1:]}", certainty=97, country=cc, lat=lat, lon=lon,
                       text=f"{what}. {text}. Reason: {reason}." if why else f"{what}. {text}.", theme="Air safety and disruption", kind="reported", url="https://nasstatus.faa.gov/", valid=1500, tell=2 if size == 2 else 9)
        for code in self.open - set(found):
            _, city, cc, lat, lon, _ = planes.airports()[code]
            self.gauge(code, "airport", f"{city} ({code})", 0, 0, 0, 0, unit="min", title=f"{city} airport ({code}): no delays reported any more", country=cc, lat=lat, lon=lon, text="Normal operation.", kind="reported", valid=600)
        self.open = set(found)
        self.note("list", {"name": "US airports", "n": len(found)}, now)
