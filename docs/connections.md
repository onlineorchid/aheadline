# Connections

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/connections-dark.svg">
  <img src="images/connections-light.svg" alt="Which connections come in, which go out, and what crosses them">
</picture>

## Coming in

| Port | Protocol | From | When |
|---|---|---|---|
| 8080 | HTTP | your network | from the start. With encryption on, it only leads to the other port |
| 8443 | HTTPS, TLS with your own certificate | your network | after you switch encryption on (Settings, Password and access) |

If 8080 is taken during the installation, the next free port is used. Both can be changed under `web` in the settings. With `public:` set, the program listens only on 127.0.0.1 and a proxy with a real certificate stands in front, see [Guests](guests.md).

Aheadline opens no other port and asks no router to open one (no UPnP).

## Inside the Pi

| Between | How | What |
|---|---|---|
| Main program and Hands | standard input and output | bytes there, lists back |
| Main program and Desk | HTTP over a Unix socket in a folder only the user can open | requests for pages, finished pages |
| Main program and database | SQLite file | reads and writes, one writer |
| Desk and database | the same file, opened read only | reads |
| Main program and translation, meaning | standard input and output | headlines there, text or numbers back |
| Main program and wireproxy | HTTP proxy on 127.0.0.1, random port, random password | the requests of the sources |
| Main program and systemd | notify socket | "ready", "still alive" |

## Going out

Everything goes over TCP 443 with checked certificates, the tunnel over UDP. Besides, the Pi itself needs DNS and the time.

| To | What for | When | What is sent |
|---|---|---|---|
| The sources below | data | always | name and version of the program, your contact if you set one, the address asked for |
| Your WireGuard server, UDP | the way of the sources | if switched on | the same, encrypted |
| Provider of a language model | analyses, answers | if switched on | headlines, readings, your questions, your key |
| openrouter.ai | price list of models | when you estimate the cost | nothing |
| ntfy.sh or your own ntfy | message to your phone | if switched on | one headline, its impact, one sentence |
| raw.githubusercontent.com and the addresses in its list | translation packages of Argos | when you install a language | nothing |
| huggingface.co | model for the meaning of headlines | when you install it | nothing |
| github.com | wireproxy | when you install it | nothing |
| pypi.org, files.pythonhosted.org | Python packages | during `setup.sh` | nothing |
| github.com | the program itself | during `git pull` | your read-only key, if the repository is private |

There are no usage statistics, no search for updates and no content from other sites in your browser.

### How it behaves

- **One name.** Every site sees `aheadline/<version>` and the contact you set. The program does not pretend to be a browser.
- **Pauses.** At most three requests to one site at a time, at least 0.4 seconds apart, longer where the service asks for it (adsb.fi 1.4, Open-Meteo 2 to 5 seconds).
- **Only what is new.** Feeds are asked with ETag and Last-Modified. A feed with one article a day is asked once an hour.
- **A no is a no.** After 401, 402, 403 or 451 it asks again after 1, 3 and 9 hours, then once a day. What is missing (404, 410) may only be late, so it looks again after minutes, then hours, then once a day. After 429, or 503 with a wish, the whole site rests for as long as it wants, or twice as long each time.
- **No way home.** A site cannot redirect Aheadline to an address in your own network.
- **A limit for everything.** 60 MB per answer after unpacking, and a time limit for each request.

What was asked and refused today is under Settings, Connection.

## Sources, one by one

"How often" is how often a source looks for something new. "Use" says what the terms allow, in our reading: *Open*, *With conditions* (such as naming the source), *Private use only*, *Ask first* (before others see it or money is earned). Details and links are in [THIRD_PARTY.md](../THIRD_PARTY.md).

<!-- made: sources -->
| Source | What it reads | Hosts | How often | Use |
| --- | --- | --- | --- | --- |
| `agenda` | Dates that are known in advance: the economic calendar of the week and the rocket launches of the next days | ll.thespacedevs.com, nfs.faireconomy.media | 4 hours | Ask first |
| `air_emergencies` | Airliners that send the emergency code 7700 or 7500: followed until they land, with route, path and diversion (adsb.fi, no key) | opendata.adsb.fi, vrs-standing-data.adsb.lol | 2 minutes | Private use only |
| `airports_us` | Delays, ground stops and closures at US airports, straight from the FAA (no key, public domain) | nasstatus.faa.gov | 10 minutes | Open |
| `airspace` | How much air traffic there is in 31 areas compared with the usual, and how many planes report poor GPS (adsb.fi, no key) | opendata.adsb.fi | 30 minutes | Private use only |
| `app_ranks` | Which shopping apps people load right now: places in Apple's list of the 100 most loaded free apps (Apple Marketing Tools, no key) | rss.marketingtools.apple.com | 4 hours | With conditions |
| `bluesky` | All public Bluesky posts, live, through Jetstream (websocket) | jetstream.us-east.bsky.network, jetstream2.us-east.bsky.network | live | With conditions |
| `bluesky_trends` | The topics that Bluesky itself lists as trending, with their subject and the number of posts | public.api.bsky.app | 15 minutes | With conditions |
| `cloud_status` | Outages of cloud, security, work, payment and AI services, from their own status pages: AWS, Azure, Okta, Zscaler, Salesforce, Shopify and others | api.status.salesforce.com, discordstatus.com, feeds.feedburner.com, health.aws.amazon.com, jira-software.status.atlassian.com, ocistatus.oraclecloud.com, rssfeed.azure.status.microsoft, slack-status.com, status.airtable.com, status.box.com, status.claude.com, status.cloud.google.com, status.cloud.microsoft, status.datadoghq.com, status.digitalocean.com, status.dropbox.com, status.duo.com, status.elastic.co, status.epicgames.com, status.figma.com, status.hubspot.com, status.linode.com, status.monday.com, status.mongodb.com, status.newrelic.com, status.npmjs.org, status.okta.com, status.openai.com, status.paloaltonetworks.com, status.python.org, status.sentinelone.com, status.snowflake.com, status.twilio.com, status.umbrella.cisco.com, status.zoom.us, trust.zscaler.com, www.akamaistatus.com, www.canvastatus.com, www.cloudflarestatus.com, www.dockerstatus.com, www.githubstatus.com, www.netlifystatus.com, www.notion-status.com, www.redditstatus.com, www.shopifystatus.com, www.stripestatus.com, www.vercel-status.com | 7 minutes | With conditions |
| `currencies` | What the euro is worth in the currencies of countries that make clothes, shoes and fabric (fawazahmed0/currency-api, CC0, no key) | cdn.jsdelivr.net | 6 hours | Open |
| `emsc` | Earthquakes worldwide within minutes, from the EMSC (websocket) | www.seismicportal.eu | live | Open |
| `eu_imports` | How many clothes and shoes the EU buys from whom, and what it pays for a kilo (Eurostat, monthly, no key) | ec.europa.eu | every day | Open |
| `exploited` | Security holes that attackers really use, from the official catalogue of CISA (US cyber agency) | raw.githubusercontent.com | 3 hours | Open |
| `filings` | Who bought more than five percent of a US-listed company, from the filings at the SEC (13D: wants to have a say, 13G: does not) | www.sec.gov | 30 minutes | Open |
| `fleet` | Where the US Navy's ships are, from the weekly Fleet Tracker of USNI News | news.usni.org | 6 hours | Ask first |
| `flights` | Flights that a story mentions: route, and position while in the air (adsb.fi, no key; routes from adsb.lol) | opendata.adsb.fi, vrs-standing-data.adsb.lol | 10 minutes, only planes in stories | Private use only |
| `fred` | World market prices for oil and gas, and US fuel and household energy, from FRED (St. Louis Fed) | fred.stlouisfed.org | 12 hours | With conditions |
| `fuel_prices` | Petrol and diesel at the pump in every EU country, weekly, from the European Commission's Oil Bulletin | datahub.io | 12 hours | Open |
| `gas_storage` | How full the gas storages of Europe are, daily, from AGSI (Gas Infrastructure Europe) | agsi.gie.eu | 12 hours, free key | With conditions |
| `gdacs` | Disasters worldwide with exact coordinates, from GDACS (United Nations and European Commission) | www.gdacs.org | 10 minutes | Open |
| `gdelt` | Worldwide news coverage from GDELT's raw 15-minute files | data.gdeltproject.org | 5 minutes | Open |
| `google_trends` | What people search for on Google right now, per country, from Google's own feed | trends.google.com | 45 minutes | Ask first |
| `heat_spots` | Heat that satellites see at your own places: fires, but also burning fields, waste and flares (NASA FIRMS, no key) | firms.modaps.eosdis.nasa.gov | 4 hours | Open |
| `home_energy` | What households pay for electricity and gas in 37 European countries, from Eurostat (every half year) | ec.europa.eu | every day | Open |
| `internet_outages` | Countries that lose their internet connection, from IODA (Georgia Tech) | api.ioda.inetintel.cc.gatech.edu | 15 minutes | Ask first |
| `investors` | What families, family offices and capital firms own, renewed once a quarter: from Wikidata, and from form 13F at the SEC | data.sec.gov, query.wikidata.org, www.sec.gov | once a quarter for each | Open |
| `listings` | Large companies that were listed only recently, such as SpaceX in 2026. Looks once a week, so that the company list stays complete | raw.githubusercontent.com | every week | Ask first |
| `mastodon_links` | News that many people share on Mastodon right now | mastodon.social | 30 minutes | With conditions |
| `military_flights` | Military aircraft that transmit their position, worldwide, and whether a region sees more of them than usual (adsb.fi, no key) | opendata.adsb.fi | 5 minutes | Private use only |
| `motorways` | Closures and long traffic jams on Germany's main motorways (Autobahn GmbH, no key) | verkehr.autobahn.de | 30 minutes | With conditions |
| `own_regions` | Rain, storms, heat and smog where your own places are, for the coming days (Open-Meteo, no key) | air-quality-api.open-meteo.com, api.open-meteo.com | 6 hours | Private use only |
| `ownership` | Who owns whom, from Wikidata (free, public domain) | query.wikidata.org | every two weeks for each company | Open |
| `polymarket` | Sudden price moves on Polymarket's most traded questions (public REST, read-only, no key) | gamma-api.polymarket.com | 5 minutes | Ask first |
| `port_countries` | Ships that call at all ports of a country, for every country with a coast, against its own average of the last year (IMF PortWatch) | services9.arcgis.com | 12 hours | With conditions |
| `ports` | Ship calls and goods in 91 important ports, against their usual, from IMF PortWatch (satellite data, about a week old) | services9.arcgis.com | 12 hours | With conditions |
| `power_prices` | Wholesale electricity prices per country for today and tomorrow, from Energy-Charts (Fraunhofer ISE) | api.energy-charts.info | 6 hours | Private use only |
| `rail` | Current disruptions of the railways in Switzerland (SBB) and Belgium (iRail) | api.irail.be, data.sbb.ch | 10 minutes | With conditions |
| `ransomware` | Organisations that ransomware gangs claim to have hacked | api.ransomware.live | every hour | Private use only |
| `reservoirs` | How full reservoirs are, against the average of the same week in earlier years: Spain by river basin, and Norway (no key) | biapi.nve.no, services-eu1.arcgis.com | 12 hours | Open |
| `rivers` | Water levels of the rivers that carry Germany's freight, against their average (PEGELONLINE of the federal waterways, no key) | www.pegelonline.wsv.de | 2 hours | Open |
| `rivers_world` | How much water the large rivers of all continents carry, against the same weeks of twelve earlier years, and what the model expects | flood-api.open-meteo.com | 6 hours | Private use only |
| `sea_passages` | Ships per day through the most important straits and canals, from IMF PortWatch (satellite data, about a week old) | services9.arcgis.com | 6 hours | With conditions |
| `ships` | Ships in the Baltic Sea, live: freighters and tankers on the map, warships, traffic against the usual, and ships that a story mentions | meri.digitraffic.fi | 15 minutes | Open |
| `shop_demand` | How the shops do: prices of clothes and shoes, and how much is sold (Eurostat, monthly, no key) | ec.europa.eu | 12 hours | Open |
| `space_weather` | Solar storms that can disturb power grids, satellites, GPS and radio, from NOAA's Space Weather Prediction Center | services.swpc.noaa.gov | 30 minutes | Open |
| `stock_prices` | Prices of stocks, oil, gas, gold, currencies and indices, through the data behind Yahoo Finance's charts (no key) | query1.finance.yahoo.com | every 30 minutes, only what somebody looks at or follows | Private use only |
| `telecom` | Outages in the networks of more than a hundred telecom operators, measured by IODA (Georgia Tech): AT&T, Vodafone, Movistar and others | api.ioda.inetintel.cc.gatech.edu | 15 minutes | Ask first |
| `trains` | How punctual the trains are right now, in countries whose railways publish it freely in the common format GTFS-RT. No keys | gtfs.kasznia.net, gtfs.livetransport.eu, gtfs.openov.nl, gtfsrt.renfe.com, proxy.transport.data.gouv.fr, rata.digitraffic.fi | 15 minutes | Open |
| `travel_advice` | Travel warnings of the German Foreign Office for every country (open data, no key) | www.auswaertiges-amt.de | 3 hours | Open |
| `weather` | Weather in 165 places against the usual for the season, rain of the last months, and storms to come (Open-Meteo, no key) | api.open-meteo.com, archive-api.open-meteo.com | 6 hours | Private use only |
| `wiki_views` | Which Wikipedia articles suddenly many people read, in 17 languages, once a day | wikimedia.org | 3 hours | Open |
| `wikipedia` | Live article edits on Wikipedia (server-sent events) | stream.wikimedia.org | live | Open |
| `warnungen` | Civil protection warnings in Germany (NINA), read by the general type `json_api` | warnung.bund.de | 5 minutes | With conditions |
| `hacker_news` | What programmers discuss right now (Hacker News), read by the general type `json_api` | hn.algolia.com | 5 minutes | With conditions |
<!-- end: sources -->

## News feeds

Headlines and short texts of these feeds belong to their publishers. Aheadline shows the headline with a link and stores no full articles.

<!-- made: feeds -->
| Group | Feeds | How often | Hosts |
| --- | --- | --- | --- |
| `news_us` | 8 | 5 minutes | abcnews.go.com, api.axios.com, cbsnews.com, feeds.npr.org, moxie.foxnews.com, rss.nytimes.com, rss.politico.com, thehill.com |
| `news_europe` | 15 | 5 minutes | euronews.com, feeds.bbci.co.uk, france24.com, heise.de, kyivindependent.com, meduza.io, n-tv.de, newsfeed.zeit.de, notesfrompoland.com, politico.eu, rss.dw.com, spiegel.de, tagesschau.de, theguardian.com, themoscowtimes.com |
| `news_china` | 5 | 5 minutes | cgtn.com, hongkongfp.com, scmp.com |
| `news_asia` | 10 | 10 minutes | abc.net.au, asia.nikkei.com, channelnewsasia.com, dawn.com, en.yna.co.kr, japantimes.co.jp, straitstimes.com, taipeitimes.com, thediplomat.com, timesofindia.indiatimes.com |
| `news_middle_east` | 3 | 10 minutes | aljazeera.com, middleeasteye.net, timesofisrael.com |
| `news_latin_america` | 4 | 15 minutes | batimes.com.ar, en.mercopress.com, mexiconewsdaily.com, riotimesonline.com |
| `news_africa` | 4 | 15 minutes | africanews.com, allafrica.com, dailymaverick.co.za, premiumtimesng.com |
| `news_markets` | 4 | 5 minutes | cnbc.com, feeds.content.dowjones.io, investing.com, rss.nytimes.com |
| `news_energy` | 3 | 15 minutes | eia.gov, oilprice.com, world-nuclear-news.org |
| `news_transport` | 5 | 10 minutes | gcaptain.com, maritime-executive.com, simpleflying.com, splash247.com, theloadstar.com |
| `news_security` | 2 | 15 minutes | breakingdefense.com, defensenews.com |
| `news_cyber` | 10 | 10 minutes | bleepingcomputer.com, cyberscoop.com, darkreading.com, feeds.feedburner.com, helpnetsecurity.com, isc.sans.edu, krebsonsecurity.com, ncsc.gov.uk, securityweek.com, therecord.media |
| `news_institutions` | 5 | 10 minutes | ecb.europa.eu, federalreserve.gov, iaea.org, news.un.org, who.int |
| `news_fashion` | 8 | 15 minutes | fashionunited.com, fashionunited.de, feeds.feedburner.com, just-style.com, news.textileexcellence.com, retaildive.com, textilwirtschaft.de, wwd.com |
| `news_more_countries` | 35 | 20 minutes | addisstandard.com, arabnews.com, astanatimes.com, capitalfm.co.ke, caracaschronicles.com, cbc.ca, colombiareports.com, e.vnexpress.net, economynext.com, egyptindependent.com, en.antaranews.com, feeds.yle.fi, haitiantimes.com, havanatimes.org, hurriyetdailynews.com, irrawaddy.com, kathmandupost.com, khmertimeskh.com, malaymail.com, mg.co.za, moroccoworldnews.com, myjoyonline.com, news.err.ee, oc-media.org, rappler.com, rnz.co.nz, sudantribune.com, tbsnews.net, tehrantimes.com, theafricareport.com, thenationalnews.com, thethaiger.com, ticotimes.net, timesca.com, vanguardngr.com |
| `news_local` | 21 | 15 minutes | 36kr.com, aawsat.com, ansa.it, antaranews.com, chinanews.com.cn, dunya.com, feeds.bbci.co.uk, feeds.elpais.com, feeds.folha.uol.com.br, ilsole24ore.com, infobae.com, ithome.com, kommersant.ru, lemonde.fr, pravda.com.ua, prothomalo.com, trthaber.com, vnexpress.net, www3.nhk.or.jp, yna.co.kr |
| `cert_bund` | 1 | 10 minutes | wid.cert-bund.de |
| `cisa` | 1 | 15 minutes | cisa.gov |
| `sec_filings` (off) | 1 | 5 minutes | sec.gov |
<!-- end: feeds -->

## Allow it in a firewall

Outgoing TCP 443 to any address is the simplest rule, because news sites use changing addresses. Whoever wants a list: the hosts above are complete for the sources that come with the program. Redirects within a publisher (`www.`, content networks) come on top.
