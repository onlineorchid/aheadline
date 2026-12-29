"""Draws the diagrams of the documentation, each for a light and a dark page.

    python scripts/diagrams.py            writes docs/images/*.svg
    python scripts/diagrams.py --check    only says whether one is out of date

They are drawn with a few helpers and fixed positions, so that they look the same everywhere and need no other program.
"""
import sys
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
FONT = "'Libre Franklin','Segoe UI',Helvetica,Arial,sans-serif"
LOOK = {
    "light": {"back": "#ffffff", "area": "#eef3f5", "deep": "#dfe8ec", "box": "#ffffff", "edge": "#9fb0b8", "ink": "#0b161b", "soft": "#4c6069", "blue": "#1668c7", "tint": "#e3effc", "green": "#13765a"},
    "dark": {"back": "#0b161b", "area": "#12222a", "deep": "#1a2f39", "box": "#0f1c22", "edge": "#4d646f", "ink": "#f2f6f7", "soft": "#a9bbc3", "blue": "#6aaefc", "tint": "#12304d", "green": "#5fd0aa"},
}


class Sheet:
    def __init__(self, w, h, title, about):
        self.w, self.h, self.title, self.about, self.out = w, h, title, about, []

    def add(self, x):
        self.out.append(x)

    def text(self, x, y, words, size=15, colour="ink", weight=400, anchor="start"):
        for n, line in enumerate([words] if isinstance(words, str) else words):
            self.add(f'<text x="{x}" y="{y + n * round(size * 1.38)}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{{{colour}}}">{escape(line)}</text>')

    def area(self, x, y, w, h, title, sub="", fill="area", dash=False):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{{{fill}}}"' + (' stroke="{edge}" stroke-width="1.5" stroke-dasharray="5 5"' if dash else "") + "/>")
        self.text(x + 18, y + 30, title, 17, weight=700)
        if sub:
            self.text(x + 18, y + 51, sub, 13.5, "soft")

    def box(self, x, y, w, h, title, lines=(), kind="", size=15):
        """kind: '' always there, 'main' the heart of it, 'maybe' only if switched on."""
        look = {"main": 'fill="{tint}" stroke="{blue}" stroke-width="2"', "maybe": 'fill="{box}" stroke="{edge}" stroke-width="1.5" stroke-dasharray="6 5"', "": 'fill="{box}" stroke="{edge}" stroke-width="1.5"'}[kind]
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" {look}/>')
        self.text(x + 14, y + 25, title, size, weight=700)
        self.text(x + 14, y + 25 + round(size * 1.38), list(lines), 13.5, "soft")

    def store(self, x, y, w, h, title, lines=()):
        self.add(f'<path d="M{x} {y + 13}v{h - 26}c0 17 {w} 17 {w} 0v-{h - 26}c0-17-{w}-17-{w} 0Z" fill="{{box}}" stroke="{{green}}" stroke-width="2"/><path d="M{x} {y + 13}c0 17 {w} 17 {w} 0" fill="none" stroke="{{green}}" stroke-width="2"/>')
        self.text(x + 14, y + 47, title, 15, weight=700)
        self.text(x + 14, y + 68, list(lines), 13.5, "soft")

    def way(self, points, kind="", label="", at=None, anchor="middle", both=False):
        """A line with a head at its end. kind: '' ordinary, 'main', 'maybe', 'data'."""
        colour, more = {"main": ("blue", 'stroke-width="2.6"'), "maybe": ("soft", 'stroke-width="1.7" stroke-dasharray="6 5"'), "data": ("green", 'stroke-width="2"'), "": ("ink", 'stroke-width="1.7"')}[kind]
        d = "M" + " L".join(f"{x} {y}" for x, y in points)
        self.add(f'<path d="{d}" fill="none" stroke="{{{colour}}}" {more} stroke-linejoin="round"/>')
        for (x0, y0), (x1, y1) in [(points[-2], points[-1])] + ([(points[1], points[0])] if both else []):
            dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
            self.add(f'<path d="M{x1 + dx * 1} {y1 + dy * 1}l{-dx * 11 - dy * 5.5} {-dy * 11 - dx * 5.5}l{dy * 11} {dx * 11}Z" fill="{{{colour}}}"/>')
        if label:
            self.text(at[0], at[1], label, 13, "blue" if kind == "main" else "green" if kind == "data" else "soft", 600, anchor)

    def draw(self, look):
        body = "\n".join(self.out)
        for name, value in LOOK[look].items():
            body = body.replace("{" + name + "}", value)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-labelledby="t d" font-family="{FONT}">\n'
                f'<title id="t">{escape(self.title)}</title><desc id="d">{escape(self.about)}</desc>\n<rect width="{self.w}" height="{self.h}" fill="{LOOK[look]["back"]}"/>\n{body}\n</svg>\n')


def legend(s, x, y):
    for n, (kind, words) in enumerate((("main", "main way of the data"), ("", "always there"), ("maybe", "only if you switch it on"), ("data", "database"))):
        a = x + (0, 215, 355, 575)[n]
        s.way([(a, y), (a + 34, y)], kind)
        s.text(a + 44, y + 5, words, 13.5, "soft")


def architecture():
    s = Sheet(1280, 840, "How Aheadline is built", "Free sources on the internet are read politely by the main program on the Raspberry Pi. A helper process reads what they send, the main program decides and saves, a second process calculates the pages, and the browser gets them finished.")
    s.area(24, 24, 300, 742, "Free sources", "53 types, 73 set up, no paid key")
    for n, (title, lines) in enumerate((
            ("News and official notices", ("145 feeds in 19 groups, GDELT,", "warnings, filings, authorities;", "every 5 to 20 minutes")),
            ("What people search and share", ("Google Trends, Bluesky, Mastodon,", "Wikipedia, betting odds, app lists;", "live to every 4 hours")),
            ("What is measured", ("straits, ports, planes, trains, rivers,", "weather, quakes, outages, networks;", "live to twice a day")),
            ("Prices and owners", ("stocks, energy, currencies,", "SEC, Wikidata, Eurostat;", "every 30 minutes to once a quarter")),
            ("Around your own places", ("rain, heat, smog, satellites,", "holidays, travel warnings;", "every 3 to 6 hours")))):
        s.box(42, 94 + n * 131, 264, 110, title, lines)
    s.area(400, 24, 560, 742, "Your Raspberry Pi", "one systemd service: no admin rights, sees only its own folder")
    s.box(420, 94, 520, 78, "Manners", ("one name, few requests, long pauses, a no is a no  (net.py)",))
    s.box(420, 222, 520, 190, "Main program", (), "main", 17)
    for n, (title, lines) in enumerate((("Collect", ("asks, listens,", "keeps count")), ("Decide", ("story, place,", "certainty")), ("Save", ("every 5 s,", "one writer")), ("Answer", ("finished pages", "from the shelf")))):
        s.box(434 + n * 124, 266, 114, 88, title, lines)
        if n:
            s.way([(424 + n * 124, 310), (434 + n * 124, 310)], "main")
    s.text(434, 388, "Fixed rules decide. A language model may only word and suggest.", 14, "ink")
    s.box(420, 470, 160, 116, "Hands", ("reads feeds, tables", "and filings, on a", "core of its own"))
    s.box(780, 470, 160, 116, "Desk", ("calculates pages,", "on a core of its own,", "knows no key"))
    s.store(606, 474, 148, 118, "SQLite", ("34 tables, one file,", "copy every week"))
    s.box(420, 640, 250, 104, "Translation and meaning", ("small models on the Pi itself,", "start only when needed"), "maybe")
    s.box(690, 640, 250, 104, "WireGuard client", ("sends only the sources through", "your own server (wireproxy)"), "maybe")
    s.area(1036, 24, 220, 742, "You", "at home or over VPN")
    s.box(1054, 222, 184, 190, "Browser", ("signs in with a", "password, gets", "finished pages,", "runs only our own", "scripts"))
    s.box(1054, 470, 184, 92, "Phone", ("one message for one", "development (ntfy)"), "maybe")
    s.box(1054, 640, 184, 104, "Language model", ("Claude, OpenAI, …", "or Ollama at home"), "maybe")
    s.way([(306, 133), (420, 133)], "main", "HTTPS 443", (363, 122))
    for n in range(1, 5):
        s.add(f'<path d="M306 {149 + n * 131}H346V133" fill="none" stroke="{{blue}}" stroke-width="2.6" stroke-linejoin="round"/>')
    s.way([(680, 172), (680, 222)], "main")
    s.way([(940, 310), (1054, 310)], "main", ("HTTPS 8443", "HTTP 8080"), (1006, 281))
    s.way([(500, 412), (500, 470)], "", "pipes", (510, 446), "start", True)
    s.way([(860, 412), (860, 470)], "", "Unix socket", (870, 446), "start", True)
    s.way([(680, 412), (680, 476)], "data", "writes", (690, 446), "start")
    s.way([(754, 540), (780, 540)], "data")
    s.text(767, 608, "read only", 13, "green", 600, "middle")
    s.way([(545, 640), (545, 612), (398 + 14, 612), (398 + 14, 380), (420, 380)], "maybe")
    s.way([(940, 370), (978, 370), (978, 516), (1054, 516)], "maybe")
    s.way([(978, 516), (978, 692), (1054, 692)], "maybe")
    s.way([(940, 692), (951, 692), (951, 133), (940, 133)], "maybe")
    legend(s, 42, 812)
    return s


def connections():
    s = Sheet(1280, 1010, "Which connections there are", "Every connection of the program with protocol, port and direction: incoming only from your network, outgoing always over encrypted connections, a few only during installation or if switched on, and the ones inside the Pi.")
    s.area(24, 24, 330, 470, "Coming in", "only from your network or VPN")
    s.box(42, 94, 294, 110, "Your browser", ("TCP 8080, HTTP, or", "TCP 8443, HTTPS, after you switch", "encryption on; 8080 then leads there"), "main")
    s.box(42, 224, 294, 90, "Invited guests", ("same ports, only the pages with news", "and data, for 7 to 90 days"), "maybe")
    s.box(42, 334, 294, 90, "SSH", ("not part of Aheadline. For you,", "to install and update"))
    s.text(42, 456, ("Nothing listens to the internet.", "Do not open a port in the router."), 14, "ink", 600)
    s.area(480, 24, 320, 470, "Aheadline on the Pi", "user pi, folder ~/aheadline")
    s.box(498, 94, 284, 84, "Main program", ("the only part that listens, and", "the one that talks to the sites"), "main")
    s.box(498, 222, 134, 78, "Hands", ("stdin, stdout",))
    s.box(648, 222, 134, 78, "Desk", ("Unix socket",))
    s.store(498, 328, 134, 100, "SQLite", ("one file",))
    s.box(648, 334, 134, 90, "wireproxy", ("127.0.0.1, free", "port, password"), "maybe")
    s.way([(565, 178), (565, 222)], "", both=True)
    s.way([(715, 178), (715, 222)], "", both=True)
    s.way([(640, 178), (640, 316), (590, 316), (590, 332)], "data")
    s.text(498, 462, "No other port is open on the Pi.", 14, "ink", 600)
    s.way([(336, 136), (498, 136)], "main")
    s.way([(336, 269), (416, 269), (416, 156), (498, 156)], "maybe")
    s.area(926, 24, 330, 962, "Going out", "certificates are always checked")
    rows = (("Sources of data", ("TCP 443, HTTPS; three live streams:", "WSS (Bluesky, EMSC), SSE (Wikipedia)"), ""),
            ("Your WireGuard server", ("UDP, port of your server. The sources", "go through it, nothing else"), "maybe"),
            ("Language model", ("TCP 443 to the provider you choose, or", "Ollama in your network. Headlines,", "signals and your questions"), "maybe"),
            ("Price list of models", ("TCP 443 to openrouter.ai, only to", "estimate the cost"), "maybe"),
            ("Phone", ("TCP 443 to ntfy.sh or your own ntfy.", "One headline and one sentence"), "maybe"),
            ("Loading a model once", ("TCP 443 to GitHub and the Argos index", "(languages), Hugging Face (meaning),", "GitHub (wireproxy)"), "maybe"),
            ("Installing and updating", ("TCP 443 to pypi.org, github.com and", "Debian. By setup.sh, not by the service"), ""))
    y, middle = 94, []
    for title, lines, kind in rows:
        h = 58 + 19 * len(lines)
        s.box(944, y, 294, h, title, lines, kind)
        middle.append(y + h / 2)
        y += h + 24
    s.way([(782, 136), (944, middle[0])] if middle[0] == 136 else [(782, 136), (860, 136), (860, middle[0]), (944, middle[0])], "main")
    s.way([(782, 379), (838, 379), (838, middle[1]), (944, middle[1])], "maybe")
    for m in middle[2:6]:
        s.add(f'<path d="M882 136V{m}" fill="none" stroke="{{soft}}" stroke-width="1.7" stroke-dasharray="6 5"/>') if m == middle[5] else None
        s.way([(882, m), (944, m)], "maybe")
    s.area(24, 524, 776, 462, "What crosses which line", "")
    lines = (("In", ("the password when you sign in, then a random session number in a cookie that", "scripts cannot read; what you change in the settings")),
             ("Out to sources", ("the name Aheadline with its version, the contact you set, the page asked for;", "for stocks, flights and places also which: tickers, call signs, middle of a region")),
             ("Out to a model", ("headlines, readings, your question; about your places only regions and numbers",)),
             ("Never out", ("password, sessions, other keys, watchlist, the list of your places",)),
             ("Not there at all", ("usage statistics, advertising, content from other sites in your browser",)))
    y = 578
    for who, what in lines:
        s.text(42, y, who, 14.5, "ink", 700)
        s.text(178, y, list(what), 14, "soft")
        y += 34 + 19 * (len(what) - 1) + 8
    s.text(42, 852, ("The sources are asked with pauses in between. A site that answers 429 or 503 gets a longer rest,", "401 and 403 count as a no. No site can redirect Aheadline into your home network, and answers", "have a size limit."), 14, "ink")
    legend(s, 42, 954)
    return s


def pipeline():
    s = Sheet(1254, 616, "The way of a headline", "Ten steps from a feed to your screen: ask, read, clean, translate, understand, group, bundle to topics, weigh, save, show. Measured values and searches join at step eight.")
    steps = (("Ask", ("when it is due and", "polite, only for what", "changed (ETag)")), ("Read", ("in the process Hands:", "RSS, JSON, tables,", "size limits")), ("Clean", ("plain text, no", "duplicates, nothing", "too old")),
             ("Translate", ("other languages, on", "the Pi, if installed")), ("Understand", ("place, subject,", "companies, ships,", "planes, doubt words")),
             ("Group", ("same rare words and", "same place: one", "story")), ("Bundle", ("stories of one", "development: one", "topic")), ("Weigh", ("certainty from the", "evidence, impact,", "rising or not")),
             ("Save", ("every 5 seconds,", "one transaction,", "SQLite")), ("Show", ("the desk calculates,", "the shelf hands out", "at once")))
    for n, (title, lines) in enumerate(steps):
        x, y = 24 + (n % 5) * 250, 84 + (n // 5) * 230
        kind = "maybe" if title == "Translate" else "main" if title in ("Group", "Weigh") else ""
        s.box(x, y, 206, 116, f"{n + 1}  {title}", lines, kind, 16)
        if n % 5:
            s.way([(x - 44, y + 58), (x, y + 58)], "main")
    s.way([(1127, 200), (1127, 257), (127, 257), (127, 314)], "main")
    s.text(24, 42, "The way of a headline", 20, "ink", 700)
    s.text(24, 64, "from the feed to your screen, usually within the interval of the feed plus a few seconds", 14, "soft")
    s.box(462, 500, 330, 92, "Not headlines, but signs", ("readings with their usual value, searches,", "social posts, prices: they support or question"), "")
    s.way([(627, 500), (627, 430)])
    s.box(1024, 500, 206, 92, "Checked later", ("claims and forecasts", "against what happened"), "")
    s.way([(1127, 430), (1127, 500)], "data")
    s.box(24, 500, 330, 92, "Your corrections", ("place, subject and companies: count at once", "and stay, whatever the rules say"), "")
    s.way([(127, 500), (127, 430)])
    return s


SHEETS = {"architecture": architecture, "connections": connections, "pipeline": pipeline}


def files():
    return {OUT / f"{name}-{look}.svg": sheet().draw(look) for name, sheet in SHEETS.items() for look in LOOK}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    old = [f for f, text in files().items() if not f.exists() or f.read_text(encoding="utf-8") != text]
    if "--check" in sys.argv:
        print("\n".join(f"out of date: {f.name}" for f in old) or "everything is current")
        sys.exit(bool(old))
    for f in old:
        f.write_text(files()[f], encoding="utf-8")
        print("written:", f.name)
