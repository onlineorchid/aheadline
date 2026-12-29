<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg"><img src="docs/images/logo-light.svg" alt="Aheadline" height="56"></picture>

**A head start on the news, on your own computer.**

Aheadline collects news, official warnings, measurements and what people search for from free sources all over the world. It groups them into stories, weighs how certain they are, and shows on a map what is happening, what is rising, and what it could mean for prices, supply chains and the places that matter to you. It runs on a Raspberry Pi 4 with 2 GB, needs no paid service, and what is yours stays at home.

![The world page: what matters right now, the map and the big stories](docs/images/world.png)

*All pictures in this repository show invented example data.*

## What it does

- **Big, rising, just in.** Counts how many different outlets in how many parts of the world report something, and notices when a topic gains pace. Noise waits behind one click.
- **Signs before headlines.** Straits, ports, air traffic, GPS trouble, trains, rivers, weather, networks, cloud services, searches: about 340 readings are compared with their usual value. When independent signs meet in one place, it says so.
- **What it could mean.** 72 materials and products from raw material to shop, 1,720 listed companies, 186 investors, 123 past cases, and forecasts that are checked a day later.
- **Your own places.** Add factories, mills or shops as a file, and see stories, storms, floods, heat and holidays around them.
- **Honest about itself.** Every value says whether it is measured, reported, derived or estimated, from whom, and how old it is.
- **A language model is optional.** With one, stories get a short analysis and you can ask about any page. Without one, everything else works the same.

It gives no investment advice, and it can be wrong. Check what matters at the source.

## How it is built

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
  <img src="docs/images/architecture-light.svg" alt="Architecture: free sources, the main program with its helpers and the database on the Raspberry Pi, and your browser">
</picture>

More in [Architecture](docs/architecture.md) and [Connections](docs/connections.md).

## Install

You need a Raspberry Pi 4 or another computer with a 64-bit Debian, Ubuntu or Raspberry Pi OS, Python 3.11 or newer, and 700 MB of free space, better 4 GB.

```bash
git clone https://github.com/onlineorchid/aheadline.git ~/aheadline
cd ~/aheadline && bash setup.sh
```

The script checks the computer, asks for a contact and a password, loads the packages, starts the service and prints the address, for example `http://raspberrypi.local:8080`. The first stories appear within a few minutes.

While the repository is private, the Pi needs a key to read it. That, the way without git, and moving over from **newsradar** (the name up to version 1.3) are in [Installation](docs/installation.md).

**Update:** `cd ~/aheadline && git pull && bash setup.sh`. Settings and data stay.

## Documentation

| Page | What is in it |
|---|---|
| [Installation](docs/installation.md) | Install, update, move from newsradar, remove |
| [User guide](docs/user-guide.md) | What each page shows and how to read it |
| [How it decides](docs/how-it-decides.md) | Certainty, impact, rising, forecasts, labels and known limits |
| [Configuration](docs/configuration.md) | All settings, own feeds and sources |
| [Optional parts](docs/optional-parts.md) | Language model, translation, meaning, phone, WireGuard |
| [Architecture](docs/architecture.md) | Processes, the way of a headline, files |
| [Connections](docs/connections.md) | Every connection: who, port, how often, what for |
| [Database](docs/database.md) and [web API](docs/api.md) | For your own evaluations |
| [Security and privacy](docs/security.md) | What is protected, how, and what is not |
| [Operations](docs/operations.md) | Logs, backup, speed, when something does not work |
| [Guests](docs/guests.md) | Let others look, safely |
| [Development](docs/development.md) | Tests, adding a source, releases |
| [Changelog](CHANGELOG.md) | What changed |

## Licence

© 2026 Nico Reinhold. Aheadline is free for **personal and other noncommercial use** under the [PolyForm Noncommercial License 1.0.0](LICENSE): use it, change it, share it, and keep the notice with it. It is source-available, not open source. For commercial use, please ask.

Data, maps, fonts and libraries of others keep their own terms, see [NOTICE](NOTICE) and [THIRD_PARTY.md](THIRD_PARTY.md). Several data sources, among them the stock prices, allow private use only.

## Author

**Nico Reinhold** · [aheadline@nr-network.com](mailto:aheadline@nr-network.com) · [LinkedIn](https://de.linkedin.com/in/nico-reinhold)
