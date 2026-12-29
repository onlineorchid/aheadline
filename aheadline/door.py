"""The front door: password, sessions, the brake for guessing, and an optional certificate for encrypted connections.

Follows the OWASP Application Security Verification Standard where it makes sense for one household: passwords are only
stored as a slow hash, a session is a random number that the program knows and can end, and a stolen file with sessions
is worthless, because it only holds their fingerprints.
"""
import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import platform
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import time
from collections import defaultdict
from pathlib import Path

from .config import ConfigError

IDLE, LONGEST = 30 * 86400, 180 * 86400         # seconds: signed out after this long without a visit, and in any case after
ROUNDS = 5                                      # scrypt with 16 MB, five times: what OWASP asks for, and a Pi can still do it
COMMON = {"password", "passwort", "aheadline", "newsradar", "raspberry", "12345678", "123456789", "1234567890", "qwertyui", "qwertz123", "iloveyou", "11111111", "password1", "passwort1", "raspberrypi", "sunshine", "football", "princess", "00000000"}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; "
                               "form-action 'self'; base-uri 'none'; frame-ancestors 'none'; require-trusted-types-for 'script'; trusted-types 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin", "Permissions-Policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=()"}
log = logging.getLogger("web")


def write_private(path, data):
    """Only the program itself may read it, and it is never half written."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".new")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


# --- password ---------------------------------------------------------------------------------------

def _file(database):
    return Path(database).parent / "web.json"


def stored(database):
    try:
        return json.loads(_file(database).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _hash(password, salt, rounds=ROUNDS):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=rounds)


def set_password(database, password):
    if len(password) < 8:
        raise ConfigError("the password needs at least 8 characters")
    if password.lower() in COMMON or len(set(password)) < 4:
        raise ConfigError("this password is among the first that everybody tries, please take another one")
    salt = secrets.token_bytes(16)
    write_private(_file(database), {"salt": salt.hex(), "hash": _hash(password, salt).hex(), "rounds": ROUNDS})


def right(database, password):
    """Is this the password? Takes a moment on purpose, so call it from a thread."""
    s = stored(database)
    if not s or not hmac.compare_digest(_hash(password, bytes.fromhex(s["salt"]), s.get("rounds", 1)), bytes.fromhex(s["hash"])):
        return False
    if s.get("rounds", 1) < ROUNDS:                 # saved by an older version: now that we know it, save it better
        salt = secrets.token_bytes(16)
        write_private(_file(database), {"salt": salt.hex(), "hash": _hash(password, salt).hex(), "rounds": ROUNDS})
    return True


class Doorman:
    """Slows down password guessing, and checks one password at a time: twenty at once would fill the memory of a Pi."""

    def __init__(self):
        self.tried, self.one = defaultdict(list), asyncio.Semaphore(1)

    def wait(self, ip):
        """Seconds this address has to wait. Every attempt counts from the moment it arrives, also those running side by side."""
        now = time.time()
        for a in [a for a, times in self.tried.items() if times[-1] < now - 600]:
            del self.tried[a]
        mine = [t for t in self.tried.get(ip, ()) if t > now - 600]
        slow = max(0, mine[-1] + min(300, 5 * 2 ** (len(mine) - 5)) - now) if len(mine) >= 5 else 0
        everybody = [t for times in self.tried.values() for t in times if t > now - 600]
        if len(everybody) >= 60:                    # many addresses together
            slow = max(slow, max(everybody) + 30 - now)
        return int(slow) + 1 if slow > 0 else 0

    def note(self, ip):
        self.tried[ip].append(time.time())

    def welcome(self, ip):
        self.tried.pop(ip, None)


# --- sessions ---------------------------------------------------------------------------------------

def device(agent):
    """'Firefox on Linux', to recognise a session in the list."""
    a = agent or ""
    browser = next((n for k, n in (("Firefox", "Firefox"), ("Edg/", "Edge"), ("OPR/", "Opera"), ("Chrome", "Chrome"), ("Safari", "Safari")) if k in a), "A program")
    system = next((n for k, n in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux")) if k in a), "")
    return f"{browser} on {system}" if system else browser


class Sessions:
    def __init__(self, database):
        self.path, self.saved = Path(database).parent / "sessions.json", 0.0
        try:
            self.all = json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            self.all = {}

    @staticmethod
    def _mark(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def _save(self):
        now = self.saved = time.time()
        self.all = {k: s for k, s in self.all.items() if now - s["seen"] < IDLE and now - s["begin"] < LONGEST}
        write_private(self.path, self.all)

    def open(self, agent="", guest=None):
        """guest: the number of an invitation. Without it, the session is yours."""
        token, now = secrets.token_urlsafe(32), time.time()
        self.all[self._mark(token)] = {"begin": now, "seen": now, "device": device(agent), **({"guest": guest} if guest else {})}
        same = [k for k, s in self.all.items() if s.get("guest") == guest]
        for k in sorted(same, key=lambda k: self.all[k]["seen"])[:-(5 if guest else 20)]:         # a guest cannot push you out
            del self.all[k]
        self._save()
        return token

    def ok(self, token):
        s, now = self.all.get(self._mark(token)) if token and len(token) < 200 else None, time.time()
        if not s or now - s["seen"] > IDLE or now - s["begin"] > LONGEST:
            return False
        s["seen"] = now
        if now - self.saved > 3600:
            self._save()
        return True

    def guest(self, token):
        """The number of the invitation this session came with, or None if it is yours."""
        return (self.all.get(self._mark(token or "")) or {}).get("guest")

    def end_guest(self, number):
        self.all = {k: s for k, s in self.all.items() if s.get("guest") != number}
        self._save()

    def end(self, token):
        if self.all.pop(self._mark(token or ""), None):
            self._save()

    def end_other(self, token, which=None):
        """Ends one session of the list, or all but this one."""
        mine = self._mark(token or "")
        self.all = {k: s for k, s in self.all.items() if k == mine or which and k[:16] != which}
        self._save()

    def list(self, token):
        mine = self._mark(token or "")
        return [{"id": k[:16], "mine": k == mine, **s} for k, s in sorted(self.all.items(), key=lambda x: -x[1]["seen"]) if not s.get("guest")]


# --- guests -----------------------------------------------------------------------------------------

CODE = re.compile(r"(?:ah|nr)-[a-z2-7]{26}")         # nr: made before version 2.0
# What a guest may ask for: reading, and nothing that shows your settings, your briefings, your logs, or that costs you money.
GUEST = re.compile(r"/api/(?:hello|logout|meta|about|overview|story/\d+|energy(?:/\w+/\w\w)?|vitals|ships|ahead|supply(?:/\w+)?|whatif|investors|money|companies|coverage|record|search|web(?:/\w+)?|feedback|oops)")


class Guests:
    """Invitations for people who may look but not change anything. Only a fingerprint of each code is stored, so nobody can read the codes from the file."""

    def __init__(self, database):
        self.path = Path(database).parent / "guests.json"
        try:
            self.all = json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            self.all = {}

    def invite(self, name, days):
        if not name.strip() or not 1 <= days <= 365:
            raise ConfigError("an invitation needs a name and between 1 and 365 days")
        if len(self.all) >= 50:
            raise ConfigError("there are 50 invitations already, please remove some first")
        code, number = "ah-" + base64.b32encode(secrets.token_bytes(17)).decode().lower().rstrip("=")[:26], secrets.token_hex(4)
        self.all[number] = {"name": name.strip()[:60], "mark": hashlib.sha256(code.encode()).hexdigest(), "made": time.time(), "until": time.time() + days * 86400, "seen": 0}
        write_private(self.path, self.all)
        return code

    def check(self, code):
        """The number of the invitation, or None. The code has 128 random bits, so a slow check like for passwords is not needed."""
        mark = hashlib.sha256(code.encode()).hexdigest()
        return next((n for n, g in self.all.items() if hmac.compare_digest(g["mark"], mark) and g["until"] > time.time()), None)

    def valid(self, number):
        g, now = self.all.get(number), time.time()
        if not g or g["until"] < now:
            return False
        if now - g["seen"] > 3600:
            g["seen"] = now
            write_private(self.path, self.all)
        return True

    def remove(self, number):
        if self.all.pop(number, None):
            write_private(self.path, self.all)

    def list(self):
        return [{"id": n, **{k: g[k] for k in ("name", "made", "until", "seen")}} for n, g in sorted(self.all.items(), key=lambda x: -x[1]["made"])]


class Feedback:
    """What guests write. A plain file next to the database, at most a megabyte."""

    def __init__(self, database):
        self.path, self.count = Path(database).parent / "feedback.jsonl", defaultdict(list)

    def add(self, who, text, page):
        now = time.time()
        self.count[who] = [t for t in self.count[who] if now - t < 86400]
        if not text.strip():
            raise ConfigError("please write something first")
        if len(self.count[who]) >= 30 or self.path.exists() and self.path.stat().st_size > 1_000_000:
            raise ConfigError("that is enough for today, thank you")
        self.count[who].append(now)
        with os.fdopen(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": now, "who": who, "text": text.strip()[:2000], "page": page[:80]}, ensure_ascii=False) + "\n")

    def list(self, most=100):
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-most:]
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out[::-1]


# --- certificate ------------------------------------------------------------------------------------

def addresses():
    """Names and numbers under which this computer can be reached at home."""
    name, found = re.sub(r"[^A-Za-z0-9-]", "", platform.node().split(".")[0]) or "aheadline", {"127.0.0.1"}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))             # sends nothing, only asks which address would be used
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return [name.lower(), f"{name.lower()}.local", "localhost"], sorted(a for a in found if ipaddress.ip_address(a).version == 4)


def certificate(database, days=397):
    """(TLS settings, fingerprint). Makes a certificate for this computer if there is none, it runs out or the address has changed."""
    folder, tool = Path(database).parent / "tls", shutil.which("openssl")
    cert, key, about = folder / "cert.pem", folder / "key.pem", folder / "about.json"
    names, numbers = addresses()
    want = {"names": names, "numbers": numbers}
    try:
        have = json.loads(about.read_text())
    except (OSError, json.JSONDecodeError):
        have = {}
    if not cert.exists() or not key.exists() or have.get("until", 0) < time.time() + 20 * 86400 or any(have.get(k) != v for k, v in want.items()):
        if not tool and not (cert.exists() and key.exists()):
            raise ConfigError("openssl is missing, so there can be no encrypted connection. Install it with: sudo apt install openssl")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        alt = ",".join([f"DNS:{n}" for n in names] + [f"IP:{a}" for a in numbers])
        done = subprocess.run([tool or "false", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", str(days), "-subj", f"/CN={names[1]}", "-keyout", key.with_suffix(".new"),
                               "-out", cert.with_suffix(".new"), "-addext", f"subjectAltName={alt}", "-addext", "extendedKeyUsage=serverAuth", "-addext", "basicConstraints=critical,CA:FALSE"],
                              capture_output=True, text=True, timeout=60, umask=0o077)
        if not done.returncode:
            os.replace(key.with_suffix(".new"), key)
            os.replace(cert.with_suffix(".new"), cert)
            write_private(about, {**want, "until": time.time() + days * 86400})
        elif not cert.exists() or not key.exists():
            raise ConfigError(f"the certificate could not be made: {done.stderr.strip()[-200:]}")
        else:                                       # an old certificate is better than no page
            log.error("the certificate could not be renewed: %s", done.stderr.strip()[-200:])
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    mark = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest().upper()
    return context, ":".join(mark[i:i + 2] for i in range(0, 64, 2))
