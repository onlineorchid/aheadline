"""Reads JSON-stat, the format in which Eurostat gives its tables."""


def cells(data):
    """[({dimension: code, ...}, value), ...] for all cells that have a number."""
    if "value" not in data or "id" not in data:
        said = data.get("error") if isinstance(data, dict) else None
        raise ValueError(str(said[0].get("label") if isinstance(said, list) and said else "this is not a table of Eurostat")[:200])
    names, sizes = data["id"], data["size"]
    codes = []
    for n in names:
        index = data["dimension"][n]["category"]["index"]
        codes.append(sorted(index, key=index.get) if isinstance(index, dict) else list(index))
    values = data["value"]
    out = []
    for at, v in (values.items() if isinstance(values, dict) else enumerate(values)):
        if v is None:
            continue
        rest, where = int(at), {}
        for n, size, row in zip(reversed(names), reversed(sizes), reversed(codes)):
            rest, k = divmod(rest, size)
            where[n] = row[k]
        out.append((where, float(v)))
    return out
