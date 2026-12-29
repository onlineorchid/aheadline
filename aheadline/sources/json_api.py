"""Any REST endpoint that returns a JSON list. Add new ones in config.yaml, no code needed.

`list` and the values in `fields` are dotted paths, e.g. `data.items` or `i18nTitle.de`.
Fields: key, text (one path or several), url, ts, and author if the kind is `social`.
"""
from ..core import Item, PollSource, parse_time


def dig(obj, path):
    for part in filter(None, str(path or "").split(".")):
        if isinstance(obj, list):
            obj = obj[int(part)] if part.isdigit() and int(part) < len(obj) else None
        else:
            obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


class JsonApi(PollSource):
    kind = "records"
    defaults = {"interval": 300, "url": "", "headers": {}, "params": {}, "list": "",
                "fields": {"key": "id", "text": "title", "url": "url", "ts": ""}}

    async def poll(self):
        data = await self.get_json(self.opt["url"], headers=self.opt["headers"],
                                   params=self.opt["params"])
        rows = dig(data, self.opt["list"])
        if not isinstance(rows, list):
            raise ValueError(f"no list at '{self.opt['list'] or 'top level'}' in the response")
        f = self.opt["fields"]
        text_paths = f["text"] if isinstance(f["text"], list) else [f["text"]]
        items = [Item(key=str(dig(r, f["key"]) or ""),
                      text=". ".join(str(t) for p in text_paths if (t := dig(r, p))),
                      url=str(dig(r, f["url"]) or "") if f.get("url") else "",
                      author=str(dig(r, f["author"]) or "") if f.get("author") else "",
                      ts=parse_time(dig(r, f["ts"])) if f.get("ts") else 0.0) for r in rows]
        if rows and not any(i.key and i.text for i in items):
            raise ValueError(f"fields {f} match nothing; the first row has {list(rows[0])[:12]}")
        self.emit_new(items)
