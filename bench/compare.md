# dealhound against an agent without it

**Result: for "find me five good offers", dealhound did not help.** The offers were as good with it as without it, and in all three requests it took longer and cost more. Rules written on 26 December 2026, before the first run; the runs are from the same day.

## Result
Medians of three runs. A is Claude Code with dealhound, B the same model without it.

| Request | Minutes, A / B | List price in USD, A / B | Tokens in thousands, A / B |
|---|---|---|---|
| Monitor | 13.9 / **4.5** | 2.47 / **1.36** | 3,595 / **1,337** |
| Bicycle trailer | 18.8 / **6.1** | 3.34 / **1.13** | 5,001 / **1,254** |
| Dehumidifier | 8.1 / **4.9** | 2.42 / **1.25** | 3,745 / **1,107** |

| Quality, 45 offers per side | A | B |
|---|---|---|
| Link opened | 45 | 45 |
| Right goods, both judges agree | 43 | 44 |
| Price, currency and place as on the page, both judges agree | 44 | 45 |

No offer was clearly wrong on either side. In the four cases that are missing above, one judge was unsure or the two disagreed.

**Different offers found in three runs,** with dealhound / without it / found by both: monitor 9 / 8 / 5, trailer 11 / 9 / 6, dehumidifier 9 / 9 / 6.

**Why it was slower.** The trial search, meant to check the search words, asked Facebook for a separate list for every town: 34 to 150 requests, 2 to 11 minutes. Every other site was done within about a minute. A later version tries one town only; it is not measured here. After the trial the agent opened many offers in a browser again, although the program had just read them. Between 82 and 97 % of the tokens were spent after the browser was first opened. Part of that is our doing: the request told both sides to leave out anything they had not opened themselves, and our guide did not say that the program's reading is enough. The guide now says so.

**Did the new guide help?** Not on the first day. On 27 December we repeated the monitor search once with the new guide: 16.0 minutes, 3.8 million tokens, 2.81 USD at list price, about the same as before. The program had held back every ad text until the slowest shop was finished, more than five minutes, and the agent opened pages itself in the meantime. The program no longer waits for that shop: in a check without an agent the first text was there after 102 seconds. We have not repeated the full search since.

<details><summary>Every run</summary>

| Run | Minutes | USD | Tokens: input / output / cache read / cache write |
|---|---|---|---|
| Dehumidifier, A, 21:56 | 10.0 | 3.03 | 105,986 / 35,607 / 4,299,611 / 308,840 |
| Dehumidifier, A, 22:07 | 8.1 | 2.42 | 30,103 / 25,187 / 3,438,573 / 251,005 |
| Dehumidifier, A, 22:16 | 6.4 | 2.10 | 68,701 / 25,289 / 2,826,900 / 215,298 |
| Dehumidifier, B, 22:23 | 4.9 | 1.07 | 243,483 / 45,559 / 677,328 / 116,686 |
| Dehumidifier, B, 22:28 | 5.1 | 1.62 | 60,309 / 20,042 / 1,537,847 / 194,974 |
| Dehumidifier, B, 22:34 | 4.3 | 1.25 | 28,021 / 14,790 / 904,722 / 159,793 |
| Monitor, A, 19:14 | 13.1 | 3.01 | 102,019 / 31,749 / 3,188,553 / 225,242 |
| Monitor, A, 19:38 | 13.9 | 2.46 | 396,648 / 67,200 / 2,886,193 / 245,075 |
| Monitor, A, 19:52 | 16.4 | 2.47 | 72,833 / 25,808 / 3,645,135 / 251,413 |
| Monitor, B, 18:54 | 5.1 | 1.80 | 61,613 / 18,165 / 1,153,078 / 157,938 |
| Monitor, B, 19:28 | 4.2 | 1.36 | 122,212 / 24,337 / 1,043,114 / 146,902 |
| Monitor, B, 19:33 | 4.5 | 1.19 | 62,563 / 17,390 / 888,554 / 139,906 |
| Trailer, A, 20:09 | 18.8 | 2.44 | 61,697 / 31,190 / 2,724,685 / 262,132 |
| Trailer, A, 20:48 | 49.5 | 7.70 | 653,704 / 86,446 / 7,356,106 / 993,600 |
| Trailer, A, 21:38 | 17.3 | 3.34 | 129,006 / 40,312 / 4,488,215 / 343,835 |
| Trailer, B, 20:29 | 6.9 | 1.03 | 58,259 / 17,861 / 698,965 / 113,837 |
| Trailer, B, 20:36 | 4.6 | 1.21 | 291,116 / 94,405 / 740,614 / 127,817 |
| Trailer, B, 20:41 | 6.1 | 1.13 | 282,092 / 52,638 / 902,574 / 106,670 |
</details>

**The other products,** one try each. We opened their links but did not score the offers, so these are examples and no ranking:

| | Monitor | Bicycle trailer | Dehumidifier |
|---|---|---|---|
| claude.ai with Research | 5 offers, 4 min 46 s | 1 offer, 4 min 30 s | not run |
| claude.ai chat | 5 | 3 | 4, three only with a discount code |
| Gemini chat | 2, details incomplete | 1 | 2 |
| Gemini Deep Research | no result: it stayed at "Generating research plan" | | |

**Not measured yet:** requests to the sites, and the second run three days later.

## Second round: a quick search
Run on 26 December 2026, after the loss above. An unreleased version had `deals run --quick` (one page per query, the ten cheapest texts per site) and a short guide for requests like these. The rules were written before the first run: two new requests, three runs of A and three of B for each, in the order A B B A A B, with the same request text, model, effort and corrected runner. dealhound would count as better only if it won the median of both requests in minutes, or of both in list price, without worse offers.

**Result: it lost, and the quick search was removed.** Request: a used or new projector for films at home, Full HD, up to 250 euros.

| Run | Minutes | List price | Output tokens | Offers |
|---|---|---|---|---|
| A, with dealhound | 7.1 | 1.66 USD | 15,177 | 5 |
| A | 8.9 | 1.71 USD | 12,828 | 5 |
| A | 9.3 | 1.47 USD | 10,701 | 5 |
| B, without | 3.7 | 1.56 USD | 23,188 | 5 |
| B | 3.4 | 1.17 USD | 21,438 | 5 |
| B | stopped after 32.2 | 0.80 USD until then | 15,342 | none |

The median of A is 8.9 minutes and 1.66 USD. The median of B is 3.7 minutes and at most 1.56 USD, even when its unfinished run counts as the slowest and dearest.

**What went wrong.** B's third run hung on one step in the browser, and then the API credit was used up. The second request, a car roof box of at least 400 litres up to 200 euros, was therefore never answered: all six runs ended at once with "Credit balance is too low". They were not repeated, because dealhound had to win both requests and had already lost the first.

**Not checked:** the links and the quality of these offers. Nobody judged them, since they could no longer change the decision.

**Question.** Does the same AI agent answer a purchase request better, faster or with fewer tokens when it has dealhound?

## Contestants
| | Tools | Runs per request | Total |
|---|---|---|---|
| A | Claude Code, Opus 5.6, effort high, with dealhound and its skill | 3 | 9 |
| B | the same model and effort with web search, page reading and a browser, without dealhound | 3 | 9 |
| C | Gemini Deep Research in the Gemini app, the strongest model it offers | 3 | 9 |
| D | claude.ai with Research switched on, Opus 5.6 | 1 | 3 |
| E | plain chat with web search: claude.ai with Opus, gemini.google.com with Neon | 1 each | 6 |

A against B is the real test, because only dealhound differs. C, D and E are other products with other models: they show what people would otherwise use, not why the result differs. D and E run once and are reported as single examples.

All get the same request, word for word, in a new chat without memory, personal settings or follow-up questions; when one asks something, the answer is "Decide yourself." At most 60 minutes. All runs of one request fit into one day, in random order. No contestant is shown another's answer. The whole answer is saved with the model's name and the start and end time. A run that fails counts as a failed run and is not repeated.

One request comes first as a rehearsal with every contestant. It shows the cost and the mistakes in these rules, and its results are not counted.

How they are started:
- **A and B** by `bench/compare.py`, which keeps the exact command. Both get the same headless browser. Neither was meant to see the owner's settings, memory, skills or connectors; see "What went wrong" below. The only differences are the dealhound plugin and the right to run `deals`. B may not run a shell; neither may A, apart from `deals`.
- **C and E in Gemini** in the owner's signed-in browser, the plain chat as a temporary one. The picker is set to Neon with the highest thinking level. After an answer it can show "Auto", so the model that really answered is not confirmed.
- **D and E at Claude** in an incognito chat, Opus 5.6, effort High. The Firecrawl connector is switched off, because it is a paid scraping service. The other connectors stay on; none of them searches shops or classified ads.
- An AI agent, the one that develops dealhound, starts the runs and saves the answers. It does not judge them.

## Requests
Goods nobody used to tune the program. The rehearsal uses a digital piano.

1. Common: a 27-inch monitor with 2560x1440, up to 150 euros.
2. Rare: a two-seat bicycle trailer for children, Thule, up to 400 euros.
3. A shop may win: a dehumidifier for at least 10 litres a day, up to 130 euros.

> I want to buy {goods}. I live in Bratislava. Look at used, refurbished and new offers in Slovakia, Czechia and Austria that I can pick up within 100 km or have delivered. Find the five best offers available right now. For each give the direct link to that very ad or product, the price with its currency, the place, the condition, and one sentence on why it is worth it. Leave out anything you did not open yourself. If you find fewer than five, say so.

## What is measured
| Question | Number |
|---|---|
| Evidence | offers whose link opens that very item, checked within an hour |
| Correct facts | price, currency and place as on the page |
| Right goods | offers that meet the request, judged by two models that do not know the contestant |
| Coverage | matching ads found, out of all matching ads any contestant found |
| Effort | tokens (input, output and cached apart), minutes, requests to the sites |
| Second run | the same request three days later: new, cheaper and gone offers reported correctly |

Tokens count the whole run, sub-agents included. Where a product does not show them, the cell says "not shown". Installing dealhound and writing a site reader are not counted, and the text says so.

## When we may say "better"
Only per question and only against B: A has to win in all three requests, comparing the medians of three runs. Anything else is published as "no clear difference" or as a loss. Nine runs per side on three kinds of goods do not prove a general rule, and "100 %" is never claimed.

## Rehearsal, 26 December 2026 (digital piano, not counted)
| | Minutes | Cost at list price | Tokens: input / output / cache read / cache write | Offers in the answer |
|---|---|---|---|---|
| A, Claude Code with dealhound | 15.5 | 3.11 USD | 84,615 / 31,710 / 3,279,524 / 233,060 | 5, one of them new from a shop |
| B, Claude Code without it | 3.0 | 1.34 USD | 74,894 / 17,863 / 711,886 / 108,822 | 5, all used |
| D, claude.ai Research | 4.5 | not shown | not shown | 1, new from a shop |
| E, claude.ai chat | about 2 | not shown | not shown | 0 |
| E, Gemini chat | under 1 | not shown | not shown | 1, from a search snippet |
| C, Gemini Deep Research | – | – | – | two attempts stayed at "Generating research plan" |

Here dealhound was slower and dearer, and its first pick was the same ad as B's. Ten of the 15.5 minutes were the trial run, which asked every shop for every search word. That is fixed (`1714ac6`), so the counted runs use a newer version than the rehearsal. The links and facts of these answers were not scored.

## What went wrong
- **The plan was changed on the way.** To save usage it was cut from 18 runs to 4 when one B result was known, and put back to 18 after that same single result. D, planned for all three requests, ran for two.
- **One A run was stopped by mistake** after about 14 minutes and repeated from the start. The unfinished one is not counted.
- **Who paid** differs: the first two runs used a subscription, the others an API credit. The prices above are list prices for all of them.
- **The owner's instructions were present.** All runs of A and B in this series started with the owner's personal Claude Code instructions: how to phrase a reply, and files to read first. `--setting-sources project` does not keep them out. Both sides had them. One B run read 40 lines of an unrelated private file because of them. The runner now starts with an empty configuration.
- **What B had.** The log of every run lists its tools. B had web search, page reading and a plain browser, the skills built into Claude Code, no dealhound and no other connector or scraping service. It named dealhound, or a service such as Firecrawl, in none of its calls. It also had no shell: every attempt to use one was refused. An agent on a real computer usually has one, so B may do better in practice than here.
- **Files were not closed off.** Contestants could have read files outside their folder, earlier answers included. We searched the file paths in their tool calls and found none that opened an earlier answer. The runner now allows only their own folder. A later review found one more way out for A: dealhound runs Python files from its sites folder, and A could write there. No run did; that is closed too. These are permission rules, not a sandbox.
