"""Where, what, which stocks, and which headlines belong together."""
import time

import pytest

from aheadline import analyse, stories
from aheadline.core import Item
from aheadline.store import Store

NOW = time.time()


@pytest.mark.parametrize("headline,country", [
    ("US strikes Havana port, Trump says Cuban drone programme destroyed", "CU"),
    ("Hezbollah says its chief of staff killed in Israeli strike", "LB"),
    ("Was der US-Angriff auf Kuba für die Finanzmärkte bedeutet", "CU"),
    ("Drohnenangriff auf Kiew: Mehrere Tote", "UA"),
    ("Fire in Japan’s Hokkaido leaves 4 dead, others missing", "JP"),
    ("Chinesische Exporte steigen", "CN"),
    ("Tell us what you think of the new turkey recipe", None),
])
def test_where(headline, country):
    found = analyse.locate(headline)
    assert (found[0][0] if found else None) == country


@pytest.mark.parametrize("headline,topic", [
    ("Uruguay floods: more than 600 displaced", "disaster"),
    ("Serbia's student-backed candidate claims decisive election victory", "politics"),
    ("Bundesliga: Bayern gewinnt gegen Dortmund, Trainer zufrieden", "culture"),
    ("Flat fire sends Hong Kong couple to hospital", "disaster"),
])
def test_what(headline, topic):
    assert analyse.topic_of(headline) == topic


@pytest.mark.parametrize("headline,named,not_named", [
    ("VodafoneThree hit by cyberattack", "VOD.L", None),
    ("Bouygues, Iliad’s Free, Orange sign deal to buy SFR; Orange shares rise", "ORA.PA", None),
    ("Target of police raid was visa fraud ring, officials say", None, {"TGT", "V"}),
    ("Fires spread in the Amazon rainforest", None, {"AMZN"}),
    ("Minister apologises on Facebook", None, {"META"}),
    ("US intel suggests attack is near", None, {"INTC"}),
])
def test_named_stocks(headline, named, not_named):
    found = {t for t, why in analyse.Stocks().find(headline).items() if not why}
    assert (not named or named in found) and not found & (not_named or set())


def test_themes_and_own_companies(tmp_path):
    assert analyse.Stocks().find("Iran threatens to close Strait of Hormuz")["XOM"] == "Oil supply"
    assert analyse.Stocks({"ABC.DE": ["Musterfirma"]}).find("Musterfirma baut Werk")["ABC.DE"] == ""
    (tmp_path / "t.yaml").write_text("Tea:\n  words: [tea + tax]\n  stocks: [ULVR.L]\n")
    s = analyse.Stocks(themes_file=tmp_path / "t.yaml")
    assert s.find("Tax on tea rises")["ULVR.L"] == "Tea" and "ULVR.L" not in s.find("Tea is nice")
    with pytest.raises(ValueError, match="'Tea' needs a list"):
        analyse.parse_themes("Tea: 5")


def test_every_theme_stock_has_a_name():
    s = analyse.Stocks()
    assert not [t for _, tickers in s.themes.values() for t in tickers if t not in s.names]


def engine(path):
    return stories.Stories(Store(path), analyse.Stocks(), NOW)


def add(e, title, outlet, ts=NOW, **meta):
    return e.add(Item(key=title, text=title, title=title, ts=ts, outlet=outlet, url="http://x", meta={"weight": 3, **meta}))


def test_one_event_is_one_story_in_two_languages(tmp_path):
    e = engine(tmp_path / "s.db")
    ids = {add(e, t, str(i)) for i, t in enumerate((
        "At least 21 killed in Cameroon crowd crush before French rapper’s show", "Cameroon: Many Killed in Tiakola Concert Crush",
        "At least 21 killed in crowd crush outside stadium ahead of concert in Cameroon", "Kamerun: 21 Tote bei Massenpanik vor Konzert"))}
    assert len(ids) == 1
    assert add(e, "Ebola epidemic claims over 7,000 lives in DR Congo", "x") not in ids


def test_same_words_elsewhere_are_another_story(tmp_path):
    e = engine(tmp_path / "s.db")
    assert add(e, "Police investigate deadly shooting in Chicago", "a") != add(e, "Police investigate deadly shooting in Lagos", "b")


def test_quakes_are_told_apart_by_place_not_wording(tmp_path):
    e = engine(tmp_path / "s.db")
    a = add(e, "Earthquake, magnitude 5.5, Indonesia", "EMSC", point=[-6.0, 107.0])
    assert add(e, "Earthquake, magnitude 5.6, Java", "GDACS", point=[-6.4, 107.3]) == a
    assert add(e, "Earthquake, magnitude 5.5, Indonesia", "EMSC", point=[3.0, 97.0]) != a


def test_stories_survive_a_restart_and_show_up(tmp_path):
    e = engine(tmp_path / "s.db")
    i = add(e, "Nvidia opens chip plant in Dresden", "Heise")
    add(e, "Lonely local headline from a small village in Bavaria", "tiny.example", weight=1)
    e.flush(NOW)
    e = engine(tmp_path / "s.db")
    assert add(e, "Nvidia opens new chip plant in Dresden, Germany", "DW") == i
    e.flush(NOW)
    rows = e.store.load_stories(NOW - 3600)
    assert len(rows) == 1                               # one small outlet alone is not a story yet
    settings = {"regions": dict.fromkeys(analyse.REGIONS, 1.0), "topics": {}}
    s = stories.summarise(rows[0], NOW, settings)
    assert (s["country"], s["outlets"], s["stocks"]["NVDA"], s["region"]) == ("DE", 2, "", "europe")
    assert abs(s["lat"] - 51.05) < 0.2                  # Dresden, not the middle of Germany
    settings["regions"]["europe"] = 0.5
    assert stories.summarise(rows[0], NOW, settings)["score"] == pytest.approx(s["score"] / 2, abs=0.01)


def test_routine_items_are_skipped(tmp_path):
    e = engine(tmp_path / "s.db")
    assert add(e, "Latest news bulletin | December 27th, 2026 – Evening", "Euronews") is None
