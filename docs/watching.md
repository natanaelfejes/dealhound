# Watch a hunt for days or weeks

Your computer searches a few times a day, and your agent looks at the news once. Make the hunt first and let the agent finish the first audit.

## 1. Search on a timer

`deals run <hunt> --unattended` searches, remembers what it found and prints only counts. It needs no AI agent, so it costs no tokens. Two to four runs a day are enough. The usual pauses and [request limits](install.md#request-limits) apply.

Timers often don't know where `deals` is, so use the full path. `which deals` prints it, on Windows `where deals`.

**macOS and Linux**, three times a day. Run `crontab -e` and add:

```
17 8,13,19 * * * /full/path/to/deals run my-hunt --unattended >> $HOME/.dealhound/watch.log 2>&1
```

Cron skips a run when the computer sleeps. The next run finds what is still online.

**Windows**, every six hours:

```
schtasks /create /tn "dealhound my-hunt" /sc hourly /mo 6 /tr "C:\full\path\to\deals.exe run my-hunt --unattended"
```

To stop, delete the line in `crontab -e`, or run `schtasks /delete /tn "dealhound my-hunt"`.

## 2. Let the agent report once a day

In Claude Code Desktop, open **Code > Scheduled > New task**, choose **Only on this computer** under the advanced settings, and paste:

> Use the dealhound skill. For the hunt my-hunt run `deals news my-hunt --check`. If there is nothing new, say so in one line and stop. Otherwise do the report as in part D of the skill and tell me only what changes my decision.

Press **Run now** once and allow the `deals` commands. Later runs would otherwise wait for your permission. The task runs only while the app is open and the computer is awake; after a missed time it runs once, when the computer wakes. [More in the Claude Code documentation](https://code.claude.com/docs/en/desktop-scheduled-tasks)

With another agent, ask it in the evening: "What's new in my hunt?"

## 3. Buy now or wait?

`deals trend <hunt>` answers from what the runs remembered. It asks no site.

| It says | From |
|---|---|
| how many ads appear a day, and how many are gone | dates of the ads and of your runs |
| how likely an equally good offer is within a week | how often one appeared so far |
| how likely the best offer is gone within a week | how fast the other ads went |
| whether prices fall or rise | new ads only, after 14 days and 20 ads, and only when chance is an unlikely reason |
| the lowest price a shop had | your own runs, not the shop's history before them |

With less than three days between the first and the last run it says that it is too early. An ad that came and went between two runs is missing from the numbers. "Gone" means sold or withdrawn, because sites don't say which. The numbers describe the past and know nothing about a sale next week.

## 4. Offers far away

An ad outside your pickup area is listed under **WORTH THE DRIVE** when it stays at least 20 % below the usual price after the drive there and back. The drive is estimated from the straight-line distance plus 30 %, at 0.25 € per kilometre; change it with `value: {drive_eur_km: 0.4}` in `hunt.yaml`. A price that low can also be a scam, so check the ad and the seller before you go.
