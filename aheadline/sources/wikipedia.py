"""Live article edits on Wikipedia (server-sent events). Free, no key.

Many different people editing one article within an hour is a strong attention signal.
"""
import json

import aiohttp

from ..core import Item, Source


class Wikipedia(Source):
    kind = "attention"
    defaults = {"languages": ["en", "de"],
                "url": "https://stream.wikimedia.org/v2/stream/recentchange"}

    last_id = ""

    async def run(self):
        wikis = {f"{lang}.wikipedia.org" for lang in self.opt["languages"]}
        headers = {"Accept": "text/event-stream"}
        if self.last_id:                        # resume where the connection dropped
            headers["Last-Event-ID"] = self.last_id
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=90)
        async with self.session.get(self.opt["url"], headers=headers, timeout=timeout,
                                    read_bufsize=2**20) as r:
            r.raise_for_status()
            async for raw in r.content:
                if raw.startswith(b"id:"):
                    self.last_id = raw[3:].strip().decode()
                elif raw.startswith(b"data:"):
                    self._change(json.loads(raw[5:]), wikis)
        # The server closes the stream regularly; returning makes the runner reconnect.

    def _change(self, c, wikis):
        self.ready.set()
        if (c.get("server_name") not in wikis or c.get("namespace") != 0
                or c.get("bot") or c.get("type") not in ("edit", "new")):
            return
        self.emit(Item(key=c["meta"]["id"], text=c["title"], ts=float(c["timestamp"]),
                       url=c["meta"].get("uri", ""), author=c.get("user", "")))
