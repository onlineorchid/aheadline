# Development

## Start

```bash
git clone https://github.com/onlineorchid/aheadline.git && cd aheadline
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.lock
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Python 3.11 or newer, and nothing else: the page needs no build step.

**Run it without the internet**, against stand-ins for all sources:

```bash
PYTHONPATH=. .venv/bin/python tests/standins.py 8766          # in one window: answers like the real services, with invented data
```

`standins.sources("http://127.0.0.1:8766")` returns the matching settings; `tests/test_web.py` shows how the tests start the program with them.

**Run it for real:** `bash setup.sh`, or without the service:

```bash
.venv/bin/python -m aheadline upgrade            # makes config.yaml
.venv/bin/python -m aheadline password
.venv/bin/python -m aheadline run
```

## Rules for the code

- **What takes long does not belong in the main program.** Large answers: `digest()` in the source and an entry in `JOBS` in `hands.py`. Pages: a handler in `shown()` in `web.py`, which the Desk calculates.
- **One writer.** Only `store.py` writes, from `_tick` in `app.py`. Sources hand over with `emit`, `sense`, `gauge`, `prices`, `note`, `track`, `stake`.
- **Every value carries its kind:** measured, reported, derived or estimated. New kinds of values get an entry in `facts.py`.
- **Text from outside is hostile.** In the browser only `h()` from `kit.js`, never `innerHTML`; the content policy forbids it anyway.
- **What exists is looked up first.** Lists such as places, companies or supply chains are in `aheadline/data`, not in the code.
- Names are plain words, comments say why and not what.

## Add a source

First the terms: it has to be free, and private use has to be allowed. Enter it in `SOURCES` in `licences.py`.

Then one file in `aheadline/sources/`. The file name is the `type`:

```python
"""One sentence that says what it reads and from whom. It appears in the documentation."""
from ..core import Item, PollSource


class MySource(PollSource):
    kind = "records"
    defaults = {"interval": 600, "url": "https://example.org/latest.txt"}

    async def poll(self):
        text = (await self.get(self.opt["url"])).decode()
        self.emit_new(Item(key=line, text=line) for line in text.splitlines())
```

`self.get` keeps the pauses, the limits, the tunnel and the ETag. For measured values:

| Call | For |
|---|---|
| `self.gauge(key, group, name, value, level, way, usual, ...)` | Everything measured. Appears under Vital signs, with the usual value |
| `self.sense(key, title, severity, certainty, ...)` | A reading that deserves attention. Appears on the map and can support stories |
| `self.prices(rows)` | Time series |
| `self.note(key, ts, data)` | Records that are not stories |
| `self.track(...)`, `self.stake(...)` | Positions; who owns whom |

`sources/space_weather.py` is a short example. Then: an entry in `config.default.yaml`, a stand-in in `tests/standins.py`, a test, and `python scripts/docs.py`.

Try it against the real service with `.venv/bin/python -m aheadline check my_source`.

## Tests

`python -m pytest` runs about 400 tests in four minutes. They start the whole program with stand-ins, so they need no internet. Among them are checks that

- every web address is closed for strangers, and for guests except a short list,
- no personal details, addresses or keys are in the repository,
- every source has an entry in the register of licences,
- the documentation fits the program, and all its links lead somewhere,
- settings of all earlier versions can still be read.

On GitHub they run on Python 3.11 and 3.13 for every push to `main` and every pull request.

## Documentation

| Changed | Then |
|---|---|
| Sources, addresses, tables, modules, licences | `python scripts/docs.py` |
| A diagram, in `scripts/diagrams.py` | `python scripts/diagrams.py` |
| What people see | `docs/user-guide.md` and a line in `CHANGELOG.md` |

## Release

1. Set `VERSION` in `aheadline/__init__.py`, and write the changes under that number in `CHANGELOG.md`.
2. If settings were added: raise `version` in `config.default.yaml`, and teach `config.py` to bring older files along.
3. Commit, then tag: `git tag v2.1 && git push origin main v2.1`.

GitHub runs the tests, packs the zip with fingerprints and publishes the release. By hand: `bash scripts/pack.sh`.
