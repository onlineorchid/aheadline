"""Keeps the program alive and its data whole: jobs that start again after an error, a sign of life for the system,
a limit for downloads, and a database that is checked after a power cut and copied once a week."""
import asyncio
import json
import logging
import os
import shutil
import socket
import sqlite3
import time
from pathlib import Path

import aiohttp

MOST = 60_000_000           # bytes one answer may have, unpacked. A Pi has little memory, and nobody we read needs more
log = logging.getLogger("aheadline")


class TooMuch(aiohttp.ClientPayloadError):
    pass


async def read(r, most=MOST):
    """The whole answer, but never more than we can carry. Counted after unpacking, so a tiny file that swells up stops too."""
    if (r.content_length or 0) > most:
        raise TooMuch(f"the answer is too large ({r.content_length // 10**6} MB)")
    parts, size = [], 0
    async for part in r.content.iter_chunked(2**17):
        size += len(part)
        if size > most:
            raise TooMuch(f"the answer is too large (more than {most // 10**6} MB)")
        parts.append(part)
    return b"".join(parts)


def modest(nice):
    """For helper processes: whoever waits in front of the screen goes first, and if memory runs out, a helper ends and not the main program."""
    try:
        os.nice(nice)
        Path("/proc/self/oom_score_adj").write_text(str(min(1000, int(Path("/proc/self/oom_score_adj").read_text()) + 300)))
    except (OSError, ValueError):
        pass


async def forever(name, job, first=10, longest=900):
    """Runs a job that should never end. If it fails, the log tells why, and it starts again."""
    wait = first
    while True:
        start = time.monotonic()
        try:
            return await job()
        except Exception:
            if time.monotonic() - start > 3600:
                wait = first
            log.exception("%s stopped, it starts again in %s s", name, wait)
        await asyncio.sleep(wait)
        wait = min(wait * 3, longest)


def tell(text):
    """A word to systemd, if it started us and wants to know."""
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect("\0" + address[1:] if address[0] == "@" else address)
            s.sendall(text.encode())
        return True
    except OSError:
        return False


class Pulse:
    """Says "alive" to systemd as long as the main job really moves. If it hangs, the silence makes systemd start us again."""

    def __init__(self, patience=1200):
        self.last, self.patience = time.monotonic(), patience

    def beat(self):
        self.last = time.monotonic()

    async def run(self):
        while True:
            if time.monotonic() - self.last < self.patience:
                tell("WATCHDOG=1")
            else:
                log.error("nothing was saved for %s minutes, so the system will start the program again", self.patience // 60)
            await asyncio.sleep(30)


# --- database ----------------------------------------------------------------------------------------

def _copy(database):
    return Path(database).parent / "backup" / Path(database).name


def healthy(database):
    try:
        db = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=30)
        db.set_progress_handler(lambda: tell("WATCHDOG=1") and 0, 2_000_000)      # a large file on a slow card takes minutes, and that is no reason to stop us
        try:
            return db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
        finally:
            db.close()
    except sqlite3.OperationalError as e:
        return "malformed" not in str(e) and "not a database" not in str(e)     # locked or read-only is no damage
    except sqlite3.DatabaseError:
        return False


def inspect(database):
    """At the start: if the last run did not end properly, see whether the database survived. Returns what happened, or ''."""
    path = Path(database)
    mark = path.parent / "running"
    crashed, there = mark.exists(), path.exists() and path.stat().st_size > 0
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(str(int(time.time())))
    if not there or not crashed:
        return ""
    log.info("the last run did not end properly, checking the database (%s MB)", path.stat().st_size // 10**6)
    if healthy(path):
        return ""
    stamp, old = time.strftime("%Y%m%d-%H%M"), _copy(path)
    for end in ("", "-wal", "-shm"):                # nothing is thrown away: the broken file may still be of use
        f = path.with_name(path.name + end)
        if f.exists():
            f.rename(path.with_name(f"{path.name}.broken-{stamp}{end}"))
    if old.exists() and healthy(old):
        shutil.copy2(old, path)
        return f"The database was damaged, probably by a power cut. The copy of {time.strftime('%d.%m.%Y', time.localtime(old.stat().st_mtime))} is in use now. The damaged file is kept as {path.name}.broken-{stamp}."
    return f"The database was damaged, probably by a power cut, and there is no copy yet. It starts again empty. The damaged file is kept as {path.name}.broken-{stamp}."


def done(database):
    (Path(database).parent / "running").unlink(missing_ok=True)


def backup(database, config=None, every=7 * 86400):
    """A whole copy of the database and your settings, at most once a week, if there is room for it. Returns its size, or 0."""
    path, copy = Path(database), _copy(database)
    if copy.exists() and time.time() - copy.stat().st_mtime < every:
        return 0
    size = path.stat().st_size
    if shutil.disk_usage(path.parent).free < 2.5 * size + 2e9:
        log.info("no weekly copy of the database: too little free space")
        return 0
    copy.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = copy.with_suffix(".new")
    new.unlink(missing_ok=True)
    a, b = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=60), sqlite3.connect(new)
    try:
        a.backup(b, pages=2000, sleep=0.05)         # in small steps, so that the program can go on writing
        b.execute("PRAGMA journal_mode=DELETE")
    finally:
        a.close()
        b.close()
    if not healthy(new):
        new.unlink(missing_ok=True)
        raise sqlite3.DatabaseError("the weekly copy of the database is not readable")
    os.replace(new, copy)
    if config and Path(config).exists():
        shutil.copy2(config, copy.parent / "config.yaml")
    return copy.stat().st_size


def state(database):
    """For the System page."""
    copy = _copy(database)
    broken = sorted(p.name for p in Path(database).parent.glob("*.broken-*") if not p.name.endswith(("-wal", "-shm")))
    try:
        note = json.loads((Path(database).parent / "repaired.json").read_text())
    except (OSError, json.JSONDecodeError):
        note = None
    return {"copy": copy.stat().st_mtime if copy.exists() else None, "size": copy.stat().st_size if copy.exists() else 0, "broken": broken, "note": note}
