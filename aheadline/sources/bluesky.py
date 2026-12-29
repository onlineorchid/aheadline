"""All public Bluesky posts, live, through Jetstream (websocket). Free, no login."""
import json

import aiohttp

from ..core import Item, Source, parse_time

POST = "app.bsky.feed.post"


class Bluesky(Source):
    kind = "social"
    defaults = {
        "languages": ["en", "de"],              # [] keeps every language
        "url": "wss://jetstream.us-east.bsky.network/xrpc/network.bsky.jetstream.subscribeEvents"
               "?collections=app.bsky.feed.post&kinds=commit",
    }
    # Older servers also work. Set url to:
    # wss://jetstream2.us-east.bsky.network/subscribe?wantedCollections=app.bsky.feed.post

    cursor = None

    async def run(self):
        url = self.opt["url"] + (f"&cursor={self.cursor}" if self.cursor else "")
        wanted = set(self.opt["languages"])
        async with self.session.ws_connect(url, heartbeat=30, max_msg_size=2**22,
                                           timeout=aiohttp.ClientWSTimeout(ws_receive=90)) as ws:
            async for msg in ws:
                if msg.type is aiohttp.WSMsgType.ERROR:
                    raise ConnectionError(ws.exception())
                if msg.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                    self._event(json.loads(msg.data), wanted)
        raise ConnectionError(f"server closed the stream (code {ws.close_code})")

    def _event(self, e, wanted):
        if "payload" in e:                      # v2: the fields are in the payload
            c = e["payload"]
            did, when, self.cursor = c.get("did"), c.get("time"), c.get("seq", self.cursor)
        elif "commit" in e:                     # v1: the fields are in `commit`
            c, did, when = e["commit"], e.get("did"), e.get("time_us")
            self.cursor, when = when, (when or 0) / 1e6
        else:
            return
        if c.get("collection") != POST:
            return
        self.ready.set()
        key = f"{c['rkey']}/{did}"              # rkey is time-ordered, which keeps inserts fast
        if c.get("operation") == "delete":
            return self.retract(key)
        rec = c.get("record") or {}
        langs = {str(lang)[:2] for lang in rec.get("langs") or []}
        if c.get("operation") != "create" or (wanted and not langs & wanted):
            return
        self.emit(Item(key=key, text=rec.get("text", ""), ts=parse_time(when), author=did,
                       url=f"https://bsky.app/profile/{did}/post/{c['rkey']}"))
