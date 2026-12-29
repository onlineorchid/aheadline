# Architecture

## The picture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/architecture-dark.svg">
  <img src="images/architecture-light.svg" alt="Free sources on the left, the Raspberry Pi with main program, helpers and database in the middle, browser, phone and language model on the right">
</picture>

Aheadline is one Python program that runs as one systemd service. There is no cloud, no message broker, no container and no database server. A Raspberry Pi 4 with 2 GB is enough, because work is split by one question: **may somebody be waiting for it?**

## Three processes

A Pi has four processor cores, but a Python program uses one at a time. So the work is spread over three processes:

| Process | File | What it does | What it may not do |
|---|---|---|---|
| **Main program** | `app.py`, `web.py` | Asks the sources, decides, writes the database, answers the browser, holds keys and sessions | Nothing that takes long |
| **Hands** | `hands.py` | Reads what the sources sent: feeds, large tables, filings. Gets bytes, gives back plain lists | No database, no network, no keys |
| **Desk** | `desk.py` | Calculates the pages from the database and packs them | Writes nothing to the database, goes to no site, knows no key |

Three more start only if you use them: translation (`translate.py`), the meaning of headlines (`meaning.py`), and the WireGuard client wireproxy (`tunnel.py`).

```mermaid
flowchart TB
  subgraph service["systemd service aheadline"]
    main["Main program<br/>app.py + web.py<br/>asyncio, one event loop"]
    writer["Writer thread<br/>every 5 seconds"]
    hands["Hands<br/>hands.py"]
    desk["Desk<br/>desk.py"]
    translate["Translation<br/>translate.py"]
    meaning["Meaning<br/>meaning.py"]
    proxy["wireproxy"]
  end
  db[("SQLite<br/>WAL")]
  main -- "stdin, stdout<br/>one job at a time" --> hands
  main -- "Unix socket<br/>HTTP" --> desk
  main --> writer --> db
  desk -- "read only" --> db
  main -. "stdin, stdout" .-> translate
  main -. "stdin, stdout" .-> meaning
  main -. "127.0.0.1" .-> proxy
```

**If one fails.** Hands and Desk are started again. If the Desk does not stay up, the main program calculates the pages itself: slower, but complete. A source that fails is restarted alone, with growing pauses. If the whole program hangs, systemd notices after five minutes without a sign of life and starts it again.

## The way of a headline

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/pipeline-dark.svg">
  <img src="images/pipeline-light.svg" alt="Ten steps from the feed to the screen">
</picture>

| Step | Where | What happens |
|---|---|---|
| Ask | `sources/`, `net.py` | Every source runs by itself and asks when it is due. `net.py` keeps the pauses per site, remembers a no, and chooses the way: directly or through the tunnel |
| Read | `hands.py`, `sources/*.digest` | Large answers are taken apart in their own process, with a limit for their size |
| Clean | `core.py`, `app.py` | One `Item` per headline: key, text, time, outlet, address. Duplicates and old ones go |
| Translate | `translate.py` | Only for installed languages. The original stays with it |
| Understand | `analyse.py` | Place, subject, companies, ships and planes, words of doubt |
| Group | `stories.py` | Same rare words and a fitting place: one story |
| Bundle | `stories.py`, `momentum.py` | Stories of one development become one topic |
| Weigh | `stories.py`, `impact.py`, `momentum.py`, `converge.py` | Certainty, impact, big, rising, several signs in one place |
| Save | `store.py` | One transaction every five seconds, one writer |
| Show | `desk.py`, `shelf.py`, `views.py` | The Desk calculates, the shelf hands out |

Readings, prices and searches come the same way, but become *gauges*, *sensors*, *prices* and *notes* instead of stories. They are compared with their usual value (`usual.py`) and may support a story, raise a question, or stand for themselves.

## The way of a click

Whoever opens a page never waits for a calculation. The shelf (`shelf.py`) holds finished, compressed pages, also after a restart.

```mermaid
sequenceDiagram
  participant B as Browser
  participant M as Main program
  participant S as Shelf
  participant D as Desk
  participant DB as SQLite
  B->>M: GET /api/overview (session cookie)
  M->>M: session valid? guest allowed?
  M->>S: finished page?
  alt lies there and is fresh
    S-->>B: at once
  else is old
    S-->>B: the old one, marked "newer is coming"
    M->>D: please calculate
    D->>DB: read
    D-->>S: finished, compressed
    B->>M: asks again a moment later
    S-->>B: the new one, or "not changed"
  end
```

While somebody is looking, the picture of the world is renewed in the background (`ready.py`). The browser keeps what it has seen and asks with an ETag, so unchanged pages cost a few bytes.

## Decisions behind it

| Decision | Why |
|---|---|
| **SQLite, one writer** | No server to look after, one file to copy, and full-text search is built in. Readers never block the writer (WAL) |
| **Processes instead of threads** | Python calculates in one thread at a time. A click must not wait for a 40 MB file |
| **Everything polls** | Free sources offer no push, with three exceptions: Bluesky, EMSC and Wikipedia are live streams |
| **Rules first, model second** | Rules are free, fast, the same every time and can be explained. A model only words, summarises and suggests, and its answers are checked field by field |
| **No framework in the browser** | Plain JavaScript modules, no build step, nothing loaded from other sites. That allows the strictest content policy |
| **Data files instead of tables** | Supply chains, companies and places are text files in `aheadline/data`, so they can be read, checked and corrected |

## Files

```
aheadline/
  __main__.py        command line
  *.py               see the table below
  sources/           one file per type of source; the file name is the type
  data/              built-in knowledge: places, companies, supply chains, cases, themes
  static/            the page: HTML, CSS, JavaScript modules, maps, font
config.default.yaml  all settings with comments; setup.sh makes config.yaml from it
aheadline.service    the systemd service with its limits
setup.sh             installs, updates, takes over newsradar, removes
scripts/             documentation and package
tests/               tests, with stand-ins for all sources (standins.py)
docs/                what you are reading
```

What appears while it runs, and is never part of the repository:

```
config.yaml          your settings (config.yaml.bak: before the last change)
.env                 optional secrets
.venv/               Python packages
data/
  aheadline.db       the database (radar.db if you came from newsradar), with -wal and -shm beside it
  web.json           password, as a slow hash
  sessions.json      fingerprints of the sessions
  guests.json        invitations, also only as fingerprints
  keys.json          keys of language models and sources
  wireguard.json     keys of the tunnel
  feedback.jsonl     what guests wrote
  tls/               certificate for encryption, if switched on
  translate/ meaning/ bin/   models and wireproxy, if installed
  pages.gz           finished pages, for the first moment after a restart
  words.gz           what the stories remember about words
  themes.yaml        your version of the rules of effect
  backup/            weekly copy of database and settings
  aheadline.log*     log, at most five files of 2 MB
```

### Modules

<!-- made: modules -->
| File | What it does |
| --- | --- |
| `__main__.py` | python -m aheadline run \| check \| status \| alerts \| stories \| types \| password \| backup \| folder \| upgrade |
| `ahead.py` | Next 24 hours: what is planned, what models expect, which topics will probably grow, and what may follow from it. |
| `analyse.py` | Reads a headline and says where it happens, what it is about and which stocks it touches. |
| `app.py` | Runs every enabled source side by side, feeds the detector and the stories, and serves the web page. |
| `arcgis.py` | Questions to public ArcGIS services, such as the ship counts of the IMF. |
| `cables.py` | Undersea cables: which ones could a story be about? |
| `cases.py` | Has something like this happened before, and what followed? |
| `config.py` | Reads, checks and changes config.yaml. Changes keep your comments and a backup of the old file. |
| `converge.py` | Where several independent signs point to the same place at the same time. |
| `core.py` | The contract between sources and the rest of the program. |
| `coverage.py` | How evenly the world is covered: which channels deliver data for each region right now. |
| `cyber.py` | The board of the view Cyber & Tech: which big services work, which holes attackers use, whom the gangs name. |
| `desk.py` | The desk: a process of its own that calculates the pages. |
| `detect.py` | Finds topics that suddenly occupy many people and checks whether the news already has them. |
| `digest.py` | The situation in a few lines, and the briefing: which topics matter now, sorted by area, and what changed since last time. |
| `discover.py` | Finds the feeds of a website: named on the page, linked from it, or at one of the usual addresses. |
| `door.py` | The front door: password, sessions, the brake for guessing, and an optional certificate for encrypted connections. |
| `energy.py` | What the Energy page shows: which prices exist, in which unit, and what they are compared with. |
| `events.py` | Puts stories about the same development together: the strike, the reactions to it, the flights cancelled because of it. |
| `facts.py` | Where every value comes from, and how far it can be trusted. One list, so that every page says the same. |
| `fixes.py` | What you correct by hand, and how often Aheadline was right when you looked. |
| `fresh.py` | What came in during the last hours, newest first: a live picture instead of a ranking. |
| `graph.py` | The web of connections: how topics, countries, companies, themes, ships, people and measurements hang together. |
| `hands.py` | A process of its own that reads what the sources send: feeds, large tables, filings. |
| `health.py` | Is a source really working? Keeps the facts per feed, turns them into a state and a plain reason, and writes the report. |
| `impact.py` | What an item usually affects, whether other signals already react, and how certain it is. |
| `incidents.py` | Finds the plane behind a story. 'Fire on board: flight lands in Newfoundland' names no flight number, but we may have followed an airliner that sent an emergency code and landed there an hour before. |
| `interest.py` | What people look for and talk about: Google searches, Bluesky and Mastodon, matched with the stories. |
| `investors.py` | Families, people, family offices and capital firms: who they are, who stands behind them and what they hold. |
| `jsonstat.py` | Reads JSON-stat, the format in which Eurostat gives its tables. |
| `keep.py` | Keeps the program alive and its data whole: jobs that start again after an error, a sign of life for the system, a limit for downloads, and a database that is checked after a power cut and copied once a week. |
| `licences.py` | Whose work is inside Aheadline, and what it may be used for. |
| `listings.py` | Which companies are listed, so that a new giant such as SpaceX does not go unnoticed. |
| `llm.py` | Optional: lets a language model improve stories, write briefings and answer questions. |
| `meaning.py` | Understands what headlines mean, in 100 languages, with a small transformer on your own computer. Optional. |
| `momentum.py` | The engine behind Big stories and Rising: how large a topic is, and how fast it gains. |
| `net.py` | How Aheadline behaves towards the sites it reads: one name, few requests, and it waits when it is asked to. |
| `noise.py` | Which stories are worth your time? Everything stays, but what hardly matters waits behind one click. |
| `notify.py` | Optional messages to your phone through ntfy (free app, no account). Off until you switch it on. |
| `outage.py` | Who is down? Telecom operators, payment, security and consumer services, from three independent sides. |
| `owners.py` | Follow the money: who owns whom, who buys whom, and which stocks really move together. |
| `planes.py` | Positions of aircraft from adsb.fi, a network of volunteers. Free for private use; the page names and links it. |
| `plants.py` | Your own places: factories, mills, warehouses or shops that matter to you, and what they are tied to. |
| `ready.py` | Keeps the pictures of the world ready, from which all pages are made, so that nobody waits for a calculation. |
| `record.py` | The track record: writes down what the program claimed, and checks later whether it came true. |
| `seas.py` | Sea areas: where they are, how reports call them, and which countries lie there. |
| `shelf.py` | The shelf: finished pages, packed and ready to send. |
| `store.py` | SQLite storage. One file, one writer. |
| `stories.py` | Groups articles from many outlets into stories, so 200 headlines about one event become one entry. |
| `supply.py` | From raw material to product: what is made from what, which countries make it, and which companies need or sell it. |
| `terms.py` | Turn a text into the words and word pairs we count. Tuned for English and German. |
| `translate.py` | Translates foreign headlines into English on your own computer, with the open models of Argos Translate. |
| `tunnel.py` | An optional WireGuard tunnel for the sources only. |
| `usual.py` | What is normal? Compares a reading with its own past, so that a deviation means something. |
| `views.py` | Views: the same data, looked at with different eyes. A view never hides or drops anything, it changes the order and says why. |
| `vitals.py` | How the world runs right now compared with the usual: sea, ports, air, rail, roads, water and weather. |
| `web.py` | The web page: dashboard, settings and system status, protected by a password. |
| `whatif.py` | What if a country, a sea route or a material drops out? Follows the loss through the supply chains, step by step. |
<!-- end: modules -->

## Limits by design

- One household. Sessions, views and settings belong to one owner; guests only look.
- One computer. The database is a local file, so a second Pi would not make it faster.
- About 110 topics at once and 25,000 own places. Beyond that a Pi 4 gets slow.
