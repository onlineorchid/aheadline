"""Command line: python -m aheadline run | check | status | alerts | stories | types | password | backup | folder | upgrade"""
import argparse
import asyncio
import fcntl
import getpass
import json
import logging
import os
import sys
import time
from pathlib import Path

from . import app, config, door, keep, sources
from .store import Store


def ago(ts):
    if not ts:
        return "never"
    s = max(0, time.time() - ts)
    return f"{s:.0f}s ago" if s < 120 else f"{s / 60:.0f}min ago" if s < 7200 else f"{s / 3600:.0f}h ago"


def cmd_run(cfg, args):
    folder = Path(cfg["database"]).parent
    folder.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)                                 # whatever we write is for this user only
    with open(folder / "lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise config.ConfigError("Aheadline is already running, probably as a service. "
                                     "Stop it first with: sudo systemctl stop aheadline") from None
        if note := keep.inspect(cfg["database"]):
            logging.getLogger("aheadline").error("%s", note)
            door.write_private(folder / "repaired.json", {"ts": time.time(), "text": note})
        asyncio.run(app.run(args.config))
        keep.done(cfg["database"])                  # only reached if everything was saved


def cmd_check(cfg, args):
    if cfg["wireguard"]["enabled"] and not args.home:
        print("Your sources go through the WireGuard tunnel, and this command cannot use it while the service does. Test them on the page: System, Fix, Test now.\n"
              "To test them from your home connection instead, add --home.")
        return 1
    results = asyncio.run(app.check(cfg, args.names, args.seconds))
    for name, (ok, message, problems) in results.items():
        print(f"{'OK  ' if ok else 'FAIL'}  {name}: {message}")
        for feed, problem in problems.items():
            print(f"      {feed}: {problem}")
    return 0 if all(ok for ok, _, _ in results.values()) else 1


def cmd_status(cfg, args):
    db = Store(cfg["database"]).db
    counts = dict(db.execute("SELECT source, SUM(n) FROM volume WHERE hour>=? GROUP BY source",
                             (time.time() // 3600 - 24,)).fetchall())
    print(f"{'source':<23}{'kind':<11}{'state':<10}{'last item':<13}{'items 24h':>10}{'restarts':>10}  last error")
    for r in db.execute("SELECT * FROM health ORDER BY source"):
        print(f"{r['source']:<23}{r['kind']:<11}{r['state']:<10}{ago(r['last_item']):<13}"
              f"{counts.get(r['source'], 0):>10}{r['restarts']:>10}  {r['error'][:80]}")


def cmd_alerts(cfg, args):
    wanted = {"alert", "covered", "watch"} if args.all else {"alert"}
    alerts = [a for a in Store(cfg["database"]).load_alerts(time.time() - args.hours * 3600) if a["status"] in wanted]
    if args.json:
        for a in alerts:
            print(json.dumps({**a, "kinds": sorted(a["kinds"])}, ensure_ascii=False))
        return
    for a in alerts:
        lead = "" if not a["news_ts"] else f", lead {(a['news_ts'] - a['ts']) / 60:+.0f} min"
        print(f"{time.strftime('%d.%m. %H:%M', time.localtime(a['ts']))}  {a['status']:<8} {a['topic']}"
              f"  [{'+'.join(sorted(a['kinds']))}, score {a['score']:.0f}, {len(a['outlets'])} outlets{lead}]")
        for e in a["evidence"][:args.evidence]:
            print(f"      {e['source']}: {e['text'][:110]}  {e['url']}")
    if not alerts:
        print(f"nothing in the last {args.hours} hours" + ("" if args.all else " (try --all)"))


def cmd_stories(cfg, args):
    from . import fixes
    from .stories import summarise
    now = time.time()
    store = Store(cfg["database"])
    ai = {i: json.loads(data) for i, data in store.db.execute("SELECT id, data FROM story_ai")}
    fixed = fixes.load(store.db)
    found = [summarise(r, now, cfg, ai.get(r["id"]), fixed.get(r["id"])) for r in store.load_stories(now - args.hours * 3600)]
    for s in sorted(found, key=lambda s: -s["score"])[:args.top]:
        if args.json:
            print(json.dumps({k: v for k, v in s.items() if k not in ("words", "raw", "ai")}, ensure_ascii=False))
        else:
            print(f"{s['country'] or '--'}  {s['topic']:<9}{s['outlets']:>4} outlets  {s['title'][:100]}"
                  + (f"  [{', '.join(t for t, why in s['stocks'].items() if not why)}]" if not all(s["stocks"].values()) else ""))


def cmd_report(cfg, args):
    from .health import report
    print(report(cfg), end="")


def cmd_backup(cfg, args):
    size = keep.backup(cfg["database"], args.config, 0)
    print(f"Copied the database ({size / 1e6:.0f} MB) and your settings to {Path(cfg['database']).parent / 'backup'}" if size else "Not enough free space for a copy.")
    return 0 if size else 1


def cmd_folder(cfg, args):
    print(Path(cfg["database"]).resolve().parent)


def cmd_types(cfg, args):
    for name, cls in sources.available().items():
        print(f"{name:<12} kind {cls.kind:<10} options: {', '.join(cls.defaults)}")


def cmd_password(cfg, args):
    from .door import set_password, stored
    if args.if_missing and stored(cfg["database"]):
        return print("A password is already set.")
    first = getpass.getpass("New password for the web page (at least 8 characters): ")
    if first != getpass.getpass("Once more: "):
        raise config.ConfigError("the two entries differ, nothing was changed")
    set_password(cfg["database"], first)
    print("Password saved.")


def cmd_key(cfg, args):
    from .llm import save_key
    key = getpass.getpass(f"API key for {args.provider} (empty removes it): ").strip()
    save_key(cfg["database"], args.provider, key)
    print("Key saved." if key else "Key removed.")


def cmd_upgrade(cfg, args):
    default = Path(__file__).parent.parent / "config.default.yaml"
    print(f"{args.config} {config.upgrade(args.config, default, args.email)}")
    if args.find_port:
        print(f"port {config.free_port(args.config)}")


def main():
    p = argparse.ArgumentParser(prog="aheadline")
    p.add_argument("-c", "--config", default="config.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="collect and serve the web page until stopped")
    s = sub.add_parser("check", help="try sources against the real services")
    s.add_argument("names", nargs="*")
    s.add_argument("--seconds", type=int, default=30)
    s.add_argument("--home", action="store_true", help="use the home connection although a tunnel is set up")
    sub.add_parser("status", help="is every source alive?")
    s = sub.add_parser("alerts", help="early signals")
    s.add_argument("--hours", type=int, default=24)
    s.add_argument("--all", action="store_true", help="include watch and covered")
    s.add_argument("--evidence", type=int, default=3)
    s.add_argument("--json", action="store_true", help="one JSON object per line, all evidence")
    s = sub.add_parser("stories", help="the most important stories")
    s.add_argument("--hours", type=int, default=24)
    s.add_argument("--top", type=int, default=25)
    s.add_argument("--json", action="store_true")
    sub.add_parser("report", help="everything needed to find a problem, without private data")
    sub.add_parser("backup", help="copy the database and the settings now (happens by itself once a week)")
    sub.add_parser("folder", help="where the data is kept")
    sub.add_parser("types", help="list source types and their options")
    s = sub.add_parser("password", help="set the password for the web page")
    s.add_argument("--if-missing", action="store_true")
    s = sub.add_parser("key", help="save an API key for a language model without using the browser")
    s.add_argument("provider", choices=config.PROVIDERS)
    s = sub.add_parser("upgrade", help="create config.yaml or bring it up to date")
    s.add_argument("--email")
    s.add_argument("--find-port", action="store_true", help="move to a free port if needed")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        cfg = None if args.cmd in ("types", "upgrade") else config.load(args.config)
        return globals()[f"cmd_{args.cmd}"](cfg, args)
    except config.ConfigError as e:
        print(f"Config problem: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
