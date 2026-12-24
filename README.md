# Lotto Calculator

Which Ontario lottery is the better buy for the next draw, **Lotto 6/49** or **Lotto Max**,
based on real jackpots, real sales and real odds.

**Live page: https://soyssauccee.github.io/lotto-calculator/** (on an iPhone, Share → Add to Home
Screen makes it an app).

## Status

| Milestone | What | State |
|---|---|---|
| M0 | Data source audit | done |
| M1 | Scraper and data model | done |
| M2 | Backfill history (6/49 from #4033, Lotto Max 7/52 from #1226) | done |
| M3 | Sales estimator (exact, from the Pools Fund) | done |
| M4 | Sales forecast model | done |
| M5 | Value engine | done |
| M6 | Phone web page | done |
| M7 | Scheduled runs and alerts | done |

## Setup

```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

## Usage

```
.venv\Scripts\python scrape.py             # fetch next-draw info and any new draws
.venv\Scripts\python scrape.py --backfill  # also fetch every draw of the current formats (~15 min)
.venv\Scripts\python scrape.py --dry-run   # fetch and report, write nothing
.venv\Scripts\python forecast.py           # backtest the sales forecasts, show next-draw forecasts
.venv\Scripts\python recommend.py          # which game to play next, with the full breakdown
.venv\Scripts\python recommend.py --all-prizes   # same, counting the lower prize categories too
.venv\Scripts\python -m pytest             # offline tests against saved pages
```

`scrape.py` exits with status 1 if anything could not be fetched or parsed. The data files
then keep their last good values and `next.json` lists the errors.

A draw's results and the next jackpot are posted 1.5 to 3.5 hours after it, not always together.
BCLC's listing can't be used in between: it moves on to the next date before the draw is even
held, still with the old jackpot, and then shows no jackpot at all. So `next.json` keeps the
finished draw until both are in, and each draw makes one change, with all of it. What is being
waited for is only noted, and becomes an error if it is still missing 12 hours after the draw.

## Data

**`data/next.json`**: the upcoming draw for each game.

| Field | Meaning |
|---|---|
| `draw_number`, `draw_date` | the draw being sold now |
| `jackpot` | 6/49: the fixed $5M Classic jackpot; Lotto Max: the main jackpot |
| `gold_ball_amount`, `balls_remaining` | 6/49 Gold Ball jackpot and balls in the drum (odds of gold = 1/balls) |
| `maxmillions_count`, `maxplus_count`, `maxplus_prize` | Lotto Max extra prizes |
| `forecast` | predicted `plays` with an 80% range (`low`–`high`), and the model's backtest error |
| `value` | expected payout per $1 in big prizes (`per_dollar`, with a range from the sales forecast), with all prizes (`per_dollar_all_prizes`), the parts, and the odds per play |
| `as_of` | when it was read; `stale: true` if BCLC couldn't be read since |

Top-level `recommendation` says whether either game is worth playing (`play`, which is false when
both are under `min_per_dollar`, $0.40 in big prizes). It also names the better buy on big prizes
(`top_prizes`) and on all prizes (`all_prizes`), with the `margin` per $1 and `close_call: true`
when the runner-up could come out ahead within the forecast ranges. Top-level `errors` and
`warnings` list what went wrong in the last run.

**`data/draws.json`**: every stored draw, one per line, sorted by game and draw number.
Records hold the winning numbers, `tier_winners` and `tier_prizes` per prize category
(national counts; `null` prize = free play or not won), plus:

- 6/49: `gold_ball_drawn` (`gold`/`white`), `gold_ball_prize`, the derived `gold_ball_amount` and
  `balls_remaining` at that draw, and `super_draw` / `super_draw_prizes`.
- Lotto Max: `jackpot`, `maxmillions_count`/`_won`, `maxplus_count`/`_won`, `maxplus_prize`.
- Both: `est_plays`, the plays sold (a $3 6/49 play or a $6 four-line Lotto Max play), and
  `est_plays_check`, a rough cross-check from winners ÷ odds; `value_per_dollar` and
  `value_per_dollar_all_prizes`, what a ticket for that draw was worth per $1 in big prizes
  and counting every prize, given the plays actually sold.

`est_plays` is recovered exactly from the prizes (`lottocalc/sales.py`). The game conditions
send a fixed amount per play to a Prize Fund ($0.55 for 6/49, $1.19 for Lotto Max). The fixed
prizes are paid from it, with free plays counted at $1.44 and $2.88, and the rest is shared
between the pooled categories by fixed percentages. So each pooled prize reveals the Pools
Fund, and plays = (Pools Fund + fixed prizes paid) ÷ Prize Fund per play. It matches Lottery
Canada's published sales to 0.01%. The winners ÷ odds cross-check swings ±15% on 6/49 because
players favour certain numbers, so it only raises a warning when it is far off.

Past 6/49 draws don't show their Gold Ball jackpot. It is derived: each gold-ball win's prize
anchors a chain, each white ball adds $2M, and a gold ball resets to $10M with 30 balls. Any
disagreement shows up as a warning.

## Sales forecast

`lottocalc/forecast.py` predicts plays for the next draw. For each game, log(plays) is
fitted on what is known before the draw:

- 6/49: the Gold Ball jackpot and its square, 1/balls, whether the jackpot is guaranteed
  (1 ball left), Saturday, Super Draw prize money, the Dec 15–Jan 1 holidays, a slow trend
  (about −4.5% a year), and a launch dummy for the format's first week.
- Lotto Max: the jackpot, e^(jackpot ÷ $30M) for sales that take off faster as the jackpot
  nears a record, and Friday. At the $90M cap the jackpot stops growing; the level
  correction below then follows what the growing MAXMILLIONS add.

Sales drift in runs, so the forecast then adds the full average miss of the last 2 draws.
6/49 used 0.7 × the last 4 until October 2026, when that fell behind during Lotto Max's record
run (6/49 sold more than forecast 5 draws in a row, by up to 8.9%); the full last 2 is as good
or better over the whole history (2.7% vs 2.8% average error).

Walk-forward backtest, where each draw is predicted only from the draws before it (as of
December 22, 2026):

| | Draws | Avg error | Median | Within ±15% | 80% range held |
|---|---|---|---|---|---|
| Lotto 6/49 | 346 | 2.8% | 1.9% | 98.6% | 77% |
| Lotto Max | 56 | 3.4% | 2.2% | 98.2% | 78% |

The 80% range is sized by the latest 20 errors in similar draws, taken as normally distributed.
It used every past error until December 2026, by when Lotto Max's sales had become harder to
predict and its range held only 61% of the time.

6/49 errors are larger on special draws (4.6% with ≤5 balls, a Super Draw or the holidays,
vs 2.4% otherwise), so those draws get their own, wider range. Upcoming Super Draws are not
announced anywhere this project can read, so forecasts assume a normal draw. Lotto Max's
model took this shape in October 2026, after its first run to $80M sold 5–11% more per draw
than the earlier model (the jackpot and its square, 0.7 × the last 4 misses) forecast: 2.9%
average error and growing misses, against 1.9% and no bias now. A sales miss barely matters
for Lotto Max's value anyway: 6% moves it by under 1%.

## Value

`lottocalc/value.py` values a ticket as its expected payout per $1: each prize times its odds,
times the share you keep if others win it too.

- **Lotto Max** ($6, 4 lines). A play matches the main jackpot or any MAXPLUS or MAXMILLIONS
  series with p = 1 in 33,446,140. Other winning lines are Poisson with mean λ = N·p (N = forecast
  plays), so the expected share is s = (1 − e^−λ)/λ.
  Value = s × (jackpot + MAXPLUS prizes + MAXMILLIONS prizes) × p ÷ $6.
- **Lotto 6/49** ($3). One play's number out of N wins the Gold Ball Draw: the jackpot with
  probability 1/balls, otherwise $1M, never shared. The Classic $5M is shared like above.
  Value = [(J/balls + $1M × (1 − 1/balls)) ÷ N + s × $5M ÷ C(49,6)] ÷ $3.
  Example: $40M with 15 balls and 4.5M plays gives $0.369.
- **Smaller prizes** (the lower categories; the `--all-prizes` toggle) add about $0.18 (6/49) and $0.20 (Lotto Max)
  per $1: fixed prizes at their odds, free plays at the game conditions' deemed value, and each
  pool's expected share.

**Minimum to play.** When both games are under $0.40 back per $1 in big prizes
(`MIN_WORTH_PLAYING` in `lottocalc/value.py`), neither is recommended and the page says "Skip
for now". The minimum is judged on big prizes, because all-prize values run about $0.20 higher.

Checked against history (as of October 9, 2026): the model expects 27.2 Gold Ball jackpots,
125.2 draws with a Classic winner, 198 MAXPLUS, 12.5 MAXMILLIONS and 5.7 Lotto Max jackpot
wins, and history shows 24, 126, 210, 14 and 10. The last is a 1-in-19 result, unremarkable
among five checks, and MAXPLUS series have the same odds per line and agree. The smaller
prizes the model expects ($0.195 per $1 for Lotto Max, $0.181 for 6/49) match what the
stored draws actually paid ($0.195, $0.181).

Rule of thumb from the stored draws (median value per $1 in big prizes):

| 6/49 balls left | 30–26 | 25–21 | 20–16 | 15–11 | 10–6 | 5–3 | 2–1 |
|---|---|---|---|---|---|---|---|
| 6/49 | $0.22 | $0.25 | $0.30 | $0.36 | $0.51 | $0.79 | $1.62 |

| Lotto Max jackpot | $10M | $20M | $30M | $40M | $50M | $55M | $60M | $65M | $70M | $75M |
|---|---|---|---|---|---|---|---|---|---|---|
| Lotto Max | $0.05 | $0.10 | $0.16 | $0.21 | $0.27 | $0.30 | $0.33 | $0.37 | $0.39 | $0.42 |

## Web page

`index.html` and `web/` make up a single static page with no build step. It reads
`data/next.json` and `data/draws.json` and shows:

- the verdict and the value gap, with a Big prizes / All prizes toggle
- a card per game: prizes, value per $1 with its range and parts, odds for one play and for a
  max $30 ticket (5 Lotto Max or 10 6/49 plays), and the sales
  forecast
- whether a winner is guaranteed: every 6/49 draw pays one ticket $1M or the Gold Ball jackpot,
  and the jackpot must be won by the draw where the gold ball is the last one left (worked out
  from the balls remaining, at $2M per white ball); Lotto Max has no must-win draw
- two charts side by side of value per $1 since Lotto Max's current game began (Apr 14, 2026),
  so both lines span the chart, up to the last 12 months; one for big prizes (with the $0.40 minimum)
  and one for the whole ticket with every prize (with a $0.55 guide line); each game's line is
  brighter above the minimum and softer below it (tap a point for details). The Big prizes /
  All prizes toggle switches the recommendation's bars between the two minimums, on a skip too
  (the pick itself always goes by big prizes)
- when the data was last updated, with warnings for failed or stale updates
- "Try a draw": buy a ticket of 1 play up to $30, any mix of your own sets of numbers and Quick
  Picks (each Lotto Max play also gets 3 Quick Pick lines, as on a real ticket), and watch it drawn
  as the game conditions describe, with the upcoming draw's jackpot, MAXPLUS/MAXMILLIONS counts
  and Gold Ball balls. Lotto Max: the main draw (7 numbers + bonus from 1–52), then one MAXPLUS
  series per $1M of jackpot, then the MAXMILLIONS series. 6/49: the Classic draw (6 + bonus from
  1–49), then one Gold Ball number from all those sold (the forecast plays), then one prize
  ball. ILC has drawn with a random number generator since May 2019; the page uses the device's
  cryptographic one (`crypto.getRandomValues`, unbiased by rejection sampling), drawing each
  number from those left. Checked on a million simulated tickets per game: every prize category
  matched its exact odds and every number came up equally often. Shared prizes show what the last
  draw paid; a running tally is kept in the browser

`.github/workflows/pages.yml` publishes `index.html`, `web/` and `data/` to GitHub Pages. To
preview locally, run `.venv\Scripts\python -m http.server 8000` and open http://localhost:8000.

## Automation and alerts

`.github/workflows/scrape.yml` runs `scrape.py` on GitHub's servers, commits `data/`, and
redeploys the page. Times are UTC in the file:

- every morning at 7:17 AM Eastern
- 5:17 PM Eastern on draw days (Tue, Wed, Fri, Sat), since jackpot estimates sometimes rise
- about 1¾ and 4¼ hours after each 10:30 PM draw, while daylight time is in effect
- 7:47 PM Eastern on Sundays, Mondays and Thursdays, so every day has an evening run too

GitHub often starts scheduled runs hours late, so those can't be relied on to catch a draw
the same night (here they have started 0.5 to 7 hours late, and some never ran).
`.github/workflows/draw-watch.yml` covers that. It is scheduled four times each draw day,
from midday on, and every scheduled Scrape run starts it too, since GitHub has skipped all four
(Dec 11 and 15, 2026). The first run to start keeps watch while later ones see it and exit.
`watch.py` sleeps until just after the draw; since a job can only run for 6 hours, it hands
over to a fresh run before then, started by dispatch, which begins at once. After the draw
it checks BCLC every 10 minutes, and as soon as anything is new (the results
or the next jackpot, not just a fresh timestamp) it starts the Scrape workflow, which also
runs at once when started that way. It stops when the night's results and next jackpots are
all in, or at noon the next day.
`.github/workflows/tests.yml` runs the test suite, and `tests/page_check.py` (every control on the page,
in Chrome, at desktop and phone width), on every push that changes code.

### Fetching from a home PC

BCLC has refused GitHub's servers since December 22, 2026, so `refresh.py` fetches the data on a
home PC instead. `install_refresh.ps1` sets it up: a scheduled task that runs it once each time the
PC starts (2 minutes after signing in), in its own clone of the repo (`Lotto Updater`, next to this
folder), without a window. The clone follows `main`, so it always runs the code that is there. It
makes 3 requests, plus 1 per new draw, and takes about 5 seconds and 50 MB. It pushes `data/`, which
redeploys the page and starts `.github/workflows/alert.yml` for the alerts, so a draw's results
arrive with the first start of the PC after they're posted. `refresh.log` in the clone says what
it did.

The workflows above keep running as they are, so they take over again by themselves if BCLC lets
GitHub in. While refused, they leave data under 48 hours old alone; past that (the PC hasn't been
started for two days) they record the errors, which sends a data-problem alert.

### Alerts

After each Scrape run, and each push of data from the home PC, `alert.py` sends these alerts:

- **Data problems.** Errors or a crash. A crash opens a
  `data-problem` issue straight away; other problems do once they last two runs in a row, so
  one network blip doesn't send anything. GitHub emails the issue to the owner, and the issue
  closes itself when a run comes back clean.
- **After each draw**, once its results are stored and the next jackpot is posted: if the
  verdict didn't change, "keep playing" the pick (or "still nothing worth playing" when both
  are under the minimum). A changed verdict sends its own alert instead.
- **Value alerts.** When the verdict changes (a game becomes worth playing, the pick switches
  games, or both fall under the $0.40 minimum), and when a draw is worth at least $0.55 per $1
  for the whole ticket, every prize counted (`WHOLE_TICKET_ALERT` in `lottocalc/alerts.py`,
  matching the whole-ticket chart's line). Each draw alerts at
  most once for the threshold, and while both games are under the big-prize minimum that alert
  adds that the pick is still a skip. They go to the ntfy.sh topic in the `NTFY_TOPIC` secret if it is set, otherwise
  they are posted as comments on a `value-alert` issue. With ntfy set up, opening and closing a
  `data-problem` issue is pushed to the phone too.

Data is committed to `main` several times a day, so run `git pull --rebase` before pushing
local changes.

## Sources

| Source | Used for | Notes |
|---|---|---|
| [BCLC](https://www.playnow.com/lottery/winning-numbers) | everything | The JSON service behind PlayNow's results pages, which its robots.txt leaves open: national results with exact prizes, each draw looked up by date, back to 2022. It replaced WCLC in December 2026, when WCLC's site moved to lottospot.ca, whose robots.txt closes its data API to bots. All 506 draws stored from WCLC were fetched again and matched, but for two: 6/49 #4046's Gold Ball prize row says $1M for a $36M gold ball, so the Gold Ball Draw's own record is used, and Lotto Max #1267 shows no MAXPLUS prize won where WCLC showed one (a count nothing here uses). |

There is no backup source. Lottery Canada was one until December 2026, when its data stopped at
the Dec 8 draw. The others can't be used: OLG's site loads its data from a private keyed API,
LottoSpot's and ALC's robots.txt close their data to bots, Loto-Québec's data loads in the browser
from a closed path, and the terms of the independent results sites forbid extracting their data.
When BCLC can't be read, the last good data stays up, marked as stale.

On December 22, 2026, BCLC's firewall began refusing GitHub's servers (HTTP 403 in all 6 probe
runs), while the same requests from a home connection still worked. A home PC does the fetching
since then; see "Fetching from a home PC" above.

Etiquette: an identifiable User-Agent, at least 1.5 s between requests to a host, retries
only on timeouts/429/5xx. A normal run makes 3 requests, plus 1 per new draw.
