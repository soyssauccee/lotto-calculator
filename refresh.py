"""Fetch new data on a home PC and push it, because BCLC refuses GitHub's servers.

A scheduled task (install_refresh.ps1) runs this every 10 minutes while the PC is on, in a
clone of the repo kept only for it. Unless something is due it ends without any request.
Otherwise it runs scrape.py and pushes data/, which redeploys the page and sends the alerts
(pages.yml and alert.yml in .github/workflows).

GitHub's own Scrape and Draw watch runs keep trying too, so nothing needs changing if BCLC
lets them in again: whichever gets the data first leaves the other nothing to do.
"""
import json
import subprocess
import sys
from datetime import date, datetime, timedelta

from lottocalc import model
from watch import EASTERN, FIRST_LOOK, ROOT, git, is_news, read_data, say, sync, utcnow

MAX_AGE = timedelta(hours=6)  # refresh at least this often: jackpot estimates sometimes rise
RETRY_AFTER = timedelta(hours=1)  # after a scrape that failed, so a refusal isn't met with more requests
LOG = ROOT / "refresh.log"
FAILED = ROOT / "refresh.failed"  # its modification time is when a scrape last failed


def is_old(doc, now):
    return now - datetime.fromisoformat(doc["scraped_at"]) > MAX_AGE


def is_due(doc, now):
    """Whether a next.json needs refreshing: it's old, or has a stale game or a finished draw."""
    def finished(info):
        return now >= datetime.combine(date.fromisoformat(info["draw_date"]), model.DRAW_TIME, EASTERN) + FIRST_LOOK
    games = [doc[game] for game in model.GAMES]
    return is_old(doc, now) or any(not info or info["stale"] or finished(info) for info in games)


def refresh(now):
    if FAILED.exists() and now.timestamp() - FAILED.stat().st_mtime < RETRY_AFTER.total_seconds():
        return
    # What was last pushed or fetched, so a commit that never got pushed doesn't count.
    if not is_due(json.loads(git("show", "origin/main:data/next.json")), now):
        return
    sync()
    before = read_data()
    if not is_due(before["next.json"], now):
        return say("Already refreshed by another run")
    result = subprocess.run([sys.executable, "scrape.py"], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        FAILED.touch()
        say(f"Scrape failed; trying again in an hour\n{result.stdout}{result.stderr}")
    else:
        FAILED.unlink(missing_ok=True)
    after = read_data()
    # A failure is published only once the data is old: until then it may well pass.
    if after == before or not (is_old(before["next.json"], now) or (not result.returncode and is_news(before, after))):
        return say("Nothing new")
    git("commit", "--quiet", "-m", "Update lottery data", "--", "data")
    git("push", "--quiet", "origin", "HEAD:main")
    say(f"Pushed new data\n{result.stdout}")


if __name__ == "__main__":
    sys.stdout = sys.stderr = LOG.open("a", encoding="utf-8")  # the task has no window
    try:
        refresh(utcnow())
    except subprocess.CalledProcessError as exc:  # offline, or another push came first: the next run tries again
        say(f"{' '.join(exc.cmd)}: {exc.stderr.strip()}")
