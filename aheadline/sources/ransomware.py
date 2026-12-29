"""Organisations that ransomware gangs claim to have hacked. Source: Ransomware.live, free for private use.

These are claims of criminals. Some are old, exaggerated or false, so they never count as confirmed.
"""
from ..core import PollSource, parse_time


class Ransomware(PollSource):
    kind = "data"
    defaults = {"interval": 3600, "url": "https://api.ransomware.live/v2/recentvictims"}

    async def poll(self):
        rows = await self.get_json(self.opt["url"], timeout=90)
        if not isinstance(rows, list):
            raise ValueError("no list in the response")
        for r in rows:
            name, seen = " ".join(str(r.get("victim") or "").split())[:120], parse_time(r.get("discovered"))
            if name and seen:                       # neither the address of the gang nor what it says it stole
                sector = str(r.get("activity") or "")
                self.note(f"{r.get('group')}|{name.lower()}", {"name": name, "gang": str(r.get("group") or ""), "country": str(r.get("country") or "").upper()[:2], "sector": "" if sector == "Not Found" else sector,
                                                              "url": r.get("url") if str(r.get("url") or "").startswith("https://www.ransomware.live/") else "https://www.ransomware.live"}, seen)
