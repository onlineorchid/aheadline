"""Questions to public ArcGIS services, such as the ship counts of the IMF.

All visitors of such a service share one limit. "Too many requests" is therefore normal there and says nothing about
us: we wait a minute or two and ask again, and we ask for little.
"""
import asyncio
import random

import aiohttp

WAIT = (65, 80, 100, 130, 170)      # seconds; the limit is counted per minute


class Busy(RuntimeError):
    pass


async def ask(source, url, wait=None, **params):
    """One answer as a dict. Raises Busy if the service stays overloaded."""
    pauses = wait or WAIT
    for n in range(len(pauses) + 1):
        try:
            data = await source.get_json(url, params={**params, "f": "json"}, timeout=90)
        except aiohttp.ClientResponseError as e:
            if e.status not in (429, 503):
                raise
            data = {"error": {"code": e.status, "message": "too many requests"}}
        error = data.get("error")
        if not error:
            return data
        text = str(error.get("message") or error)
        if error.get("code") not in (429, 503) and "too many" not in text.lower():
            raise RuntimeError(f"the service answered: {text[:160]}")
        if n < len(pauses):
            await asyncio.sleep(pauses[n] * random.uniform(0.9, 1.2))
    raise Busy("too many visitors ask this service at the same time. The next try comes by itself, older numbers stay visible")


async def rows(source, url, page=1000, most=8, wait=None, **params):
    """All rows of a longer answer."""
    out = []
    for n in range(most):
        data = await ask(source, url, wait, resultRecordCount=page, resultOffset=n * page, **params)
        found = [f["attributes"] for f in data.get("features", [])]
        out += found
        if len(found) < page and not data.get("exceededTransferLimit"):
            break
        if not found:
            break
    return out
