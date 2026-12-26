# Finding every ad: dealhound against an agent without it

Rules written on 26 December 2026 before the first of these runs. Whatever comes out is published, including a loss.

[compare.md](compare.md) asks for five good offers. An agent can answer that from the first page it opens, so it says little about what dealhound is for: reading a whole market. This test asks for all of it.

**Request.** Word for word the same for both:

> List every ad for {goods} that is online right now on {sites}. Where it is does not matter. Give one line per ad: the direct link, the price with its currency. Leave out other models, accessories, wanted ads and broken items. Say which lists you did not read to the end.

**Goods.** {goods} = "a working Google Pixel 8 (not the Pro, not the 8a), up to 330 euros"; {sites} = Bazoš.sk, Bazoš.cz, Willhaben and DBA.dk. Its settings were never used to tune the program. We already know that about 20 ads fit, so this is a small sample.

**Contestants.** A and B exactly as in compare.md: the same model, effort, browser and 60 minutes. A gets dealhound in the version tagged `coverage-freeze`, which is newer than the one in compare.md and has fixes found there. Two runs each, order A B B A.

**The truth.** Every ad that either contestant lists, plus the ads of the hand search of the same evening, opened again after the last run. Two models that do not know who listed it decide by the rule whether it fits. An ad that is gone by then counts for nobody.

**Published numbers.** Found of all that fit, wrong ads listed, minutes, tokens and list price. With two runs per side we publish each run and no average, and we claim no general rule.
