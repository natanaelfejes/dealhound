# dealhound against an agent without it

Rules written on 26 December 2026, before the first run. No results yet. Whatever comes out is published, including a loss.

**Question.** Does the same AI agent answer a purchase request better, faster or with fewer tokens when it has dealhound?

## Contestants
| | Tools |
|---|---|
| A | Claude agent with dealhound and its skill |
| B | the same model with web search, page reading and a browser, without dealhound |
| C | Claude deep research |
| D | Gemini Deep Research |

All get the same request, word for word, and may run until they say they are finished, at most 60 minutes. A and B run three times per request, C and D once, because they are different products and serve only as orientation. The order is drawn at random and all runs of one request fit into one day. No contestant sees another's answer.

## Requests
Three kinds of goods that nobody used to tune the program: one common, one rare, one where a shop may beat a used item. Each names a budget, countries and a place, and asks for the five best offers with links.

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
Only per question and only against B: A has to win in all three requests, comparing the medians of three runs. Anything else is published as "no clear difference" or as a loss. Nine runs per side do not prove a general rule, and "100 %" is never claimed.
