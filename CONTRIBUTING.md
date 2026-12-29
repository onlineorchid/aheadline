# Contributing

Thank you for looking at the code. Ideas, corrections and reports of errors are welcome as issues.

## Before you write code

Please open an issue first and say what you want to change. That saves you work that may not fit.

## Rules of the project

1. **Accuracy first.** Every value says whether it is measured, reported, derived or estimated, from whom and how old. A guess is never shown as a fact.
2. **Rules decide, a language model may suggest.** Everything has to work without one.
3. **Free sources that allow private use.** Read the terms, add the source to `aheadline/licences.py`, ask rarely, accept a no.
4. **It runs on a Raspberry Pi 4 with 2 GB.** Nothing that takes long belongs in the main program, see [Architecture](docs/architecture.md).
5. **Nothing personal in the repository.** No addresses, keys, own places or watchlists. A test checks this.
6. **Plain words** in the page and in the code.

## Check your change

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest
.venv/bin/python scripts/docs.py && .venv/bin/python scripts/diagrams.py
```

The same runs on GitHub for every pull request, on Python 3.11 and 3.13. More in [Development](docs/development.md).

## Rights

Aheadline belongs to Nico Reinhold and is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE). With a pull request you confirm that the contribution is your own work, or that you may pass it on, and you give Nico Reinhold the permanent, worldwide, free right to use, change, publish and license it, as part of Aheadline, under this or any other licence. You keep the copyright in your contribution and are named in the history.

Questions: aheadline@nr-network.com
