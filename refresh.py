"""Fetch new data on a home PC and push it, because BCLC refuses GitHub's servers.

A scheduled task (install_refresh.ps1) runs this once each time the PC starts, in a clone of
the repo kept only for it: scrape.py, then a push of data/, which redeploys the page and sends
the alerts (pages.yml and alert.yml in .github/workflows). It takes about 5 seconds.

GitHub's own Scrape and Draw watch runs keep trying too, so nothing needs changing if BCLC
lets them in again.
"""
import subprocess
import sys
import time

from watch import ROOT, git, say, sync

LOG = ROOT / "refresh.log"
TRIES = 3  # the network may not be up yet, or another push may come first


def refresh():
    sync()
    result = subprocess.run([sys.executable, "scrape.py"], cwd=ROOT, capture_output=True, text=True)
    say(result.stdout + result.stderr)
    if git("status", "--porcelain", "data"):  # not if BCLC refused this PC too
        git("commit", "--quiet", "-m", "Update lottery data", "--", "data")
        git("push", "--quiet", "origin", "HEAD:main")
        say("Pushed")


if __name__ == "__main__":
    sys.stdout = sys.stderr = LOG.open("a", encoding="utf-8")  # the task has no window
    for _ in range(TRIES):
        try:
            refresh()
            break
        except subprocess.CalledProcessError as exc:
            say(f"{' '.join(exc.cmd)}: {exc.stderr.strip()}")
            time.sleep(60)
