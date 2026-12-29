"""What the euro is worth in the currencies of countries that make clothes, shoes and fabric (fawazahmed0/currency-api, CC0, no key).

A currency that falls makes buying there cheaper and imported cotton, dye and fuel dearer for the factories. The past year is loaded
once, one small file per day or week. After that it is one file a day.
"""
import asyncio
import calendar
import json
import math
import statistics
import time

from .. import analyse
from ..core import PollSource

MONEY = {"CN": ("CNY", "Chinese yuan"), "VN": ("VND", "Vietnamese dong"), "BD": ("BDT", "Bangladeshi taka"), "IN": ("INR", "Indian rupee"), "TR": ("TRY", "Turkish lira"), "LK": ("LKR", "Sri Lankan rupee"), "ID": ("IDR", "Indonesian rupiah"), "KH": ("KHR", "Cambodian riel"),
         "TN": ("TND", "Tunisian dinar"), "EG": ("EGP", "Egyptian pound"), "MA": ("MAD", "Moroccan dirham"), "PK": ("PKR", "Pakistani rupee"), "MM": ("MMK", "Myanmar kyat"), "TH": ("THB", "Thai baht"), "PH": ("PHP", "Philippine peso"), "TW": ("TWD", "Taiwan dollar"), "KR": ("KRW", "South Korean won"),
         "JP": ("JPY", "Japanese yen"), "US": ("USD", "US dollar"), "BR": ("BRL", "Brazilian real"), "MX": ("MXN", "Mexican peso"), "GT": ("GTQ", "Guatemalan quetzal"), "HN": ("HNL", "Honduran lempira"), "PE": ("PEN", "Peruvian sol"), "CO": ("COP", "Colombian peso"), "KE": ("KES", "Kenyan shilling"),
         "ET": ("ETB", "Ethiopian birr"), "MG": ("MGA", "Malagasy ariary"), "MU": ("MUR", "Mauritian rupee"), "JO": ("JOD", "Jordanian dinar"), "RO": ("RON", "Romanian leu"), "RS": ("RSD", "Serbian dinar"), "MD": ("MDL", "Moldovan leu"), "CZ": ("CZK", "Czech koruna"), "PL": ("PLN", "Polish zloty"),
         "HU": ("HUF", "Hungarian forint"), "GB": ("GBP", "British pound"), "CH": ("CHF", "Swiss franc"), "SE": ("SEK", "Swedish krona"), "UA": ("UAH", "Ukrainian hryvnia"), "ZA": ("ZAR", "South African rand"), "NG": ("NGN", "Nigerian naira"), "AR": ("ARS", "Argentine peso"), "RU": ("RUB", "Russian rouble"),
         "IL": ("ILS", "Israeli shekel"), "LA": ("LAK", "Lao kip")}


def judge(rows, now):
    """rows: [(unix time, units for one euro), ...], oldest first. {"week", "month", "year", "level", "way", "usual"}, or None.
    The move of a week counts, against the weekly moves of the past year."""
    rows = [r for r in rows if r[1] > 0]
    if len(rows) < 30 or now - rows[-1][0] > 6 * 86400:
        return None
    then = lambda back: min(rows, key=lambda r: abs(r[0] - (rows[-1][0] - back * 86400)))
    move = lambda back: round((then(back)[1] / rows[-1][1] - 1) * 100, 2) if abs(then(back)[0] - (rows[-1][0] - back * 86400)) < 8 * 86400 else None       # how much the currency gained against the euro
    steps = [math.log(b / a) / math.sqrt(max(1, (t - s) / 86400) / 7) for (s, a), (t, b) in zip(rows, rows[1:]) if t - s >= 0.5 * 86400 and t < rows[-1][0] - 7 * 86400]        # without the week that is judged
    if len(steps) < 15:
        return None
    middle = statistics.median(steps)
    spread = max(1.4826 * statistics.median(abs(x - middle) for x in steps), 0.5 * statistics.pstdev(steps), 0.002) * 100
    week = move(7) or 0
    times = abs(week) / spread
    level = sum(abs(week) >= p and times >= t for p, t in ((1.8, 2.2), (3.5, 3.2), (7, 4.5)))
    return {"week": week, "month": move(30), "year": move(364), "level": level, "way": (week > 0) - (week < 0), "usual": round(statistics.median(v for t, v in rows if rows[-1][0] - 35 * 86400 <= t < rows[-1][0] - 7 * 86400), 4)}


class Currencies(PollSource):
    kind = "data"
    defaults = {"interval": 21600, "pause": 2, "weeks": 52, "url": "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{date}/v1/currencies/eur.min.json", "second": "https://{date}.currency-api.pages.dev/v1/currencies/eur.min.json"}

    async def _day(self, date):
        error = None
        for url in (self.opt["url"], self.opt["second"]):
            try:
                d = json.loads(await self.get(url.format(date=date)))
                return calendar.timegm(time.strptime(d["date"], "%Y-%m-%d")), d["eur"]
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError) as e:
                error = error or e
        raise error

    async def poll(self):
        now, fresh = time.time(), {}
        have = {int(t // 86400) for t, _ in await self.history("fx", "USD", 400)}
        wish, missing = [int(now // 86400) - n for n in [*range(1, 31), *range(36, self.opt["weeks"] * 7, 7)]], 0
        for n, day in enumerate(["latest", *(d for d in wish if not have & ({d} if d > int(now // 86400) - 31 else {d - 1, d, d + 1, d - 2, d + 2, d + 3, d - 3}))]):
            if n:
                await asyncio.sleep(self.opt["pause"])
            try:
                ts, rates = await self._day(day if day == "latest" else time.strftime("%Y-%m-%d", time.gmtime(day * 86400)))
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError) as e:
                missing += 1
                if day == "latest" or missing > 5:
                    raise
                self.log.debug("no rates for %s: %s", day, e)
                continue
            rows = [("fx", code, ts // 86400 * 86400, rates[code.lower()], None, None) for code, _ in MONEY.values() if rates.get(code.lower())]
            fresh |= {(r[1], r[2]): r[3] for r in rows}
            self.prices(rows)
            if n == 0:
                self.ready.set()
        known = analyse.countries()
        for cc, (code, name) in MONEY.items():
            rows = sorted({**dict(await self.history("fx", code, 380)), **{t: v for (c, t), v in fresh.items() if c == code}}.items())
            if x := judge(rows, now):
                rate = rows[-1][1]
                said = f"{'rose' if x['week'] > 0 else 'fell'} {abs(x['week']):.1f}% against the euro in a week" if abs(x["week"]) >= 0.05 else "hardly moved against the euro in a week"
                self.gauge(code, "currency", name, round(rate, 4), x["level"], x["way"], x["usual"], tell=3, unit="for one euro", title=f"{name} {said}", country=cc, lat=known[cc]["lat"], lon=known[cc]["lon"], certainty=88, ts=rows[-1][0] + 86400, valid=6 * 86400, kind="reported",
                           text="Buying there gets cheaper, but imported cotton, dye and fuel get dearer for the factories." if x["way"] < 0 else "Buying there gets dearer.", trend=[round(v, 4) for _, v in rows[-45:]], theme="Currencies", extra={"month": x["month"], "year": x["year"], "code": code})
