# dealhound against an agent without it

Rules written on 26 December 2026, before the first run. No results yet. Whatever comes out is published, including a loss.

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

Here dealhound was slower and dearer, and its first pick was the same ad as B's. Ten of the 15.5 minutes were the trial run, which asked every shop for every search word. That is fixed (`0967263`), so the counted runs use a newer version than the rehearsal. The links and facts of these answers were not scored.

## What went wrong
- **The owner's instructions were present.** All runs of A and B in this series started with the owner's personal Claude Code instructions: how to phrase a reply, and files to read first. `--setting-sources project` does not keep them out. Both sides had them. One B run read 40 lines of an unrelated private file because of them. The runner now starts with an empty configuration.
- **Files were not closed off.** Contestants could have read files outside their folder, earlier answers included. We searched the file paths in their tool calls and found none that opened an earlier answer. The runner now allows only their own folder. A later review found one more way out for A: dealhound runs Python files from its sites folder, and A could write there. No run did; that is closed too. These are permission rules, not a sandbox.
