"""A process of its own that reads what the sources send: feeds, large tables, filings.

Python calculates in one thread at a time. A file from GDELT keeps it busy for many seconds on a Pi, and two hundred feeds arrive
at once after a start. None of that may hold up the page, so it is read here, on another core. What goes back are plain lists.
If this process cannot run, the same functions run in a thread of the main program: slower, but nothing is missing.
"""
import asyncio
import json
import logging
import os
import sys
import time
import weakref
from importlib import import_module
from pathlib import Path

JOBS = {        # name: (module, function). The function gets the bytes and named options and returns something that JSON can carry
    "feed": ("aheadline.sources.rss", "digest"), "gdelt": ("aheadline.sources.gdelt", "digest"), "gdacs": ("aheadline.sources.gdacs", "digest"), "status": ("aheadline.sources.cloud_status", "digest"),
    "exploited": ("aheadline.sources.exploited", "digest"), "listings": ("aheadline.sources.listings", "digest"), "filings": ("aheadline.sources.filings", "digest"), "holdings": ("aheadline.sources.investors", "holdings"), "json": ("json", "loads"),
    "plants": ("aheadline.plants", "digest"), "spots": ("aheadline.sources.heat_spots", "digest"), "travel": ("aheadline.sources.travel_advice", "digest"), "imports": ("aheadline.sources.eu_imports", "digest"), "shops": ("aheadline.sources.shop_demand", "digest")}
PART = 150                  # so many entries go back in one piece, so that a large answer does not hold up the page either
PATIENCE = 300
log = logging.getLogger("aheadline")


def do(name, body, options):
    module, function = JOBS[name]
    return getattr(import_module(module), function)(body, **options)


# --- the process that reads --------------------------------------------------------------------------------

def main():
    from .keep import modest
    modest(10)
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr                         # a stray print must not spoil an answer
    while line := inp.readline():
        job = json.loads(line)
        body = inp.read(job["size"])
        try:
            found = do(job["do"], body, job["options"])
            if isinstance(found, list) and len(found) > PART:
                for n in range(0, len(found), PART):
                    out.write(json.dumps({"part": found[n:n + PART]}, ensure_ascii=False).encode() + b"\n")
                    out.flush()
                found = []
            answer = {"ok": found}
        except Exception as e:
            answer = {"error": f"{type(e).__name__}: {e}"[:300]}
        del body
        out.write(json.dumps(answer, ensure_ascii=False).encode() + b"\n")
        out.flush()


# --- the side of Aheadline ----------------------------------------------------------------------------------

class Hands:
    def __init__(self):
        self.process, self.lock, self.failed, self.done, self.busy = None, asyncio.Lock(), 0, 0, 0.0

    async def _start(self):
        self.process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "aheadline.hands", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=2**26,
            env={**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).parent.parent), os.environ.get("PYTHONPATH", "")])})

    async def ask(self, name, body, options):
        async with self.lock:                       # one after the other: that is what keeps a small computer usable
            start = time.monotonic()
            if self.process is None or self.process.returncode is not None:
                await self._start()
            try:
                self.process.stdin.write(json.dumps({"do": name, "options": options, "size": len(body)}).encode() + b"\n")
                self.process.stdin.write(body)
                await self.process.stdin.drain()
                parts = []
                while True:
                    line = await asyncio.wait_for(self.process.stdout.readline(), PATIENCE)
                    if not line:
                        raise OSError("the process ended")
                    answer = json.loads(line)
                    if "part" not in answer:
                        break
                    parts += answer["part"]
            except BaseException:
                await self.stop()                   # also when Aheadline stops in the middle: half an answer would spoil the next one
                raise
            self.done, self.busy = self.done + 1, self.busy + time.monotonic() - start
        if "error" in answer:
            raise ValueError(answer["error"])
        return parts or answer["ok"]

    async def stop(self):
        process, self.process = self.process, None
        if process and process.returncode is None:
            process.kill()
            await process.wait()


hands = None                                        # set by the running program; tests and single commands do without
_turns = weakref.WeakKeyDictionary()                # event loop: semaphore, for the way without a process


async def turn(name, body, **options):
    """The result of one job from the list above."""
    if hands and hands.failed < 5:
        try:
            found = await hands.ask(name, body, options)
            hands.failed = 0
            return found
        except (OSError, TimeoutError) as e:
            hands.failed += 1
            log.warning("the process that reads the sources stopped (%s), the main program does it this time", e or type(e).__name__)
    loop = asyncio.get_running_loop()
    if loop not in _turns:
        _turns[loop] = asyncio.Semaphore(1)
    async with _turns[loop]:
        return json.loads(await asyncio.to_thread(lambda: json.dumps(do(name, body, options), ensure_ascii=False)))        # as if it had come from the process


if __name__ == "__main__":
    main()
