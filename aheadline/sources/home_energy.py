"""What households pay for electricity and gas in 37 European countries, from Eurostat (every half year)."""
from ..core import PollSource, parse_time

SETS = {"power_home": ("nrg_pc_204", "KWH2500-4999"), "gas_home": ("nrg_pc_202", "GJ20-199")}     # a typical household
CODES = {"EL": "GR", "UK": "GB"}


def cells(data):
    """Walk through a JSON-stat table: ({dimension: category}, value) for every filled cell."""
    names, sizes = data["id"], data["size"]
    labels = []
    for name in names:
        index = data["dimension"][name]["category"]["index"]
        labels.append(sorted(index, key=index.get) if isinstance(index, dict) else index)
    for position, value in data["value"].items():
        n, cell = int(position), {}
        for name, size, label in reversed(list(zip(names, sizes, labels))):
            n, i = divmod(n, size)
            cell[name] = label[i]
        yield cell, value


class HomeEnergy(PollSource):
    kind = "data"
    defaults = {"interval": 86400, "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"}

    async def poll(self):
        for series, (table, band) in SETS.items():
            data = await self.get_json(f"{self.opt['url']}/{table}", params={
                "format": "JSON", "lang": "EN", "currency": "EUR", "tax": "I_TAX", "unit": "KWH", "nrg_cons": band, "lastTimePeriod": "8"})
            rows = []
            for cell, value in cells(data):
                country = CODES.get(cell["geo"], cell["geo"])
                year, half = cell["time"].split("-S")
                if len(country) == 2 and country != "EA" and value and value > 0.005:       # 0 means "not reported"
                    rows.append((series, country, parse_time(f"{year}-{'06-30' if half == '1' else '12-31'}"), value, None, None))
            if not rows:
                raise ValueError(f"{table} came back empty")
            self.prices(rows)
