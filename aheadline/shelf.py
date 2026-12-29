"""The shelf: finished pages, packed and ready to send.

Whoever opens a page gets what lies here at once, and the desk is asked whether there is something newer. If the newer one takes
longer than a moment, the page shows the old one and is told that it should ask again. After a restart the shelf is filled from the
disk, so every page that was open before is there immediately.
"""
import asyncio
import json
import logging
import re
import time
from collections import namedtuple
from pathlib import Path

from . import VERSION

FRESH = 15                              # seconds in which nobody needs to ask whether there is something newer
MOMENT, PATIENT = 0.25, 3.0             # how long a page waits for the newer one: normally, and after you corrected or changed something
KEPT, HOT = 3 * 86400, 3 * 3600         # how old a page may be to be shown after a restart, and how long it is renewed after somebody looked
MOST, SPACE = 90, 16_000_000            # pages and bytes: a Pi has little memory
PASSING = re.compile(r"/api/(?:story/|web\?.*center=[^&]|companies|supply/|energy/|whatif\?.*kind=|money\?t=)")      # not worth a place on the disk or a renewal in advance
log = logging.getLogger("web")
Answer = namedtuple("Answer", "status kind body mark notes")                 # what the desk says. body: compressed; notes: hints for the main program


class Sheet:
    __slots__ = ("answer", "at", "checked", "used", "old", "wrong")

    def __init__(self, answer, at, old=False):
        self.answer, self.at, self.old, self.wrong = answer, at, old, False
        self.checked = self.used = 0 if old else time.time()


class Shelf:
    def __init__(self, ask, file=None, touched=lambda: 0.0):
        """ask(path, mark, quiet) -> Answer; with status 304 if the page still is what mark says. quiet: nobody is looking at it right now.
        touched(): when the language model last wrote something."""
        self.touched = touched
        self.ask, self.file, self.sheets, self.jobs, self.version, self.written = ask, file and Path(file), {}, {}, 0, time.time()
        self._load()

    async def get(self, path, quiet=False):
        """(answer, when it was made, from before the restart?, is a newer one on its way?). quiet: the page only fetches it in advance."""
        s, now = self.sheets.get(path), time.time()
        if s:
            s.used = s.used if quiet else now
            if not s.wrong and now - s.checked < FRESH and s.checked >= self.touched():
                return s.answer, s.at, s.old, path in self.jobs
        job = self.jobs.get(path) or self._renew(path, quiet)
        if s:
            await asyncio.wait({job}, timeout=PATIENT if s.wrong else MOMENT)
            if not job.done() or job.exception() or job.result().status >= 500:
                return s.answer, s.at, s.old, True
        answer = await asyncio.shield(job)
        s = self.sheets.get(path)
        return (s.answer, s.at, s.old, False) if s and answer.status in (200, 304) else (answer, now, False, False)

    def _renew(self, path, quiet=False):
        job = self.jobs[path] = asyncio.create_task(self._fetch(path, quiet))
        job.add_done_callback(lambda t: (self.jobs.pop(path, None) if self.jobs.get(path) is t else None, t.cancelled() or t.exception()))
        return job

    async def _fetch(self, path, quiet=False):
        s, version = self.sheets.get(path), self.version
        answer = await self.ask(path, s.answer.mark if s and not s.wrong else "", quiet)
        now = time.time()
        if version != self.version:                 # something was changed in the meantime, so this answer may already be wrong
            return answer
        if answer.status == 304 and s:
            s.checked, s.old, s.at = now, False, answer.notes.get("at", now)
            s.answer = s.answer._replace(notes=answer.notes)
        elif answer.status == 200:
            new = Sheet(answer, answer.notes.get("at", now))
            new.used = s.used if s else now
            self.sheets[path] = new
            self._tidy()
        else:
            self.sheets.pop(path, None)
        return answer

    def _tidy(self):
        size = sum(len(s.answer.body) for s in self.sheets.values())
        for path in sorted(self.sheets, key=lambda p: self.sheets[p].used):
            if len(self.sheets) <= MOST and size <= SPACE:
                break
            size -= len(self.sheets.pop(path).answer.body)

    def hot(self, window=None):
        """The pages somebody looked at lately, the last one first. window: only those that were made from this one."""
        now = time.time()
        return [p for p, s in sorted(self.sheets.items(), key=lambda x: -x[1].used) if not PASSING.match(p) and now - s.used < HOT and (window is None or s.answer.notes.get("window") in (window, None))]

    async def renew(self, window=None):
        """The desk has made a new picture: fetch the pages that belong to it before somebody asks."""
        for path in self.hot(window):
            try:
                await asyncio.shield(self.jobs.get(path) or self._renew(path, True))
            except Exception as e:
                log.debug("%s was not renewed: %s", path, e)

    def wrong(self):
        """Something was corrected or set differently: what lies here is not only old but wrong."""
        self.version += 1
        self.jobs.clear()
        for s in self.sheets.values():
            s.wrong = True

    def recheck(self):
        """Something was written, for example an analysis: ask again next time."""
        for s in self.sheets.values():
            s.checked = 0

    # --- on the disk ---------------------------------------------------------------------------------------

    def _load(self):
        try:
            head, _, rest = self.file.read_bytes().partition(b"\n")
            head = json.loads(head)
            if head["version"] != VERSION:
                return
            at = 0
            for x in head["pages"]:
                body, at = rest[at:at + x["size"]], at + x["size"]
                if time.time() - x["at"] < KEPT and len(body) == x["size"]:
                    self.sheets[x["path"]] = s = Sheet(Answer(200, "application/json", body, x["mark"], x["notes"]), x["at"], True)
                    s.used = x["used"]
        except (OSError, AttributeError, ValueError, KeyError, TypeError):
            self.sheets = {}

    def save(self):
        """The pages as they are now, for the moment after the next start."""
        self.written = time.time()
        keep = [(p, s) for p, s in list(self.sheets.items()) if not PASSING.match(p) and not s.wrong and time.time() - s.used < KEPT]
        if not self.file or not keep:
            return
        head = {"version": VERSION, "pages": [{"path": p, "at": s.at, "used": s.used, "mark": s.answer.mark, "notes": s.answer.notes, "size": len(s.answer.body)} for p, s in keep]}
        part = self.file.with_suffix(".part")
        try:
            part.touch(0o600)
            part.write_bytes(json.dumps(head).encode() + b"\n" + b"".join(s.answer.body for _, s in keep))
            part.replace(self.file)
        except OSError as e:
            log.warning("the pages for the next start could not be saved: %s", e)
