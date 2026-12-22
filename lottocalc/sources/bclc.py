"""BCLC's lottery results service (playnow.com), the source since December 2026.

Until then the source was WCLC, whose pages now redirect to lottospot.ca: a script-only
site whose robots.txt closes its data API to bots. BCLC's PlayNow site loads the same
national results as JSON from a service its robots.txt leaves open: each draw's full
prize breakdown by game and date (back to 2022), the newest draws, and the next jackpots.
"""
import json
from collections import Counter
from datetime import date, datetime

from .. import model
from . import NotPosted, ParseError

BASE_URL = "https://www.playnow.com/bclc-lottery-be/services2/lotto"
CODES = {model.LOTTO_649: "six49", model.LOTTO_MAX: "lmax"}
LATEST_URL = f"{BASE_URL}/draw/latest"
NEXT_URLS = {game: f"{BASE_URL}/jackpot/{code}" for game, code in CODES.items()}
# Prize divisions after the main categories (which are divisions 1, 2, ... in model.TIERS order)
MAXMILLIONS, MAXPLUS, SUPER_DRAW = 15, 16, 21


def draw_url(game, draw_date):
    return f"{BASE_URL}/draw/{CODES[game]}/{draw_date}"


def parse_latest(body):
    """{game: {'draw_number', 'draw_date'}} of each game's newest draw with results."""
    latest = _json(body)
    try:
        return {
            game: {"draw_number": latest[code.upper()]["drawNbr"], "draw_date": _date(latest[code.upper()]["drawDate"])}
            for game, code in CODES.items()
        }
    except (KeyError, TypeError):
        raise ParseError("newest draws not found") from None


def parse_next(body, game):
    """Next-draw info for one game. NotPosted between a draw and the posting of the next
    jackpot, while BCLC shows it as null (6/49) or 0 (Lotto Max)."""
    info = _json(body)
    try:
        if not info["six49GPJackpot" if game == model.LOTTO_649 else "jackpot"]:
            raise NotPosted("next jackpot not posted yet")
        draw_date = date.fromisoformat(info["nextDrawDate"][:10]).isoformat()
        if game == model.LOTTO_649:
            return {
                "draw_date": draw_date,
                "jackpot": model.CLASSIC_JACKPOT,
                "gold_ball_amount": round(info["six49GPJackpot"]),
                "balls_remaining": info["six49GPGoldBallsRemaining"] + info["six49GPWhiteBallsRemaining"],
            }
        return {
            "draw_date": draw_date,
            "jackpot": round(info["jackpot"]),
            "maxmillions_count": info["bonusDraws"],
            "maxplus_count": info["additionalDrawsCount"],
            "maxplus_prize": round(info["additionalDrawsAmount"]),
        }
    except NotPosted:
        raise
    except (KeyError, TypeError, ValueError):
        raise ParseError(f"unreadable next-draw info {body[:200]!r}") from None


def parse_draw(body, game):
    """Draw record from a draw's results. Gold Ball state is filled in later."""
    draw = _json(body)
    if not isinstance(draw, dict) or not draw.get("gameBreakdown"):
        raise NotPosted("prize breakdown not posted yet")
    # A prize won in several regions has a row per region, each with the national total.
    prizes = {(row["prizeDiv"], row["seqNbr"]): row for row in draw["gameBreakdown"]}
    record = {
        "game": game,
        "draw_number": draw["drawNbr"],
        "draw_date": _date(draw["drawDate"]),
        "numbers": draw["drawNbrs"],
        "bonus": draw["bonusNbr"],
    }
    winners, amounts = {}, {}
    for division, tier in enumerate(model.TIERS[game], 1):
        row = prizes.get((division, 0))
        if row is None or row["abbrev"].replace("+", "+B") != tier:
            raise ParseError(f"prize division {division} isn't {tier}: {row and row['abbrev']!r}")
        winners[tier] = row["winnersTotal"]
        # no amount for a free play or a prize nobody won, as the lottery pages show it
        amounts[tier] = _amount(row["prizeAmount"]) if row["winnersTotal"] and tier != model.TIERS[game][-1] else None

    if game == model.LOTTO_649:
        # The Gold Ball Draw's own record, not its prize row: that shows $1M for the $36M gold of #4046.
        gold = draw.get("gpNumbers") or []
        if len(gold) != 1:
            raise ParseError(f"expected one Gold Ball Draw, found {len(gold)}")
        won = gold[0]["goldBallDrawn"]
        extra = Counter(_amount(row["prizeAmount"]) for row in _division(prizes, SUPER_DRAW))
        record.update(
            jackpot=model.CLASSIC_JACKPOT,
            gold_ball_drawn="gold" if won else "white",
            gold_ball_prize=_amount(gold[0]["goldBallPrizeAmount" if won else "whiteBallPrizeAmount"]),
            gold_ball_amount=None,
            balls_remaining=None,
            super_draw=bool(extra),
            super_draw_prizes=[{"prize": p, "count": c} for p, c in sorted(extra.items(), reverse=True)],
        )
    else:
        maxmillions, maxplus = _division(prizes, MAXMILLIONS), _division(prizes, MAXPLUS)
        top = prizes[(1, 0)]
        record.update(
            jackpot=round(top["prizeAmount"] * max(top["winnersTotal"], 1)),  # the row has each winner's share
            maxmillions_count=len(maxmillions),
            maxmillions_won=sum(1 for row in maxmillions if row["winnersTotal"]),
            maxplus_count=len(maxplus),
            maxplus_won=sum(1 for row in maxplus if row["winnersTotal"]),
            maxplus_prize=max((_amount(row["prizeAmount"]) for row in maxplus), default=None),
            super_draw=False,
        )
    record.update(tier_winners=winners, tier_prizes=amounts)
    return record


def _json(body):
    try:
        return json.loads(body)
    except ValueError:
        raise ParseError(f"not JSON: {body[:200]!r}") from None


def _date(label):
    """'Dec 5, 2026' -> '2026-12-05'."""
    try:
        return datetime.strptime(label, "%b %d, %Y").date().isoformat()
    except (TypeError, ValueError):
        raise ParseError(f"unrecognised draw date {label!r}") from None


def _amount(value):
    """82782.5 -> 82782.5 and 10.0 -> 10."""
    value = round(value, 2)
    return int(value) if value.is_integer() else value


def _division(prizes, division):
    return [row for (div, _), row in sorted(prizes.items()) if div == division]
