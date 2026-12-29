"""Dates that are known in advance: the economic calendar of the week and the rocket launches of the next days. No keys.

Both are only noted. The page Next 24 hours shows them, and forecasts are measured against them.
"""
import time

from ..core import PollSource, parse_time

AREA = {"USD": "US", "EUR": "EU", "GBP": "GB", "JPY": "JP", "CNY": "CN", "AUD": "AU", "NZD": "NZ", "CAD": "CA", "CHF": "CH"}
WEIGHT = {"high": 3, "medium": 2, "low": 1, "holiday": 2}


def economy(data):
    for r in data:
        ts, title = parse_time(r.get("date")), " ".join(str(r.get("title") or "").split())
        if ts and title:
            kind = str(r.get("impact") or "").lower()
            yield f"economy|{r.get('country')}|{title}|{int(ts // 86400)}", {
                "what": "holiday" if kind == "holiday" else "economy", "name": title, "title": title, "cc": AREA.get(r.get("country")), "at": ts, "weight": WEIGHT.get(kind, 1), "forecast": str(r.get("forecast") or ""), "previous": str(r.get("previous") or "")}


def launches(data):
    for r in data.get("results", []):
        ts, status = parse_time(r.get("net")), (r.get("status") or {})
        # "Go" and "To be confirmed" with a time of day; everything else is only a month or a quarter.
        exact = str((r.get("net_precision") or {}).get("name", r.get("net_precision") or "")).lower()
        if ts and r.get("name") and (status.get("abbrev") in ("Go", "TBC") or status.get("id") in (1, 8)) and not any(w in exact for w in ("day", "month", "quarter", "year", "half")):
            yield f"launch|{r.get('id') or r['name']}", {"what": "launch", "name": r["name"], "title": f"Rocket launch: {r['name']}", "cc": None, "at": ts, "weight": 1, "state": status.get("name", "")}


class Agenda(PollSource):
    kind = "data"
    defaults = {"interval": 14400, "economy": "https://nfs.faireconomy.media/ff_calendar_thisweek.json", "launches": "https://ll.thespacedevs.com/2.3.0/launches/upcoming/"}

    async def poll(self):
        bad = 0
        for name, url, params, read in (("economic calendar", self.opt["economy"], None, economy), ("rocket launches", self.opt["launches"], {"limit": 25, "mode": "list"}, launches)):
            try:
                rows = list(read(await self.get_json(url, params=params)))
                for key, data in rows:
                    if data["at"] > time.time() - 2 * 86400:
                        self.note(key, data)
                self.problems.pop(name, None)
                self.parts.ok(name)
                self.ready.set()
            except Exception as e:
                self.problems[name] = f"{type(e).__name__}: {e}"[:200]
                bad += 1
        if bad == 2:
            raise RuntimeError("; ".join(self.problems.values())[:300])
