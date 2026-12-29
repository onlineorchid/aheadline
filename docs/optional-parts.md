# Optional parts

Everything on this page is off until you switch it on. Without it, Aheadline works completely.

| Part | What it adds | What leaves the Pi | Cost |
|---|---|---|---|
| [Language model](#language-model) | Analyses, wording, answers to questions | headlines, readings, your questions | the provider's price, or nothing with Ollama |
| [Translation](#translation) | News in other languages | nothing | about 100 MB per language |
| [Meaning](#meaning) | Finds the same story across 100 languages | nothing | 135 MB, some minutes of work an hour |
| [Messages to your phone](#messages-to-your-phone) | One message per important development | one headline and one sentence | free |
| [WireGuard](#requests-and-your-own-wireguard-server) | Sites see the address of your server | the traffic of the sources, through your server | your server |

## Language model

Settings, Language model. Works with Claude, OpenAI, Grok, Gemini, Mistral, OpenRouter, Ollama and any other OpenAI-compatible service. Choose a provider, enter a key, load the models, test, switch on.

- **What it does:** analyses every story on the page (what it means, what to watch), takes a closer look when you open one, says what matters right now in three lines, words the next 24 hours, writes the briefings, judges unexpected links and places with several signs, answers questions on every page, corrects country and topic, rates how important stories are and joins duplicates. Each can be switched off. Everything it wrote carries the mark **AI**.
- **What it may not do:** change a measured value or a certainty, or move a story to a country that its headlines do not name. Every sentence with a number, country or name that the material does not contain is thrown away.
- **When it runs:** the three lines and the links only while you look at those pages, at once when you open a view that has none yet, and not again if nothing changed. When a story gets a new headline, the old analysis disappears and a new one follows.
- **Cost:** the settings page estimates it while you change them, from the list prices of OpenRouter or a price you enter, and from your real usage after a few requests. It stops at the daily token limit you set; improving stories stops at 70% of it.
- **Privacy:** headlines, signals and your questions go to the provider. With Ollama they stay in your network.
- **Keys** are in `data/keys.json`, readable only by the user that runs Aheadline, and are never sent to the browser. The page uses plain HTTP, so to keep a key off the network, enter it on the Pi: `.venv/bin/python -m aheadline key openai`.
- **Trust:** headlines come from strangers and may try to instruct the model. It therefore has no tools, its answers are checked field by field, and unknown companies, countries and story numbers are dropped. It can still be wrong, so check the linked stories.
- **Ollama:** run it on a stronger computer; 2 GB are not enough for a useful model. Start it there with `OLLAMA_HOST=0.0.0.0` and enter `http://<its address>:11434`. Give the model a context of at least 16,000 tokens (`OLLAMA_CONTEXT_LENGTH=16384`), or it silently forgets part of the headlines.

## Translation

Settings, Translation installs a language with one click. The open models of Argos Translate then run on the Pi itself, with low priority and one language in memory at a time. Nothing is sent anywhere. The feeds of the group "Local languages" start as soon as their language is there. The result is rough, above all from Chinese, Japanese and Arabic, so a story always shows the original headline too. If the packages cannot be installed on your system, everything else works the same.

## Meaning

Settings, Translation also offers a small transformer (multilingual-e5-small, MIT licence, 135 MB). It turns headlines into numbers that lie close together when they mean the same, in 100 languages, on your own computer. Three things come of it:

- Headlines in languages without an installed translation find the story they belong to. They count as outlets and show how far a story has spread. Their words, places and companies do not count, because nobody here has read them.
- A story shows similar ones from your own archive.
- The search also finds stories that use other words for the same thing.

How good is it? Measured on published test sets: comparing words finds the right headline in another language 3 to 87 times in 100, depending on the language, the model 76 to 100 times. But closeness alone is no proof, so a headline only joins a story if it is clearly closer to it than to any other. Then 99 of 100 were right in the test, also in languages that were not used for setting it up. It found 89% of the German, 71% of the Russian, but only 10% of the Chinese ones. Real headlines differ more than translations do, so expect it to find fewer. Within English the gain is small, so there the words still decide.

It works in a process of its own that starts every ten minutes, needs up to 350 MB for some minutes and gives them back. The model file is only accepted with the fingerprint its publisher gives.

## Messages to your phone

Off until you switch it on under Settings, Messages to your phone. One development causes one message, not one for each story about it. It uses ntfy, a free app without an account. The headline, its impact and one sentence pass through the ntfy server, so choose a long secret address or run your own server.

## Requests, and your own WireGuard server

Aheadline says who it is, leaves pauses between requests to one site, asks a feed with one article a day once an hour instead of every five minutes, and waits when a site says no, asks for a break or has a problem. Settings, Connection shows how much it asked for today, and lets you set the contact that every site sees, an email or a web address. It is stored only in `config.yaml` (`contact:`).

There you can also send all sources through your own WireGuard server, so that sites see its address instead of your home's:

1. Install the helper program wireproxy (open source, 4 MB, checked against a known fingerprint). It needs no admin rights and leaves the network of the Pi alone.
2. Enter the address this Pi shall have in the tunnel, for example 10.8.0.2/32, make a key, and add the four lines that the page shows as a peer on your server. Or paste a finished configuration.
3. Enter the server and switch it on. "Edit the whole client configuration as text" shows everything in one place; secrets stay hidden and are kept unless you replace them. "Which address do sites see?" proves that it works.

Only the sources use the tunnel; this page, SSH, the language model and messages to your phone do not. If the tunnel drops, the sources wait, unless you choose otherwise. Many news sites trust the address of a cloud server less than a home address: "Compare all sources" finds the ones that then refuse, and reads them from home if you agree. The keys are in `data/wireguard.json`, readable only by the user that runs Aheadline, and are never sent to the browser. If a site refuses automated readers, Aheadline accepts that and does not try another address.
