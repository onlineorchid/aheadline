"""The topics that Bluesky itself lists as trending, with their subject and the number of posts. No login."""
from ..core import Item, PollSource, parse_time


class BlueskyTrends(PollSource):
    kind = "trends"
    defaults = {"interval": 900, "url": "https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=25"}

    async def poll(self):
        rows = (await self.get_json(self.opt["url"])).get("trends")
        if not isinstance(rows, list):
            raise ValueError("no list 'trends' in the response")
        out = []
        for r in rows:
            name, n = " ".join(str(r.get("displayName") or "").split()), int(r.get("postCount") or 0)
            if name:
                link = f"https://bsky.app{r['link']}" if str(r.get("link") or "").startswith("/") else ""
                out.append(Item(key=f"{r.get('topic') or name}|{len(str(n))}|{n // 1000}", text=f"{name}. {r.get('description') or ''}"[:500], ts=0.0, url=link, title=name,
                                meta={"note": (str(r.get("topic") or name.lower()), {"from": "bluesky", "term": name, "n": n, "url": link, "category": r.get("category") or "", "since": parse_time(r.get("startedAt")),
                                                                                    "heads": [r["description"]] if r.get("description") else []})}))
        self.emit_new(out)
