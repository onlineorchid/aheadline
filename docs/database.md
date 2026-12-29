# Database

One SQLite file, `data/aheadline.db`, or `data/radar.db` if you came from newsradar. Mode WAL, one writer (the main program, every five seconds), any number of readers.

## Read it yourself

Open it read only, then nothing can go wrong, also while Aheadline runs:

```python
import json
import sqlite3
import time

db = sqlite3.connect("file:/home/pi/aheadline/data/aheadline.db?mode=ro", uri=True)
since = time.time() - 86400
for story, data in db.execute("SELECT id, data FROM stories WHERE last > ? ORDER BY reach DESC LIMIT 10", (since,)):
    print(story, json.loads(data)["title"])
```

On the command line, `.venv/bin/python -m aheadline stories --json` gives the same without knowing the tables. For another program or a language model, a read-only copy is best: `.venv/bin/python -m aheadline backup` writes one to `data/backup`.

Times are seconds since 1970 (UTC). Columns named `data` hold JSON; their content may change from version to version.

## The main tables

```mermaid
erDiagram
  stories ||--o{ items : "raw headlines, up to 72 h"
  stories ||--o| archive : "best headlines, kept"
  stories ||--o| story_ai : "written by a model"
  stories ||--o| story_search : "full text"
  stories ||--o| fixes : "your corrections"
  stories ||--o{ pulse : "standing per hour"
  stories ||--o{ forecasts : "chances"
  stories ||--o| deals : "takeovers"
  things ||--o{ links : "a"
  things ||--o{ links : "b"
  stories {
    int id
    real first
    real last
    real reach
    json data
  }
  items {
    text source
    text key
    real ts
    text text
    text url
    text outlet
    int story
  }
  gauges {
    text source
    text key
    real ts
    json data
  }
  sensors {
    text source
    text key
    text country
    int severity
    int certainty
    real value
    real normal
  }
  prices {
    text series
    text country
    real ts
    real value
  }
  things {
    text id
    text kind
    text name
    real lat
    real lon
  }
  links {
    text a
    text b
    text kind
    real weight
  }
  stakes {
    text owner
    text owned
    real share
    text source
  }
```

`things` and `links` form a small graph: a place, its region, country, brands, owner, port and goods are things, and links tie them together. Companies and investors come in through `stakes`.

## All tables

<!-- made: tables -->
| Table | Columns | What is in it | How long |
| --- | --- | --- | --- |
| `items` | `source`, `key`, `ts`, `text`, `url`, `outlet`, `title`, `story`, `original` | What came in: headlines, posts, edits, filings. Raw material for stories and early signals | 6 to 72 hours, depending on the source; headlines of a story move to `archive` |
| `stories` | `id`, `first`, `last`, `reach`, `data` | One row per story: place, topic, companies, certainty, impact, headlines, state | for good, or as long as set under Storage |
| `archive` | `story`, `data` | The best headlines of older stories | like the story |
| `story_search` | `title`, `more` | Full-text index over titles and words of all stories (SQLite FTS5) | like the story |
| `story_ai` | `id`, `ts`, `articles`, `data` | What a language model wrote about a story | like the story |
| `kin` | `story`, `ts`, `data` | Similar older stories, found by meaning | 30 days |
| `deals` | `story`, `ts`, `data` | Takeovers and stakes recognised in headlines | 400 days |
| `pulse` | `hour`, `topic`, `data` | Standing of the biggest topics, hour by hour. Basis of Rising and of the forecasts | 35 days |
| `forecasts` | `id`, `ref`, `made`, `due`, `kind`, `title`, `p`, `base`, `data`, `checked`, `result` | Every chance that was given, when it is due and what came of it | 400 days |
| `claims` | `id`, `ref`, `ts`, `kind`, `title`, `certainty`, `impact`, `data`, `checked`, `result` | What was claimed about certainty, signals and prices, and the result of the later check | for good |
| `fixes` | `story`, `ts`, `data`, `title` | Your corrections | like the story |
| `reviews` | `id`, `ts`, `story`, `drawn`, `wrong`, `data` | Stories you judged, drawn by chance or while reading. Basis of the accuracy | for good |
| `alerts` | `id`, `ts`, `topic`, `status`, `kinds`, `score`, `terms`, `outlets`, `news_ts`, `evidence` | Early signals with their evidence | until you delete them |
| `volume` | `source`, `hour`, `n` | Items per source and hour, to notice silence | with the early signals |
| `baseline` | `kind`, `term`, `mean` | How often a word usually appears, per kind of source | renewed constantly |
| `searched` | `day`, `place`, `term`, `n` | What was searched for, per day and country, to recognise routine | 60 days |
| `notes` | `source`, `key`, `first`, `ts`, `data` | Records that are not stories: searches, exploited holes, calendars, listings, travel warnings | 60 days |
| `sensors` | `source`, `key`, `begin`, `ts`, `title`, `severity`, `certainty`, `country`, `lat`, `lon`, `value`, `normal`, `url`, `data` | Readings that deserve attention, with usual value, severity and certainty | as long as stories |
| `gauges` | `source`, `key`, `ts`, `data` | The latest value of everything that is measured, with its usual value and trend | 45 days |
| `prices` | `series`, `country`, `ts`, `value`, `low`, `high` | Time series: energy, daily closing prices, counts of articles, own counts | about four years; own counts 45 days, article counts 60 days; the long daily series stay |
| `quotes` | `ticker`, `ts`, `price`, `currency`, `data`, `closes` | Latest prices of stocks, currencies and indices | 30 days |
| `vehicles` | `id`, `checked`, `info` | Ships and planes that a story names or that sent an emergency code | as long as stories; military 72 hours |
| `tracks` | `vehicle`, `ts`, `lat`, `lon` | Their positions | as long as stories; military 36 hours |
| `stakes` | `owner`, `owned`, `share`, `kind`, `since`, `source`, `ts`, `url` | Who owns how much of whom, with the source | renewed; about every two weeks or once a quarter |
| `things` | `id`, `kind`, `name`, `country`, `lat`, `lon`, `data`, `source`, `ts` | Your own places, their regions, brands and owners | until you remove them |
| `links` | `a`, `b`, `kind`, `weight`, `source`, `ts` | What ties these things together, with a weight | until you remove them |
| `briefings` | `ts`, `data` | Briefings | as long as stories |
| `llm_calls` | `day`, `job`, `model`, `input`, `output`, `calls` | Tokens per day, job and model. Basis of the daily limit and the cost | for good, a few rows a day |
| `health` | `source`, `kind`, `state`, `last_item`, `restarts`, `error` | State of each source | current |
| `feed_health` | `source`, `part`, `first`, `last_try`, `last_ok`, `newest`, `gap`, `fails`, `since`, `error` | State of each single feed, across restarts | current |
| `sent` | `ref`, `ts` | Which developments already caused a message to the phone | as long as stories |
| `meta` | `key`, `value` | Small facts about the database itself | current |
<!-- end: tables -->

"Like the story" and "as long as stories" follow `archive_days` in the settings; the standard is for good. If less than 1.5 GB are free, stories older than 30 days go.

A second small file, `data/meaning/vectors.db`, exists only if the meaning of headlines is switched on.

Author names are not stored in a field of their own, but links to posts contain the account. Posts deleted on Bluesky are deleted here too, except copies already saved in an alert.
