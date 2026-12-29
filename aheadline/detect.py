"""Finds topics that suddenly occupy many people and checks whether the news already has them.

Every 5 minutes, per word or word pair (per article for Wikipedia):
    score = (distinct people now - usual number) / sqrt(usual number + 1)

A burst in one kind of source is a `watch`. It becomes an `alert` when a second kind agrees,
or `covered` if enough outlets already report it. Records that match your watchlist alert at once.
"""
import logging
import math
from collections import deque

from .core import KINDS
from .terms import terms

STEP = 300              # seconds per bucket
GRACE = 30              # wait this long for late items before closing a bucket
MEMORY = 0.02           # how fast the usual number adapts (about 4 hours)
log = logging.getLogger("detector")

DEFAULTS = {
    "enabled": True,
    "warmup_hours": 24,         # learn what is normal before alerting
    "confirm_minutes": 60,      # a second kind must agree within this time
    "covered_outlets": 3,       # this many outlets means it is already news
    "social": {"window_minutes": 5, "min_people": 20, "min_score": 8},
    "attention": {"window_minutes": 60, "min_people": 5, "min_score": 4},
}


def people(v):
    return {v} if isinstance(v, int) else v


def words(topic):
    return {w for t in topic for w in t.split()}


def strong(topic):
    """The single words that carry the burst. In 'google outage' that is 'outage', not 'google'."""
    singles = {t: s for t, s in topic.items() if " " not in t}
    return {t for t, s in singles.items() if s >= 0.5 * max(singles.values())}


def same_story(a, b):
    """Word order and phrasing differ between sources, so compare words. a, b: {term: score}"""
    return len(words(a) & words(b)) >= 2 or bool(strong(a) & strong(b))


def mentions(text, topic):
    """Does this text report the topic? Stricter than same_story: 'earthquake' alone is not enough."""
    have, low, need = words(terms(text)), text.lower(), words(topic)
    hit = {w for w in need if w in have or (len(w) >= 6 and w in low)}     # finds compounds
    return len(hit) >= min(2, len(need)) and bool(hit & strong(topic))


class Detector:
    def __init__(self, cfg, store, source_kinds, watchlist, now):
        self.cfg, self.store, self.source_kinds = cfg, store, source_kinds
        self.watchlist = [w.lower() for w in watchlist]
        self.volume_kinds = [k for k in ("social", "attention") if k in source_kinds.values()]
        self.means, self.steps = store.load_baseline()
        self.next_bucket = int(now // STEP) + 1     # skip the bucket we started in the middle of
        self.open: dict[int, dict] = {}
        self.window = {k: deque(maxlen=max(1, cfg[k]["window_minutes"] * 60 // STEP)) for k in self.volume_kinds}
        self.events: list = []                      # recent records, odds and trends
        self.recent = store.load_alerts(now - 48 * 3600)

    def adopt(self, old):
        """Settings changed: carry on with what the previous detector had in memory."""
        self.means, self.steps, self.recent = old.means, old.steps, old.recent
        self.open, self.next_bucket, self.events = old.open, old.next_bucket, old.events
        for kind in self.window:
            self.window[kind].extend(old.window.get(kind, ()))

    # --- counting -----------------------------------------------------------------------------

    def add(self, source, item):
        kind = self.source_kinds[source]
        if KINDS[kind] == "event":
            self._event(kind, source, item)
        elif KINDS[kind] == "volume":
            bucket = int(item.ts // STEP)
            if bucket < self.next_bucket:           # too late, e.g. replayed after a disconnect
                return
            counts = self.open.setdefault(bucket, {}).setdefault(kind, {})
            who = hash(item.author) & 0xFFFFFFFF
            # Attention is about one page, so count people per title. Social is counted per word.
            for t in (item.text,) if kind == "attention" else terms(item.text):
                seen = counts.get(t)
                if seen is None:
                    counts[t] = who                 # most words occur once: an int is much
                elif isinstance(seen, set):         # smaller than a set
                    seen.add(who)
                elif seen != who:
                    counts[t] = {seen, who}

    def _event(self, kind, source, item):
        self.events.append((item.ts, kind, dict.fromkeys(terms(item.text), 1.0), source, item))
        text = item.text.lower()
        if any(w in text for w in self.watchlist):
            a = self._new(item.ts, item.text[:120], dict.fromkeys(sorted(terms(item.text))[:20], 1.0), kind, 0.0)
            a["evidence"] = [{"kind": kind, "source": source, "ts": item.ts, "text": item.text, "url": item.url}]
            a["status"] = "alert"
            self._keep(a)

    # --- every 5 minutes ----------------------------------------------------------------------

    def step(self, now):
        while (self.next_bucket + 1) * STEP + GRACE <= now:
            counts = self.open.pop(self.next_bucket, {})
            end = (self.next_bucket + 1) * STEP
            self.next_bucket += 1
            for kind in self.volume_kinds:
                if counts.get(kind):                # no data at all means an outage, not silence
                    for topic in self._bursts(kind, counts[kind]):
                        self._merge(end, kind, topic)
        self.events = [e for e in self.events if e[0] > now - 3 * 3600]
        self.recent = [a for a in self.recent if a["ts"] > now - 48 * 3600]
        for a in self.recent:
            if a["status"] == "watch" and a["ts"] > now - self.cfg["confirm_minutes"] * 60:
                self._confirm(a, now)
            elif a["status"] == "alert" and not a["news_ts"]:
                self._first_report(a)

    def _bursts(self, kind, counts):
        cfg, window = self.cfg[kind], self.window[kind]
        window.append(counts)
        if len(window) > 1:
            counts = {}
            for part in window:
                for t, who in part.items():
                    counts[t] = people(counts[t]) | people(who) if t in counts else who
        mean, n = self.means.setdefault(kind, {}), self.steps.get(kind, 0)
        ready = n * STEP >= self.cfg["warmup_hours"] * 3600
        rate = max(MEMORY, 1 / (n + 1))
        hot = []
        for t, who in counts.items():
            c = 1 if isinstance(who, int) else len(who)
            if c < 3 and t not in mean:
                continue
            usual = mean.get(t, 0.0)
            score = (c - usual) / math.sqrt(usual + 1)
            if ready and c >= cfg["min_people"] and score >= cfg["min_score"]:
                hot.append((score, t, who))
            mean[t] = usual + rate * (c - usual)
        for t in [t for t in mean if t not in counts]:
            mean[t] *= 1 - rate
            if mean[t] < 0.05:
                del mean[t]
        self.steps[kind] = n + 1
        return self._topics(hot, whole_titles=kind == "attention")

    def _topics(self, hot, whole_titles):
        """Words used by the same people at the same time belong to one topic."""
        topics = []
        for score, t, who in sorted(hot, key=lambda h: h[0], reverse=True)[:300]:
            found = dict.fromkeys(terms(t) if whole_titles else (t,), round(score, 1))
            if not found:
                continue
            for topic in topics:
                if len(people(who) & topic["who"]) >= 0.5 * min(len(people(who)), len(topic["who"])):
                    if len(topic["terms"]) < 12:
                        topic["terms"] = found | topic["terms"]
                    break
            else:
                topics.append({"score": round(score, 1), "terms": found, "who": people(who), "title": t})
        for topic in topics:
            topic["title"] = topic["title"] if whole_titles else self._title(topic["terms"])
        return topics

    @staticmethod
    def _title(topic):
        """Up to three terms without repeating a word, word pairs first."""
        used, title = set(), []
        for t in sorted(topic, key=lambda t: (" " not in t, -topic[t])):
            if not used & set(t.split()):
                used |= set(t.split())
                title.append(t)
        return ", ".join(title[:3])

    # --- topics become alerts -----------------------------------------------------------------

    def _new(self, ts, title, topic, kind, score):
        return {"ts": ts, "topic": title, "status": "watch", "kinds": {kind}, "score": score,
                "terms": topic, "outlets": [], "news_ts": None, "evidence": []}

    def _keep(self, a):
        self.store.save_alert(a)
        self.recent.append(a)
        log.info("%s: %s (%s, score %s)", a["status"].upper(), a["topic"], "+".join(sorted(a["kinds"])), a["score"])

    def _merge(self, ts, kind, topic):
        for a in reversed(self.recent):             # still the same story?
            hours = self.cfg["confirm_minutes"] / 60 if a["status"] == "watch" else 6
            if a["ts"] > ts - hours * 3600 and same_story(a["terms"], topic["terms"]):
                a["score"] = max(a["score"], topic["score"])
                a["kinds"].add(kind)
                return self.store.save_alert(a)
        a = self._new(ts, topic["title"], topic["terms"], kind, topic["score"])
        self._evidence(a)
        self._keep(a)

    def _sources(self, *kinds):
        return [s for s, k in self.source_kinds.items() if k in kinds]

    def _evidence(self, a):
        """Keep up to 10 different texts per kind, because the originals get deleted."""
        seen = {e["text"] for e in a["evidence"]}
        for kind in sorted(a["kinds"] & set(self.window)):
            since = a["ts"] - self.cfg[kind]["window_minutes"] * 60 - self.cfg["confirm_minutes"] * 60
            names, found = self._sources(kind), sum(e["kind"] == kind for e in a["evidence"])
            for r in self.store.find(names, strong(a["terms"]), since, 1000):
                if found >= 10:
                    break
                if r["text"] not in seen and mentions(r["text"], a["terms"]):
                    seen.add(r["text"])
                    found += 1
                    a["evidence"].append({"kind": kind, "source": r["source"], "ts": r["ts"],
                                          "text": r["text"], "url": r["url"]})

    def _confirm(self, a, now):
        for _, kind, topic, source, item in self.events:
            if kind not in a["kinds"] and same_story(a["terms"], topic):
                a["kinds"].add(kind)
                a["evidence"].insert(0, {"kind": kind, "source": source, "ts": item.ts,
                                         "text": item.text, "url": item.url})
        if len(a["kinds"]) < 2:
            return
        self._first_report(a)
        a["ts"] = now                               # the moment you hear about it
        a["status"] = "covered" if len(a["outlets"]) >= self.cfg["covered_outlets"] else "alert"
        self._evidence(a)
        self.store.save_alert(a)
        log.info("%s: %s (%s, score %s, outlets: %s)", a["status"].upper(), a["topic"],
                 "+".join(sorted(a["kinds"])), a["score"], ", ".join(a["outlets"]) or "none")

    def _first_report(self, a):
        """When did the news first have it? The gap to `ts` is your lead time."""
        rows = [r for r in self.store.find(self._sources("news"), strong(a["terms"]), a["ts"] - 24 * 3600, 5000)
                if mentions(r["text"], a["terms"])]
        if rows:
            a["outlets"] = sorted({r["outlet"] for r in rows})
            a["news_ts"] = min(r["ts"] for r in rows)
            self.store.save_alert(a)

    def save(self):
        self.store.save_baseline(self.means, self.steps)
