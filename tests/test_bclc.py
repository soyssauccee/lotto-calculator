import json

import pytest

from lottocalc import model
from lottocalc.sources import NotPosted, ParseError, bclc


def test_newest_draws(page):
    assert bclc.parse_latest(page("bclc_latest.json")) == {
        model.LOTTO_649: {"draw_number": 4452, "draw_date": "2026-09-19"},
        model.LOTTO_MAX: {"draw_number": 1272, "draw_date": "2026-09-22"},
    }


def test_next_draws(page):
    assert bclc.parse_next(page("bclc_next_649.json"), model.LOTTO_649) == {
        "draw_date": "2026-09-23",
        "jackpot": 5_000_000,
        "gold_ball_amount": 10_000_000,
        "balls_remaining": 30,
    }
    assert bclc.parse_next(page("bclc_next_max.json"), model.LOTTO_MAX) == {
        "draw_date": "2026-09-25",
        "jackpot": 60_000_000,
        "maxmillions_count": 6,
        "maxplus_count": 60,
        "maxplus_prize": 100_000,
    }


@pytest.mark.parametrize("body", ["<html><body>Down for maintenance</body></html>", "{}", "null"])
def test_unreadable_responses_are_parse_errors(body):
    with pytest.raises(ParseError):
        bclc.parse_latest(body)
    with pytest.raises(ParseError):
        bclc.parse_next(body, model.LOTTO_MAX)


@pytest.mark.parametrize("game, fixture, blank", [
    (model.LOTTO_649, "bclc_next_649.json", {"six49GPJackpot": None, "six49GPGoldBallsRemaining": 0, "six49GPWhiteBallsRemaining": 0}),
    (model.LOTTO_MAX, "bclc_next_max.json", {"jackpot": 0.0, "bonusDraws": 0, "additionalDrawsCount": 0}),
])
def test_next_jackpot_not_posted_yet_says_so(page, game, fixture, blank):
    # as BCLC answers from a draw until the next jackpot is posted
    with pytest.raises(NotPosted):
        bclc.parse_next(json.dumps(dict(json.loads(page(fixture)), **blank)), game)


def test_649_gold_ball_win(page):
    draw = bclc.parse_draw(page("bclc_649_4452.json"), model.LOTTO_649)
    assert (draw["draw_number"], draw["draw_date"]) == (4452, "2026-09-19")
    assert (draw["numbers"], draw["bonus"]) == ([1, 4, 13, 18, 25, 42], 29)
    assert draw["tier_winners"] == {
        "6/6": 0, "5/6+B": 2, "5/6": 95, "4/6": 4707, "3/6": 82670, "2/6+B": 55821, "2/6": 548286,
    }
    assert draw["tier_prizes"] == {
        "6/6": None, "5/6+B": 82782.5, "5/6": 731.8, "4/6": 59.5, "3/6": 10, "2/6+B": 5, "2/6": None,
    }
    assert (draw["gold_ball_drawn"], draw["gold_ball_prize"]) == ("gold", 32_000_000)
    assert (draw["super_draw"], draw["super_draw_prizes"]) == (False, [])
    assert model.check_draw(draw) == []


def test_649_super_draw(page):
    draw = bclc.parse_draw(page("bclc_649_4446.json"), model.LOTTO_649)
    assert (draw["super_draw"], draw["super_draw_prizes"]) == (True, [{"prize": 40_000, "count": 20}])
    assert (draw["gold_ball_drawn"], draw["gold_ball_prize"]) == ("white", 1_000_000)
    assert (draw["tier_winners"]["5/6+B"], draw["tier_prizes"]["5/6+B"]) == (2, 108203.4)
    assert model.check_draw(draw) == []


def test_649_first_gold_ball_draw_has_an_unwon_pool(page):
    draw = bclc.parse_draw(page("bclc_649_4033.json"), model.LOTTO_649)
    assert draw["draw_date"] == "2022-09-14"
    assert (draw["tier_winners"]["5/6+B"], draw["tier_prizes"]["5/6+B"]) == (0, None)
    assert draw["tier_winners"]["2/6"] == 438991
    assert model.check_draw(draw) == []


@pytest.mark.parametrize(
    "number, draw_date, jackpot, maxmillions, maxplus",
    [
        (1272, "2026-09-22", 55_000_000, (4, 0), (55, 7)),
        (1271, "2026-09-18", 50_000_000, (2, 1), (50, 10)),  # includes MAXPLUS prizes won in several regions
        (1270, "2026-09-15", 40_000_000, (0, 0), (40, 3)),  # below $50M: no MAXMILLIONS
    ],
)
def test_lotto_max_breakdowns(page, number, draw_date, jackpot, maxmillions, maxplus):
    draw = bclc.parse_draw(page(f"bclc_max_{number}.json"), model.LOTTO_MAX)
    assert (draw["draw_number"], draw["draw_date"], draw["jackpot"]) == (number, draw_date, jackpot)
    assert (draw["maxmillions_count"], draw["maxmillions_won"]) == maxmillions
    assert (draw["maxplus_count"], draw["maxplus_won"], draw["maxplus_prize"]) == (*maxplus, 100_000)
    assert list(draw["tier_winners"]) == list(model.TIERS[model.LOTTO_MAX])
    assert model.check_draw(draw) == []


def test_lotto_max_prize_tiers(page):
    draw = bclc.parse_draw(page("bclc_max_1272.json"), model.LOTTO_MAX)
    assert (draw["numbers"], draw["bonus"]) == ([1, 10, 12, 17, 30, 37, 42], 8)
    assert draw["tier_winners"] == {
        "7/7": 0, "6/7+B": 2, "6/7": 42, "5/7+B": 120, "5/7": 2753,
        "4/7+B": 4691, "4/7": 63262, "3/7+B": 65417, "3/7": 644944,
    }
    assert (draw["tier_prizes"]["6/7+B"], draw["tier_prizes"]["4/7"], draw["tier_prizes"]["3/7"]) == (85036.2, 20, None)


def test_shared_lotto_max_jackpot_is_stored_whole(page):
    draw = bclc.parse_draw(page("bclc_max_1236.json"), model.LOTTO_MAX)  # two tickets shared $25M
    assert draw["jackpot"] == 25_000_000
    assert (draw["tier_winners"]["7/7"], draw["tier_prizes"]["7/7"]) == (2, 12_500_000)


def test_breakdown_for_the_wrong_game_is_rejected(page):
    with pytest.raises(ParseError, match="prize division 1 isn't 6/6"):
        bclc.parse_draw(page("bclc_max_1272.json"), model.LOTTO_649)


def test_changed_prize_divisions_are_a_parse_error(page):
    draw = json.loads(page("bclc_max_1272.json"))
    draw["gameBreakdown"] = [row for row in draw["gameBreakdown"] if row["prizeDiv"] != 3]
    with pytest.raises(ParseError, match="prize division 3 isn't 6/7"):
        bclc.parse_draw(json.dumps(draw), model.LOTTO_MAX)


def test_empty_response_is_rejected():
    with pytest.raises(ParseError):
        bclc.parse_draw("", model.LOTTO_649)


def test_breakdown_not_posted_yet_says_so(page):
    # the numbers are out but not the prizes: the breakdown is null, as in the newest-draws response
    draw = dict(json.loads(page("bclc_max_1272.json")), gameBreakdown=None)
    with pytest.raises(NotPosted):
        bclc.parse_draw(json.dumps(draw), model.LOTTO_MAX)
