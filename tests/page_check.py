"""Use the whole page the way its owner does, in a real browser, and fail on anything that doesn't respond.

  pip install playwright          (once; it drives the Chrome or Edge already installed)
  python tests/page_check.py      every control, at desktop and phone width, in light and dark
  python tests/page_check.py --shots DIR    also save a picture of each

It serves this folder as it is, with the page's clock set to when data/next.json was read, so it needs no
network and changes nothing. Each step checks that a control CHANGED what's on screen, because a dead
control leaves a page that still looks right.
"""
import argparse
import functools
import http.server
import json
import re
import sys
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIEWS = {"desktop light": (1100, 900, "light"), "phone dark": (375, 812, "dark")}
BACKGROUND = {"light": "rgb(245, 241, 232)", "dark": "rgb(0, 0, 0)"}  # docs/DESIGN.md: cream, true black


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Check:
    def __init__(self, page, view):
        self.page, self.view, self.failed, self.passed = page, view, [], 0

    def ok(self, what, passed, detail=""):
        self.passed += bool(passed)
        if not passed:
            self.failed.append(f"{self.view}: {what}{f' ({detail})' if detail else ''}")

    def text(self, selector):
        return self.page.inner_text(selector)

    def changes(self, what, selector, act):
        before = self.text(selector)
        act()
        self.page.wait_for_timeout(150)
        self.ok(what, self.text(selector) != before, "nothing changed on screen")


def use_everything(page, view, data):
    c = Check(page, view)
    wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    c.ok("the page fits the screen", wide <= 0, f"{wide}px too wide")
    c.ok("no broken values", not any(bad in c.text("main") for bad in ("undefined", "NaN", "[object", "went wrong")))
    background = page.evaluate("getComputedStyle(document.body).backgroundColor")
    c.ok("the background is the one in docs/DESIGN.md", background == BACKGROUND[view.split()[1]], background)

    # The numbers on screen are the ones in the data.
    for game, value in (("lottomax", "jackpot"), ("lotto649", "gold_ball_amount")):
        if data[game].get(value):  # not posted yet for a few hours after some draws
            millions = f"${round(data[game][value] / 1e6, 1):g}M"
            c.ok(f"the {game} card shows {millions}", millions in c.text("#games"))

    # Big prizes / All prizes changes the cards, and is remembered after a reload.
    c.changes("All prizes changes the game cards", "#games", lambda: page.click("#basis [data-basis=all_prizes]"))
    if data["lottomax"].get("value"):
        c.ok("All prizes shows the whole-ticket value",
             f"${data['lottomax']['value']['per_dollar_all_prizes']:.2f}" in c.text("#games"))
    page.reload()
    page.wait_for_selector("#games .card")
    c.ok("All prizes is remembered", page.get_attribute("#basis [data-basis=all_prizes]", "aria-pressed") == "true")
    c.changes("Big prizes changes them back", "#games", lambda: page.click("#basis [data-basis=top_prizes]"))

    # Tapping a chart shows that draw, and another spot shows another draw. The phone uses real touches:
    # a mouse also picks a draw just by hovering, which would hide a tap that does nothing.
    tap = page.touchscreen.tap if view.startswith("phone") else page.mouse.click
    for chart, readout in (("#chart", "#readout"), ("#chart-all", "#readout-all")):
        page.locator(chart).scroll_into_view_if_needed()
        box = page.locator(f"{chart} svg").bounding_box()
        for at in (0.4, 0.8):
            c.changes(f"tapping {chart} at {at:.0%} shows a draw", readout,
                      lambda: tap(box["x"] + box["width"] * at, box["y"] + box["height"] * 0.5))
        c.ok(f"{chart} compares it with the minimum", "minimum" in c.text(readout))

    # The simulator, for each game.
    act = lambda name, extra="": page.click(f"#sim [data-act={name}]{extra}")
    price = lambda: int(re.search(r"\$(\d+)", c.text("#sim-ticket .kicker"))[1])
    for game, per_play, picks in (("lotto649", 3, 6), ("lottomax", 6, 7)):
        page.click(f"#sim [data-game={game}]")
        c.ok(f"{game}: a ticket starts at one play", price() == per_play, f"${price()}")
        act("add", "[data-kind=quick]")
        c.ok(f"{game}: + adds a Quick Pick", price() == 2 * per_play, f"${price()}")
        while page.locator("#sim [data-act=add][data-kind=quick]:not([disabled])").count():
            act("add", "[data-kind=quick]")
        c.ok(f"{game}: a ticket stops at $30", price() == 30, f"${price()}")
        while page.locator("#sim [data-act=less][data-kind=quick]:not([disabled])").count():
            act("less", "[data-kind=quick]")
        c.ok(f"{game}: - takes them off again", price() == per_play, f"${price()}")
        act("change")
        for button in page.locator("#sim .sim-grid [aria-pressed=true]").all_inner_texts():
            page.click(f"#sim [data-num='{button}']")
        for n in range(1, picks + 1):
            page.click(f"#sim [data-num='{n}']")
        c.ok(f"{game}: no more than {picks} numbers", page.locator("#sim .sim-grid button:not([disabled])").count() == picks)
        act("done")
        c.ok(f"{game}: your numbers are on the ticket",
             c.text("#sim-ticket .sim-nums").split() == [str(n) for n in range(1, picks + 1)])
        act("draw")
        c.ok(f"{game}: Draw shows {picks} numbers and a bonus", page.locator("#sim-result .ball.drawn").count() == picks + 1)
        c.ok(f"{game}: Draw says what you won", re.search("You won|No prize", c.text("#sim-result .sim-won")))
        c.ok(f"{game}: the tally counts it", f"So far: 1 ticket, ${per_play} spent" in c.text("#sim-tally"), c.text("#sim-tally"))
        act("draw100")
        c.ok(f"{game}: Play 100 draws adds up", f"${100 * per_play} spent" in c.text("#sim-result")
             and "101 tickets" in c.text("#sim-tally"))
        act("reset")
        c.ok(f"{game}: Reset clears the tally", not c.text("#sim-tally").strip())

    # The status button loads the data again.
    with page.expect_response(re.compile("data/next.json")) as answer:
        page.click("#refresh")
    c.ok("the status button reloads the data", answer.value.ok)
    page.wait_for_timeout(200)
    c.ok("and says when it's from", c.text("#refresh").startswith("Updated"), c.text("#refresh"))

    # If the data can't be loaded, the page says so and Retry recovers.
    page.route("**/data/next.json*", lambda r: r.fulfill(status=500, body=""))
    page.click("#refresh")
    page.wait_for_function("document.querySelector('#refresh').innerText === 'Retry'")
    c.ok("a failed load is explained", "Couldn't load the data" in c.text("#notices"))
    page.unroute("**/data/next.json*")
    page.click("#refresh")
    page.wait_for_function("document.querySelector('#refresh').innerText.startsWith('Updated')")
    c.ok("Retry recovers", "Couldn't load" not in c.text("#notices"))
    return c


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--shots", type=Path)
    args = p.parse_args()
    from playwright.sync_api import Error, sync_playwright
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    data = json.loads((ROOT / "data" / "next.json").read_text(encoding="utf-8"))
    now = datetime.fromisoformat(data["scraped_at"].replace("Z", "+00:00"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    failed, passed = [], 0
    with sync_playwright() as pw:
        for channel in ("chrome", "msedge", None):  # None: the browser from "playwright install chromium"
            try:
                browser = pw.chromium.launch(channel=channel)
                break
            except Error as e:
                missing = e
        else:
            raise missing
        for view, (width, height, scheme) in VIEWS.items():
            context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                          has_touch=view.startswith("phone"))
            page = context.new_page()
            page.set_default_timeout(10000)
            page.on("pageerror", lambda e, v=view: failed.append(f"{v}: script error: {e}"))
            page.clock.install(time=now)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.wait_for_selector("#games .card")
            if args.shots:
                page.wait_for_timeout(400)  # the prize toggle fades in
                page.screenshot(path=str(args.shots / f"{view.replace(' ', '-')}.png"), full_page=True)
            try:
                c = use_everything(page, view, data)
                failed += c.failed
                passed += c.passed
            except Error as e:  # a control that isn't there, or never answers
                failed.append(f"{view}: stopped: {str(e).splitlines()[0]}")
            context.close()
        browser.close()
    server.shutdown()
    print(f"Page check: {passed} passed, {len(failed)} failed")
    for f in failed:
        print("  FAIL", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
