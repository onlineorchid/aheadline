"""Which Wikipedia articles suddenly many people read, in 17 languages, once a day. Free, no key.

Reading Wikipedia is what people do when they hear a name for the first time. The same method for every language, so it
shows what gains attention in Jakarta as well as in Berlin. What counts is not the number of readers but how many more than before.
"""
import asyncio
import re
import statistics
import time

import aiohttp

from ..core import Item, PollSource
from ..translate import guess

LANGUAGES = ["en", "de", "fr", "es", "it", "pt", "nl", "pl", "tr", "uk", "ru", "ar", "zh", "ja", "ko", "id", "vi"]
PAGE = re.compile(r"^[^\s:]+:(?!_)|^(?:Main_Page|Hauptseite|-)$")       # Special:Search, Wikipedia:Featured and the like
DAYS, BASE = 5, 3


def rows(data):
    """{article: (views, rank)} without pages that are no articles."""
    items = data.get("items") or [{}]
    return {a["article"]: (int(a["views"]), int(a["rank"])) for a in items[0].get("articles", []) if a.get("article") and not PAGE.search(a["article"])}


def risen(days, most, times=3.0):
    """Articles of the newest day with many more readers than on the days before. days: [{article: (views, rank)}, ...], the newest first.
    Returns [(article, views, times)]. An article that was not among the thousand before had at most as many readers as the last of them."""
    if len(days) < 2:
        return []
    top, before = days[0], days[1:]
    floor = [min((v for v, _ in d.values()), default=1) for d in before]
    out = []
    for name, (views, rank) in top.items():
        if rank > most:
            continue
        old = statistics.median(d.get(name, (floor[n], 0))[0] for n, d in enumerate(before))
        x = views / max(1, old)
        if x >= times:
            out.append((name, views, round(x, 1)))
    return sorted(out, key=lambda r: -r[1] * min(r[2], 20) ** 0.5)


class WikiViews(PollSource):
    kind = "data"
    defaults = {"interval": 10800, "languages": LANGUAGES, "most": 300, "keep": 40, "pause": 1.5, "url": "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{lang}.wikipedia/all-access/{day}"}

    def __init__(self, *args):
        super().__init__(*args)
        self.days, self.done = {}, {}

    async def _day(self, lang, back):
        """The articles of the day `back` days ago, or None if it is not published yet."""
        number = int(time.time() // 86400) - back
        if (lang, number) not in self.days:
            try:
                data = await self.get_json(self.opt["url"].format(lang=lang, day=time.strftime("%Y/%m/%d", time.gmtime(number * 86400))), timeout=40)
            except aiohttp.ClientResponseError as e:
                if e.status == 404:
                    return number, None
                raise
            self.days[lang, number] = rows(data)
            await asyncio.sleep(self.opt["pause"])
        return number, self.days[lang, number]

    async def poll(self):
        today, bad = int(time.time() // 86400), 0
        self.days = {k: v for k, v in self.days.items() if k[1] >= today - DAYS - 2}
        for lang in self.opt["languages"]:
            try:
                number, newest = await self._day(lang, 1)
                first = 1
                if not newest:                      # yesterday comes some hours after midnight
                    first = 2
                    number, newest = await self._day(lang, 2)
                if not newest:
                    raise ValueError("no numbers for the last two days")
                if self.done.get(lang) != number:
                    before = [d for back in range(first + 1, first + 1 + BASE) if (d := (await self._day(lang, back))[1])]
                    for name, views, times in risen([newest, *before], self.opt["most"])[:self.opt["keep"]]:
                        term = name.replace("_", " ")
                        spoken = lang if lang not in ("en", "de") else ""
                        self.emit(Item(key=f"{lang}|{name}|{number}", text=term, ts=time.time(), url=f"https://{lang}.wikipedia.org/wiki/{name}", title="" if spoken else term, meta={
                            "note": (f"{lang}|{name}", {"from": "wiki", "term": term, "geo": f"wiki {lang}", "lang": lang, "n": views, "times": times, "day": number, "url": f"https://{lang}.wikipedia.org/wiki/{name}", "heads": []}),
                            **({"lang": guess(term) or spoken} if spoken else {})}))
                    self.done[lang] = number
                self.problems.pop(lang, None)
                self.parts.ok(lang)
                self.ready.set()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.problems[lang] = f"{type(e).__name__}: {e}"[:200]
                bad += 1
                if bad >= 4 and bad == len(self.problems):
                    raise
