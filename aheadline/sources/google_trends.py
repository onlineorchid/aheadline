"""What people search for on Google right now, per country, from Google's own feed. No key needed."""
import asyncio
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from ..core import Item, PollSource
from ..translate import guess

NS = {"ht": "https://trends.google.com/trending/rss"}
# The language in which people search there. Other languages need their translation package; without it only names can be matched.
SPEAK = {"DE": "de", "AT": "de", "CH": "de", "FR": "fr", "BE": "fr", "IT": "it", "ES": "es", "MX": "es", "AR": "es", "CO": "es", "CL": "es", "BR": "pt", "PT": "pt", "NL": "nl", "PL": "pl", "TR": "tr",
         "JP": "ja", "KR": "ko", "TW": "zh", "HK": "zh", "UA": "uk", "RU": "ru", "VN": "vi", "ID": "id", "SA": "ar", "EG": "ar", "BD": "bn", "PE": "es"}


def number(text):
    """'2000+', '5K+', '1M+' as a number."""
    text = str(text or "").strip().upper().rstrip("+").replace(",", "").replace(".", "")
    times = {"K": 1000, "M": 10**6}.get(text[-1:], 1)
    digits = text.rstrip("KM")
    return int(digits) * times if digits.isdigit() else 0


class GoogleTrends(PollSource):
    kind = "trends"
    defaults = {"interval": 2700, "countries": ["US", "GB", "DE", "FR", "IT", "ES", "NL", "PL", "AT", "CH", "IE", "CA", "AU", "IN", "JP", "KR", "TW", "SG", "BR", "MX", "TR", "UA", "IL", "ZA", "NG",
                                              "ID", "VN", "TH", "PH", "MY", "HK", "AR", "CO", "CL", "PE", "EG", "SA", "KE", "SE", "PT", "GR", "RO", "CZ", "HU", "NZ"],
                "pause": 3, "url": "https://trends.google.com/trending/rss"}

    async def poll(self):
        failed = 0
        for cc in self.opt["countries"]:
            try:
                body = await self.get(self.opt["url"], params={"geo": cc}, timeout=30)
                self.emit_new(list(self.read(body, cc)), group=cc)
                self.problems.pop(cc, None)
                self.parts.ok(cc)
                self.ready.set()
            except asyncio.CancelledError:
                raise
            except Exception as e:                  # one country must not stop the others
                self.problems[cc] = f"{type(e).__name__}: {e}"
                failed += 1
                if failed >= 4 and failed == len(self.problems):
                    raise                           # Google said no, so do not go on asking for every country
            await asyncio.sleep(self.opt["pause"])

    @staticmethod
    def read(body, cc):
        for e in ET.fromstring(body).iter("item"):
            term = " ".join((e.findtext("title") or "").split())
            heads = [" ".join(t.split()) for x in e.findall("ht:news_item", NS) if (t := x.findtext("ht:news_item_title", "", NS))][:3]
            if not term:
                continue
            n, link = number(e.findtext("ht:approx_traffic", "", NS)), next((x.findtext("ht:news_item_url", "", NS) for x in e.findall("ht:news_item", NS)), "")
            try:
                ts = parsedate_to_datetime(e.findtext("pubDate")).timestamp()
            except (TypeError, ValueError):
                ts = 0.0
            text = ". ".join([term, *heads])
            lang = guess(text) or SPEAK.get(cc, "en")
            yield Item(key=f"{cc}|{term.lower()}|{int(ts // 86400)}|{n}", text=text, ts=ts, url=link, title=term if lang in ("en", "de") else "",
                       meta={"note": (f"{cc}|{term.lower()}", {"from": "google", "term": term, "geo": cc, "n": n, "url": link, "heads": heads}), **({"lang": lang} if lang not in ("en", "de") else {})})
