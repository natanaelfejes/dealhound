# Benchmark

Answers four questions about the program: does it find what an AI agent finds by going through the sites in a browser, does it throw away anything good, does it copy the facts correctly, and does it recognise one item advertised twice. Written on 25 December 2026, before the first page was collected, and corrected after two independent checks of the method, still before the first page of the held-out goods.

What is measured is the program with settings written by an AI agent, before any AI reads the ads. Classifieds only: of shops the program reads one page of prices as leads, so "finds everything" cannot be said about them.

## Data
Nine kinds of goods on real sites. `categories/<name>.yaml` holds the shopper's request, the sites, a narrow price window and the rule that says which ad is right (request and rule were written in Slovak and translated afterwards). `hunts/<name>.yaml` holds the settings, written by an AI agent that had only the request and the skill, never the rule. For the held-out goods the agent also makes the trial run the skill recommends (`trial`), and its requests count.

- **Tuning (5):** phone, washer, bicycle, laptop, couch. We look at the mistakes and improve the program.
- **Held out (3):** lens, stroller, tools. Collected on another day, after the program is frozen, and opened only with `--held-out`. They give the published numbers. If they fail, the fix is proved on a new category, not on these.
- **New (1):** mixer. The held-out goods failed (three right ads rejected, nine left unread), so this one was chosen, with its rule, after the fix and before anybody opened a site.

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
| | Held out: lens, stroller, tools | New: mixer |
|---|---|---|
| Right ads found by hand | 52 | 78, all on Willhaben |
| Seen by the program | 52 | 78 |
| Reached the user | **40 of 52, limit failed** | first reading 24 of 78, after the second **78 of 78** |
| Lost | 9 left unread by the cap, 2 lenses 660 and 800 km away without delivery, 1 title of one word (fixed since) | none |
| Right ads among those kept and read | 45 of 60 | 78 of 94 |
| Price, currency, place | 69 of 69, 69 of 69, 68 of 69 | 116 of 116 each |
| Judges agree | 138 of 139 | 135 of 137 |

Pairs from the held-out goods: 177 judged, two of them real copies. None joined wrongly, both copies marked "maybe". Two copies are too few to speak of a share.

All 78 mixers found means at most 3.8 % missed with 95 % confidence, for one kind of goods on one site. Tools measured next to nothing: one right ad.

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
- The benchmark reads less per site than the program normally does (10 requests for the search and 12 texts, 40 for the mixer), to stay polite. An ad left unread counts as not reached.
- The mixer was read in two goes. The cap stopped the first one after 24 texts on Willhaben; the owner then allowed more requests and the other 101 were read some three hours later with a newer version of the program. `score` prints both results, and both are published.
- Two days (25 and 26 December 2026), one home connection in Slovakia. Sites change.

## Running it
Real ads and photos stay on the machine that collected them. `BENCH_DATA=<folder> python bench/bench.py replay|tolabel|score <category>` needs them; `record` collects new ones, at most 4,000 requests in total and 1,000 per site (1,300 for Willhaben) over the whole benchmark; the first four held-out goods were read under caps of 910, 180 and 270. Pages the agent opens in the browser are not counted by the script, enter them in `ledger.jsonl`. `rest` later reads the texts a collection left unread; the first result stays beside it. `BENCH_DATA=<folder> python bench/pairs.py make|pool|score` does the same for pairs; its method `meaning` needs `uv run --with model2vec`. `pytest tests/test_bench.py tests/test_bench_pairs.py` checks the scripts themselves.
