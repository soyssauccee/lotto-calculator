# Lotto Calculator

A phone web page that says which Ontario lottery is the better buy for the next draw, Lotto 6/49 or Lotto Max. Python scrapes and forecasts, GitHub Actions and a home PC keep `data/` current, GitHub Pages serves a static page, and ntfy sends the alerts. README.md explains the method and the automation.

This repository is public. Never commit a key, a personal name or email, or anything private.

## Who does what
- The owner is non-technical. Do all the coding, installing, testing and checking. Never ask them to review code or run a command. Stop only for what physically needs them, with click-by-click steps.
- You own the design and maintenance of the code. Decide code questions yourself and report in plain English, a few lines.
- Quality first, then performance, then efficiency. Write the least code that does the job: no frameworks, no build step.

## Checks
- `python -m pytest -q`: scraper, model, alerts and watcher, against saved pages (`pip install -r requirements-dev.txt`; on the owner's PC, `.venv\Scripts\python`)
- `python tests/page_check.py`: every control on the page in a real browser (needs `pip install playwright`)
- `.github/workflows/tests.yml` runs both on every push that changes code.
- Nothing to build. A push to main puts the page live; `install_refresh.ps1` sets up the home PC's fetching (run it again to repair it).
- When the owner finds a bug, add the step that would have caught it.

## Rules
- Always commit as `soyssauccee <306345590+soyssauccee@users.noreply.github.com>`, passed with `git -c user.name=... -c user.email=...`, in cloud sessions too. Never edit git config, and never commit as Claude. No force push, no `--amend`, never skip hooks.
- A push to main deploys the page at once, so push only when the checks pass. `data/` is committed several times a day: `git pull --rebase` first.
- Before changing how the page looks, read docs/DESIGN.md. For a new look, show a few mockups side by side before touching the code.

## Easy to get wrong
- BCLC is the only source, and it has refused GitHub's servers since December 22, 2026. `refresh.py` fetches from a home PC at each start-up, in a second clone called `Lotto Updater` that follows main. Don't edit that clone. Cloud sessions can't fetch either: test against `tests/fixtures`.
- Don't scrape OLG, LottoSpot, ALC or Loto-Québec (README, Sources, says why).
- The minimums appear in both Python and JavaScript, and must match: $0.40 in big prizes (`MIN_WORTH_PLAYING` in lottocalc/value.py, `DEFAULT_MINIMUM` in web/app.js) and $0.55 for the whole ticket (`WHOLE_TICKET_ALERT` in lottocalc/alerts.py, `WHOLE_TICKET_MINIMUM` in web/app.js). The pick always goes by big prizes.
- Draw nights are in Eastern time and the workflows are in UTC. Check both sides of a clock change.
