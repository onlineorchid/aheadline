# Configuration

Nearly everything can be changed in the page under **Settings**. The same settings are in `config.yaml`, which you can edit by hand or in the page under Settings, Settings files. Comments stay. Every change is checked first, and the file before it is kept as `config.yaml.bak`. After editing by hand: `sudo systemctl restart aheadline`.

Everything personal is in `config.yaml` and in the folder `data`. Both are ignored by git, so they cannot end up in the repository.

## The blocks

| Block | What it sets | Standard |
|---|---|---|
| `contact` | Email or web address told to the sites that are read. Wikipedia and the SEC ask for one | empty |
| `database` | Where the database is. Everything else that is saved lies in the same folder | `data/aheadline.db` |
| `web` | `port`, `https` and `https_port`, `shared`, `public`, `imprint`, `privacy` | 8080, no encryption, not shared |
| `regions` | How much each region of the world counts in the ranking. 0 hides it from the ranking | 0.5 to 1.0 |
| `watchlist` | An official record that contains one of these words alerts at once | empty |
| `stocks` | `follow`: keep on top. `extra`: companies the built-in list lacks | empty |
| `views` | What a view puts first: `topics`, `words`, `stocks`, `places`, `themes`, `blocks` | Investing, Cyber & Tech, Fashion retail |
| `translate` | Languages translated on the Pi | none |
| `meaning` | The small model that compares headlines by meaning | off |
| `archive_days` | How long stories are kept. 0 means for good | 0 |
| `alerts` | Messages to your phone | off |
| `wireguard` | Send the sources through your own server | off |
| `llm` | Language model: `provider`, `model`, `daily_tokens` | off |
| `detector` | Sensitivity of the early signals | set in the page |
| `sources` | All feeds and sources, see below | 73 |

`config.default.yaml` shows every block with comments. `setup.sh` adds new sources from it at an update and leaves yours alone. A source you deleted does not come back.

## Views

A view changes the order and says why. It never hides or drops anything.

```yaml
views:
  My view:
    topics: {economy: 1.5, cyber: 1.0, culture: 0.1}     # how much each subject counts
    words: [customs, parcel, returns]                    # stories with these words move up
    stocks: [ZAL.DE, ITX.MC]
    places: [BD, VN, TR]
    themes: [Fashion and textiles, Shipping routes]      # names from themes.yaml
    blocks: [signs, odd, effects, stocks, talk, links]   # what the World page shows, and in which order
```

## Feeds

Settings, News feeds. Enter the address of a site, and Aheadline finds the feed. In the file:

```yaml
sources:
  my_feeds:
    type: rss
    kind: news
    interval: 900                  # seconds
    feeds:
      My paper: {url: "https://example.org/rss", country: DE, lang: de}
```

`kind` says how a source is used:

| Kind | Meaning |
|---|---|
| `news` | What is being reported. Becomes stories |
| `records` | Each entry is official and counts by itself |
| `social`, `attention` | Many small events: looks for bursts |
| `trends`, `odds` | Searches, shared links, betting odds |
| `data` | Numbers and positions for the map, the energy page and the vital signs |

`on_map: false` keeps a source out of the stories and the map. `enabled: false` switches it off.

## A web service without a line of code

```yaml
  my_api:
    type: json_api
    kind: records
    url: https://example.org/api/latest
    headers: {Authorization: "Bearer ${MY_KEY}"}   # MY_KEY=... goes in the file .env, then restart
    list: data.items                               # where the list sits in the response
    fields: {key: id, text: [title, summary], url: link, ts: created}
```

Anything else is one small file, see [Development](development.md#add-a-source).

## Secrets

| Secret | Where | How to set it |
|---|---|---|
| Password of the page | `data/web.json`, only as a slow hash | setup, Settings, or `.venv/bin/python -m aheadline password` |
| Keys of language models and of the gas storages | `data/keys.json` | Settings, or `.venv/bin/python -m aheadline key anthropic` |
| WireGuard keys | `data/wireguard.json` | Settings, Connection |
| Anything used as `${NAME}` | `.env` | by hand, one `NAME=value` per line |

These files can only be read by the user that runs Aheadline.

## Your own rules and cases

- `themes.yaml` (Settings, Settings files): what a kind of news typically means and what usually rises or falls. Your version is kept in `data`.
- `data/cases.txt`: past events to compare with, one per line: `2025-04-22 | hack | GB | clothes food | A retailer reports a cyberattack`. The kinds and goods are listed in `aheadline/data/cases.txt`.

## Commands

In the folder `~/aheadline`, as `.venv/bin/python -m aheadline ...`

| Command | What it does |
|---|---|
| `check [name]` | Tests one or all sources live |
| `status` | State and volume of every source |
| `stories [--hours 24] [--json]` | The most important stories |
| `alerts [--all] [--json]` | Early signals with evidence |
| `types` | All types of source with their options |
| `report` | The report for finding errors, as text |
| `backup` | Copies the database and the settings now |
| `folder` | Where the data is |
| `password` | Sets a new password for the page |
| `key <provider>` | Saves a key for a language model |
