"""Refresh data/next.json and data/draws.json from BCLC's lottery results.

    python scrape.py             fetch next-draw info and any draws not stored yet
    python scrape.py --backfill  also fetch every draw back to the current format's first
    python scrape.py --dry-run   fetch and report, but write nothing

Exits with status 1 when data could not be fetched or parsed. The files then
keep the last good data and next.json lists the errors, so a scheduled run can
raise an alert and the page can show that its numbers are stale.
"""
import argparse
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from lottocalc import forecast, model, sales, store, value
from lottocalc.http import FetchError, PoliteSession
from lottocalc.sources import NotPosted, ParseError, bclc

DATA_DIR = Path(__file__).resolve().parent / "data"
EASTERN = ZoneInfo("America/Toronto")
FIRST_RUN_DRAWS = 8  # with no history stored yet, take this many of the newest draws
MAX_CATCH_UP = 30  # a longer gap is a job for the backfill
CHECKPOINT_EVERY = 25  # during a long catch-up, save after this many new draws
BACKFILL_DELAY = 2.0  # seconds between requests during a backfill
# A draw's prizes and the next jackpot are posted 1.5 to 3.5 hours after it. Until this long
# after the draw they are waited for; missing ones are an error only then.
POSTING_GRACE = timedelta(hours=12)
# BCLC has refused GitHub's servers since December 22, 2026, and refresh.py fetches from a home
# PC. A refused run leaves data this recent as it is, so it can't mark what the PC got as stale.
RECENT = timedelta(hours=48)
REFUSED = 3  # exit status then


@dataclass
class Report:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    added: list = field(default_factory=list)  # (game, draw_number, draw_date)
    pending: list = field(default_factory=list)  # what a recent draw is still waiting for


def update(session, draws, previous_next, now, first_run_draws=FIRST_RUN_DRAWS, backfill=False, checkpoint=None):
    """Fetch new data and merge it into draws, in place. Returns (next_doc, report).

    With backfill, every draw of the current format is fetched, however many are
    missing. checkpoint(draws) is called every CHECKPOINT_EVERY new draws.
    """
    report = Report()
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    newest = {}
    try:
        newest = bclc.parse_latest(session.get(bclc.LATEST_URL))
    except Exception as exc:
        report.errors.append(f"BCLC's newest draws unavailable, so no new draws ({_problem(exc)})")
    for game, latest in newest.items():
        _catch_up(session, game, latest, draws, now, stamp, report, first_run_draws, backfill, checkpoint)

    next_doc = {"scraped_at": stamp}
    for game in model.GAMES:
        records = sorted((d for d in draws if d["game"] == game), key=lambda d: d["draw_number"])
        report.warnings += model.check_history(game, records)
        report.warnings += sales.annotate(records)
        previous = (previous_next or {}).get(game)
        info, failed = _next_draw(session, game, records, previous, now, report)
        if game == model.LOTTO_649:
            report.warnings += model.derive_gold_ball(records, info)
        value.annotate(records)  # needs est_plays and the Gold Ball state
        if info is None:
            next_doc[game] = dict(previous, stale=failed) if previous else None
            continue
        report.warnings += model.check_next(game, info)
        info["forecast"] = info["value"] = None
        if info["draw_number"]:
            try:
                info["forecast"] = forecast.forecast_next(game, records, info)
                info["value"] = value.next_draw_value(game, info)
            except Exception as exc:
                report.errors.append(f"{model.GAME_NAMES[game]}: sales forecast failed ({_problem(exc)})")
            else:
                if info["forecast"] is None:
                    report.warnings.append(f"{model.GAME_NAMES[game]}: too little history to forecast sales; run --backfill")
        next_doc[game] = dict(info, as_of=stamp, stale=False)
    next_doc["recommendation"] = value.recommend({g: (next_doc[g] or {}).get("value") for g in model.GAMES})
    next_doc["errors"] = report.errors
    next_doc["warnings"] = report.warnings
    return next_doc, report


def _catch_up(session, game, newest, draws, now, stamp, report, first_run_draws, backfill, checkpoint):
    """Fetch every draw up to the newest one that isn't stored, filling gaps too."""
    name = model.GAME_NAMES[game]
    have = {d["draw_number"] for d in draws if d["game"] == game}
    latest = newest["draw_number"]
    if backfill or have:
        start = model.FORMAT_FIRST_DRAW[game] if backfill else min(have)
    else:
        start = latest - first_run_draws + 1
    wanted = [n for n in range(start, latest + 1) if n not in have]
    if len(wanted) > MAX_CATCH_UP and not backfill:
        report.warnings.append(
            f"{name}: {len(wanted)} draws missing; fetching the newest {MAX_CATCH_UP}, backfill the rest"
        )
        wanted = wanted[-MAX_CATCH_UP:]
    # Results are looked up by date: count back along the draw schedule from the newest draw.
    newest_date = date.fromisoformat(newest["draw_date"])
    dates = model.draws_between(game, newest_date - timedelta(days=4 * (latest - start + 1)), newest_date)
    for number in wanted:
        draw_date = dates[number - latest - 1].isoformat()
        try:
            record = bclc.parse_draw(session.get(bclc.draw_url(game, draw_date)), game)
            if record["draw_number"] != number:
                raise ParseError(f"the {draw_date} draw is #{record['draw_number']}, not #{number}")
        except Exception as exc:
            # Until a draw's results are posted, BCLC answers its date with HTTP 400 or a draw without prizes
            if isinstance(exc, (FetchError, NotPosted)) and _just_drawn(draw_date, now):
                report.pending.append(f"{name} draw {number}: listed, but its prizes aren't posted yet")
            else:
                report.errors.append(f"{name} draw {number}: {_problem(exc)}")
            continue
        problems = model.check_draw(record)
        if problems:
            report.errors.append(f"{name} draw {number} rejected: {'; '.join(problems)}")
            continue
        record.update(source="bclc", scraped_at=stamp)
        draws.append(record)
        report.added.append((game, number, record["draw_date"]))
        if checkpoint and len(report.added) % CHECKPOINT_EVERY == 0:
            checkpoint(draws)
            print(f"  {name}: saved through draw {number} ({len(report.added)} new so far)", flush=True)


def _next_draw(session, game, records, previous, now, report):
    """(info, failed): the game's next draw as BCLC lists it, or None to keep the previous one,
    with whether that is because something failed.

    BCLC's listing is unusable around a draw: it moves on to the next date before the draw is
    even held, still with the old jackpot, then shows none until the new one is posted. So the
    previous draw is kept until its results and the next jackpot are both in, and everything
    that compares updates (the alerts, watch.py) sees one change per draw, with all of it.
    """
    name = model.GAME_NAMES[game]
    awaited = previous and _just_drawn(previous["draw_date"], now)
    try:
        info = bclc.parse_next(session.get(bclc.NEXT_URLS[game]), game)
        if previous and info["draw_date"] < previous["draw_date"]:
            raise ParseError(f"BCLC lists the {info['draw_date']} draw, older than the {previous['draw_date']} one already known")
        if awaited:
            moved_on = info["draw_date"] > previous["draw_date"]
            has_results = any(d["draw_date"] == previous["draw_date"] for d in records)
            if moved_on != has_results:
                raise NotPosted("only one of the results and the next jackpot is in")
        elif not _just_drawn(info["draw_date"], now):
            report.errors.append(f"{name}: BCLC still lists the {info['draw_date']} draw as the next one")
    except Exception as exc:
        if awaited and isinstance(exc, NotPosted):
            report.pending.append(f"{name}: waiting for the {previous['draw_date']} draw's results and the next jackpot")
            return None, False
        report.errors.append(f"{name}: next draw unavailable, kept the last good data ({_problem(exc)})")
        return None, True
    return {"draw_number": _next_draw_number(game, info, records, report), **info}, False


def _just_drawn(draw_date, now):
    """Whether a draw on `draw_date` is still to come or was held less than POSTING_GRACE ago."""
    held = datetime.combine(date.fromisoformat(draw_date), model.DRAW_TIME, EASTERN)
    return now - held < POSTING_GRACE


def _problem(exc):
    """An error message for the report. Anything other than a fetch or parse failure is a
    surprise (most likely a site change); it is recorded with its type rather than
    crashing the run, so the rest of the data still updates and the alert says what broke."""
    if isinstance(exc, (FetchError, ParseError)):
        return str(exc)
    return f"unexpected {type(exc).__name__}: {exc}"


def _next_draw_number(game, info, records, report):
    """Number of the advertised draw, counting scheduled draws since the newest stored one."""
    if not records:
        return None
    last = records[-1]
    pending = model.draws_between(game, date.fromisoformat(last["draw_date"]), date.fromisoformat(info["draw_date"]))
    if not pending:
        return None  # it already has results
    if len(pending) > 1:
        missing = ", ".join(d.isoformat() for d in pending[:-1])
        report.warnings.append(f"{model.GAME_NAMES[game]}: results for {missing} not stored yet")
    return last["draw_number"] + len(pending)


def summarize(next_doc, report, requests_made):
    def dollars(value):
        return f"${value:,}" if isinstance(value, (int, float)) else "?"

    def stale(info):
        return "  [STALE]" if info.get("stale") else ""

    lines = []
    def sales_forecast(info):
        result = info.get("forecast")
        if not result:
            return ""
        return f"; forecast {result['plays'] / 1e6:.2f}M plays ({result['low'] / 1e6:.2f}M-{result['high'] / 1e6:.2f}M)"

    info = next_doc.get(model.LOTTO_649)
    if info:
        lines.append(
            f"Lotto 6/49  next {info['draw_date']} (#{info['draw_number']}): Gold Ball "
            f"{dollars(info['gold_ball_amount'])} with {info['balls_remaining']} balls{sales_forecast(info)}{stale(info)}"
        )
    info = next_doc.get(model.LOTTO_MAX)
    if info:
        lines.append(
            f"Lotto Max   next {info['draw_date']} (#{info['draw_number']}): jackpot {dollars(info['jackpot'])}, "
            f"{info['maxmillions_count']} MAXMILLIONS, {info['maxplus_count']} MAXPLUS{sales_forecast(info)}{stale(info)}"
        )
    recommendation = next_doc.get("recommendation") or {}
    best = recommendation.get("top_prizes")
    if best and recommendation["play"]:
        lines.append(
            f"Best buy: {model.GAME_NAMES[best['game']]}, ${best['per_dollar']:.2f} vs ${best['runner_up_per_dollar']:.2f} "
            f"back per $1 in big prizes{' (close call)' if best['close_call'] else ''}"
        )
    elif best:
        lines.append(
            f"Skip for now: the better game, {model.GAME_NAMES[best['game']]}, is worth ${best['per_dollar']:.2f} "
            f"back per $1 in big prizes, under the ${recommendation['min_per_dollar']:.2f} minimum"
        )
    for game in model.GAMES:
        added = sorted(n for g, n, _ in report.added if g == game)
        if added:
            lines.append(f"{model.GAME_NAMES[game]}: added {len(added)} draw(s), #{added[0]}-#{added[-1]}")
    if not report.added:
        lines.append("No new draws.")
    lines += report.pending
    lines += [f"WARNING: {w}" for w in report.warnings]
    lines += [f"ERROR: {e}" for e in report.errors]
    lines.append(f"{requests_made} request(s) made.")
    return "\n".join(lines)


def _is_recent(next_doc, now):
    """Whether both games were last read less than RECENT ago."""
    games = [(next_doc or {}).get(game) for game in model.GAMES]
    return all(info and now - datetime.fromisoformat(info["as_of"]) < RECENT for info in games)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Refresh next.json and draws.json from BCLC's lottery results.")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="folder with draws.json and next.json")
    parser.add_argument("--backfill", action="store_true", help="fetch every draw of the current format")
    parser.add_argument("--dry-run", action="store_true", help="fetch and report, but write nothing")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")  # an odd character in a site's text mustn't crash a Windows console

    draws_path, next_path = args.data_dir / "draws.json", args.data_dir / "next.json"
    draws = store.load_draws(draws_path)
    session = PoliteSession(delay=BACKFILL_DELAY) if args.backfill else PoliteSession()

    def checkpoint(partial):
        if not args.dry_run:
            store.write_if_changed(draws_path, store.dumps_draws(partial))

    now, previous = datetime.now(timezone.utc), store.load_json(next_path)
    next_doc, report = update(session, draws, previous, now, backfill=args.backfill, checkpoint=checkpoint)
    print(summarize(next_doc, report, session.requests_made))
    if any("HTTP 403" in e for e in report.errors) and _is_recent(previous, now):
        print("BCLC refuses requests from here; left the data as it was, since it's recent.")
        return REFUSED
    if not args.dry_run:
        store.write_if_changed(draws_path, store.dumps_draws(draws))
        store.write_if_changed(next_path, store.dumps_next(next_doc))
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
