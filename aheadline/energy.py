"""What the Energy page shows: which prices exist, in which unit, and what they are compared with."""
import json
import statistics
from collections import defaultdict

DAY = 86400
# factor turns the stored unit into the shown one. `back` is how far back the comparison looks, `stale` when a price is too old to show.
METRICS = {
    "power_spot": {"name": "Electricity, wholesale", "unit": "€/MWh", "digits": 0, "factor": 1, "stale": 4, "compare": "average of the 7 days before",
                   "about": "Average of today's exchange prices for delivery today. Divide by 10 for cents per kWh. Households pay "
                            "grid fees, taxes and margins on top.", "source": "Energy-Charts, Fraunhofer ISE"},
    "power_home": {"name": "Electricity at home", "unit": "ct/kWh", "digits": 1, "factor": 100, "back": 365, "stale": 420, "compare": "a year earlier",
                   "about": "What a typical household pays including all taxes, 2,500 to 5,000 kWh a year. Published twice a year; "
                            "the United States monthly.", "source": "Eurostat; US Bureau of Labor Statistics via FRED"},
    "gas_home": {"name": "Gas at home", "unit": "ct/kWh", "digits": 1, "factor": 100, "back": 365, "stale": 420, "compare": "a year earlier",
                 "about": "What a typical household pays for natural gas including all taxes, 5,600 to 56,000 kWh a year. Published twice a "
                          "year; the United States monthly.", "source": "Eurostat; US Bureau of Labor Statistics via FRED"},
    "gas_storage": {"name": "Gas storage", "unit": "% full", "digits": 0, "factor": 1, "back": 365, "stale": 7, "compare": "a year earlier",
                    "about": "How full the gas storages of a country are. Full storages before winter keep prices calm.", "source": "AGSI, Gas Infrastructure Europe (GIE)"},
    "petrol": {"name": "Petrol", "unit": "€/litre", "digits": 2, "factor": 1, "back": 28, "stale": 45, "compare": "4 weeks earlier",
               "about": "Average price at the pump including taxes, Euro 95; the United States regular. Updated weekly.",
               "source": "European Commission Oil Bulletin via DataHub; EIA via FRED"},
    "diesel": {"name": "Diesel", "unit": "€/litre", "digits": 2, "factor": 1, "back": 28, "stale": 45, "compare": "4 weeks earlier",
               "about": "Average price at the pump including taxes. Updated weekly.",
               "source": "European Commission Oil Bulletin via DataHub; EIA via FRED"}}
WORLD = {"brent": ("Oil, Brent", "$/barrel", 1), "wti": ("Oil, WTI (US)", "$/barrel", 1), "gas_eu": ("Gas, Europe", "€/MWh", 1),
         "gas_us": ("Gas, US", "€/MWh", 1), "gas_asia": ("Gas, Asia", "€/MWh", 1)}


MEANS = {       # what it means when a price is unusually high or low
    "power_spot": ("Expensive for industry today. Household tariffs follow only if it stays like this for months.", "Cheap for industry today, often because of much wind or sun."),
    "power_home": ("Households have less left for other things, and power-hungry firms look for other locations.", "Relief for households and small firms."),
    "gas_home": ("Heating costs rise, and industry that needs gas comes under pressure.", "Relief for heating costs and industry."),
    "gas_storage": ("Fuller than a year ago, which calms gas prices.", "Emptier than a year ago, so a cold spell would push gas prices up."),
    "petrol": ("Commuting and deliveries get dearer, which pushes prices in general.", "Relief for commuters and deliveries."),
    "diesel": ("Freight, farming and building get dearer, which reaches food prices after some weeks.", "Relief for freight, farming and building.")}
LIVE = {"brent": ("BZ=F", 1), "gas_eu": ("TTF=F", 1)}


def _state(series, value, before, rows):
    """high, low or nothing, compared with what is usual for this country."""
    if series == "power_spot":
        month = [r[1] for r in rows[-31:-1]]
        usual = statistics.fmean(month) if len(month) >= 10 else before
        if usual is None:
            return "", None
        return ("high" if value >= 1.5 * usual and value - usual >= 30 else "low" if value <= 0.5 * usual and usual - value >= 20 else ""), usual
    change = value / before - 1 if before else 0
    least = 0.15 if series.endswith("_home") else 0.05
    return ("high" if change >= least else "low" if change <= -least else ""), before


def _rows(db, series, since):
    found = defaultdict(list)
    for country, ts, value, low, high in db.execute(
            "SELECT country, ts, value, low, high FROM prices WHERE series=? AND ts>=? ORDER BY ts", (series, since)):
        found[country].append((ts, value, low, high))
    return found


def overview(db, now):
    today = (now + 3600) // DAY * DAY               # the day in central Europe, where the exchange is
    metrics = {}
    for series, m in METRICS.items():
        countries = {}
        for cc, rows in _rows(db, series, now - 900 * DAY).items():
            past = [r for r in rows if r[0] <= today]
            if not past or past[-1][0] < now - m["stale"] * DAY:
                continue
            ts, value, low, high = past[-1]
            if series == "power_spot":
                week = [r[1] for r in past[:-1] if r[0] >= ts - 7 * DAY]
                before = statistics.fmean(week) if len(week) >= 4 else None
            else:
                near = min(past, key=lambda r: abs(r[0] - (ts - m["back"] * DAY)))
                before = near[1] if abs(near[0] - (ts - m["back"] * DAY)) <= m["back"] * DAY / 4 else None
            c = countries[cc] = {"value": value * m["factor"], "ts": ts, "before": before * m["factor"] if before is not None else None}
            c["state"], _ = _state(series, value, before, past)
            c["means"] = MEANS[series][c["state"] == "low"] if c["state"] else "About as usual, so no extra effect."
            if series == "power_spot":
                c.update(low=low, high=high, next=next((r[1] for r in rows if r[0] == today + DAY), None))
        metrics[series] = {k: m[k] for k in ("name", "unit", "digits", "compare", "about", "source")} | {"countries": countries}
    world = []
    for series, (name, unit, digits) in WORLD.items():
        rows = _rows(db, series, now - 400 * DAY).get("", [])
        if rows:
            ts, value = rows[-1][:2]
            monthly = len(rows) < 30
            before = [r[1] for r in rows if r[0] <= ts - 27 * DAY]
            world.append({"id": series, "name": name, "unit": unit, "digits": digits, "value": value, "ts": ts, "monthly": monthly,
                          "before": before[-1] if before else None, "line": [round(r[1], 2) for r in rows][-13 if monthly else -250:]})
    live = {r[0]: r for r in db.execute("SELECT ticker, price, ts, data, closes FROM quotes")}
    for series, (ticker, digits) in LIVE.items():       # the exchange price of the last minutes beats an average of last month
        if ticker in live:
            _, price, ts, data, closes = live[ticker]
            month = json.loads(data)["m1"]
            new = {"id": series, "name": WORLD[series][0], "unit": WORLD[series][1], "digits": digits, "value": price, "ts": ts, "monthly": False, "live": True,
                   "before": price / (1 + month / 100) if month is not None else None, "line": [c for _, c in json.loads(closes)][-250:] + [price]}
            world = [new if w["id"] == series else w for w in world] if any(w["id"] == series for w in world) else [new, *world]
    for w in world:
        change = w["value"] / w["before"] - 1 if w["before"] else 0
        gas, up = w["id"].startswith("gas"), change > 0
        w["means"] = "Little change, no extra effect." if abs(change) < 0.08 else (
            ("Heating, electricity and fertiliser get dearer." if up else "Relief for heating, electricity and industry.") if gas else
            ("Fuel, flights and plastics get dearer." if up else "Fuel and transport get cheaper."))
    return {"now": now, "metrics": metrics, "world": world}


def history(db, series, country, now):
    m = METRICS[series]
    data = _rows(db, series, now - (62 if series == "power_spot" else 1500) * DAY)
    by_day = defaultdict(list)
    for rows in data.values():
        for r in rows:
            by_day[r[0]].append(r[1])
    f = m["factor"]
    return {"points": [[ts, value * f, low * f if low is not None else None, high * f if high is not None else None]
                       for ts, value, low, high in data.get(country, [])],
            "median": [[ts, statistics.median(v) * f] for ts, v in sorted(by_day.items()) if len(v) >= 8]}
