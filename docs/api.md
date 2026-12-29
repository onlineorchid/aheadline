# Web API

The page talks to these addresses, and so can you. There is no promise that they stay the same between versions; for something lasting, read the [database](database.md) or use the [command line](configuration.md#commands).

## Sign in

```python
import requests

base, s = "http://raspberrypi.local:8080", requests.Session()
s.headers["X-Aheadline"] = "1"                                  # needed for every POST
s.post(f"{base}/api/login", json={"password": "..."}).raise_for_status()
print(s.get(f"{base}/api/overview", params={"hours": 24, "view": ""}).json().keys())
```

- The answer to the sign-in sets a cookie. It ends after 30 days without a visit, and after 180 days in any case.
- Every POST needs the header `X-Aheadline: 1`. Browsers do not let other sites send it, which protects you against forged requests.
- Errors come as `{"error": "..."}` with status 400, 401, 403, 429 or 500.
- Pages come from the shelf. The header `X-State` says from when they are (`at`), and `"coming": true` means that a newer one is being made: ask again in a moment.
- What takes long answers with `{"job": "..."}`. Ask `/api/job/<id>` until `done` is true.

## Addresses

"Who": *everybody* works without signing in, *you and guests* also for invited [guests](guests.md), *you* only for the owner.

<!-- made: routes -->
| Method | Address | What it does | Who |
| --- | --- | --- | --- |
| GET | `/` | The page itself, a single HTML file. Everything else is loaded by its scripts. | everybody |
| GET | `/static/{edition}/{name}` | Scripts, styles, fonts and maps of the page. With an edition in the address the browser may keep them for a year. | everybody |
| GET | `/static/{name}` | Scripts, styles, fonts and maps of the page. With an edition in the address the browser may keep them for a year. | everybody |
| GET | `/api/about` | Owner, licence, sources and software, with what each may be used for. | you and guests |
| GET | `/api/accuracy` | How often the program was right in the stories you checked, with the range of uncertainty. | you |
| GET | `/api/ahead` | The page Next 24 hours. Always from the last day and without a view, so that forecasts stay comparable. | you and guests |
| POST | `/api/alerts/test` | Send a test message to the phone. | you |
| POST | `/api/ask` | A question about what is on the page. Runs as a job. | you |
| POST | `/api/briefing` | Write a briefing now. Runs as a job. | you |
| GET | `/api/briefings` | The briefings written so far. | you |
| GET | `/api/check` | A story by chance to look at, with what Aheadline says about it. | you |
| POST | `/api/check` | What you say about a story: all right, or what is wrong. Counts at once. | you |
| GET | `/api/companies` | All companies we know, page by page, with prices for those on the screen. | you and guests |
| GET | `/api/coverage` | How evenly the world is covered: which kinds of data arrive from which region. | you and guests |
| POST | `/api/discover` | Which feeds does this website offer? | you |
| GET | `/api/energy` | Prices of electricity, gas and fuel per country, and the world market. | you and guests |
| GET | `/api/energy/{series}/{country}` | One price in one country over time. | you |
| POST | `/api/feedback` | A few words of a guest to the owner. | you and guests |
| GET | `/api/guests` | The invitations, what guests wrote, and what sharing the page means for the sources. | you |
| POST | `/api/guests` | Make or remove an invitation. The code is shown once. | you |
| GET | `/api/health` | The true state of every feed, with the reason and a way to fix it. | you |
| GET | `/api/hello` | Is a password set, and are you signed in? The only thing that is told to strangers, besides an imprint. | everybody |
| GET | `/api/investors` | Families, family offices and capital firms with their listed holdings, and which of them are in the news. | you and guests |
| GET | `/api/job/{id}` | How far a long job is, and its result. | you |
| POST | `/api/key` | Save a free key of a source, for example for gas storages. | you |
| GET | `/api/llm` | The language model: provider, use today, cost, last error. | you |
| POST | `/api/llm/estimate` | What the settings in the form would cost. | you |
| POST | `/api/llm/key` | Save or remove the key of a provider. It is never sent back. | you |
| POST | `/api/llm/models` | The models that a provider offers. | you |
| POST | `/api/llm/test` | One short question to the model, to see that it works. | you |
| GET | `/api/log` | New lines of the log since number `after`. | you |
| POST | `/api/login` | Sign in with the password or an invitation. Answers with a session cookie. | everybody |
| POST | `/api/logout` | End this session. | you and guests |
| GET | `/api/meaning` | The small model that compares headlines by meaning: installed, on, how much it knows. | you |
| POST | `/api/meaning` | Install the model if it is missing, switch it on or off, or remove it. | you |
| GET | `/api/meta` | What the page needs at the start: views, names, versions, which parts are switched on. | you and guests |
| GET | `/api/money` | Who owns whom. With t: one company, its owners, its holdings, and the stocks that move with it. Without: the newest deals and filings. | you and guests |
| POST | `/api/oops` | Errors of the page itself, so that they are in the report. | you and guests |
| GET | `/api/overview` | The heart of the page: topics, countries, big, rising, just in, searches and readings for a time window and a view. | you and guests |
| POST | `/api/password` | Set a new password. All other sessions end. | you |
| GET | `/api/plants` | The regions with your own places, what happens around them, and who is behind them. Not for guests, see door.py. | you |
| POST | `/api/plants` | Remove all your places. | you |
| POST | `/api/plants/file` | A file with places. It is read piece by piece, taken apart in the process that reads the sources, and not kept. | you |
| GET | `/api/plants/{id}` | The regions with your own places, what happens around them, and who is behind them. Not for guests, see door.py. | you |
| POST | `/api/reconnect` | Connect all sources again, and forget that a site had refused. | you |
| GET | `/api/record` | What was claimed and what came of it. | you and guests |
| GET | `/api/report` | One text file for finding errors, without anything personal. | you |
| GET | `/api/search` | Search all stories ever kept. | you and guests |
| GET | `/api/sessions` | Where you are signed in. | you |
| POST | `/api/sessions/end` | Sign out one device, or all others. | you |
| GET | `/api/settings` | All settings, with secrets replaced by a mark. | you |
| POST | `/api/settings` | Change settings. They are checked before they are saved, and the old file is kept. | you |
| GET | `/api/ships` | Ships in the Baltic Sea right now, for the map. | you and guests |
| GET | `/api/story/{id}` | One story with its headlines, evidence, companies, effects, similar cases and links. | you and guests |
| POST | `/api/story/{id}/analysis` | A closer look at one story by the language model, when somebody opens it. | you |
| GET | `/api/supply` | The map of materials and products, with what is under strain now. | you and guests |
| GET | `/api/supply/{thing}` | What matters for one material or product now, also from far up the chain. | you and guests |
| GET | `/api/system` | State of the program and the computer: memory, load, speed, processes, disk. | you |
| POST | `/api/test` | Try a source or a single feed right now, before you rely on it. | you |
| GET | `/api/translate` | Translation: installed languages, and which feeds wait for one. | you |
| POST | `/api/translate/install` | Load or remove a language. Runs as a job. | you |
| POST | `/api/translate/switch` | Switch translation on or off. | you |
| POST | `/api/translate/try` | Translate one sentence, to see how good it is. | you |
| GET | `/api/tunnel` | The WireGuard tunnel: state, addresses, public key. No secrets. | you |
| POST | `/api/tunnel` | Install the helper, make a key, save the server, or forget everything. Keys are never sent back. | you |
| POST | `/api/tunnel/compare` | Try every source from home and through the tunnel. Runs as a job. | you |
| POST | `/api/tunnel/test` | Which address do the sites see, from home and through the tunnel? | you |
| GET | `/api/vitals` | Everything that is measured, with its usual value. | you and guests |
| GET | `/api/web` | The web of connections, whole or around one thing. | you and guests |
| POST | `/api/web/analysis` | What the unexpected links could mean, in a few sentences by the language model. | you |
| GET | `/api/web/find` | Find a thing in the web by its name. | you and guests |
| GET | `/api/web/hidden` | Links between topics that do not look related. | you and guests |
| GET | `/api/web/path` | How two things are connected, step by step. | you and guests |
| GET | `/api/whatif` | What follows if a country, a sea route or a material drops out. Without a question: what one can ask. | you and guests |
<!-- end: routes -->
