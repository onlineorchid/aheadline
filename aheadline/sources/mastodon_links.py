"""News that many people share on Mastodon right now. Public, no login."""
import time
from urllib.parse import urlsplit

from ..core import Item, PollSource


class MastodonLinks(PollSource):
    kind = "trends"
    # least: how many people must have shared a link today or yesterday
    defaults = {"interval": 1800, "servers": ["mastodon.social"], "least": 30}

    async def poll(self):
        for server in self.opt["servers"]:
            rows = await self.get_json(f"{server if '://' in server else 'https://' + server}/api/v1/trends/links?limit=20")
            out = []
            for r in rows:
                n = sum(int(d.get("accounts") or 0) for d in (r.get("history") or [])[:2])
                title = " ".join(str(r.get("title") or "").split())
                if n < self.opt["least"] or len(title) < 12:
                    continue
                lang = (r.get("language") or "en")[:2].lower()
                about = " ".join(str(r.get("description") or "").split())[:300]
                out.append(Item(key=f"{r['url']}|{n // 50}", text=f"{title}. {about}", ts=time.time(), url=r["url"], title=title,
                                meta={"note": (r["url"][:300], {"from": "mastodon", "term": title, "n": n, "url": r["url"], "outlet": r.get("provider_name") or urlsplit(r["url"]).hostname or "", "heads": []}),
                                      **({"lang": lang} if lang not in ("en", "de") else {})}))
            self.emit_new(out, group=server)
