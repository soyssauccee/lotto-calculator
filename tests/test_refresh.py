"""refresh.py on a real git repo: a bare origin, the updater's clone, and a stub scrape.py."""
import subprocess

import pytest

import refresh
import watch


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True, encoding="utf-8").stdout


@pytest.fixture
def clone(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin")
    git(tmp_path, "init", "-q", "-b", "main", "clone")
    clone = tmp_path / "clone"
    with (clone / ".git" / "config").open("a") as config:
        config.write('[user]\nname = t\nemail = t@example.com\n[core]\nautocrlf = false\n'
                     '[remote "origin"]\nurl = ../origin\nfetch = +refs/heads/*:refs/remotes/origin/*\n')
    (clone / "data").mkdir()
    (clone / "data" / "next.json").write_text("old")
    (clone / "scrape.py").write_text("")
    git(clone, "add", "-A")
    git(clone, "commit", "-qm", "x")
    git(clone, "push", "-q", "origin", "main")
    monkeypatch.setattr(watch, "ROOT", clone)
    monkeypatch.setattr(refresh, "ROOT", clone)
    return clone


def scraper_writes(clone, text):
    """Push a scrape.py that writes `text`, from elsewhere: the clone must pick it up itself."""
    (clone / "scrape.py").write_text(f"open('data/next.json', 'w').write({text!r})")
    git(clone, "commit", "-qam", "scraper")
    git(clone, "push", "-q", "origin", "main")
    git(clone, "reset", "-q", "--hard", "HEAD~1")


def published(clone):
    return git(clone.parent / "origin", "show", "main:data/next.json")


def test_pushes_what_the_newest_scraper_fetched_and_recovers_from_a_failed_push(clone):
    scraper_writes(clone, "new")
    git(clone, "remote", "set-url", "--push", "origin", "../offline")
    with pytest.raises(subprocess.CalledProcessError):
        refresh.refresh()
    assert published(clone) == "old"
    git(clone, "remote", "set-url", "--push", "origin", "../origin")
    refresh.refresh()
    assert published(clone) == "new"


def test_pushes_nothing_when_the_scraper_left_the_data_alone(clone):
    head = git(clone, "rev-parse", "origin/main")
    refresh.refresh()
    assert git(clone.parent / "origin", "rev-parse", "main") == head
