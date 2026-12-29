# User guide

*The pictures show invented example data.*

## The pages

At the top right you choose a **view** and the time window. A view, such as "Fashion retail", puts first what matters for it and says why. It never hides or drops anything. Edit them under Settings, Views.

| Page | What it is for |
|---|---|
| World | What matters right now in three lines, with the same numbers on the map. Beside it three lists: **Big stories** nobody can ignore, **Rising**, and **Just in**. Each story with impact, certainty, supply chain and what to expect. The search looks at the current window, Enter searches everything ever kept |
| Rising | Topics that gain faster than before, with the evidence: new outlets per hour, searches, Wikipedia, social networks, betting odds, prices, readings. Beside it places with several signs, and the searches that say something. What was left out as noise is listed with the reason |
| Next 24 hours | Planned dates and exchange hours on one line, which topics will probably grow or fade, what the exchanges have not seen yet, what may follow along the supply chain, and how good these forecasts have been |
| Connections | A web of topics and what they share, starting with the ones that matter most. Drag things where you want them, they stay there; "Tidy up" puts them back. Click for details, double click to move the centre. Lists links you may not expect, and shows how any two things are connected. The second tab, **Supply chains**, shows 72 materials and products from raw material to product, who makes them, and what is under strain now. The third, **What if**, takes a country, a sea route or a material out and follows the loss step by step |
| Markets | Oil, gas, gold, indices, and every company in the news: price, change over 1 day to 1 year, effect of the news. The star keeps one on top. Below: all 1,720 companies with search, industry and country. **Follow the money** shows deals, new large stakes and who holds several companies; a click on any company shows its owners, holdings, place in the supply chain and the stocks that really move with it |
| Vital signs | How the world runs against its usual value: straits and ports, air traffic, GPS interference, military flights, railways and motorways, reservoirs and rivers, weather in 165 places, and what people buy: shopping apps, prices, what the EU imports, currencies. With a map for each field |
| Energy | Electricity, gas, petrol and diesel per country, oil and gas on the world market |
| Briefing | Figures, the topics of each area, and what changed since the last briefing. With a language model also sentences that connect all this |
| Settings | Feeds, sources, translation, views, priorities, watchlist, stocks, sensitivity, language model, messages to your phone, connection, storage, files, password |
| System | True state of every feed with the reason and a way to fix it, how evenly the world is covered, how often Aheadline is right, live log, report to download |

The page belongs in your home network. Do not open the port in your router. For access from outside, use a VPN such as Tailscale or WireGuard. Pages are prepared in the background, so they open at once, and turn current by themselves. After a restart the last picture of every page is there immediately, marked with its time, until the new one is ready.

The view **Cyber & Tech** starts with a board: outages, among 46 services with a status page of their own (AWS, Azure, Microsoft 365, Cloudflare, Okta, Zscaler, Salesforce, Shopify, OpenAI and others), 124 telecom operators from AT&T to Vodafone and Movistar, and 35 payment, security and consumer services such as Netskope, PayPal or WhatsApp. An outage can show in three ways: the company says so, the network is measured as out of reach (IODA, Georgia Tech), or headlines and searches name it. Two that agree count more than one. The board also shows which security holes attackers really use, and whom ransomware gangs claim to have hacked. You can switch this block on for every view with "Choose what is shown here".

With a language model switched on, the field **Ask about this page** stands at the top of every page. It knows what you have open, so "What does this mean for shipping?" works.

## The World page

![What matters right now, the map and the list of big stories](images/world.png)

A circle on the map is a place that a headline names, larger with more outlets. A square is a country, when no exact place is known. Rings and diamonds are readings that are far from their usual value. Click anything for the story behind it, or use "Layers" to choose what is drawn.

![A story with its evidence, what it could mean and your places nearby](images/story.png)

A story shows why it is certain or not, how it went on, what this kind of news usually does, which prices moved since, similar cases from the past and its connections. "Something wrong here?" at its end lets you correct it.

## Less noise

Most news matters only where it happens. Such stories stay, but wait behind one click ("Show 54 minor topics too"): sport and everyday life, local crime, single reports without a wider effect. At most about 110 topics are shown at once. What fits your view, or names a company you follow, is always shown. "Layers" above the map switches minor stories, cables, readings, military planes, sea lanes, railways, motorways and ships on and off.

**Just in** shows what came in during the last 12 hours, newest first: new stories, new developments, readings and prices. A headline follows its story: when a newer good one says something else, it takes over, and "How it went on" shows the ones before. Reports lose half their weight every 8 hours, so a story that has run for days makes room for what happens now.

**Searches** count only if they say something: about a story, about trouble such as a power cut, about a company or your view, or in several countries at once. A word such as "china" is searched everywhere, every day, so it gets its meaning from the headlines beside it or is left out. The same goes for what is on the list again and again, and for a few thousand searches in a large country.

## Big, rising, and the next 24 hours

![What is planned, which topics will probably grow, and what the exchanges have not seen yet](images/ahead.png)

All three use the same engine, which counts and does not judge wording:

- **Big** is how many different outlets report something, from how many of seven world regions, together with its impact. It does not depend on your priorities.
- **Rising** is the increment. An outlet counts only when it reports a topic for the first time, copies of the same agency text count less, and the pace is compared with the 24 hours before, as a share of everything written in the same hours. So a night, a weekend or a broken feed does not look like a trend. One channel alone is not enough: others must agree, or many outlets from several parts of the world.
- **Next 24 hours** starts from how often topics usually go on, corrected by what Aheadline has seen itself (it notes the standing of the 80 biggest topics every hour). Every chance is written down and checked a day later. The table at the bottom of the page shows whether 60% really means 60%. Until about 20 checks per kind, treat the numbers as first guesses.

A language model may put the outlook into words. It cannot change a chance.

## Connections

![The web of topics and what they share](images/connections.png)

The first picture shows the topics that matter most, from as many places as possible, and no topic takes more than a quarter of it. Topics hang together through countries, companies, themes, people, ships and planes, undersea cables, searches and measured signals. "Unexpected links" are pairs from different places or subjects that share something rare (the same person, ship or company), or form a chain: a flood in Bangladesh touches fashion, fashion touches Zalando, and another story is about Zalando. Solid lines are said in a headline or measured, dashed lines are a rule of thumb. A link is only "strong" if both topics are well reported and share a ship, a flight or several facts; a chain is always "loose". Whatever nearly everybody mentions is faded and never counts as a link, because it connects everything and explains nothing. A link is a hint to look closer, not a proof.

## Supply chains and owners

![Materials and products from raw material to shop, with what is under strain now](images/chains.png)

- **Supply chains:** `data/supply.json` holds 72 things from cotton, oil and gallium to clothes, chips and cars. Shares of countries come from the US Geological Survey (2026 edition), Our World in Data, USDA, FAO and WTO; a few are own estimates and marked so. A story reaches the chains in four ways, from strong to weak: its headline names the thing and it happens where much of it is made, or it is about the world market; a **sea route** is hit that the thing needs, with the share that passes there (20% of the oil through Hormuz); mines, plants or exports stop in a country that makes much of it; or its subject usually moves it, such as the war in Ukraine oil and gas. From there the effect travels along the chain and gets weaker with every step. Choose "Clothes and shoes" to see what matters for it now and by which way, for example Hormuz through oil, plastics, polyester and yarn. The links are typical. What one company buys from whom is not public.
- **Investors:** `data/investors.txt` holds 186 families, people, family offices, funds and states: who stands behind them, what they do, their large stakes and a link to the source. It changes slowly, so Aheadline checks it once a quarter: stakes from Wikidata, and the complete list of American shares from form 13F at the SEC, with what was bought and sold since the quarter before. Connections, Investors shows all; in the web of connections they tie companies together.
- **Owners:** Wikidata (about a day for all companies, renewed every two weeks), stakes above 5% reported to the SEC, and a starter list of about 170 well-known owners with rounded shares. The label beside each stake says which.
- **Moves with:** the correlation of daily prices over 120 days without the general market. It shows that two prices react to the same things, not that one moves the other.

## Your own places

![Regions with your own places and the signs around them](images/places.png)

Factories, mills, warehouses or shops that matter to you belong on the tab **Your places** under Connections. Add a CSV file there: a download from [Open Supply Hub](https://opensupplyhub.org/facilities) (search, sign in for free, Download, CSV; 5,000 places per free account) or your own table with the columns `name, lat, lng, country` and, if you like, `workers, owner, brand, type`. Files can be added one after the other. Up to 25,000 places work.

Every place is tied to its region, country, the brands that name it, its owner, the listed companies and investors behind them, the nearest port that is counted, and the goods it makes. In the database these are two tables, `things` and `links`, which you can also read yourself.

Around each region of about 60 km, signs of different kinds are put side by side:

| Sign | From | Label |
|---|---|---|
| Stories nearby, or about the whole country if they concern work, power, ports, customs or disasters | your feeds | reported |
| Heavy rain, storm and heat (also with humidity, as wet-bulb temperature) of the next days; flood-prone places count one level more | Open-Meteo, limits of weather services | derived |
| Fine dust, compared with the usual of the month | Copernicus through Open-Meteo | derived |
| Heat within 600 m of a place, seen by satellites. Places where it is hot every few days are left out | NASA FIRMS | estimated |
| Rivers, the nearest port, networks that are down (often a power cut) | what Aheadline measures anyway | measured, derived |
| A falling currency, a changed travel warning | currency-api, German Foreign Office | reported |

**One sign is a hint, two of different kinds are a signal.** Ten stories are still one kind. The calendar "When factories stand still" knows the public holidays of 77 countries until 2029 and adds how long factories usually close around them; that part is an estimate.

The list stays on the Pi. Contact details in the file are not read, the file is not kept, guests cannot see your places, the report does not contain them, and a language model gets names of regions and numbers only, and only when you ask on this page. That a company names a place comes from its public lists of suppliers. It does not say how much it buys there, or whether it still does.

## Vital signs

![Readings that are far from their usual value](images/vitals.png)

| Signal | How current | From |
|---|---|---|
| Ships through 28 straits and canals | about a week late | IMF PortWatch |
| Outages of 21 cloud and online services | 7 minutes | their own status pages |
| Damaged undersea cables | with the news | headlines, matched with 90 cables |
| Security holes in use | 3 hours | CISA, US cyber agency |
| Claims by ransomware gangs, not confirmed | 1 hour | Ransomware.live |
| Searches, trending topics, shared news | 15 to 30 minutes | Google Trends, Bluesky, Mastodon |
| Countries losing their internet connection (very small ones only if two sensors agree) | minutes | IODA, Georgia Tech |
| Airliners that send an emergency code, followed until they land | 2 minutes | adsb.fi |
| Air traffic in 31 areas, and how many planes have GPS trouble | 30 minutes | adsb.fi |
| Military tankers, radar, reconnaissance and transport planes that transmit | 5 minutes | adsb.fi |
| US Navy by sea area | weekly | USNI News |
| Ships and goods in 91 ports, and ships at all ports of every country with a coast | about a week late | IMF PortWatch |
| 48 large rivers on all continents, against twelve earlier years; a model | daily | GloFAS through Open-Meteo |
| Trains late or cancelled in the Netherlands, France, Spain, Finland, Poland and Bulgaria | 15 minutes | the railways' open data |
| Wikipedia articles that suddenly many read, 17 languages | daily | Wikimedia |
| Economic calendar, rocket launches | 4 hours | Forex Factory, The Space Devs |
| Freighters, tankers and warships in the Baltic Sea | 15 minutes | Digitraffic |
| Delays and closures at US airports | 10 minutes | FAA |
| Temperature and rain in 165 places, storms ahead | 6 hours | Open-Meteo |
| Reservoirs of Spain and Norway | weekly | MITECO, NVE |
| Rhine, Elbe, Danube, Oder | 2 hours | PEGELONLINE |
| Railways in Switzerland and Belgium, motorways in Germany | 10 to 30 minutes | SBB, iRail, Autobahn GmbH |
| Solar storms | 30 minutes | NOAA |
| Unusual moves of oil, gas, gold, indices | 30 minutes | Yahoo Finance |
| Countries with far more news than usual | live, after 3 days of learning | your own data |

**What is usual?** Straits, ports, reservoirs and rivers come with years of data. For everything Aheadline counts itself (planes, GPS, military flights, the Baltic, trains, roads) the usual value is the median of the same time of day in the past four weeks. That needs four days. Until then a reading is shown as "learning" and never called unusual. The last 12 hours do not count, so that an event does not become its own normal.

**Several signs, one place:** when independent kinds of signs point to the same country at the same time, such as an empty sky, jammed GPS and missing ships, Aheadline says so. Only different kinds count, and only those that one cause could explain. "Few reports yet" marks the interesting ones: measured, but hardly written about.

## Energy prices

| Price | Countries | How current | From |
|---|---|---|---|
| Electricity, wholesale | about 30 in Europe | today and tomorrow | Energy-Charts (Fraunhofer ISE) |
| Electricity and gas at home | 37 in Europe, US | half-yearly, US monthly | Eurostat, FRED |
| Petrol and diesel | EU, US | weekly | EU Oil Bulletin via DataHub, FRED |
| Oil, gas on the world market | | daily; gas in Europe and Asia monthly | FRED |

There is no free and current source for the rest of the world. Some electricity zones may only be used privately, so do not republish them.

How full the gas storages of Europe are comes daily from AGSI (Gas Infrastructure Europe). It needs a free key: Settings, Other sources, "Get a free key".

## Ships and planes

Names such as "tanker Eagle S" or "flight CX251" are recognised in headlines. For flights, the page shows the route and, while the plane is in the air, its position (adsb.fi). When an airliner sends an emergency code, Aheadline follows it from that moment, keeps the path for 30 days and notices when it lands somewhere else than planned. A story such as "Swiss jet lands in Gander after smoke in the cabin" gets that plane and its path, even without a flight number, if airline, place and time fit. Airlines reuse flight numbers daily, so it may be a later flight than the one in the story. Live positions of ships are free only for the Baltic Sea (Digitraffic, Finland). Elsewhere the ship stands in the story with links to look it up, but not on the map.

**Where nothing is measured, silence means nothing.** The System page shows for seven world regions which kinds of data arrive. Trains and electricity prices are free only for Europe, and Germany's railway publishes nothing without a key.

## Stock prices

There is no official free service for prices of stocks worldwide. The page uses the data behind Yahoo Finance's charts: free, no key, for personal use only, partly delayed, and Yahoo may block it at any time. The program therefore asks little (what is on the page, every 30 minutes) and pauses for an hour when Yahoo refuses. If that happens permanently, everything else keeps working without prices.

## Does a source really work?

The System page judges every single feed by what arrives, not by whether the program runs:

| State | Meaning |
|---|---|
| Working | Answers, and the newest article is recent |
| Silent | Answers, but nothing new for much longer than usual for this feed |
| Failing | Worked before, now it does not. The page says what the error means |
| Never worked | No useful answer since it was added |
| Paused | Waits for something: a key, a translation package, the end of a break |

"Fix" looks for a new address, tests or removes the feed. "Download report" gives you one text file with all states, the errors of the last 7 days and the last lines of the log. It leaves out keys, passwords, your mail address, watchlist and stocks. Without the page: `.venv/bin/python -m aheadline report`. The log itself is `data/aheadline.log` (at most 5 files).
