"""Worldwide news coverage from GDELT's raw 15-minute files. Free, no key.

Uses the raw files because the search API is heavily rate limited.
"""
import asyncio
import html
import io
import re
import zipfile

from ..analyse import locate_gdelt
from ..core import Item, PollSource, parse_time
from ..hands import turn
from ..translate import THREE

TITLE = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>")


class Gdelt(PollSource):
    kind = "news"
    # For the 65 translated languages, set url to .../gdeltv2/lastupdate-translation.txt
    defaults = {"interval": 300, "url": "https://data.gdeltproject.org/gdeltv2/lastupdate.txt"}

    latest = ""

    async def poll(self):
        listing = (await self.get(self.opt["url"])).decode()
        url = next(line.split()[-1] for line in listing.splitlines() if ".gkg.csv" in line)
        if url == self.latest:
            return
        body = await self.get(re.sub(r"^http://data\.", "https://data.", url), timeout=300)
        for n, item in enumerate(await turn("gdelt", body)):
            self.emit(Item(**item))
            if n % 200 == 199:
                await asyncio.sleep(0)              # let others have their turn
        self.latest = url


def digest(body):
    """The articles of one file, as plain data. Runs in the process that reads the sources."""
    items = []
    with zipfile.ZipFile(io.BytesIO(body)) as z, z.open(z.namelist()[0]) as f:
        if z.infolist()[0].file_size > 600_000_000:         # normal are 30 to 90 MB
            raise ValueError("the file is unexpectedly large")
        for raw in f:                       # line by line, so memory stays flat
            col = raw.decode("utf-8", "replace").rstrip("\n").split("\t")
            title = TITLE.search(col[-1])
            if title and len(col) > 5:
                d, headline = col[1], html.unescape(title[1]).strip()[:300]
                lang = THREE.get(col[25][6:9]) if len(col) > 25 and col[25].startswith("srclc:") else None
                items.append(dict(key=col[0], outlet=col[3], url=col[4],
                                  text=headline, title=headline,
                                  meta={"places": locate_gdelt(col[10] if len(col) > 10 else ""), "weight": 1,
                                        **({"lang": lang, "hold": True} if lang and lang != "de" else {})},
                                  ts=parse_time(f"{d[:4]}-{d[4:6]}-{d[6:8]}T{d[8:10]}:{d[10:12]}:00")))
    return items
