# dealhound against an agent without it

Rules written on 26 December 2026, before the first run. No results yet. Whatever comes out is published, including a loss.

**Question.** Does the same AI agent answer a purchase request better, faster or with fewer tokens when it has dealhound?

## Contestants
| | Tools | Runs per request | Total |
|---|---|---|---|
| A | Claude Code, Opus 5.6, effort high, with dealhound and its skill | 3 | 9 |
| B | the same model and effort with web search, page reading and a browser, without dealhound | 3 | 9 |
| C | Gemini Deep Research in the Gemini app, the strongest model it offers | 3 | 9 |
| D | Claude deep research workflow, Opus 5.6 | 1 | 3 |
| E | plain chat with web search: claude.ai with Opus, gemini.google.com with Neon | 1 each | 6 |

A against B is the real test, because only dealhound differs. C, D and E are other products with other models: they show what people would otherwise use, not why the result differs. D and E run once and are reported as single examples.

All get the same request, word for word, in a new chat without memory, personal settings or follow-up questions; when one asks something, the answer is "Decide yourself." At most 60 minutes. All runs of one request fit into one day, in random order. No contestant sees another's answer. The whole answer is saved with the model's name and the start and end time. A run that fails counts as a failed run and is not repeated.

One request with one run of A and one of B comes first as a rehearsal. It shows the cost and the mistakes in these rules, and its results are not counted.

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
