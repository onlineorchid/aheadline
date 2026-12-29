# How it decides

Fixed rules decide everything here. A language model, if you use one, may word things and make suggestions, but it cannot change a measured value, a certainty or a chance.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/pipeline-dark.svg">
  <img src="images/pipeline-light.svg" alt="The way of a headline in ten steps, from the feed to the screen">
</picture>

## Where a value comes from

Accuracy comes first, so every value says how solid it is, who it is from and how old it is:

| Word | Meaning |
|---|---|
| measured | Read from an instrument, an exchange or an official register |
| reported | Said by news outlets, authorities or people; Aheadline did not check it itself |
| derived | Worked out by Aheadline from the two above, by fixed rules |
| estimated | A rule of thumb, a model or an AI; can be wrong in the single case |

- **No guessed places:** a dot on the map stands at a known place. If only the country is known, the story goes into the square badge of that country. A ship or plane without a measured position is not on the map. The one exception is the US Navy: its weekly report names the sea area, and the mark says so.
- **Serious readings** say which second source supports them, or that none does yet. An internet outage seen by one method only stays at the lowest level.
- **Prices** of the S&P 500, the VIX, US rates, the euro and Bitcoin are compared with official closing prices. If they differ too much, Aheadline says so and draws no conclusion. A price that jumps by exactly 2, 5 or 10 times is marked as a probable stock split.
- **People talking and prices moving** are shown, but do not make a report more certain.
- **A language model** may not add numbers, countries, names or companies that no headline contains. Such sentences are thrown away.

**Corrections:** open a story and choose "Something wrong here?" to set the place, the subject or the companies right. That counts at once and stays. On the System page, "Check a few stories" shows stories drawn by chance; from your answers it works out how often Aheadline is right for your own sources, with the range in which the true figure lies. Corrections are part of the report, because they show which rules need work.

## The rules

- **Stories:** headlines that share unusual words and the place belong together, also across English and German. Bigger circles on the map mean more outlets.
- **Topics:** stories about the same development, such as a strike, the reactions to it and the flights cancelled because of it, become one topic. The list shows its main story and "12 more stories about this".
- **Place:** taken from the headline ("US strikes Havana port" is Cuba), then from the text, then from institutions such as the Senate or the NHS, then from the outlet's country. The story says which, and how many headlines agree.
- **Rank:** number of outlets, your priority for the region and topic, and age.
- **Certainty, 5 to 98:** a score for the evidence, not a probability. Different reports add up, copies of one agency text count once. Your own feeds weigh more than unknown sites, official sources most. Headlines with "could", "reportedly" or a denial lower it. A fitting measurement raises it. The story shows its reasons.
- **Impact, 0 to 100:** number of outlets, topic, whether it touches supply, prices or trade, and what the measured signals show. A language model refines it if you use one.
- **Cause and effect:** every theme in `themes.yaml` says what it typically means and what usually rises or falls. The page compares that with what prices have done since the story began, and stocks with their own market, so a day when everything rises is no reaction. If a headline names no effect but the place matters, such as unrest in Iran, the page says why. All of this is typical, not certain, and no advice. You can change it under Settings, Settings files, `themes.yaml`.
- **Tailwind and headwind:** what this kind of news usually does to a company, weighted by impact and certainty. "Open" means the headline does not say.
- **What matters right now:** the most important well reported topics from different places. Rules choose them; a language model, if you use one, picks from the best 14 and words them.
- **Searches:** Google Trends for 45 countries, trending topics on Bluesky and news shared on Mastodon are matched with the stories by their words. Sport, television and routine searches are hidden. They show what occupies people and never raise the certainty.
- **Undersea cables:** a cable lights up when headlines name it. If they only name a sea, the cables there light up in that area as "could be meant". The 90 routes are schematic: real landing points, joined through the sea, because the exact current routes are not free.
- **Early signals:** distinct people per word on Bluesky and per article on Wikipedia, compared with the usual number. Nothing is flagged in the first 24 hours. One kind alone is "Watching"; a second kind makes it "Ahead of the news", or "Already reported" if three outlets have it.

Known limits: everything is based on words, so some stories stay split or get a wrong place or topic. Headlines in other languages than English and German need translation to be grouped. Coverage of a country depends on how much is written about it in English.

## Has this happened before?

Every story is compared with 123 well-documented events since 2014, from blocked straits and export bans to outages, earthquakes and strikes. A case counts as similar if it is of the same kind and shares the place or the goods. Then Aheadline looks up what 13 prices (oil, gas, gold, indices, copper, wheat, cotton and others) did a day, a week and a month after each case.

- It only shows a pattern if there are at least four cases, if the price moved the same way in at least 7 of 10, if the move is larger than ordinary, and if it would rarely come out by chance among all comparisons (Benjamini and Hochberg, 10%). Otherwise it says that there is no clear pattern.
- Famous cases became famous because they had consequences. So an ordinary event will usually move prices less.
- Add your own cases in `data/cases.txt`, one per line: `2025-04-22 | hack | GB | clothes food | Marks & Spencer reports a cyberattack`. The kinds and goods are listed in `aheadline/data/cases.txt`.

**What if** uses the same supply chains and cases for a question of yours. It is a map of dependencies, not a forecast: stocks, substitutes and politics are not in it.

## Were the signals right?

Aheadline writes down what it claims and checks it later: did three outlets report a topic within two days, was a "certain" story confirmed after two days, did prices move the expected way after five days. The Rising page shows the result; the forecasts of Next 24 hours are checked on that page. Fewer than 20 checks say little, and for price moves 50% is what chance alone would give.
