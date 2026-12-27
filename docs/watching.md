# Watch a hunt for days or weeks

Your computer searches a few times a day, and your agent looks at the news once. Make the hunt first and let the agent finish the first audit.

## 1. Search on a timer

`deals run <hunt> --unattended` searches, remembers what it found and prints only counts. It needs no AI agent, so it costs no tokens. Two to four runs a day are enough. The usual pauses and [request limits](install.md#request-limits) apply.

`deals schedule my-hunt` prints the entry for your computer, with the right paths, and installs nothing. On macOS and Linux it is a line for `crontab -e`:

```
17 8,13,19 * * * /full/path/to/deals run my-hunt --unattended >> /path/to/my-hunt/watch.log 2>&1
```

On Windows it is a `schtasks` command. Cron skips a run when the computer sleeps; the next one finds what is still online.

When you have bought, `deals done my-hunt` stops the timer's runs from asking the sites. The hunt stays saved, and `--undo` goes on.

## 2. Let the agent report once a day

In Claude Code Desktop, open **Code > Scheduled > New task**, choose **Only on this computer** under the advanced settings, and paste:

> Use the dealhound skill. For the hunt my-hunt run `deals news my-hunt --check`. If there is nothing new, say so in one line and stop. Otherwise do the report as in part D of the skill and tell me only what changes my decision.

Press **Run now** once and allow the `deals` commands. Later runs would otherwise wait for your permission. The task runs only while the app is open and the computer is awake; after a missed time it runs once, when the computer wakes.

With another agent, ask it in the evening: "What's new in my hunt?"

For your own alert, `deals news my-hunt --below 450` prints the new and cheaper items with their links and ends with one of three codes, which your own script can turn into a message. dealhound itself sends none:

| Exit code | Meaning |
|---|---|
| 0 | a new or cheaper item up to 450 €; with `--check`, any new or cheaper item, or one you picked was reserved or is gone |
| 1 | nothing |
| 3 | not sure: the last search is more than 36 hours old, a site refused, failed or was never searched, a request limit ended the search, texts are still unread or would not load, or the command itself failed |

Two things don't count as "not sure": Facebook shows only part of its ads, and `max_pages` in `hunt.yaml` cuts long lists. A mistyped command ends with 2.

The check marks nothing as seen. `deals news my-hunt` shows the items, with links: new, cheaper, dearer, reserved or free again, gone, and those that came and went since you last looked. It prints at most 40 new ones at a time and says how many are left for the next call. Of new shop offers it names the cheapest, when it beats those you know. Some sites say "reserved" only in the ad itself, so for ads your agent picked the program reads the text again once a day.

## 3. Buy now or wait?

`deals trend <hunt>` counts what the runs remembered and asks no site. An ad that was edited or promoted before the first run can look newer than it is. It gives no advice. Your agent weighs the numbers together with what you need.

| It says | From |
|---|---|
| how many ads appear a day, and how many are gone | dates of the ads and of your runs |
| how many others were at least as good as the best offer now, how many of those are gone and how fast | yearly cost, the same as in the report |
| whether asking prices fall or rise | first price of new ads within your budget, after 14 days and 20 ads, and only when chance is an unlikely reason. Ads above your budget are left out, so a rising market is easy to miss |
| the lowest price a shop had | your own runs, not the shop's history before them |

With less than three days between the first and the last run it says that it is too early. An ad that came and went between two runs is missing from the numbers. "Gone" means sold, withdrawn or posted again, because sites don't say which.

## 4. Offers far away

An ad outside your pickup area is listed under **WORTH THE DRIVE** when it stays at least 20 % below the usual price after the drive there and back. The drive is estimated from the straight-line distance plus 30 %, at 0.25 € per kilometre; change it with `value: {drive_eur_km: 0.4}` in `hunt.yaml`. On Facebook the search stays around your zones, so offers farther away come from the other sites. A price that low can also be a scam, so check the ad and the seller before you go.
