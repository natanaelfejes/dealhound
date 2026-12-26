# Benchmark

Answers four questions about the program: does it find what an AI agent finds by going through the sites in a browser, does it throw away anything good, does it copy the facts correctly, and does it recognise one item advertised twice. Written on 25 December 2026, before the first page was collected, and corrected after two independent checks of the method, still before the first page of the held-out goods.

What is measured is the program with settings written by an AI agent, before any AI reads the ads. Classifieds only: of shops the program reads one page of prices as leads, so "finds everything" cannot be said about them.

## Data
Fifteen kinds of goods on real sites. `categories/<name>.yaml` holds the shopper's request, the sites, a narrow price window and the rule that says which ad is right (request and rule were written in Slovak and translated afterwards). `hunts/<name>.yaml` holds the settings, written by an AI agent that had only the request and the skill, never the rule. For the held-out goods the agent also makes the trial run the skill recommends (`trial`), and its requests count.

- **Tuning (5):** phone, washer, bicycle, laptop, couch. We look at the mistakes and improve the program.
- **Held out (10):** lens, stroller, tools, then mixer, coffee, vacuum, console, watch, backpack, pixel. Collected after the program is frozen and opened only with `--held-out`. They give the published numbers. When a category fails, the fix is proved on a new one, not on the same: that is why there are ten. Each rule was written before anybody opened a site for it.

Held out are new goods, not new sites: the same site readers serve them all.

## How the truth is made
1. In the same hour as the program's run, an agent goes through the same sites in a browser, in the same price window (`limits` prints the program's own numbers for each currency), with its own words and misspellings. It writes down each ad that could fit. It does not see the program's settings or results.
2. Every answer of every site is kept, so the program's run can be repeated without the network (`replay`).
3. The ads the program kept get their full text read, and so do three rejected ads per site drawn at random, or nobody could tell whether a title was rejected rightly. An ad that cannot be opened is replaced by another.
4. Two different models judge each ad by the rule: yes, no, unclear. The ads are mixed and carry no origin; the judges get the text, the condition the site states and whether the site marks the item as broken, but no photos. We report how often the two agree and Cohen's kappa. What the two dispute (`disputes`) is settled without seeing who said what. The owner handed that to a third model from another family (Gemini Helium XHigh), which got the same rule and text without names, phone numbers or links; no person judged the ads. Where it was not sure either, the item stays unclear. `score` refuses to run while one label is missing.

## What is measured
| Question | Number | Limit on the held-out goods |
|---|---|---|
| Finds everything? | right ads found by hand that reach the user; the rest listed as never seen, rejected, gone, unread or joined. A joined copy counts when the user sees the right ad it points to; those pairs are printed | ≥ 95 %, each miss explained |
| Throws away anything good? | right ads found by hand that were rejected (complete), and right ads in the sample of rejected ones ("k of n") | 0 |
| How much is left to read? | right ads among those kept | reported |
| Copies facts correctly? | price, currency and place, each alone, against the notes made by hand | ≥ 98 % each |
| Joins two different items? (it joins only when the whole text, the title and the price match) | pairs of different items marked "same" | 0 |
| Recognises one item twice? | pairs of the same item marked "same" or "maybe", each reported | ≥ 90 % |

**Pairs.** The same = one physical piece advertised twice; two equal pieces of one dealer are different pieces, reported apart. Candidates come from three places that ask none of the compared methods: every two ads of one category within 25 % of the price, sampled at random within bands of plain letter similarity; pairs of one seller; pairs from one town at one price. Then the pairs any compared method points at are added. Those extra pairs show wrong joins, but they flatter the share of copies found, so `copies_found_without_the_methods` counts the copies from the first three places alone, and that is the number to publish. Copies that none of these finds stay unknown. Two judges see both ads and whether the seller is the same, not the photos or the method's answer. The method is chosen on tuning goods only. Photos are downloaded for finalists only, so real hunts hold too few shared ones to compare; that rule is checked on invented cases. Pairs with texts we changed on purpose are reported apart: sentences reordered, the last one left out, a shorter title, a lower price; and the same text with another number or colour (`pairs.py altered`). Rewritten and translated texts are not covered.

## Results
Collected on 26 December 2026. Ten kinds of goods that were never used to tune the program, 1,526 right ads found by hand.

| Site | Right ads found by hand | Reached the user | |
|---|---|---|---|
| Willhaben | 565 | 561 | 99.3 % |
| Bazoš.cz | 188 | 183 | 97.3 % |
| Bazoš.sk | 145 | 144 | 99.3 % |
| DBA | 112 | 111 | 99.1 % |
| Sbazar | 62 | 56 | 90.3 % |
| Facebook, Slovakia only | 35 | 35 | 100 % |
| **These six together** | **1,107** | **1,090** | **98.5 %** |
| Kleinanzeigen | 419 | 218 | **52 %** |
| All seven | 1,526 | 1,308 | 85.7 % |

**Kleinanzeigen failed.** 180 of its 201 lost ads were found by the program but not read. The console search left 1,375 ads to read there and the test allowed 120, so all 193 right consoles were lost: 180 unread, 10 never seen, 3 rejected. During the second reading of the watches the site refused us (HTTP 403 after 152 requests in ten minutes), with 100 texts still unread. We read those an hour later, one every 15 to 30 seconds, without another refusal. Before that the site stood at 122 of 420 (29 %) and all seven at 1,212 of 1,527 (79.4 %). Both judges then judged 98 watches again, now by the whole text: one turned out to have a broken button and left the count. The split into six sites and one was made after we saw the result, so read both lines.

| Goods | Reached the user | After the first reading | Lost |
|---|---|---|---|
| Stroller | 40 of 40 | 31 | |
| Stand mixer | 78 of 78 | 24 | |
| Vacuum cleaner | 51 of 51 | 51 | |
| Backpack | 223 of 224 | 70 | 1 rejected: a lot of small and adult bags |
| Coffee machine | 455 of 458 | 279 | 3 never seen |
| Phone (Pixel 8) | 17 of 18 | 17 | 1 never seen: the title does not name the model |
| Lens | 9 of 11 | 9 | 2 rejected: 660 and 800 km away, no delivery |
| Power tools | 1 of 1 | 0 | |
| Watch | 411 of 429 | 311 | 18 never seen, mostly misspelled |
| **Game console** | **23 of 216** | 23 | 180 unread, 10 never seen and 3 rejected, all on Kleinanzeigen |

The limit of 95 % held for six of the ten, for the watch only after that slow extra reading: 95.8 %, which proves about 94 %. The console missed it. Lens, phone and tools have too few ads to tell. One ad with a one-word title counts as reached because of a fix made after it had been lost here, in the first three goods; that fix was not proved on new goods.

- **The first reading is not enough.** In the versions measured, one run read at most 60 texts per site by default and the user had to run it again. The newest version reads everything the request limits allow in one run, and `--wait` continues after the hour. That version was not measured.
- **Facts:** 1,863 ads compared with the notes made by hand. Price and currency were right in all of them, the place was missing in 3.
- **Thrown away:** 3 right ads in a random sample of 109 rejected ones, 2 consoles and 1 lens.
- **Left to read:** 1,437 of the 1,931 kept and read ads were right. The rest is the agent's work.
- **Judges:** they agreed on 95 to 100 % of the ads, kappa 0.91 to 1.
- **Pairs** (lens, stroller, tools): 177 judged, two of them real copies. None joined wrongly, both copies marked "maybe". Two copies are too few to speak of a share.

**The agent's choice.** A Sonnet agent with the skill picked the five best mixers out of 124 waiting ones, without photos and without looking at sellers. Both judges had marked all five as right. That says it did not recommend a wrong item, not that these were the five best.

## What the numbers do not say
- Below 59 right ads we publish "k of n", never "at least 95 %": 57 of 60 only proves about 88 %. Nothing wrong in 40 cases still allows 7 %, in 300 cases 1 %.
- The agent in the browser uses the sites' own search too. What that search hides, both miss.
- A site where the browser found nothing or was refused is not measured. A list the program did not read to the end is printed with the result.
- Unclear ads found by hand are listed with their fate, not scored.
- It speaks about an AI agent searching the sites in a browser, not about a person, and that agent may think of the same words as the one that wrote the settings.
- The price windows are narrow and leave out the cheap end, where accessories, broken items and scams gather. The numbers hold for lists that short.
- `replay` cannot check a rule that lets more ads through: it stops when the program asks for a page nobody kept. It says nothing about refusals and pauses either.
- Condition, damage, coordinates and photos copied from a page are not checked, and most sites have one currency, so that number is easy.
- **The program changed between the goods.** We froze it before each round and fixed what the round found, so the ten goods were not read by one version. The newest version was not measured.
- **The limits changed too.** The first four goods were read under tight caps (12 texts per site, 40 for the mixer), the later ones with 120 or 200. The cap for Willhaben was raised from 1,000 to 1,300 requests during the test. Texts left unread were fetched up to some hours later; both results are in the table.
- The console was started again from the beginning once, and the watch and the coffee machine were collected in several parts.
- Unread ads that nobody found by hand were not judged. Right ads the program found and the browser did not (150) are not in the percentages.
- **Ads that do not name the model.** "DeLonghi Kaffeemaschine" or "Nintendo Switch" may be the wanted model or not. The judges left 436 ads found by hand unclear, and they are not in the percentages. The program never saw 165 of them, because it searches by name: 154 on the six sites, 11 on Kleinanzeigen. If every one of the 154 were right, the 98.5 % would be 86 %.
- Some hand searches were incomplete: one long list on DBA was left after page 2 of about 5, broad words for the phone were read on the first page only, and Sbazar stopped the phone search with its consent page. Backpack and phone were not searched on Kleinanzeigen.
- One judge once ran the other judge's helper script. It only printed the ads' texts.
- No cars, property, clothes by size or services. Seven sites in five countries; shops, price comparers and Facebook outside Slovakia are not measured.
- One home connection in Slovakia, one day of collecting. Sites change.

## Running it
Real ads and photos stay on the machine that collected them. `BENCH_DATA=<folder> python bench/bench.py replay|tolabel|score <category>` needs them; `record` collects new ones, at most 4,000 requests in total and 1,000 per site (1,300 for Willhaben) over the whole benchmark; the first four held-out goods were read under caps of 910, 180 and 270. Pages the agent opens in the browser are not counted by the script, enter them in `ledger.jsonl`. `rest` later reads the texts a collection left unread; the first result stays beside it. `BENCH_DATA=<folder> python bench/pairs.py make|pool|score` does the same for pairs; its method `meaning` needs `uv run --with model2vec`. `pytest tests/test_bench.py tests/test_bench_pairs.py` checks the scripts themselves.
