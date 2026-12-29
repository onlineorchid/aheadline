"""Understands what headlines mean, in 100 languages, with a small transformer on your own computer. Optional.

The model (multilingual-e5-small, MIT licence) turns a sentence into 384 numbers; sentences that say the same lie close together,
whatever the language. Measured on published test sets before it was allowed in: across languages, comparing words finds the right
headline 3 to 87 times in 100, this model 76 to 100 times. But closeness alone is no proof: it also calls two different strikes alike.
So a foreign headline only joins a story if it is clearly closer to it than to any other. Then 99 in 100 are right, also in
languages that were not used for setting it up.

It never decides what is important, and nothing leaves your computer. It works in a process of its own that starts every ten
minutes, does its work and gives the memory back. Without it everything else works the same.
"""
import array
import asyncio
import base64
import hashlib
import json
import logging
import math
import os
import re
import shutil
import sqlite3
import sys
import time
import unicodedata
from collections import deque
from importlib.util import find_spec
from pathlib import Path

import aiohttp

log = logging.getLogger("meaning")
HUB = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
FILES = {       # name here: (address, size, SHA-256 as published by the model hub). Anything else is refused
    "model.onnx": ("onnx/model_quantized.onnx", 118308185, "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
    "tokenizer.json": ("tokenizer.json", 17082730, "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39")}
EVERY, FULL, MOST = 600, 250, 60000         # seconds between two rounds, waiting headlines that start one earlier, vectors kept
SPAN = 36 * 3600                            # a foreign headline belongs to a story that is not older than this
SURE = 0.8                                  # how sure a match must be
NUMBER, NAME = re.compile(r"\d+(?:[.,]\d+)*"), re.compile(r"\b[A-Z][\w-]{2,}")


def available():
    return bool(find_spec("onnxruntime") and find_spec("numpy"))


# --- the process that thinks ------------------------------------------------------------------------------

class Pieces:
    """Cuts text into the pieces the model knows (Unigram, as SentencePiece does it), with a tenth of the memory of the usual library."""

    def __init__(self, folder):
        words = (folder / "pieces.txt").read_text(encoding="utf-8").split("\n")
        self.at, self.score = {p: n for n, p in enumerate(words)}, array.array("f")
        self.score.frombytes((folder / "scores.f32").read_bytes())
        self.longest, self.bad = max(map(len, words)), min(self.score) - 10

    @staticmethod
    def convert(folder):
        vocabulary = json.loads((folder / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
        if any("\n" in p for p, _ in vocabulary):
            raise ValueError("unexpected word list")
        (folder / "pieces.txt").write_text("\n".join(p for p, _ in vocabulary), encoding="utf-8")
        (folder / "scores.f32").write_bytes(array.array("f", [x for _, x in vocabulary]).tobytes())
        (folder / "tokenizer.json").unlink()

    def __call__(self, text, limit=62):
        text = "～".join(unicodedata.normalize("NFKC", part) for part in text[:600].split("～"))
        text = "".join(" " if c.isspace() or c in "\u200b\u200d\u200e\u200f\ufeff" else c for c in text if c.isspace() or unicodedata.category(c) != "Cc")
        text = "▁" + "▁".join(text.split())
        n, at, score = len(text), self.at, self.score
        best, back = [0.0] + [-1e9] * n, [None] * (n + 1)
        for i in range(n):
            so_far = best[i]
            for k in range(i + 1, min(n, i + self.longest) + 1):
                p = at.get(text[i:k])
                if p is not None and so_far + score[p] > best[k]:
                    best[k], back[k] = so_far + score[p], (i, p)
            if so_far + self.bad > best[i + 1]:
                best[i + 1], back[i + 1] = so_far + self.bad, (i, 3)
        out, k = [], n
        while k:
            k, p = back[k]
            if not (p == 3 and out and out[-1] == 3):
                out.append(p)
        return [0, *out[::-1][:limit], 2]


class Mind:
    def __init__(self, folder):
        import numpy as np
        import onnxruntime as ort
        self.np, self.cut = np, Pieces(folder)
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.inter_op_num_threads, o.enable_cpu_mem_arena, o.log_severity_level = 2, 1, False, 3
        self.model = ort.InferenceSession(str(folder / "model.onnx"), o, providers=["CPUExecutionProvider"])
        self.wants = {i.name for i in self.model.get_inputs()}
        # All sentences lie in one corner of the space. Without this middle, everything looks alike.
        self.middle = np.frombuffer(base64.b64decode((Path(__file__).parent / "data/meaning.b64").read_text()), dtype=np.float32)
        self.db = sqlite3.connect(folder / "vectors.db")
        self.db.executescript("PRAGMA journal_mode=WAL; CREATE TABLE IF NOT EXISTS v(story INTEGER PRIMARY KEY, ts REAL, reach REAL, mark TEXT, v BLOB); CREATE TABLE IF NOT EXISTS c(title TEXT PRIMARY KEY, v BLOB);")
        self._load()

    def _load(self):
        rows = self.db.execute("SELECT story, ts, v FROM v ORDER BY story").fetchall()
        np = self.np
        self.ids, self.ts = np.array([r[0] for r in rows], np.int64), np.array([r[1] for r in rows], np.float64)
        self.all = np.frombuffer(b"".join(r[2] for r in rows), np.int8).reshape(len(rows), 384)

    def vectors(self, texts):
        np, out = self.np, []
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))          # alike lengths together: less padding, less work
        for at in range(0, len(order), 8):
            cut = [self.cut("query: " + texts[i]) for i in order[at:at + 8]]
            wide = max(map(len, cut))
            ids, mask = np.ones((len(cut), wide), np.int64), np.zeros((len(cut), wide), np.int64)
            for n, c in enumerate(cut):
                ids[n, :len(c)], mask[n, :len(c)] = c, 1
            feed = {"input_ids": ids, "attention_mask": mask} | ({"token_type_ids": np.zeros_like(ids)} if "token_type_ids" in self.wants else {})
            h = self.model.run(None, feed)[0]
            v = (h * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
            v = v / np.linalg.norm(v, axis=1, keepdims=True) - self.middle
            out.append(np.round(v / np.linalg.norm(v, axis=1, keepdims=True) * 127).astype(np.int8))
        done = np.zeros((len(texts), 384), np.int8)
        if out:
            done[order] = np.concatenate(out)
        return done

    def close(self, v, rows):
        """How close in meaning, -1 to 1."""
        return rows.astype(self.np.int32) @ v.astype(self.np.int32) / 16129.0

    def sync(self, rows, gone):
        known = dict(self.db.execute("SELECT story, mark FROM v"))
        fresh = [r for r in rows if known.get(r[0]) != (mark := hashlib.sha1(r[3].encode()).hexdigest()[:12]) and not r.append(mark)]
        for at in range(0, len(fresh), 64):
            part = fresh[at:at + 64]
            self.db.executemany("INSERT OR REPLACE INTO v VALUES(?,?,?,?,?)", [(r[0], r[1], r[2], r[4], v.tobytes()) for r, v in zip(part, self.vectors([r[3] for r in part]))])
            self.db.commit()
        self.db.executemany("UPDATE v SET ts=?, reach=? WHERE story=?", [(r[1], r[2], r[0]) for r in rows])
        self.db.executemany("DELETE FROM v WHERE story=?", [(i,) for i in gone])
        if (many := self.db.execute("SELECT COUNT(*) FROM v").fetchone()[0]) > MOST:       # what few reported goes first
            self.db.execute("DELETE FROM v WHERE story IN (SELECT story FROM v WHERE ts<? ORDER BY reach, ts LIMIT ?)", (time.time() - 7 * 86400, many - MOST))
        self.db.commit()
        self._load()
        return len(fresh)

    def match(self, rows, titles):
        """[[story or None, how sure], ...] for foreign headlines [[text, ts], ...]."""
        np, out = self.np, []
        for (text, ts), v in zip(rows, self.vectors([r[0] for r in rows])):
            near = np.flatnonzero(np.abs(self.ts - ts) < SPAN)
            if not len(near):
                out.append([None, 0])
                continue
            sims = self.close(v, self.all[near])
            top = int(sims.argmax())
            other = self.close(self.all[near[top]], self.all[near]) < 0.62       # reports about the same thing are no rivals
            second = float(sims[other].max()) if other.any() else 0.0
            story = int(self.ids[near[top]])
            sure = certain(float(sims[top]), float(sims[top]) - second, text, titles.get(str(story), ""))
            out.append([story if sure >= SURE else None, round(sure, 2)])
        return out

    def kin(self, ids, cases, most=12):
        """For each story: earlier stories that mean nearly the same, and the cases from the list of the past."""
        have = dict(self.db.execute("SELECT title, v FROM c"))
        new = [c for c in cases if c not in have]
        if new:
            self.db.executemany("INSERT OR REPLACE INTO c VALUES(?,?)", [(c, v.tobytes()) for c, v in zip(new, self.vectors(new))])
            self.db.commit()
            have = dict(self.db.execute("SELECT title, v FROM c"))
        np, out = self.np, {}
        past = np.frombuffer(b"".join(have[c] for c in cases), np.int8).reshape(len(cases), 384) if cases else np.zeros((0, 384), np.int8)
        where = {int(i): n for n, i in enumerate(self.ids)}
        for i in ids:
            if i not in where:
                continue
            v, ts = self.all[where[i]], self.ts[where[i]]
            sims = self.close(v, self.all)
            old = np.flatnonzero((self.ts < ts - 3 * 86400) & (sims >= 0.5))
            best = old[np.argsort(-sims[old])][:most]
            out[i] = {"old": [[int(self.ids[n]), round(float(sims[n]), 2)] for n in best], "cases": {str(n): round(float(x), 2) for n, x in enumerate(self.close(v, past)) if x >= 0.35}}
        return out

    def search(self, text, most=80):
        np = self.np
        if not len(self.ids):
            return []
        sims = self.close(self.vectors([text])[0], self.all)
        best = np.argsort(-sims)[:most]
        return [[int(self.ids[n]), round(float(sims[n]), 2)] for n in best if sims[n] >= max(0.28, sims[best[0]] - 0.22)]


def numbers(text):
    return {x.replace(",", ".").rstrip(".") for x in NUMBER.findall(unicodedata.normalize("NFKC", text)) if x not in ("1", "2")}


def certain(top, lead, foreign, title):
    """How sure a match is. The weights were learned from 1,048 translated headlines among 1,632 others, and tested on languages left out."""
    a, b = numbers(foreign), numbers(title)
    same = len(a & b) - 0.7 * bool(a and b and not a & b)
    names = min(3, len({x.lower()[:6] for x in NAME.findall(foreign)} & {x.lower()[:6] for x in NAME.findall(title)}))
    return 1 / (1 + math.exp(2.95 - 1.71 * top - 13.28 * lead - 1.36 * same - 0.77 * names)) if top >= 0.42 else 0.0


def main(folder):
    os.nice(15)
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    mind = None
    for line in sys.stdin:
        job = json.loads(line)
        try:
            mind = mind or Mind(Path(folder))
            op, reply = job.pop("op"), {}
            reply = {"sync": mind.sync, "match": mind.match, "kin": mind.kin, "search": mind.search}[op](**job)
            answer = {"ok": reply}
        except Exception as e:
            answer = {"error": f"{type(e).__name__}: {e}"}
        answers.write(json.dumps(answer) + "\n")
        answers.flush()


# --- the side of Aheadline --------------------------------------------------------------------------------------

class Meaning:
    def __init__(self, database):
        self.database, self.folder = str(database), Path(database).parent / "meaning"
        self.wanted, self.process, self.lock, self.used = False, None, asyncio.Lock(), 0.0
        self.queue, self.wake = deque(maxlen=3000), asyncio.Event()
        self.stats = {"rounds": 0, "asked": 0, "joined": 0, "stories": 0, "seconds": 0.0, "last": None, "error": ""}
        self.progress = None

    def installed(self):
        return (self.folder / "model.onnx").exists() and (self.folder / "pieces.txt").exists()

    def on(self):
        return self.wanted and self.installed() and available()

    def put(self, source, item):
        self.queue.append((source, item))
        if len(self.queue) >= FULL:
            self.wake.set()

    async def _ask(self, op, timeout=600, **job):
        async with self.lock:
            if self.process is None or self.process.returncode is not None:
                self.process = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "aheadline.meaning", str(self.folder), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=2**24,
                    env={**os.environ, "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join([str(Path(__file__).parent.parent), os.environ.get("PYTHONPATH", "")])})
            try:
                self.process.stdin.write((json.dumps({"op": op, **job}, ensure_ascii=False) + "\n").encode())
                await self.process.stdin.drain()
                line = await asyncio.wait_for(self.process.stdout.readline(), timeout)
            except (TimeoutError, OSError, ValueError) as e:
                await self.stop()
                raise RuntimeError(f"no answer ({type(e).__name__})") from None
            except asyncio.CancelledError:
                await self.stop()
                raise
            self.used = time.monotonic()
            if not line:
                await self.stop()
                raise RuntimeError("the process ended, probably because memory ran out")
            answer = json.loads(line)
            if "error" in answer:
                raise RuntimeError(answer["error"][:200])
            return answer["ok"]

    async def stop(self):
        process, self.process = self.process, None
        if process and process.returncode is None:
            process.kill()
            await process.wait()

    def _stories(self, since):
        db = sqlite3.connect(f"file:{self.database}?mode=ro", uri=True, timeout=30)
        try:
            rows = db.execute("SELECT id, last, reach, json_extract(data, '$.title') FROM stories WHERE last>=? AND reach>=2 ORDER BY last DESC LIMIT 4000", (since,)).fetchall()
            return [[i, last, reach, title] for i, last, reach, title in rows if title]
        finally:
            db.close()

    def _keep(self, found, now):
        db = sqlite3.connect(self.database, timeout=30)
        try:
            with db:
                db.executemany("INSERT OR REPLACE INTO kin VALUES(?,?,?)", [(int(i), now, json.dumps(x)) for i, x in found.items()])
                db.execute("DELETE FROM kin WHERE ts<?", (now - 30 * 86400,))
        finally:
            db.close()

    async def round(self, adopt, too_old, folder=""):
        """One round: learn the new headlines, find the stories of the foreign ones, look for similar cases in the past."""
        from . import cases
        start = time.time()
        rows = await asyncio.to_thread(self._stories, start - (3 * 86400 if self.stats["rounds"] else 14 * 86400))
        if not rows:
            return
        new = await self._ask("sync", rows=[list(r) for r in rows], gone=[])
        titles, waiting = {str(r[0]): r[3] for r in rows}, []
        while self.queue:
            waiting.append(self.queue.popleft())
        waiting = [(s, i) for s, i in waiting if not too_old(s, i)][-1500:]
        joined = 0
        for at in range(0, len(waiting), 100):
            part = waiting[at:at + 100]
            found = await self._ask("match", rows=[[i.title or i.text[:300], i.ts or start] for _, i in part], titles=titles)
            for (source, item), (story, _) in zip(part, found):
                if story:
                    adopt(source, item, story)
                    joined += 1
        top = [r[0] for r in sorted(rows, key=lambda r: -r[2]) if r[1] > start - 86400][:150]
        await asyncio.to_thread(self._keep, await self._ask("kin", ids=top, cases=[c["title"] for c in cases.known(folder)]), start)
        s = self.stats
        s.update(rounds=s["rounds"] + 1, asked=s["asked"] + len(waiting), joined=s["joined"] + joined, stories=s["stories"] + new, seconds=round(time.time() - start, 1), last=start, error="")

    async def run(self, adopt, too_old, busy=lambda: False):
        """Every ten minutes, as long as the radar runs. busy(): the translation has a model in memory right now."""
        folder = str(self.folder.parent)
        await asyncio.sleep(90)
        while True:
            if self.on():
                for _ in range(20):                 # two models at once are too much for a small Pi
                    if not busy():
                        break
                    await asyncio.sleep(15)
                try:
                    await self.round(adopt, too_old, folder)
                except (RuntimeError, sqlite3.Error, OSError) as e:
                    if self.stats["error"] != str(e):
                        log.warning("%s", e)
                    self.stats["error"] = str(e)[:200]
                finally:
                    await self.stop()
            self.wake.clear()
            await asyncio.sleep(EVERY / 3)
            try:
                await asyncio.wait_for(self.wake.wait(), EVERY * 2 / 3)
            except TimeoutError:
                pass

    async def search(self, text):
        """Stories that mean this, in whatever words. Starts the model if it is asleep, which takes a few seconds."""
        found = await self._ask("search", 60, text=text[:300])
        asyncio.get_running_loop().call_later(100, self._rest)
        return found

    def _rest(self):
        if self.process and time.monotonic() - self.used > 90 and not self.lock.locked():
            asyncio.ensure_future(self.stop())

    async def install(self, hub=HUB, files=None):
        """Loads the model once, about 135 MB, and refuses anything that is not exactly the published file."""
        if not available():
            raise ValueError("the packages for it are not installed. On the Pi: .venv/bin/python -m pip install -r requirements-meaning.txt")
        if shutil.disk_usage(self.folder.parent).free < 1.5e9:
            raise ValueError("less than 1.5 GB free on the disk")
        new, files = self.folder.with_suffix(".new"), files or FILES
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(parents=True)
        total, done = sum(size for _, size, _ in files.values()), 0
        try:
            self.progress = 0.0
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5400, sock_read=120)) as session:
                for name, (path, size, mark) in files.items():
                    have = hashlib.sha256()
                    async with session.get(hub + path) as r:
                        r.raise_for_status()
                        with open(new / name, "wb") as f:
                            got = 0
                            async for part in r.content.iter_chunked(2**18):
                                got += len(part)
                                if got > size:
                                    raise ValueError(f"{name} is larger than published")
                                have.update(part)
                                f.write(part)
                                done += len(part)
                                self.progress = done / total
                    if got != size or have.hexdigest() != mark:
                        raise ValueError(f"{name} is not the published file, so it was thrown away")
            await asyncio.to_thread(Pieces.convert, new)
            await self.stop()
            shutil.rmtree(self.folder, ignore_errors=True)
            new.rename(self.folder)
            await self._ask("search", 180, text="test")            # better to fail here than silently later
            log.info("installed the model for the meaning of headlines")
        except RuntimeError as e:
            shutil.rmtree(self.folder, ignore_errors=True)
            raise ValueError(f"the model does not work here: {e}") from None
        finally:
            self.progress = None
            shutil.rmtree(new, ignore_errors=True)
            await self.stop()

    def remove(self):
        shutil.rmtree(self.folder, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
