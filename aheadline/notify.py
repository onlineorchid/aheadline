"""Optional messages to your phone through ntfy (free app, no account). Off until you switch it on.

Only the headline, its impact and one sentence leave your network, and only for stories that pass your limits.
"""
import logging
import time

import aiohttp

log = logging.getLogger("notify")


def quiet(now, hours):
    """Is it quiet time? hours = [22, 7] means from 22:00 to 7:00."""
    start, end = hours
    h = time.localtime(now).tm_hour
    return start != end and (start <= h < end if start < end else h >= start or h < end)


def choose(c, stories, sent, sent_today, now):
    """The stories worth a message right now."""
    if quiet(now, c["quiet"]) or sent_today >= c["most_a_day"]:
        return []
    told = {s.get("about") for s in stories if f"story {s['id']}" in sent} - {None}       # one message for each development, not for each story about it
    good = [s for s in stories if s.get("about") not in told and s["impact"]["score"] >= c["min_impact"] and s["certainty"]["score"] >= c["min_certainty"] and now - s["first"] < 12 * 3600
            and f"story {s['id']}" not in sent and s["group"] != "other" and (not c["only_view"] or s.get("match"))]
    first = {}
    for s in sorted(good, key=lambda s: -s["score"]):
        first.setdefault(s.get("about", s["id"]), s)
    return list(first.values())[:min(2, c["most_a_day"] - sent_today)]


async def send(c, title, text, urgent=False):
    if not c["url"]:
        raise ValueError("enter an address such as https://ntfy.sh/your-secret-name first")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        async with session.post(c["url"], data=text.encode(), headers={"X-Title": title.encode("ascii", "replace").decode()[:200].replace("\n", " "), "X-Priority": "high" if urgent else "default"}) as r:
            if r.status >= 400:
                raise ValueError(f"the service answered with error {r.status}")


def text_for(s):
    moves = [f"{x['name']} {x['move']:+.1f}%" for x in s["impact"]["expected"] if x["move"] is not None][:2]
    return f"{s['impact']['means']}\n{s['impact']['word']} impact, certainty {s['certainty']['score']}, {s['outlets']} outlets" + (f"\n{', '.join(moves)}" if moves else "")
