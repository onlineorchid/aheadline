"""The desk: a process of its own that calculates the pages.

Python calculates in one thread at a time. When collecting, calculating and answering share one process, whoever clicks waits for
all of them. So the main program only collects and answers. Everything that takes longer is done here, on another core of the Pi, and
what comes out are finished, compressed pages that the main program puts on its shelf.

The two talk over a socket in a folder that only this user can open. The desk reads the database; it knows no password, no API key and
never goes to the internet. If it ends, for example because memory ran out, it is started again. If it cannot be started at all,
the main program calculates by itself: slower, but complete.
"""
import asyncio
import json
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import aiohttp
from aiohttp import web

from . import config, llm, ready
from .analyse import Stocks
from .shelf import Answer, Shelf

log = logging.getLogger("web")


# --- the process that calculates ----------------------------------------------------------------------------

class Clerk:
    """Stands in for the program: what the pages need to know, as far as it can be read from the settings and the database."""

    def __init__(self, path):
        self.path, self.desk, self.learned = Path(path), None, None
        self.assistant, self.tunnel = SimpleNamespace(touched=0.0, error=""), SimpleNamespace(state="off")
        self.reload()

    def reload(self):
        self.cfg = config.load(self.path)
        stocks = Stocks(self.cfg["stocks"]["extra"], Path(self.cfg["database"]).parent / "themes.yaml")
        self.radar, self.learned = SimpleNamespace(stories=SimpleNamespace(stocks=stocks), meaning=None, detector=None, health={}), None
        self.learn()

    def learn(self):
        """Companies that were listed only recently."""
        try:
            db = sqlite3.connect(f"file:{self.cfg['database']}?mode=ro", uri=True, timeout=20)
            try:
                mark = db.execute("SELECT COUNT(*), MAX(ts) FROM notes WHERE source='listings'").fetchone()
                if mark != self.learned:
                    self.radar.stories.stocks.learn({k: json.loads(d) for k, d in db.execute("SELECT key, data FROM notes WHERE source='listings'")})
                    self.learned = mark
            finally:
                db.close()
        except sqlite3.Error:
            pass


@web.middleware
async def hand_over(request, handler):
    """Turns what a page says into something finished: compressed, with a fingerprint, and with hints for the main program."""
    from .web import READY, SERVICE
    service = request.app[SERVICE]
    service.assistant.touched = max(service.assistant.touched, float(request.headers.get("X-Touched") or 0))
    try:
        response = await handler(request)
    except web.HTTPException:
        raise
    except (config.ConfigError, ValueError, llm.LLMError) as e:
        return web.json_response({"error": str(e.args[0] if e.args else e)}, status=400)
    except Exception:
        log.exception("%s failed", request.path)
        return web.json_response({"error": "Something went wrong. The System page shows the log."}, status=500)
    if response.status != 200 or request.path.startswith("/desk/"):
        return response
    body, mark = response.body, response.headers.get("ETag")
    if not mark:
        body, mark = await asyncio.to_thread(ready.pack, bytes(body)) if len(body) > 20000 else ready.pack(bytes(body))
    notes = {"at": time.time(), **request.get("notes", {}), "busy": request.app[READY].building is not None}
    headers = {"ETag": mark, "X-Desk": json.dumps(notes)}
    if request.headers.get("If-None-Match") == mark:
        return web.Response(status=304, headers=headers)
    return web.Response(body=body, content_type="application/json", headers={**headers, "Content-Encoding": "gzip"})


async def figure(request):
    """One of the small calculations that the language model part needs, on the picture that lies here already."""
    from .web import READY, SERVICE
    d, service = await request.json(), request.app[SERVICE]
    e = await request.app[READY].get(d["hours"], d["view"] if d["view"] in service.cfg["views"] else "", enough=900)
    return web.json_response({"result": await asyncio.to_thread(llm.FIGURES[d["name"]], service, e.keep, **d["args"])})


async def renew(request):
    """The settings were changed, or a story was corrected."""
    from .web import READY, SERVICE, SHARED
    service = request.app[SERVICE]
    if request.query.get("settings"):
        await asyncio.to_thread(service.reload)
    SHARED.clear()
    request.app[READY].clear()
    request.app[READY].wake.set()
    return web.json_response({"ok": True})


def tell(**what):
    """A line to the main program."""
    try:
        sys.stdout.write(json.dumps(what) + "\n")
        sys.stdout.flush()
    except OSError:
        pass


async def serve(path, address, windows):
    from . import web as pages
    service = Clerk(path)
    make = pages._make(service)

    def fresh(hours, view):
        service.learn()
        return make(hours, view)
    a = web.Application(middlewares=[hand_over], client_max_size=2**22)
    a[pages.SERVICE] = service
    a[pages.READY] = ready.Ready(fresh, lambda: service.assistant.touched, patient=True, tell=lambda what, key: tell(**{what: f"{key[0]}|{key[1]}"}))
    a.add_routes([*pages.shown(lambda handler: handler), web.post("/desk/figure", figure), web.post("/desk/renew", renew)])
    runner = web.AppRunner(a, access_log=None)
    await runner.setup()
    await web.UnixSite(runner, address).start()
    os.chmod(address, 0o600)
    tell(up=os.getpid())
    await a[pages.READY].run([w for w in windows if not w[1] or w[1] in service.cfg["views"]] or [(24, "")])


def main():
    from .keep import modest
    modest(3)
    os.umask(0o077)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()          # the main program ended, so there is nothing left to do
    asyncio.run(serve(sys.argv[1], sys.argv[2], [(int(h), v) for h, _, v in (w.partition("|") for w in sys.argv[3:])]))


# --- the side of Aheadline ----------------------------------------------------------------------------------

class Desk:
    def __init__(self, service):
        self.service, self.process, self.session, self.folder, self.up = service, None, None, None, asyncio.Event()
        self.failed, self.broken, self.building, self.began = 0, False, None, 0.0
        self.shelf = Shelf(self.ask, Path(service.cfg["database"]).parent / "pages.gz", lambda: service.assistant.touched)

    async def run(self):
        """Keeps the process running for as long as the program runs."""
        while not self.broken and not self.service.stopping:
            start = time.monotonic()
            try:
                await self._once()
            finally:
                await self.stop()
            if self.service.stopping:
                return
            self.failed = 1 if time.monotonic() - start > 600 else self.failed + 1
            if self.failed >= 4:
                self.broken = True
                log.error("the process that calculates the pages does not stay up, so the main program does it. The page will be slower")
                return
            log.warning("the process that calculates the pages ended, it starts again")
            await asyncio.sleep(2 * self.failed)

    async def _once(self):
        self.folder = tempfile.mkdtemp(prefix="aheadline-")
        address = os.path.join(self.folder, "desk")
        windows = dict.fromkeys(w for p in self.shelf.hot() if (w := self.shelf.sheets[p].answer.notes.get("window")))
        self.process = p = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "aheadline.desk", str(self.service.path), address, *[*windows][:3], stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=2**20,
            env={**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).parent.parent), os.environ.get("PYTHONPATH", "")])})
        self.session = aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=address, limit=24), auto_decompress=False, timeout=aiohttp.ClientTimeout(total=180))
        complaints = asyncio.create_task(self._listen(p.stderr))
        try:
            while line := await p.stdout.readline():
                what = json.loads(line)
                if "up" in what:
                    self.up.set()
                elif "begin" in what:
                    self.building, self.began = what["begin"], time.monotonic()
                elif "end" in what:
                    self.building = None
                    if self.began:
                        self.service.speed.made[what["end"]] = time.monotonic() - self.began, time.time()
                    asyncio.create_task(self.shelf.renew(what["end"]))
                    if time.time() - self.shelf.written > 900:
                        await asyncio.to_thread(self.shelf.save)
            await p.wait()
        finally:
            complaints.cancel()

    async def _listen(self, stream):
        while line := await stream.readline():
            text = line.decode("utf-8", "replace").rstrip()
            log.log(logging.ERROR if text.startswith("ERROR") else logging.WARNING, "pages: %s", text[:500])

    async def stop(self):
        self.up.clear()
        self.building = None
        session, self.session, process, self.process, folder, self.folder = self.session, None, self.process, None, self.folder, None
        if session:
            await session.close()
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        if folder:
            shutil.rmtree(folder, ignore_errors=True)

    async def _call(self, method, path, **kw):
        """One question. The process may just be starting again, so there is a second try."""
        for last in (False, True):
            await asyncio.wait_for(self.up.wait(), 90)
            try:
                async with self.session.request(method, "http://desk" + path, **kw) as r:
                    return r.status, r.headers, await r.read()
            except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError, AttributeError):
                if last:
                    raise
                await asyncio.sleep(1)

    async def ask(self, path, mark="", quiet=False):
        headers = {"X-Touched": str(self.service.assistant.touched), **({"If-None-Match": mark} if mark else {}), **({"X-Quiet": "1"} if quiet else {})}
        status, given, body = await self._call("GET", path, headers=headers)
        return Answer(status, given.get("Content-Type", "application/json").partition(";")[0], body, given.get("ETag", ""), json.loads(given.get("X-Desk") or "{}"))

    async def figure(self, name, hours, view, args):
        status, _, body = await self._call("POST", "/desk/figure", json={"name": name, "hours": hours, "view": view, "args": args})
        answer = json.loads(body)
        if status != 200:
            raise ValueError(answer.get("error", "the calculation failed"))
        return answer["result"]

    async def renew(self, settings=False):
        """Something was corrected, or the settings were changed."""
        self.shelf.wrong()
        try:
            await self._call("POST", "/desk/renew" + ("?settings=1" if settings else ""))
        except (aiohttp.ClientError, TimeoutError) as e:
            log.warning("the pages could not be told about the change: %s", type(e).__name__)


if __name__ == "__main__":
    main()
