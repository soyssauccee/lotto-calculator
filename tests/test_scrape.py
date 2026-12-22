import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import scrape
from lottocalc import alerts, model, store
from lottocalc.http import FetchError
from lottocalc.sources import bclc

FIXTURES = Path(__file__).parent / "fixtures"
LATEST = {  # what every run fetches: the newest draws, then each game's next draw
    bclc.LATEST_URL: "bclc_latest.json",
    bclc.NEXT_URLS[model.LOTTO_649]: "bclc_next_649.json",
    bclc.NEXT_URLS[model.LOTTO_MAX]: "bclc_next_max.json",
}
DETAILS = {  # each draw's results, by date
    **{bclc.draw_url(model.LOTTO_649, day): f"bclc_649_{n}.json" for n, day in zip(range(4446, 4453), (
        "2026-08-29", "2026-09-02", "2026-09-05", "2026-09-09", "2026-09-12", "2026-09-16", "2026-09-19"))},
    **{bclc.draw_url(model.LOTTO_MAX, day): f"bclc_max_{n}.json" for n, day in zip((1270, 1271, 1272), (
        "2026-09-15", "2026-09-18", "2026-09-22"))},
}
NOW = datetime(2026, 9, 24, 0, 0, tzinfo=timezone.utc)  # 8 PM Eastern, before Wednesday's 6/49 draw
STAMP = "2026-09-24T00:00:00Z"


class FakeSession:
    """Serves saved pages by URL (a dict is an answer made up for the test); any other URL
    fails like a missing page."""

    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    @property
    def requests_made(self):
        return len(self.requested)

    def get(self, url):
        self.requested.append(url)
        if url not in self.pages:
            raise FetchError(f"{url}: HTTP 404")
        page = self.pages[url]
        return json.dumps(page) if isinstance(page, dict) else (FIXTURES / page).read_text(encoding="utf-8")


def stored(game, number):
    prefix = "bclc_649" if game == model.LOTTO_649 else "bclc_max"
    body = (FIXTURES / f"{prefix}_{number}.json").read_text(encoding="utf-8")
    return dict(bclc.parse_draw(body, game), source="bclc", scraped_at="2026-09-20T12:00:00Z")


def numbers(draws, game):
    return sorted(d["draw_number"] for d in draws if d["game"] == game)


def test_first_run_stores_the_latest_draws_and_the_next_draw():
    session = FakeSession(LATEST | DETAILS)
    draws = []
    next_doc, report = scrape.update(session, draws, None, NOW, first_run_draws=3)

    assert report.errors == []
    assert report.warnings == [
        "Lotto 6/49: history starts at draw 4450, not 4033",
        "Lotto 6/49: too little history to forecast sales; run --backfill",
        "Lotto Max: history starts at draw 1270, not 1226",
        "Lotto Max: too little history to forecast sales; run --backfill",
    ]
    assert numbers(draws, model.LOTTO_649) == [4450, 4451, 4452]
    assert numbers(draws, model.LOTTO_MAX) == [1270, 1271, 1272]
    assert session.requests_made == 3 + 6  # the newest and next draws, then one breakdown per draw
    assert all(d["source"] == "bclc" and d["scraped_at"] == STAMP for d in draws)

    gold = {d["draw_number"]: (d["gold_ball_amount"], d["balls_remaining"]) for d in draws if d["game"] == model.LOTTO_649}
    assert gold == {4450: (28_000_000, 21), 4451: (30_000_000, 20), 4452: (32_000_000, 19)}

    assert next_doc["scraped_at"] == STAMP
    assert next_doc[model.LOTTO_649] == {
        "draw_number": 4453,
        "draw_date": "2026-09-23",
        "jackpot": 5_000_000,
        "gold_ball_amount": 10_000_000,
        "balls_remaining": 30,
        "forecast": None,
        "value": None,
        "as_of": STAMP,
        "stale": False,
    }
    assert next_doc[model.LOTTO_MAX] == {
        "draw_number": 1273,
        "draw_date": "2026-09-25",
        "jackpot": 60_000_000,
        "maxmillions_count": 6,
        "maxplus_count": 60,
        "maxplus_prize": 100_000,
        "forecast": None,
        "value": None,
        "as_of": STAMP,
        "stale": False,
    }
    assert (next_doc["errors"], next_doc["warnings"]) == (report.errors, report.warnings)


def test_next_draw_forecasts_come_from_the_stored_history():
    draws = store.load_draws(FIXTURES / "draws_history.json")  # every draw through 6/49 #4452 and Max #1272
    next_doc, report = scrape.update(FakeSession(LATEST), draws, None, NOW)

    assert (report.errors, report.warnings) == ([], [])
    lotto649, lottomax = next_doc[model.LOTTO_649]["forecast"], next_doc[model.LOTTO_MAX]["forecast"]
    assert lotto649["plays"] == pytest.approx(3_761_610, rel=1e-6)  # #4453 actually sold 3,651,921
    assert lotto649["low"] < 3_651_921 < lotto649["high"]
    assert lottomax["low"] < lottomax["plays"] < lottomax["high"]
    # $60M Lotto Max with 6 MAXMILLIONS beats a fresh $10M Gold Ball
    assert next_doc["recommendation"]["top_prizes"]["game"] == model.LOTTO_MAX
    assert next_doc["recommendation"]["play"] is False  # about $0.33, under the $0.40 minimum
    assert next_doc[model.LOTTO_MAX]["value"]["per_dollar"] > next_doc[model.LOTTO_649]["value"]["per_dollar"]
    assert all(d["value_per_dollar"] for d in draws)
    json.dumps(next_doc)  # plain JSON types only


def test_backfill_fetches_everything_from_the_format_start(monkeypatch):
    monkeypatch.setitem(model.FORMAT_FIRST_DRAW, model.LOTTO_649, 4446)
    monkeypatch.setitem(model.FORMAT_FIRST_DRAW, model.LOTTO_MAX, 1270)
    monkeypatch.setattr(scrape, "MAX_CATCH_UP", 2)  # a backfill ignores the catch-up cap
    monkeypatch.setattr(scrape, "CHECKPOINT_EVERY", 4)
    saved = []
    draws = [stored(model.LOTTO_649, 4452)]
    _, report = scrape.update(
        FakeSession(LATEST | DETAILS), draws, None, NOW, backfill=True, checkpoint=lambda d: saved.append(len(d)),
    )

    assert report.errors == []
    assert all("forecast" in w for w in report.warnings)  # 7 and 3 draws are too few to forecast from
    assert numbers(draws, model.LOTTO_649) == list(range(4446, 4453))
    assert numbers(draws, model.LOTTO_MAX) == [1270, 1271, 1272]
    assert saved == [5, 9]  # after the 4th and 8th new draw
    assert next(d for d in draws if d["draw_number"] == 4446)["balls_remaining"] == 25


def test_later_run_fetches_only_missing_draws_and_fills_gaps():
    session = FakeSession(LATEST | DETAILS)
    draws = [stored(model.LOTTO_649, 4446), stored(model.LOTTO_649, 4452), stored(model.LOTTO_MAX, 1272)]
    _, report = scrape.update(session, draws, None, NOW)

    assert report.errors == []
    assert [n for _, n, _ in report.added] == [4447, 4448, 4449, 4450, 4451]
    assert session.requests_made == 3 + 5
    super_draw = next(d for d in draws if d["draw_number"] == 4446)
    assert (super_draw["gold_ball_amount"], super_draw["balls_remaining"]) == (20_000_000, 25)


def test_nothing_new_costs_three_requests():
    session = FakeSession(LATEST)
    draws = [stored(model.LOTTO_649, 4452), stored(model.LOTTO_MAX, 1272)]
    _, report = scrape.update(session, draws, None, NOW)
    assert session.requests_made == 3
    assert (report.added, report.errors) == ([], [])


def next_max(draw_date, jackpot, maxmillions=0):
    body = json.loads((FIXTURES / "bclc_next_max.json").read_text(encoding="utf-8"))
    return dict(body, nextDrawDate=f"{draw_date}T00:00", jackpot=jackpot, bonusDraws=maxmillions,
                additionalDrawsCount=round(jackpot / 1e6))


def test_an_outage_keeps_the_previous_next_draw_marked_stale():
    history = store.load_draws(FIXTURES / "draws_history.json")
    good, _ = scrape.update(FakeSession(LATEST), history, None, NOW)
    next_doc, report = scrape.update(FakeSession({}), history, good, NOW)
    for game in model.GAMES:
        assert next_doc[game] == dict(good[game], stale=True)
    assert next_doc["recommendation"] == good["recommendation"]  # the page keeps its recommendation
    assert len(report.errors) == 3 and next_doc["errors"] == report.errors
    assert scrape.update(FakeSession({}), [], None, NOW)[0][model.LOTTO_MAX] is None  # nothing to keep


def test_an_older_listing_doesnt_replace_a_newer_next_draw():
    draws = [stored(model.LOTTO_649, 4452), stored(model.LOTTO_MAX, 1272)]
    previous = {model.LOTTO_649: {"draw_number": 4454, "draw_date": "2026-09-26", "as_of": "2026-09-23T12:00:00Z"}}
    next_doc, report = scrape.update(FakeSession(LATEST), draws, previous, NOW)  # BCLC lists 09-23
    assert next_doc[model.LOTTO_649] == dict(previous[model.LOTTO_649], stale=True)
    assert "lists the 2026-09-23 draw, older than the 2026-09-26 one" in report.errors[0]


def test_a_listing_stuck_on_a_finished_draw_is_an_error():
    draws = [stored(model.LOTTO_649, 4452), stored(model.LOTTO_MAX, 1272)]
    good, _ = scrape.update(FakeSession(LATEST), draws, None, NOW)
    next_noon = datetime(2026, 9, 24, 16, 0, tzinfo=timezone.utc)  # 13.5 hours after Wednesday's draw
    _, report = scrape.update(FakeSession(LATEST), draws, good, next_noon)
    assert report.errors == ["Lotto 6/49: BCLC still lists the 2026-09-23 draw as the next one"]


def test_a_draw_night_is_one_change_once_results_and_jackpot_are_both_in():
    # Friday's draw #1271, with BCLC's listing as seen on 2026-12-12 and 2026-12-18
    draws = [d for d in store.load_draws(FIXTURES / "draws_history.json") if (d["game"], d["draw_number"]) not in
             ((model.LOTTO_MAX, 1271), (model.LOTTO_MAX, 1272), (model.LOTTO_649, 4452))]
    latest = json.loads((FIXTURES / "bclc_latest.json").read_text(encoding="utf-8"))
    newest_649 = dict(latest["SIX49"], drawNbr=4451, drawDate="Sep 16, 2026")
    newest_max = dict(latest["LMAX"], drawNbr=1270, drawDate="Sep 15, 2026")
    listing = {
        bclc.LATEST_URL: {"SIX49": newest_649, "LMAX": newest_max},
        bclc.NEXT_URLS[model.LOTTO_649]: dict(json.loads((FIXTURES / "bclc_next_649.json").read_text(encoding="utf-8")),
                                              nextDrawDate="2026-09-19T00:00", six49GPJackpot=32e6, six49GPWhiteBallsRemaining=18),
        bclc.NEXT_URLS[model.LOTTO_MAX]: next_max("2026-09-18", 50e6, 2),
    }

    def at(day, hour, minute, previous, **changes):
        listing.update({bclc.LATEST_URL if k == "latest" else bclc.NEXT_URLS[model.LOTTO_MAX]: v for k, v in changes.items()})
        when = datetime(2026, 9, day, hour, minute, tzinfo=timezone.utc)
        next_doc, report = scrape.update(FakeSession(listing | DETAILS if results_in else listing), draws, previous, when)
        assert report.errors == []
        return next_doc, report

    results_in = False
    evening, _ = at(18, 21, 0, None)
    assert evening[model.LOTTO_MAX]["draw_number"] == 1271 and alerts.verdict(evening) == "skip"

    held = evening
    for step in (
        dict(day=19, hour=1, minute=59, jackpot=next_max("2026-09-22", 50e6, 2)),  # 9:59 PM: already on the next date, old jackpot
        dict(day=19, hour=4, minute=0, jackpot=next_max("2026-09-22", 0)),  # midnight: no jackpot
        dict(day=19, hour=4, minute=56, jackpot=next_max("2026-09-22", 80e6, 14),  # 12:56 AM: jackpot, but no prizes
             latest={"SIX49": newest_649, "LMAX": dict(newest_max, drawNbr=1271, drawDate="Sep 18, 2026")}),
    ):
        held, report = at(previous=held, **step)
        assert held[model.LOTTO_MAX] == evening[model.LOTTO_MAX]
        assert held["recommendation"] == evening["recommendation"] and alerts.value_alerts(evening, held) == []
        assert "Lotto Max: waiting for the 2026-09-18 draw's results and the next jackpot" in report.pending

    results_in = True
    morning, report = at(19, 5, 27, held)
    assert report.added == [(model.LOTTO_MAX, 1271, "2026-09-18")] and report.pending == []
    assert (morning[model.LOTTO_MAX]["draw_number"], morning[model.LOTTO_MAX]["jackpot"]) == (1272, 80_000_000)
    messages = alerts.value_alerts(held, morning)
    assert messages[0].startswith("Lotto Max is worth playing: $0.4")


def test_unreadable_draw_is_reported_and_not_stored():
    pages = LATEST | {bclc.draw_url(model.LOTTO_649, "2026-09-19"): "bclc_max_1272.json"}
    draws = [stored(model.LOTTO_649, 4451), stored(model.LOTTO_MAX, 1272)]
    next_doc, report = scrape.update(FakeSession(pages), draws, None, NOW)

    assert numbers(draws, model.LOTTO_649) == [4451]
    assert any("draw 4452" in e for e in report.errors)
    assert next_doc[model.LOTTO_649]["draw_number"] == 4453
    assert any("2026-09-19 not stored yet" in w for w in report.warnings)


def test_a_listed_draw_is_waited_for_until_its_prizes_are_posted():
    # BCLC lists Tuesday's Lotto Max #1272 as the newest draw, but looking it up by date fails until its results are posted
    draws = [stored(model.LOTTO_649, 4452), stored(model.LOTTO_MAX, 1271)]
    that_night = datetime(2026, 9, 23, 3, 50, tzinfo=timezone.utc)  # 11:50 PM Eastern
    next_doc, report = scrape.update(FakeSession(LATEST), draws, None, that_night)

    assert (report.errors, report.pending) == ([], ["Lotto Max draw 1272: listed, but its prizes aren't posted yet"])
    assert numbers(draws, model.LOTTO_MAX) == [1271]
    assert next_doc["errors"] == []
    assert "Lotto Max draw 1272: listed, but its prizes aren't posted yet" in scrape.summarize(next_doc, report, 3)

    # still missing the next afternoon: something is wrong
    next_day = datetime(2026, 9, 23, 17, 0, tzinfo=timezone.utc)  # 1 PM Eastern
    _, report = scrape.update(FakeSession(LATEST), draws, None, next_day)
    assert report.errors == [f"Lotto Max draw 1272: {bclc.draw_url(model.LOTTO_MAX, '2026-09-22')}: HTTP 404"]
    assert report.pending == []


def test_a_surprise_error_in_one_draw_is_reported_and_the_run_carries_on(monkeypatch):
    real_parse = bclc.parse_draw

    def flaky(body, game):
        record = real_parse(body, game)
        if record["draw_number"] == 4451:
            raise IndexError("list index out of range")
        return record

    monkeypatch.setattr(bclc, "parse_draw", flaky)
    draws = [stored(model.LOTTO_649, 4450), stored(model.LOTTO_MAX, 1272)]
    next_doc, report = scrape.update(FakeSession(LATEST | DETAILS), draws, None, NOW)

    assert report.errors == ["Lotto 6/49 draw 4451: unexpected IndexError: list index out of range"]
    assert numbers(draws, model.LOTTO_649) == [4450, 4452]  # the draw after it still arrived
    assert next_doc[model.LOTTO_649]["gold_ball_amount"] == 10_000_000


def test_a_failing_forecast_is_reported_without_losing_the_rest(monkeypatch):
    def broken(game, records, info):
        raise ValueError("SVD did not converge")

    monkeypatch.setattr(scrape.forecast, "forecast_next", broken)
    draws = store.load_draws(FIXTURES / "draws_history.json")
    next_doc, report = scrape.update(FakeSession(LATEST), draws, None, NOW)

    assert report.errors == [
        "Lotto 6/49: sales forecast failed (unexpected ValueError: SVD did not converge)",
        "Lotto Max: sales forecast failed (unexpected ValueError: SVD did not converge)",
    ]
    assert next_doc[model.LOTTO_MAX]["jackpot"] == 60_000_000  # jackpots still update
    assert next_doc[model.LOTTO_MAX]["value"] is None and next_doc["recommendation"] is None


def test_main_updates_both_files_for_the_latest_draw(tmp_path, monkeypatch):
    draws_path, next_path = tmp_path / "draws.json", tmp_path / "next.json"
    store.write_if_changed(draws_path, store.dumps_draws([stored(model.LOTTO_649, 4451), stored(model.LOTTO_MAX, 1271)]))
    monkeypatch.setattr(scrape, "PoliteSession", lambda: FakeSession(LATEST | DETAILS))
    monkeypatch.setattr(scrape, "POSTING_GRACE", timedelta(days=9999))  # the saved draws are long over by now

    assert scrape.main(["--data-dir", str(tmp_path)]) == 0
    draws = store.load_draws(draws_path)
    assert [(d["game"], d["draw_number"]) for d in draws] == [
        (model.LOTTO_649, 4451), (model.LOTTO_649, 4452), (model.LOTTO_MAX, 1271), (model.LOTTO_MAX, 1272),
    ]
    next_doc = json.loads(next_path.read_text(encoding="utf-8"))
    assert (next_doc[model.LOTTO_649]["draw_number"], next_doc[model.LOTTO_MAX]["draw_number"]) == (4453, 1273)
    assert next_doc["errors"] == []

    before = draws_path.read_bytes()
    assert scrape.main(["--data-dir", str(tmp_path)]) == 0
    assert draws_path.read_bytes() == before


def test_a_refused_run_leaves_recent_data_alone(tmp_path, monkeypatch):
    class Refused:
        requests_made = 3

        def get(self, url):
            raise scrape.FetchError(f"{url}: HTTP 403")

    def previous(hours):
        read = datetime.now(timezone.utc) - timedelta(hours=hours)
        return scrape.update(FakeSession(LATEST), store.load_draws(FIXTURES / "draws_history.json"), None, read)[0]

    monkeypatch.setattr(scrape, "PoliteSession", Refused)
    path = tmp_path / "next.json"
    path.write_text(json.dumps(previous(hours=47)), encoding="utf-8")
    before = path.read_bytes()
    assert scrape.main(["--data-dir", str(tmp_path)]) == scrape.REFUSED and path.read_bytes() == before
    path.write_text(json.dumps(previous(hours=49)), encoding="utf-8")
    assert scrape.main(["--data-dir", str(tmp_path)]) == 1  # by now it's a problem to report
    assert json.loads(path.read_text(encoding="utf-8"))[model.LOTTO_MAX]["stale"]


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(scrape, "PoliteSession", lambda: FakeSession(LATEST | DETAILS))
    scrape.main(["--data-dir", str(tmp_path), "--dry-run"])
    assert list(tmp_path.iterdir()) == []
