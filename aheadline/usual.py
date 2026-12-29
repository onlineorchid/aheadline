"""What is normal? Compares a reading with its own past, so that a deviation means something.

No fixed idea of "a lot": 40 planes are nothing over Germany and unusual over Cuba. The usual value is the median of
the same time of day in the past weeks, working days and weekends apart as soon as there are enough of each. Until there
are enough days, a reading is shown but never called unusual.

A few days say little about how much a reading varies. So the bar is higher in the first weeks (the widths of Student's t
distribution). Tested with made-up readings in which nothing happens: fewer than 1 in 100 is called unusual.
"""
import math
import statistics
from collections import defaultdict

DAYS, BACK, REST = 4, 28, 12        # days needed, days looked back, hours left out (they may already be part of what is happening)
WIDER = {3: 3.6, 4: 2.27, 5: 1.79, 6: 1.57, 7: 1.44, 8: 1.36, 9: 1.3, 10: 1.26, 12: 1.21, 14: 1.17, 18: 1.13, 22: 1.1, 28: 1.07}     # t(0.995) against the normal distribution


def wider(days):
    """How much more room a reading needs because we know it for a few days only."""
    return next((w for d, w in sorted(WIDER.items(), reverse=True) if days >= d), 5.0) * math.sqrt(1 + 1 / max(1, days))


def weekend(ts):
    return (int(ts // 86400) + 3) % 7 >= 5


def usual(rows, now, hourly=True, need=DAYS):
    """rows: [(unix time, value), ...]. Returns {"usual", "spread", "low", "high", "days"}; usual is None while there is too little past."""
    past = [(ts, v) for ts, v in rows if now - BACK * 86400 <= ts <= now - REST * 3600 and v is not None]
    if hourly:                      # the same time of day, one hour more or less
        hour = int(now // 3600) % 24
        past = [(ts, v) for ts, v in past if min((int(ts // 3600) - hour) % 24, (hour - int(ts // 3600)) % 24) <= 1]
    by_day = defaultdict(list)
    for ts, v in past:
        by_day[int(ts // 86400)].append(v)
    days = len(by_day)
    if days < need:
        return {"usual": None, "spread": None, "low": None, "high": None, "days": days, "need": need}
    alike = {d: v for d, v in by_day.items() if weekend(d * 86400) == weekend(now)}
    if len(alike) >= max(need, 5):                                  # a Sunday is compared with Sundays and Saturdays
        by_day, days = alike, len(alike)
    values = [statistics.mean(v) for v in by_day.values()]          # every day counts the same
    middle = statistics.median(values)
    away = sorted(abs(v - middle) for v in values)
    # The median deviation is not misled by one odd day, but too small by chance when there are few days. So the ordinary deviation
    # has a say too, without the oddest day.
    spread = max(1.4826 * statistics.median(away), math.sqrt(sum(a * a for a in away[:-1]) / max(1, len(away) - 2))) * wider(days)
    return {"usual": middle, "spread": spread, "low": max(0, middle - 2 * spread), "high": middle + 2 * spread, "days": len(by_day), "need": need}


def level(value, normal, spread=None, floor=1.0, steps=((0.25, 2.0), (0.4, 2.8), (0.6, 4))):
    """0 usual, 1 noticeable, 2 unusual, 3 very unusual. Both must be true: far in percent, and far for this reading.
    floor: a difference smaller than this many units never counts double. Returns (level, way), way -1 below and 1 above."""
    if value is None or normal is None:
        return 0, 0
    gap = value - normal
    part = abs(gap) / max(abs(normal), floor)
    times = abs(gap) / max(spread or 0, 0.08 * abs(normal), floor)
    if normal > floor and spread:                   # half as many is as far from normal as twice as many. The plain difference does not see that
        share = abs(math.log(max(value, floor) / normal)) / max(math.log1p(spread / normal), 0.08)
        times = min(times, share) if gap > 0 else max(times, min(0.9 * share, 1.5 * times))
    return sum(part >= p and times >= t for p, t in steps), (gap > 0) - (gap < 0)


def ratio(value, normal, low=(0.82, 0.68, 0.45), high=(1.3, 1.6, 2.2)):
    """The same for readings whose usual value comes from years of data, by their share of it."""
    if value is None or not normal:
        return 0, 0
    x = value / normal
    return (sum(x <= s for s in low), -1) if x < 1 else (sum(x >= s for s in high), 1)
