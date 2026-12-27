<div align="center">

<img src="docs/assets/icon.svg" width="96" alt="">

# dealhound

**Stop checking for deals every day.**

[![tests](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml/badge.svg)](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-14684a)](LICENSE)

</div>

Tell your AI agent what you want to buy. dealhound searches Facebook Marketplace, Amazon and local second-hand sites and shops in five European countries. Put it on a timer, then ask what changed: which second-hand ads are new, cheaper or gone, and whether a shop has a better price. Your agent reads the ads, checks the best ones and says which offer is worth buying.

Free, and it runs on your computer. [See the website](https://dealhound.nfejes.me/)

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/report-dark.png">
  <img src="docs/assets/report-light.png" width="760" alt="A report ranking four offers of one coffee machine: refurbished 349 EUR at 46 € a year, used 260 EUR at 47 €, used 190 EUR at 51 €, new 449 EUR at 51 €">
</picture>

<sub>The table at the top of a report. The offers in it are invented.</sub>

</div>

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and [git](https://git-scm.com/downloads).

```
uv tool install git+https://github.com/natanaelfejes/dealhound
```

Then connect your agent:

| Agent | How |
|---|---|
| Claude Code | `/plugin install dealhound --marketplace natanaelfejes/dealhound` |
| Codex | `codex plugin marketplace add natanaelfejes/dealhound`<br>`codex plugin add dealhound@dealhound`<br>then [allow network access](docs/install.md) |
| Claude Desktop | open [dealhound.mcpb](https://github.com/natanaelfejes/dealhound/releases/latest/download/dealhound.mcpb) (needs only uv) |
| Cursor and other tools with skills | `npx skills add natanaelfejes/dealhound` |
| Antigravity and the rest | see [docs/install.md](docs/install.md) |

Now ask: *"Watch for a used washing machine under 300 € around Bratislava and tell me when a good one turns up."*

## Keep it searching

Each search is saved as a "hunt" with a name; `deals hunts` lists them.

```
deals schedule my-hunt   # prints a timer entry for you to add
deals news my-hunt       # what is new, cheaper, reserved or gone since you last looked
```

The timed search uses no AI and no tokens. If a site refuses, it says so instead of reporting "nothing new". [Get a daily report](docs/watching.md)

## Sites it searches

| Country | Second-hand ads | Shops | Price comparison |
|---|---|---|---|
| Slovakia | Bazoš, Facebook Marketplace | Alza, Allegro | Heureka |
| Czechia | Bazoš, Sbazar, Facebook Marketplace | Alza, Allegro | Heureka, Zboží.cz |
| Austria | Willhaben, Facebook Marketplace | Amazon, Amazon Resale | Geizhals |
| Denmark | DBA, Facebook Marketplace | | |
| Germany | Kleinanzeigen, Facebook Marketplace | Amazon, Amazon Resale | |

Facebook is searched only around larger towns, and Amazon means amazon.de. [How each site behaves](docs/sites.md)

### Add your own site

Give your agent the address and say "add this site". It writes one Python file, [following the guide](skills/dealhound/adding-a-site.md), and tests it. No fork needed.

## What it finds and what it misses

- **It finds almost everything on six sites:** 1,090 of the 1,107 matching ads (98.5 %) that an AI agent found there by searching in a browser. Some were read only in a second or third run. The newest version reads on by itself, but has not been measured. Facebook was tested in Slovakia only.
- **It fails on Kleinanzeigen:** 218 of 419, mostly because there were more ads than it was allowed to open. Narrow the price or the area there: by default it makes at most [300 requests a day](docs/install.md#request-limits) to one site.
- **It searches by name.** An ad that says only "Dyson vacuum cleaner" won't come up when you ask for a V11. Such ads are not in the numbers above; if all of them fitted, 98.5 % would be 86 %.
- **For one quick search you probably don't need it.** Claude Opus 5.6 [found equally good offers alone](bench/compare.md), faster and cheaper. On a small market it also [found all 47 matching ads](bench/coverage.md) with and without dealhound. dealhound is for a purchase you can wait for, and we have not yet measured how much the waiting helps.

AI models judged the ads, no person did. [Method and all results](bench/README.md)

## Why the cheapest offer may not come first

Offers are ranked by yearly cost: price and delivery, plus expected repairs and risk, minus what you can resell it for, divided by the years you will use it. A refurbished machine with a warranty can beat a cheaper used one. These are estimates, and you can change them.

## Before you use it

- **Site terms.** Willhaben, DBA and Kleinanzeigen forbid automated reading, and Bazoš allows its API only with consent. We have not read the terms of the others. The decision is yours; `--skip SITE` leaves one out.
- **Blocking.** It pauses between requests and stops when a site refuses, but a site can still block your address. It never logs in or solves captchas. It does identify itself as a common browser.
- **Other people's data.** Ads, sellers' texts and photos stay in `~/.dealhound` until you run `deals forget <hunt> --yes`. Your agent reads them, so they also reach the company that runs its model.

It can't message sellers or pay.

## Contributing

New sites, repairs and checklists are welcome: [CONTRIBUTING.md](CONTRIBUTING.md). Vulnerabilities: [SECURITY.md](SECURITY.md). For Facebook alerts that run all the time, see [ai-marketplace-monitor](https://github.com/BoPeng/ai-marketplace-monitor).

[MIT licence](LICENSE)
