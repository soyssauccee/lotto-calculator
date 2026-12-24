---
name: verify
description: Prove a Lotto Calculator change works by using the real page - every control in a browser, plus the test suite. Use before every commit that changes code, and whenever the owner asks for an audit or reports something broken.
---

# Verify Lotto Calculator

1. Run both. Each must end clean:
   ```
   python -m pytest -q
   python tests/page_check.py --shots <temp folder>
   ```
   `page_check.py` serves this folder with the page's clock set to when the data was read. It needs no network. If playwright is missing, `pip install playwright` (it drives the Chrome or Edge already installed).
2. Look at both pictures (desktop light, phone dark) against docs/DESIGN.md. The script checks that controls work and nothing overflows; it can't tell that something looks wrong.
3. Exercise what you changed that the script doesn't cover yet, then add it. A new control gets a step that checks it CHANGED the screen. A scraper or model change gets a test against a saved page.
4. For a change to a value or a forecast, recompute one draw by hand from `data/draws.json` and compare.

## When it's a bug the owner found
Reproduce it first and add the step that fails. Then fix it and watch that step pass.

## When they ask for an audit
Use it before reading it: run the checks, then see whether the data is doing its job:
- `data/next.json`: `errors`, `warnings`, any `stale: true`, and how old `scraped_at` is
- `data/draws.json`: every draw since the last audit is there (6/49 Wed and Sat, Lotto Max Tue and Fri)
- the last few forecasts against what the draws really sold: inside the 80% range about 8 times in 10
- failed or skipped runs: `gh run list --limit 100`

Read code only where one of these points. Fix what's worth fixing, and say plainly if nothing was wrong.

## Report
What you ran and what it answered, in a few plain lines. Never "should work".
