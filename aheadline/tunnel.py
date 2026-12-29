"""An optional WireGuard tunnel for the sources only.

WireGuard normally needs admin rights and changes the network of the whole computer. Here a small helper program,
wireproxy, speaks WireGuard on its own and offers a proxy that only this computer can reach, with a password that
changes at every start. So the Pi, this page and SSH stay as they are, and nothing has to be set up as admin.
"""
import asyncio
import base64
import hashlib
import io
import ipaddress
import json
import logging
import os
import platform
import re
import secrets
import socket
import tarfile
import time
from pathlib import Path

import aiohttp

from .config import ConfigError

log = logging.getLogger("wireguard")
VERSION, PAGE = "1.1.3", "https://github.com/windtf/wireproxy"
# The program for each kind of processor, and the fingerprint that the file must have.
FILES = {"arm64": "370e00bd2167960d1ecd1c3c1439715bbaa94a0a110a2040468670c9af6021b6", "arm": "19bbc5571f8f7a00e35f6f0d653201f25de2ce1a25659e4a45fb9e00929c954c",
         "amd64": "e88c1d090740373fc606c1bafd81d9a5eadc642cce5667616e20e9d7a444f51c"}
CHIP = {"aarch64": "arm64", "arm64": "arm64", "armv7l": "arm", "armv8l": "arm", "x86_64": "amd64", "amd64": "amd64"}
FRESH = 200                 # seconds after which a handshake is too old; WireGuard renews it every two minutes


# --- keys -------------------------------------------------------------------------------------------

def public_key(private):
    """The public key that belongs to a private one: X25519 as in RFC 7748. Both as base64."""
    p, k = 2**255 - 19, bytearray(base64.b64decode(private))
    k[0] &= 248
    k[31] = k[31] & 127 | 64
    k = int.from_bytes(k, "little")
    x1, x2, z2, x3, z3, swap = 9, 1, 0, 9, 1, 0
    for t in range(254, -1, -1):
        bit = k >> t & 1
        if swap ^ bit:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b, c, d = x2 + z2, x2 - z2, x3 + z3, x3 - z3
        aa, bb, da, cb = a * a % p, b * b % p, d * a % p, c * b % p
        e = aa - bb
        x3, z3 = (da + cb) ** 2 % p, x1 * (da - cb) ** 2 % p
        x2, z2 = aa * bb % p, e * (aa + 121665 * e) % p
    if swap:
        x2, z2 = x3, z3
    return base64.b64encode((x2 * pow(z2, p - 2, p) % p).to_bytes(32, "little")).decode()


def new_key():
    return base64.b64encode(secrets.token_bytes(32)).decode()


# --- the settings of the tunnel ---------------------------------------------------------------------

NAMES = {"privatekey": "private_key", "address": "address", "dns": "dns", "mtu": "mtu", "publickey": "server_key", "presharedkey": "preshared_key", "endpoint": "endpoint", "persistentkeepalive": "keepalive", "allowedips": "allowed"}
HIDDEN = "(kept secret)"


def _key(value, what):
    try:
        if len(base64.b64decode(value, validate=True)) == 32 and len(value) == 44:
            return value
    except ValueError:
        pass
    raise ConfigError(f"The {what} is not a WireGuard key. It has 44 characters and ends with =.")


def check_address(text):
    try:
        address = [ipaddress.ip_interface(a) for a in re.split(r"[,\s]+", text) if a]
        out = ", ".join(f"{a.ip}/{a.max_prefixlen}" for a in address)
    except ValueError:
        out = ""
    if not out:
        raise ConfigError("The tunnel address of this Pi is missing or wrong. It is what your server allows for this peer, for example 10.8.0.2/32.")
    return out


def check(d):
    """Only well-formed values, so that nothing else can slip into the file of the helper."""
    d = {k: " ".join(str(d.get(k) or "").split()) for k in NAMES.values()}
    out = {"private_key": _key(d["private_key"], "private key"), "server_key": _key(d["server_key"], "public key of the server")}
    if d["preshared_key"]:
        out["preshared_key"] = _key(d["preshared_key"], "preshared key")
    out["address"] = check_address(d["address"])
    try:
        out["dns"] = ", ".join(str(ipaddress.ip_address(a)) for a in re.split(r"[,\s]+", d["dns"]) if a) or "1.1.1.1"
    except ValueError:
        raise ConfigError("DNS must be an IP address, for example 1.1.1.1.") from None
    m = re.fullmatch(r"(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]{1,250}):(\d{1,5})", d["endpoint"])
    if not m or not 0 < int(m[2]) < 65536:
        raise ConfigError("The address of the server needs a port, for example vpn.example.com:51820.")
    out["endpoint"] = d["endpoint"]
    if d["keepalive"]:
        if not d["keepalive"].isdigit() or int(d["keepalive"]) > 65535:
            raise ConfigError("PersistentKeepalive must be a number of seconds, usually 25.")
        out["keepalive"] = d["keepalive"]
    if d["allowed"]:
        try:
            nets = [ipaddress.ip_network(a, strict=False) for a in re.split(r"[,\s]+", d["allowed"]) if a]
        except ValueError:
            raise ConfigError("AllowedIPs must be networks, for example 0.0.0.0/0, ::/0.") from None
        if ipaddress.ip_network("0.0.0.0/0") not in nets:
            raise ConfigError("AllowedIPs must contain 0.0.0.0/0, because the sources are all over the internet. (On the server it is the other way round: there it is only the address of this Pi.)")
    if d["mtu"]:
        if not d["mtu"].isdigit() or not 576 <= int(d["mtu"]) <= 9000:
            raise ConfigError("MTU must be a number, usually 1420.")
        out["mtu"] = d["mtu"]
    return out


def read_conf(text):
    """The values of a WireGuard configuration as servers and apps export it."""
    if len(text) > 20000 or "[interface]" not in text.lower() or "[peer]" not in text.lower():
        raise ConfigError("That is no WireGuard configuration. It starts with [Interface] and has a part [Peer].")
    if text.lower().count("[peer]") > 1:
        raise ConfigError("This configuration has several servers. Keep only the one that Aheadline shall use.")
    out = {}
    for line in text.splitlines():
        name, _, value = line.partition("#")[0].partition("=")
        if name.strip().lower() in NAMES and value.strip():
            name = NAMES[name.strip().lower()]
            if name == "dns":                       # may also name search domains
                value = ", ".join(v for v in re.split(r"[,\s]+", value) if re.fullmatch(r"[\d.]+|[\da-fA-F:]+", v))
            out[name] = f"{out[name]}, {value.strip()}" if name in out and name in ("address", "dns") else value.strip()
    return out


def helper_conf(d, port, user, password):
    psk, mtu = f"PresharedKey = {d['preshared_key']}\n" if d.get("preshared_key") else "", f"MTU = {d['mtu']}\n" if d.get("mtu") else ""
    return (f"[Interface]\nPrivateKey = {d['private_key']}\nAddress = {d['address']}\nDNS = {d['dns']}\n{mtu}\n"
            f"[Peer]\nPublicKey = {d['server_key']}\n{psk}Endpoint = {d['endpoint']}\nAllowedIPs = 0.0.0.0/0, ::/0\nPersistentKeepalive = {d.get('keepalive') or 25}\n\n"
            f"[http]\nBindAddress = 127.0.0.1:{port}\nUsername = {user}\nPassword = {password}\n")


def _private(path, text):
    """Write a file that only this user can read."""
    tmp = path.with_suffix(".new")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(text)
    os.replace(tmp, path)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --- the tunnel -------------------------------------------------------------------------------------

class Tunnel:
    def __init__(self, database):
        self.folder = Path(database).resolve().parent
        self.file, self.program = self.folder / "wireguard.json", self.folder / "bin" / f"wireproxy-{VERSION}"
        self.wanted, self.task, self.process = False, None, None
        self.port = self.info = 0
        self.user = self.password = ""
        self.state, self.text, self.since = "off", "", time.time()
        self.stats, self.started, self.changed = {}, 0.0, asyncio.Event()

    # settings

    def load(self):
        try:
            return json.loads(self.file.read_text())
        except (OSError, ValueError):
            return {}

    def save(self, d):
        _private(self.file, json.dumps(d))

    def create_key(self):
        """A new key pair. The private key never leaves this computer."""
        d = self.load()
        d["private_key"] = new_key()
        self.save(d)
        return public_key(d["private_key"])

    def set_address(self, text):
        d = self.load()
        d["address"] = check_address(text)
        self.save(d)

    def as_text(self, d):
        """The client configuration as WireGuard writes it, with a note in place of the secrets."""
        lines = ["[Interface]", f"PrivateKey = {HIDDEN}", f"Address = {d.get('address') or '10.8.0.2/32'}", f"DNS = {d.get('dns') or '1.1.1.1'}", *([f"MTU = {d['mtu']}"] if d.get("mtu") else []), "", "[Peer]", f"PublicKey = {d.get('server_key', '')}",
                 *([f"PresharedKey = {HIDDEN}"] if d.get("preshared_key") else []), f"Endpoint = {d.get('endpoint', '')}", "AllowedIPs = 0.0.0.0/0, ::/0", f"PersistentKeepalive = {d.get('keepalive') or 25}"]
        return "\n".join(lines) + "\n"

    def set(self, given):
        """given: {"text": a whole configuration} or single values. An empty preshared key keeps the old one."""
        old, new = self.load(), read_conf(given["text"]) if given.get("text") else {k: given[k] for k in ("server_key", "endpoint", "address", "dns", "preshared_key", "mtu", "keepalive") if k in given}
        if given.get("text"):
            for k in ("private_key", "preshared_key"):
                if new.get(k, "").startswith("("):  # the note that stands for the saved value
                    new[k] = old.get(k, "")
        if not given.get("text"):
            new = {**{k: old[k] for k in ("address", "keepalive") if old.get(k)}, **new}
            new["private_key"] = old.get("private_key", "")
            new["preshared_key"] = new.get("preshared_key") or ("" if given.get("no_preshared") else old.get("preshared_key", ""))
            if not new["private_key"]:
                raise ConfigError("Create a key first.")
        self.save(check(new))

    def forget(self):
        self.file.unlink(missing_ok=True)

    def public(self):
        """What the page may know. Never the private or the preshared key."""
        d = self.load()
        return {"key": public_key(d["private_key"]) if d.get("private_key") else "", "preshared": bool(d.get("preshared_key")),
                **{k: d.get(k, "") for k in ("server_key", "endpoint", "address", "dns", "mtu")}, "complete": all(d.get(k) for k in ("private_key", "server_key", "endpoint", "address")), "text_": self.as_text(d) if d.get("private_key") else "",
                "installed": self.program.exists(), "chip": CHIP.get(platform.machine(), ""), "version": VERSION, "page": PAGE,
                "state": self.state, "text": self.text, "since": self.since, **self.stats}

    # the helper program

    async def install(self):
        chip = CHIP.get(platform.machine())
        if not chip:
            raise ConfigError(f"There is no helper program for this processor ({platform.machine()}).")
        url = f"{PAGE}/releases/download/v{VERSION}/wireproxy_linux_{chip}.tar.gz"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600, sock_read=60)) as session, session.get(url) as r:
            r.raise_for_status()
            data = await r.content.read(30_000_000) if r.content_length is None else await r.read()
        await asyncio.to_thread(self._unpack, data, FILES[chip])
        log.info("helper program wireproxy %s installed", VERSION)

    def _unpack(self, data, fingerprint):
        if hashlib.sha256(data).hexdigest() != fingerprint:
            raise ConfigError("The downloaded file is not the expected one, so it was thrown away. Try again later.")
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            member = next(m for m in tar.getmembers() if m.isfile() and Path(m.name).name == "wireproxy")
            raw = tar.extractfile(member).read()
        self.program.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.program.with_suffix(".new")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700), "wb") as f:
            f.write(raw)
        os.replace(tmp, self.program)

    # running

    @property
    def proxy(self):
        return {"proxy": f"http://127.0.0.1:{self.port}", "proxy_auth": aiohttp.BasicAuth(self.user, self.password)}

    def _is(self, state, text=""):
        if state != self.state:
            level = logging.WARNING if state in ("down", "error") else logging.INFO
            log.log(level, "%s", {"up": "tunnel connected", "down": "tunnel lost", "starting": "tunnel starts", "off": "tunnel off", "error": "tunnel does not start"}[state] + (f": {text}" if text else ""))
            self.since = time.time()
        self.state, self.text = state, text
        self.changed.set()
        self.changed = asyncio.Event()

    async def apply(self, on):
        """Start or stop it as the settings say."""
        if on and self.task and not self.task.done():
            return
        await self.stop()
        if on:
            self.wanted, self.started = True, time.time()
            self._is("starting")
            self.task = asyncio.create_task(self._keep())

    async def stop(self):
        self.wanted = False
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        self.stats = {}
        if self.state != "off":
            self._is("off")

    async def restart(self):
        on = self.wanted
        await self.stop()
        await self.apply(on)

    async def ready(self, wait=20):
        """Is the tunnel up? Right after the start it gets a moment."""
        end = time.monotonic() + wait
        while self.state == "starting" and time.monotonic() < end:
            try:
                await asyncio.wait_for(asyncio.shield(self.changed.wait()), end - time.monotonic())
            except TimeoutError:
                break
        return self.state == "up"

    async def _keep(self):
        """Keep the helper running, and know whether the server really answers."""
        pause = 5
        while True:
            try:
                d = self.load()
                if not self.program.exists():
                    self._is("error", "The helper program is not installed yet.")
                    return
                try:
                    d = check(d)
                except ConfigError as e:
                    self._is("error", str(e))
                    return
                began = time.monotonic()
                await self._run(d)
                pause = 5 if time.monotonic() - began > 600 else min(pause * 2, 300)
            except OSError as e:
                self._is("error", f"{type(e).__name__}: {e}")
            await asyncio.sleep(pause)

    async def _run(self, d):
        self.port, self.info, self.user, self.password = _free_port(), _free_port(), secrets.token_hex(6), secrets.token_urlsafe(24)
        conf = self.folder / "wireproxy.conf"
        await asyncio.to_thread(_private, conf, helper_conf(d, self.port, self.user, self.password))
        self._is("starting")
        self.started, last = time.time(), []
        self.process = p = await asyncio.create_subprocess_exec(str(self.program), "-c", str(conf), "-i", f"127.0.0.1:{self.info}", stdin=asyncio.subprocess.DEVNULL,
                                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env={"PATH": "/usr/bin:/bin", "HOME": str(self.folder)})

        async def listen():
            while line := await p.stdout.readline():
                last[:] = [*last, line.decode(errors="replace").strip()][-8:]
        ears = asyncio.create_task(listen())
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4)) as session:
                while p.returncode is None:
                    await self._look(session, d)
                    try:
                        await asyncio.wait_for(p.wait(), 1 if self.state == "starting" else 10)
                    except TimeoutError:
                        pass
            text = next((l.split(": ", 1)[-1] for l in reversed(last) if "ERROR" in l), last[-1] if last and "DEBUG" not in last[-1] and "metric" not in last[-1] else "")
            for secret in (d["private_key"], d.get("preshared_key") or "-", self.password):
                text = text.replace(secret, "[hidden]")
            self._is("down", f"The helper program stopped. {text[-200:]}")
        finally:
            ears.cancel()
            if p.returncode is None:
                p.terminate()
                try:
                    await asyncio.wait_for(p.wait(), 3)
                except TimeoutError:
                    p.kill()
            await asyncio.gather(ears, return_exceptions=True)
            conf.unlink(missing_ok=True)

    async def _look(self, session, d):
        """Ask the helper when the server last answered."""
        try:
            async with session.get(f"http://127.0.0.1:{self.info}/metrics") as r:
                raw = dict(l.split("=", 1) for l in (await r.text()).splitlines() if "=" in l)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return
        shake, now = int(raw.get("last_handshake_time_sec") or 0), time.time()
        self.stats = {"handshake": shake, "received": int(raw.get("rx_bytes") or 0), "sent": int(raw.get("tx_bytes") or 0)}
        if shake and now - shake < FRESH:
            if self.state != "up":
                self._is("up")
        elif self.state == "up":
            self._is("down", "The server has not answered for more than three minutes.")
        elif self.state == "starting" and now - self.started > 15:
            self._is("down", "The server does not answer. Check its address and port, both keys, and whether its firewall lets UDP through.")

    async def where(self, session, through):
        """The address that sites see, asked at Cloudflare."""
        async with session.get("https://www.cloudflare.com/cdn-cgi/trace", timeout=aiohttp.ClientTimeout(total=15), **(self.proxy if through else {})) as r:
            r.raise_for_status()
            d = dict(l.split("=", 1) for l in (await r.text()).splitlines() if "=" in l)
        return {"ip": d.get("ip", ""), "country": d.get("loc", "")}
