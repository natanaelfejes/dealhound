<div align="center">

<img src="docs/assets/icon.svg" width="96" alt="">

# dealhound

**Your AI agent reads the classifieds and tells you which offer is worth buying.**

[![tests](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml/badge.svg)](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-14684a)](LICENSE)

[Website](https://natanaelfejes.github.io/dealhound/) · [Install](#install) · [Sites](#what-it-reads) · [Benchmark](#does-it-miss-good-ads) · [Add a site](#add-your-own-site)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/report-dark.png">
  <img src="docs/assets/report-light.png" width="760" alt="A report ranking four offers of one coffee machine: refurbished 349 EUR at 46 € a year, used 260 EUR at 47 €, used 190 EUR at 51 €, new 449 EUR at 51 €">
</picture>

<sub>The table at the top of a report. The offers in it are invented.</sub>

</div>

Ask your agent for "a used KitchenAid under 400 €, Austria or Czechia". dealhound searches the classifieds and shops there, and the agent reads the ads that fit. You get a short ranking with reasons, links and questions for the sellers. Run it again in three days to see what is new, cheaper or gone.

It is free and runs on your computer. You don't need an account or an API key for it.

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and [git](https://git-scm.com/downloads).

```
uv tool install git+https://github.com/natanaelfejes/dealhound
```

Then add the skill to your agent:

| Agent | How |
|---|---|
| Claude Code | `/plugin install dealhound --marketplace natanaelfejes/dealhound` |
| Codex | `codex plugin marketplace add natanaelfejes/dealhound`<br>`codex plugin add dealhound@dealhound` |
| Claude Desktop | open [dealhound.mcpb](https://github.com/natanaelfejes/dealhound/releases/latest/download/dealhound.mcpb) |
| Antigravity and others | see [docs/install.md](docs/install.md) |

Now ask: *"Find me a used washing machine under 300 €, I live in Bratislava."*

## What it reads

| Country | Second-hand ads | Shops | Price comparison |
|---|---|---|---|
| Slovakia | Bazoš, Facebook Marketplace | Alza, Allegro | Heureka |
| Czechia | Bazoš, Sbazar, Facebook Marketplace | Alza, Allegro | Heureka, Zboží.cz |
| Austria | Willhaben, Facebook Marketplace | Amazon, Amazon Resale | Geizhals |
| Denmark | DBA, Facebook Marketplace | | |
| Germany | Kleinanzeigen, Facebook Marketplace | Amazon, Amazon Resale | |

Facebook is read only in towns of these five countries, and Amazon only at amazon.de. Run `deals check` to see which sites work from your computer today. [docs/sites.md](docs/sites.md) describes each one.

### Add your own site

A site is one Python file in `~/.dealhound/sites/`, so you don't have to fork anything. Give your agent the address and say "add this site". It follows [the guide](skills/dealhound/adding-a-site.md) and tests the result.

## How it works

1. The agent picks the search words for each country, the price range and the pickup area.
2. The program reads the result lists, drops what doesn't fit, merges reposts and remembers every price. It also says how much it saw, for example "seen 118 of 122".
3. The agent reads the ads that are left, looks at the photos of the promising ones and checks the best sellers.

Offers are ranked by **yearly cost**: the price with delivery, plus expected repairs and the risk of a scam, minus what you can resell it for, divided by the years you will use it. That is how a refurbished machine with a warranty can beat a cheaper used one. Lifetimes, repairs and risks are estimates, and you can change them.

An agent with a browser can do this too, but it has to go through every result page itself and remember what it saw last time. Here a program does that part.

You can also run it by hand: `deals new`, `deals run`, `deals list`, `deals report`. `deals --help` shows the rest.

## Does it miss good ads?

Sometimes. An AI agent searched the same sites in a browser within the same hour and wrote down every ad that fit. Two other models judged the ads without knowing who had found them.

| | Lens, stroller, tools | Stand mixer |
|---|---|---|
| Matching ads found in the browser | 52 | 78 |
| Seen by the program | 52 | 78 |
| Reached the user | **40** | **78**, after a second reading |
| Price, currency and place copied correctly | 206 of 207 | 348 of 348 |
| Different items merged by mistake | 0 of 177 judged pairs | not measured |

The first column missed our target of 95 %. Nine of the twelve lost ads were never opened because of a request cap we had set for the test. One had a one-word title, which is fixed since. Two were 660 and 800 km away without delivery. The mixer search hit the same cap: its first reading got 24 of 78, and the second, three hours later, read the rest. No human judged the ads. [Method and limits](bench/README.md)

## Before you use it

- **Site terms.** Willhaben, DBA and Kleinanzeigen forbid automated reading, and Bazoš allows its API only with consent. We have not read the terms of all the others. Whether you use a site this way is your decision; `--skip SITE` leaves one out.
- **Blocking.** The program pauses between requests and stops when a site refuses, but a site can still block your address. It never logs in or solves captchas. It does identify itself as a common browser.
- **Other people's data.** Ads contain texts and photos of real people. They stay in `~/.dealhound` until you run `deals forget <hunt> --yes`, but your agent reads them, so they also reach the company that runs its model.

dealhound can't message sellers or pay. That part is yours.

## Contributing

New sites, repairs and checklists are welcome: [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md). For Facebook alerts that run all the time, see [ai-marketplace-monitor](https://github.com/BoPeng/ai-marketplace-monitor).

[MIT licence](LICENSE)
