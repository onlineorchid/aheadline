"""Translates foreign headlines into English on your own computer, with the open models of Argos Translate.

The models run in a process of their own: at low priority, one language at a time, and gone from memory
when there is nothing to do. Nothing is sent anywhere; only the model files are downloaded once.
"""
import asyncio
import json
import logging
import os
import re
import shutil
import sys
import time
import zipfile
from collections import defaultdict, deque
from importlib.util import find_spec
from pathlib import Path

import aiohttp

log = logging.getLogger("translate")
INDEX = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"
LANGUAGES = {"zh": "Chinese", "ar": "Arabic", "es": "Spanish", "ru": "Russian", "uk": "Ukrainian", "tr": "Turkish", "fr": "French", "it": "Italian",
             "pt": "Portuguese", "ja": "Japanese", "ko": "Korean", "vi": "Vietnamese", "bn": "Bengali", "id": "Indonesian", "hi": "Hindi", "fa": "Persian",
             "pl": "Polish", "nl": "Dutch", "de": "German"}
KNOWN = {"en", "de"}            # the program understands these without help
THREE = {"zho": "zh", "ara": "ar", "spa": "es", "rus": "ru", "ukr": "uk", "tur": "tr", "fra": "fr", "ita": "it", "por": "pt", "jpn": "ja", "kor": "ko",
         "vie": "vi", "ben": "bn", "ind": "id", "hin": "hi", "fas": "fa", "pol": "pl", "nld": "nl", "deu": "de"}
IDLE = 180                      # seconds until the process ends and gives back its memory
SCRIPTS = (("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7af]"), ("zh", r"[\u4e00-\u9fff]"), ("bn", r"[\u0980-\u09ff]"), ("hi", r"[\u0900-\u097f]"),
           ("fa", r"[پچژگ]"), ("ar", r"[\u0600-\u06ff]"), ("uk", r"[іїєґІЇЄҐ]"), ("ru", r"[\u0400-\u04ff]"))


def guess(text):
    """The language, if the script gives it away."""
    letters = sum(c.isalpha() for c in text) or 1
    for code, pattern in SCRIPTS:
        n = len(re.findall(pattern, text))
        if n >= (1 if code in ("ja", "fa", "uk") else 0.3 * letters):
            return code
    return ""


def available():
    return bool(find_spec("ctranslate2") and find_spec("sentencepiece"))


# --- the process that translates --------------------------------------------------------------------

class Model:
    def __init__(self, folder):
        import ctranslate2
        self.prefix = json.loads((folder / "metadata.json").read_text(encoding="utf-8")).get("target_prefix", "")
        self.engine = ctranslate2.Translator(str(folder / "model"), device="cpu", compute_type="int8", inter_threads=1, intra_threads=2)
        if (folder / "sentencepiece.model").exists():
            import sentencepiece
            pieces = sentencepiece.SentencePieceProcessor(model_file=str(folder / "sentencepiece.model"))
            self.encode = lambda text: pieces.encode(text, out_type=str)
            self.decode = lambda tokens: pieces.decode_pieces(tokens).replace("▁", " ").replace("_", " ")
        else:                                       # older models split words in another way
            from sacremoses import MosesDetokenizer, MosesPunctNormalizer, MosesTokenizer
            from subword_nmt.apply_bpe import BPE
            code = folder.name
            split, join, plain = MosesTokenizer(code), MosesDetokenizer("en"), MosesPunctNormalizer(code)
            with open(folder / "bpe.model", encoding="utf-8") as f:
                bpe = BPE(f)
            self.encode = lambda text: bpe.segment_tokens(split.tokenize(plain.normalize(text), escape=False))
            self.decode = lambda tokens: join.detokenize(" ".join(tokens).replace("@@ ", "").replace("@@", "").split())

    def run(self, texts):
        tokens = [self.encode(t)[:200] for t in texts]
        out = self.engine.translate_batch(tokens, target_prefix=[[self.prefix]] * len(tokens) if self.prefix else None, beam_size=2, replace_unknowns=True,
                                          max_batch_size=512, batch_type="tokens", max_decoding_length=120, length_penalty=0.2)
        done = []
        for r in out:
            found = r.hypotheses[0]
            done.append(" ".join(self.decode(found[1:] if self.prefix and found[:1] == [self.prefix] else found).split()))
        return done


def main(folder):
    """Reads one JSON object per line, answers with one per line."""
    os.nice(15)
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")       # libraries may print to the normal output
    os.dup2(2, 1)
    code, model = None, None
    for line in sys.stdin:
        job = json.loads(line)
        try:
            if job["lang"] != code:
                model, code = None, None                        # only one in memory
                model, code = Model(Path(folder) / job["lang"]), job["lang"]
            reply = {"texts": model.run(job["texts"])}
        except Exception as e:
            reply = {"error": f"{type(e).__name__}: {e}"}
        answers.write(json.dumps(reply, ensure_ascii=False) + "\n")
        answers.flush()


# --- the side of Aheadline --------------------------------------------------------------------------

class Translator:
    def __init__(self, database):
        self.folder = Path(database).parent / "translate"
        self.wanted: set[str] = set()               # languages switched on in the settings
        self.queue: dict[str, deque] = defaultdict(deque)
        self.process, self.lock, self.used = None, asyncio.Lock(), 0.0
        self.stats = defaultdict(lambda: {"n": 0, "seconds": 0.0, "skipped": 0, "error": ""})
        self.progress: dict[str, float] = {}

    def installed(self):
        return {p.name for p in self.folder.glob("*") if (p / "metadata.json").exists()}

    def waiting(self, lang):
        """Why headlines in this language cannot be used yet, or '' if all is well."""
        name = LANGUAGES.get(lang, lang)
        if lang in KNOWN and lang not in self.wanted:
            return ""
        if not available():
            return "Waits for translation, but the packages for it are not installed. Settings, Translation says how"
        if lang not in self.installed():
            return f"Waits for the {name} translation package. Install it under Settings, Translation"
        if lang not in self.wanted:
            return f"Translation of {name} is switched off"
        return f"Translation problem: {self.stats[lang]['error']}" if self.stats[lang]["error"] else ""

    def wants(self, lang):
        return lang in self.wanted and lang in self.installed() and available()

    def put(self, source, item, patient=False):
        """patient: huge sources wait behind the feeds, and the oldest are dropped if it gets too much."""
        q = self.queue[item.meta["lang"]]
        if patient and len(q) > 600 or len(q) > 3000:
            self.stats[item.meta["lang"]]["skipped"] += 1
            return
        (q.append if patient else q.appendleft)((source, item))

    async def _ask(self, lang, texts, timeout=300):
        async with self.lock:
            if self.process is None or self.process.returncode is not None:
                self.process = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "aheadline.translate", str(self.folder), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, limit=2**22, env={**os.environ, "OMP_NUM_THREADS": "2", "PYTHONPATH": os.pathsep.join(
                        [str(Path(__file__).parent.parent), os.environ.get("PYTHONPATH", "")])})
            self.used = time.monotonic()
            try:
                self.process.stdin.write((json.dumps({"lang": lang, "texts": texts}, ensure_ascii=False) + "\n").encode())
                await self.process.stdin.drain()
                line = await asyncio.wait_for(self.process.stdout.readline(), timeout)
            except (TimeoutError, OSError, ValueError) as e:
                await self.stop()
                raise RuntimeError(f"no answer ({type(e).__name__})") from None
            except asyncio.CancelledError:          # half an answer would confuse the next question
                await self.stop()
                raise
            self.used = time.monotonic()
            if not line:
                await self.stop()
                raise RuntimeError("the process ended, probably because memory ran out")
            answer = json.loads(line)
            if "error" in answer:
                raise RuntimeError(answer["error"][:200])
            return answer["texts"]

    async def stop(self):
        process, self.process = self.process, None
        if process and process.returncode is None:
            process.kill()
            await process.wait()

    async def run(self, deliver, known, too_old):
        """Works off the queue for as long as the radar runs."""
        while True:
            lang = max((k for k, q in self.queue.items() if q and self.wants(k)), key=lambda k: len(self.queue[k]), default=None)
            if not lang:
                if self.process and time.monotonic() - self.used > IDLE and not self.lock.locked():
                    await self.stop()
                await asyncio.sleep(3)
                continue
            q, batch = self.queue[lang], []
            while q and len(batch) < 48:
                batch.append(q.popleft())
            batch = [(s, i) for s, i in batch if not too_old(s, i)]
            have = await asyncio.to_thread(known, [(s, i.key) for s, i in batch])       # after a restart, feeds repeat what we had
            batch = [(s, i) for s, i in batch if (s, i.key) not in have]
            if not batch:
                continue
            stats, start = self.stats[lang], time.monotonic()
            try:
                texts = await self._ask(lang, [i.title or i.text[:300] for _, i in batch])
            except RuntimeError as e:
                if stats["error"] != str(e):
                    log.warning("%s: %s", LANGUAGES.get(lang, lang), e)
                stats["error"] = str(e)
                await asyncio.sleep(120)
                continue
            stats["error"] = ""
            stats["n"] += len(batch)
            stats["seconds"] += time.monotonic() - start
            for (source, item), text in zip(batch, texts):
                if len(text) >= 8:
                    item.meta["original"] = item.title or item.text[:300]
                    item.title = item.text = text
                    deliver(source, item)

    # packages

    async def catalogue(self):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session, session.get(INDEX) as r:
            r.raise_for_status()
            return {p["from_code"]: p for p in await r.json(content_type=None) if p.get("to_code") == "en" and p.get("from_code") in LANGUAGES}

    async def install(self, lang):
        if lang not in LANGUAGES:
            raise ValueError("unknown language")
        if shutil.disk_usage(self.folder.parent).free < 2 * 10**9:
            raise ValueError("less than 2 GB free on the disk")
        package = (await self.catalogue()).get(lang)
        url = next((u for u in (package or {}).get("links", []) if u.startswith("https://")), None)
        if not url:
            raise ValueError(f"there is no package for {LANGUAGES[lang]} at the moment")
        self.folder.mkdir(parents=True, exist_ok=True)
        file = self.folder / f"{lang}.download"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3600, sock_read=120)) as session, session.get(url) as r:
                r.raise_for_status()
                total, done = int(r.headers.get("Content-Length") or 0), 0
                with open(file, "wb") as f:
                    async for chunk in r.content.iter_chunked(2**18):
                        done += len(chunk)
                        if done > 800 * 10**6:
                            raise ValueError("the package is unexpectedly large")
                        f.write(chunk)
                        self.progress[lang] = done / total if total else 0.5
            await asyncio.to_thread(unpack, file, self.folder / lang)
            async with self.lock:
                pass
            await self.stop()
            log.info("installed the translation package for %s, %s MB", LANGUAGES[lang], size(self.folder / lang) // 10**6)
        finally:
            self.progress.pop(lang, None)
            file.unlink(missing_ok=True)
        try:
            await self._ask(lang, ["1"])            # better to fail here than silently later
        except RuntimeError as e:
            shutil.rmtree(self.folder / lang, ignore_errors=True)
            raise ValueError(f"the package does not work here: {e}") from None

    def remove(self, lang):
        if lang in LANGUAGES:
            shutil.rmtree(self.folder / lang, ignore_errors=True)


def size(folder):
    return sum(f.stat().st_size for f in Path(folder).rglob("*") if f.is_file())


def unpack(file, target):
    """Takes only the four things we need out of the package, and never writes anywhere else."""
    new = target.with_suffix(".new")
    shutil.rmtree(new, ignore_errors=True)
    with zipfile.ZipFile(file) as z:
        for info in z.infolist():
            parts = Path(info.filename).parts
            inside = parts[1:] if len(parts) > 1 else parts
            if info.is_dir() or not inside or ".." in parts or info.filename.startswith("/"):
                continue
            if inside[0] in ("metadata.json", "sentencepiece.model", "bpe.model") and len(inside) == 1 or inside[0] == "model" and len(inside) == 2:
                out = new.joinpath(*inside)
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as a, open(out, "wb") as b:
                    shutil.copyfileobj(a, b)
    if not (new / "metadata.json").exists() or not (new / "model" / "model.bin").exists():
        shutil.rmtree(new, ignore_errors=True)
        raise ValueError("the package is incomplete")
    shutil.rmtree(target, ignore_errors=True)
    new.rename(target)


if __name__ == "__main__":
    main(sys.argv[1])
