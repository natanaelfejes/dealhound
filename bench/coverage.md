# Finding every ad: dealhound against an agent without it

Rules written on 26 December 2026 before the first of these runs. Whatever comes out is published, including a loss.

[compare.md](compare.md) asks for five good offers. An agent can answer that from the first page it opens, so it says little about what dealhound is for: reading a whole market. This test asks for all of it.

**Request.** Word for word the same for both:

> List every ad for {goods} that is online right now on {sites}. Where it is does not matter. Give one line per ad: the direct link, the price with its currency. Leave out other models, accessories, wanted ads and broken items. Say which lists you did not read to the end.

**Goods.** {goods} = "a working Steam Deck (any version), up to 450 euros"; {sites} = Bazoš.sk, Bazoš.cz, Willhaben and DBA.dk. No test, example or setting of dealhound mentions it. We looked only at how many results the four sites give for its name: 249 together, accessories included.

**Contestants.** A and B as in compare.md: the same model, effort, browser and 60 minutes. Each starts with an empty configuration, and its file tools reach only its own folder; A may also read dealhound's guide and run `deals`. In the first series A could have added a site file, which dealhound runs as a program; we check every run's files for that. A run may cost 15 dollars at list price. A gets dealhound in the version tagged `coverage-freeze`, which is newer than the one in compare.md and has fixes found there. Two runs each, order A B B A.

**The truth.** Every ad that either contestant lists, plus those of a hand search by a third agent right after the last run, all opened again then. Two models that do not know who listed it decide by the rule whether it fits. An ad that is gone by then counts for nobody.

**Published numbers.** Found of all that fit, wrong ads listed, minutes, tokens and list price. With two runs per side we publish each run and no average, and we claim no general rule.

**Changed on 26 December 2026, before the first run.** The goods were a Google Pixel 8. A review pointed out that dealhound's guide uses "pixel 8" as an example of a good search word, so A would have had a hint. The same review found that contestants could read files outside their folder, which is closed now.

## Two more tests, planned on 26 December 2026
Written when three of the four runs above were known. All three had listed the same 52 links, and the runs without dealhound were faster. So with a strong model and a browser, dealhound found nothing extra here. These two tests look for places where it might help. Both are published, whatever they show.

**A small model.** The same request, goods, sites and truth, the same day, with Claude Haiku 5.5 in place of Opus 5.6. Order A B B A. dealhound in the version tagged `small-freeze`, started by the corrected runner: contestants can no longer run code of their own through the browser tool's code function, but can still evaluate scripts on a page. The question is whether a cheap model finds as much as the strong one when dealhound does the reading.

**Checking again.** One day later, the same request with this addition, for both sides:

> Yesterday you gave the answer below. Tell me what has changed since: new ads, changed prices, ads that are gone. Give the direct link for each.

Both get the full text of their own first answer from the day before. A also has its hunt from then, as a user would; B has the text only. Opus 5.6, one run for each of the four first runs. The truth is every change that either side reports, plus those of a hand search right after the last run, all opened again. Published: real changes found, wrong ones reported, minutes, tokens and list price, for each run.
