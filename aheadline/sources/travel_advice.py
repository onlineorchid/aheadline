"""Travel warnings of the German Foreign Office for every country (open data, no key).

A changed warning is the judgement of people who know the country. It says something about unrest, war or disasters before the
effects show in trade. Kept is the state of every country with a warning, and a signal appears when it changes.
"""
import time

from .. import analyse
from ..core import PollSource
from ..hands import turn

SAYS = {0: "no warning", 1: "a warning because of the current situation", 2: "a warning against travel to parts of the country", 3: "a warning against all travel"}


def digest(body):
    """{country: [level, last change]}."""
    import json
    out = {}
    for x in json.loads(body).get("response", {}).values():
        if isinstance(x, dict) and len(str(x.get("countryCode") or "")) == 2:
            level = 3 if x.get("warning") else 2 if x.get("partialWarning") else 1 if x.get("situationWarning") or x.get("situationPartWarning") else 0
            cc = x["countryCode"].upper()
            out[cc] = [max(level, out.get(cc, [0])[0]), x.get("lastModified") or 0]
    return out


class TravelAdvice(PollSource):
    kind = "data"
    defaults = {"interval": 10800, "url": "https://www.auswaertiges-amt.de/opendata/travelwarning"}

    async def poll(self):
        found = await turn("travel", await self.get(self.opt["url"], timeout=120))
        if len(found) < 100:
            raise ValueError("the list of countries is not complete")
        now, known, kept = time.time(), analyse.countries(), {k: v for k, (_, v) in (await self.recall()).items()}
        page = "https://www.auswaertiges-amt.de/de/reiseundsicherheit/reise-und-sicherheitshinweise"
        for cc, (level, _) in found.items():
            if cc not in known:
                continue
            old = kept.get(cc)
            before = old["level"] if old else 0 if kept else level          # the first time nothing has changed
            note = {"name": known[cc]["n"], "level": level, "text": SAYS[level], "url": page, "before": (old or {}).get("before", level), "changed": (old or {}).get("changed")}
            if before != level:
                note |= {"before": before, "changed": now}
            if level or note["changed"]:
                self.note(cc, note, now)
            if note["changed"]:
                fresh = now - note["changed"] < 4 * 86400
                worse = level > note["before"]
                self.sense(cc, f"German Foreign Office, {known[cc]['n']}: now {SAYS[level]}, before {SAYS[note['before']]}", (min(3, level) if worse else 1) if fresh else 0, 95, country=cc, url=page, begin=note["changed"], data={"group": "conflict" if worse else ""})
