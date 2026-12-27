<div align="center">

<img src="docs/assets/icon.svg" width="96" alt="">

# dealhound

**Stop refreshing the classifieds.**

[![tests](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml/badge.svg)](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-14684a)](LICENSE)

</div>

dealhound keeps searching second-hand sites and shops for the thing you want. It remembers every ad and price, and tells you what is new, cheaper or gone. Your AI agent reads the ads, checks the photos and sellers, and says which offer is worth buying.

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

Now ask: *"Find me a used washing machine under 300 €, I live in Bratislava."*

## Keep it searching

```
deals schedule my-hunt   # prints a timer entry for you to add
deals news my-hunt       # what is new, cheaper, reserved or gone since you last looked
```

The timed search uses no AI and no tokens. If a site refuses, it says so instead of reporting "nothing new". [Get a daily report](docs/watching.md)

## What it reads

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

## Does it work?

- **It finds almost everything on six sites:** 1,090 of the 1,107 matching ads that an AI agent found there by searching in a browser. Facebook was tested in Slovakia only.
- **It fails on Kleinanzeigen:** 218 of 419, mostly because there were more ads than it was allowed to open. Narrow the price or the area there.
- **It searches by name.** An ad that says only "Dyson vacuum cleaner" won't come up when you ask for a V11.
- **For one quick search you probably don't need it.** Claude Opus 5.6 [found equally good offers alone](bench/compare.md), faster and cheaper. dealhound is for a purchase you can wait for, and we have not yet measured how much the waiting helps.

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
