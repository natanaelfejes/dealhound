<div align="center">

<img src="docs/assets/icon.svg" width="96" alt="">

# dealhound

**Watches classifieds and shops until the right offer turns up.**

[![tests](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml/badge.svg)](https://github.com/natanaelfejes/dealhound/actions/workflows/tests.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-14684a)](LICENSE)

[Website](https://dealhound.nfejes.me/) · [Install](#install) · [Sites](#what-it-reads) · [Watching](#watch-for-a-better-offer) · [Benchmark](#does-it-miss-good-ads) · [Add a site](#add-your-own-site)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/report-dark.png">
  <img src="docs/assets/report-light.png" width="760" alt="A report ranking four offers of one coffee machine: refurbished 349 EUR at 46 € a year, used 260 EUR at 47 €, used 190 EUR at 51 €, new 449 EUR at 51 €">
</picture>

<sub>The table at the top of a report. The offers in it are invented.</sub>

</div>

Tell your agent what you want: "a used KitchenAid under 400 €, Austria or Czechia, no hurry". dealhound searches the classifieds and shops there, several times a day if you like, and remembers every ad and every price. The agent reads the ads that fit and ranks them with reasons, links and questions for the sellers. After that you hear about what is new, cheaper, reserved or gone.

dealhound is free and runs on your computer. You bring the AI agent: Claude Code, Codex, Claude Desktop or another one.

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

## Watch for a better offer

Used goods come and go within hours or days, and a price that is fair today may be beaten next week. Put the hunt on a timer:

```
deals schedule my-hunt       # prints a timer entry for your computer, for you to add
deals news my-hunt           # new, cheaper, reserved, gone and back since you last looked
deals news my-hunt --check   # for scripts: exit code 0 news, 1 nothing, 3 not sure
deals trend my-hunt          # how many ads come and go, and which way prices move
```

- The timed search uses no AI and no tokens. Your agent looks only when something changed.
- When a site refuses or your connection is down, it says so and does not report "nothing new".
- An ad outside your area is named when it is cheaper even after the drive.
- `trend` counts what your own runs saw. It does not predict prices.

[How to get a daily report](docs/watching.md)

## Do you need it?

**For one quick search, probably not.** We gave Claude Opus 5.6 the same requests with and without dealhound. It found equally good offers without it, faster and cheaper: [five best offers](bench/compare.md), [every ad on four sites](bench/coverage.md).

**For a purchase you can wait for, that is what it is built for.** It keeps every ad, every price and your verdicts between chats. We have not yet measured how much that helps.

## What it reads

| Country | Second-hand ads | Shops | Price comparison |
|---|---|---|---|
| Slovakia | Bazoš, Facebook Marketplace | Alza, Allegro | Heureka |
| Czechia | Bazoš, Sbazar, Facebook Marketplace | Alza, Allegro | Heureka, Zboží.cz |
| Austria | Willhaben, Facebook Marketplace | Amazon, Amazon Resale | Geizhals |
| Denmark | DBA, Facebook Marketplace | | |
| Germany | Kleinanzeigen, Facebook Marketplace | Amazon, Amazon Resale | |

Facebook is searched only around larger towns, at most 24 ads per town and search word. Amazon means amazon.de. Run `deals check` to see which sites work from your computer today. [docs/sites.md](docs/sites.md) describes each one.

### Add your own site

A site is one Python file in `~/.dealhound/sites/`, no fork needed. Give your agent the address and say "add this site". It follows [the guide](skills/dealhound/adding-a-site.md) and tests the result.

## How it works

1. The agent picks the search words for each country, the price range and the pickup area.
2. The program reads the result lists, drops what doesn't fit, merges reposts and remembers every price. It also says how much it saw, for example "seen 118 of 122".
3. The agent reads the ads that are left, looks at the photos of the promising ones and checks the sellers of the best ones.

Offers are ranked by **yearly cost**: the price with delivery, plus expected repairs and the risk of losing your money, minus what you can resell it for, divided by the years you will use it (3 unless you say otherwise). That is how a refurbished machine with a warranty can beat a cheaper used one. Lifetime, repairs, risk and resale price are estimates, and you can change them.

Without an agent you read the ads and record the verdicts yourself; `deals --help` lists the commands.

## Does it miss good ads?

On six sites it brought back **1,090 of 1,107** matching ads, 98.5 %. On Kleinanzeigen it failed: 218 of 419.

An AI agent went through the same sites in a browser on the same day and wrote down every ad that could fit, for ten kinds of goods the program was never tuned on. Two other models judged the ads without knowing who had found them.

| Site | Found in the browser | Reached the user |
|---|---|---|
| Willhaben | 565 | 561 |
| Bazoš.cz | 188 | 183 |
| Bazoš.sk | 145 | 144 |
| DBA | 112 | 111 |
| Sbazar | 62 | 56 |
| Facebook, Slovakia only | 35 | 35 |
| **Kleinanzeigen** | **419** | **218** |

- **Kleinanzeigen:** most of the lost ads were found but never opened. A search for a Switch OLED left 1,375 ads to read, and the test allowed 120. At the default limit of 300 requests a day that takes five days, so narrow the price or the area on a site this big.
- **Ads without a model name** are the blind spot. The program searches by name, so "Dyson vacuum cleaner" does not come up when you ask for a V11. Such ads are not in the numbers above, because nobody can tell whether they fit.
- **Several readings:** some of these ads were only read in a second or third run. The newest version reads on by itself, but it has not been measured.
- **Facts:** the price was copied correctly in all 1,863 ads we compared.

No person judged the ads. [Method, every category and what the numbers do not say](bench/README.md)

## Before you use it

- **Site terms.** Willhaben, DBA and Kleinanzeigen forbid automated reading, and Bazoš allows its API only with consent. We have not read the terms of the others. Whether you use a site this way is your decision; `--skip SITE` leaves one out.
- **Blocking.** The program pauses between requests and stops when a site refuses, but a site can still block your address. It never logs in or solves captchas. It does identify itself as a common browser.
- **Other people's data.** Each search is saved as a "hunt" in `~/.dealhound`, including sellers' texts and photos, until you run `deals forget <hunt> --yes`. Your agent reads them, so they also reach the company that runs its model.

dealhound can't message sellers or pay.

## Contributing

New sites, repairs and checklists are welcome: [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md). For Facebook alerts that run all the time, see [ai-marketplace-monitor](https://github.com/BoPeng/ai-marketplace-monitor).

[MIT licence](LICENSE)
