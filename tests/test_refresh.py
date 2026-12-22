"""refresh.py on a real git repo: a bare origin, the updater's clone, and a stub scrape.py that
writes whatever next.json the test has planned."""
import json
import shutil
import subprocess
from datetime import datetime, timezone

import pytest

import refresh
import watch

STUB = """import json, pathlib, sys
here = pathlib.Path(__file__).parent
plan = json.loads((here.parent / "plan.json").read_text())
(here.parent / "calls").open("a").write("x")
if plan["next"]:
    (here / "data" / "next.json").write_text(json.dumps(plan["next"]))
print(plan["out"])
sys.exit(plan["exit"])
"""


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def doc(scraped_at, lottomax=("2026-12-22", 80), stale=False, errors=()):
    return {
        "scraped_at": scraped_at,
        "lotto649": {"draw_date": "2026-12-23", "gold_ball_amount": 14, "as_of": scraped_at, "stale": stale},
        "lottomax": {"draw_date": lottomax[0], "jackpot": lottomax[1], "as_of": scraped_at, "stale": stale},
        "errors": list(errors),
    }


EVENING = doc("2026-12-23T00:00:00Z")  # 7 PM Eastern on Tuesday Dec 22, before the 10:30 PM draw
RESULTS = doc("2026-12-23T06:30:00Z", lottomax=("2026-12-25", 10))


@pytest.mark.parametrize("now, change, due", [
    (at(23, 3, 40), {}, False),  # 10:40 PM: too soon after the draw
    (at(23, 3, 45), {}, True),  # 10:45 PM
    (at(23, 2, 0), {"lotto649": None}, True),
    (at(23, 2, 0), {"lottomax": dict(EVENING["lottomax"], stale=True)}, True),
    (at(23, 2, 0), {}, False),
    (at(23, 2, 0), {"scraped_at": "2026-12-22T19:59:00Z"}, True),  # over 6 hours old
])
def test_when_a_refresh_is_due(now, change, due):
    assert refresh.is_due(EVENING | change, now) is due


class Setup:
    def __init__(self, folder):
        self.folder, self.clone = folder, folder / "clone"

    def create(self):
        self.run("init", "-q", "--bare", "-b", "main", "origin")
        self.run("init", "-q", "-b", "main", "clone")
        with (self.clone / ".git" / "config").open("a") as config:
            config.write('[user]\nname = t\nemail = t@example.com\n[core]\nautocrlf = false\n'
                         '[remote "origin"]\nurl = ../origin\nfetch = +refs/heads/*:refs/remotes/origin/*\n')
        (self.clone / "data").mkdir()
        (self.clone / "scrape.py").write_text(STUB)
        (self.clone / "data" / "draws.json").write_text('{"draws": []}')
        self.publish(EVENING)

    def run(self, *args):
        return subprocess.run(["git", *args], cwd=self.folder, check=True, capture_output=True, encoding="utf-8").stdout

    def publish(self, next_doc):
        (self.clone / "data" / "next.json").write_text(json.dumps(next_doc))
        self.run("-C", "clone", "add", "-A")
        self.run("-C", "clone", "commit", "-qm", "x")
        self.run("-C", "clone", "push", "-q", "origin", "HEAD:main")

    def plan(self, next_doc, status=0, out=""):
        (self.folder / "plan.json").write_text(json.dumps({"next": next_doc, "exit": status, "out": out}))

    @property
    def scrapes(self):
        calls = self.folder / "calls"
        return len(calls.read_text()) if calls.exists() else 0

    @property
    def published(self):
        return json.loads(self.run("-C", "origin", "show", "main:data/next.json"))


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    folder = tmp_path_factory.mktemp("template")
    Setup(folder).create()
    return folder


@pytest.fixture
def setup(template, tmp_path, monkeypatch):
    shutil.copytree(template, tmp_path, dirs_exist_ok=True)
    made = Setup(tmp_path)
    monkeypatch.setattr(watch, "ROOT", made.clone)
    monkeypatch.setattr(watch, "DATA_DIR", made.clone / "data")
    monkeypatch.setattr(refresh, "ROOT", made.clone)
    monkeypatch.setattr(refresh, "FAILED", tmp_path / "refresh.failed")
    return made


def test_a_draw_night(setup):
    setup.plan(RESULTS)
    refresh.refresh(at(23, 3, 0))  # 10 PM: nothing due
    assert setup.scrapes == 0
    setup.plan(doc("2026-12-23T05:00:00Z"))  # midnight: no results yet, only new timestamps
    refresh.refresh(at(23, 5, 0))
    assert setup.scrapes == 1 and setup.published == EVENING
    setup.plan(RESULTS)
    refresh.refresh(at(23, 6, 30))
    assert setup.published == RESULTS
    refresh.refresh(at(23, 6, 40))  # and then it rests
    assert setup.scrapes == 2


def test_old_data_is_restamped_even_without_news(setup):
    setup.plan(doc("2026-12-23T12:00:00Z", lottomax=("2026-12-25", 10)))
    setup.publish(RESULTS)
    refresh.refresh(at(23, 12, 0))
    assert setup.scrapes == 0
    refresh.refresh(at(23, 12, 31))
    assert setup.published["scraped_at"] == "2026-12-23T12:00:00Z"


def test_a_failure_waits_an_hour_and_isnt_published_while_the_data_is_fresh(setup, monkeypatch):
    setup.plan(doc("2026-12-23T04:00:00Z", stale=True, errors=["down"]), status=1)
    refresh.refresh(at(23, 4, 0))
    assert setup.scrapes == 1 and setup.published == EVENING
    failed_at = refresh.FAILED.stat().st_mtime
    setup.plan(RESULTS)
    monkeypatch.setattr(refresh, "is_due", lambda *a: True)
    refresh.refresh(datetime.fromtimestamp(failed_at + 3500, timezone.utc))
    assert setup.scrapes == 1
    refresh.refresh(datetime.fromtimestamp(failed_at + 3700, timezone.utc))
    assert setup.scrapes == 2 and setup.published == RESULTS and not refresh.FAILED.exists()


def test_a_failure_with_old_data_is_published_so_the_alerts_see_it(setup):
    broken = doc("2026-12-23T07:00:00Z", stale=True, errors=["down"])
    setup.plan(broken, status=1)
    refresh.refresh(at(23, 7, 0))
    assert setup.published == broken


def test_a_refusal_changes_nothing(setup):
    setup.plan(None, status=3, out="HTTP 403")
    refresh.refresh(at(23, 7, 0))
    assert setup.scrapes == 1 and setup.published == EVENING


def test_leaves_it_when_another_run_already_got_the_data(setup):
    before = setup.run("-C", "clone", "rev-parse", "HEAD").strip()
    setup.publish(RESULTS)
    setup.run("-C", "clone", "reset", "-q", "--hard", before)
    setup.run("-C", "clone", "update-ref", "refs/remotes/origin/main", before)  # as if someone else had pushed
    refresh.refresh(at(23, 6, 30))
    assert setup.scrapes == 0 and setup.published == RESULTS


def test_a_push_that_failed_is_tried_again(setup):
    setup.plan(RESULTS)
    setup.run("-C", "clone", "remote", "set-url", "--push", "origin", "../offline")
    with pytest.raises(subprocess.CalledProcessError):
        refresh.refresh(at(23, 6, 30))
    setup.run("-C", "clone", "remote", "set-url", "--push", "origin", "../origin")
    refresh.refresh(at(23, 6, 40))
    assert setup.published == RESULTS
