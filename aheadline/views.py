"""Views: the same data, looked at with different eyes. A view never hides or drops anything, it changes the order and says why."""
import re

from . import analyse

BLOCKS = {"signs": "Several signs, one place", "odd": "Far from usual", "effects": "Cause and effect", "talk": "What people look for", "links": "Unexpected links", "cyber": "Cyber incidents and outages", "world": "Around the world", "stocks": "Stocks in the news"}
KEYS = {"topics", "words", "stocks", "places", "themes", "blocks"}


def parse(raw, error):
    """Check the views in config.yaml."""
    out = {}
    for name, v in (raw or {}).items():
        where = f"view '{name}'"
        v = v or {}
        if not isinstance(v, dict) or set(v) - KEYS:
            raise error(f"{where}: only {', '.join(sorted(KEYS))} are possible")
        lists = {k: v.get(k) or [] for k in ("words", "stocks", "places", "themes", "blocks")}
        for k, x in lists.items():
            if not isinstance(x, list):
                raise error(f"{where}: {k} must be a list")
            lists[k] = [str(i).strip() for i in x if str(i).strip()]
        lists["places"] = [p.upper() for p in lists["places"]]
        if bad := [p for p in lists["places"] if p not in analyse.countries()]:
            raise error(f"{where}: unknown country code {', '.join(bad)}")
        if bad := [b for b in lists["blocks"] if b not in BLOCKS]:
            raise error(f"{where}: unknown block {', '.join(bad)}, possible are {', '.join(BLOCKS)}")
        topics = v.get("topics") or {}
        if not isinstance(topics, dict) or set(topics) - {*analyse.TOPICS, "other"} or not all(isinstance(x, (int, float)) and 0 <= x <= 3 for x in topics.values()):
            raise error(f"{where}: topics must be known topics with a weight from 0 to 3")
        out[str(name)[:40]] = {**lists, "topics": topics}
    return out


class View:
    def __init__(self, name, view):
        self.name, self.view = name, view
        self.words = [(w, re.compile(r"(?<!\w)" + re.escape(w.lower()) + (r"(?!\w)" if len(w) <= 3 else ""))) for w in view["words"]]
        self.places, self.stocks, self.themes = set(view["places"]), set(view["stocks"]), set(view["themes"])

    def why(self, s, names):
        """Why a story matters for this view, strongest reason first. Empty if it does not."""
        text = " ".join((s["title"], s["raw"]["title"], s.get("summary") or "")).lower()
        out = [f"about {w}" for w, p in self.words if p.search(text)][:2]
        out += [names.get(t, t) for t, theme in s["stocks"].items() if t in self.stocks and not theme][:2]
        if s["impact"]["theme"] in self.themes:
            out.append(s["impact"]["theme"])
        if s["country"] in self.places and s["group"] != "other" and s["impact"]["score"] >= 25:
            out.append(f"{analyse.countries()[s['country']]['n']} matters here")
        return out[:3]
