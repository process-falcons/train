"""Train app tests: WebKit with an iPhone profile, against the made-up data in tests/fixtures.

Run from anywhere:  python3 tests/run.py          (add --shots to save screenshots in tests/shots/)
Needs:              pip install playwright  &&  python3 -m playwright install webkit

The page is opened as /?dev=fixtures, so nothing touches GitHub or the real data repo,
and the clock is fixed to Tuesday 8 January 2030 so the sample schedule and roster line up.
"""
import functools
import http.server
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "tests" / "shots"
SAVE_SHOTS = "--shots" in sys.argv
VERSION = re.search(r"APP_VERSION = '([^']+)'", (ROOT / "app.js").read_text()).group(1)
results, errors = [], []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


def serve():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/?dev=fixtures"


def iphone(p):
    for name in ("iPhone 17 Pro", "iPhone 16 Pro", "iPhone 15 Pro", "iPhone 14 Pro"):
        if name in p.devices:
            return p.devices[name]
    return p.devices["iPhone 13"]


def open_app(browser, p, url, day, hour=8, tz="Europe/London"):
    ctx = browser.new_context(**iphone(p), timezone_id=tz)
    page = ctx.new_page()
    page.clock.set_fixed_time(datetime(2030, 1, day, hour, 0, tzinfo=timezone.utc))
    page.on("pageerror", lambda e: errors.append(f"pageerror after check {len(results)} ({results[-1][0] if results else "-"}): {e}"))
    page.on("console", lambda m: m.type == "error" and "favicon" not in m.text and errors.append(f"console: {m.text}"))
    page.goto(url)
    page.wait_for_selector(".day")
    page.wait_for_timeout(400)
    return ctx, page


def wait(page, ms=300):
    page.wait_for_timeout(ms)


def shot(page, name):
    if SAVE_SHOTS:
        SHOTS.mkdir(exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"))


def pick_day(page, k):
    page.locator(f'[data-a="selDay"][data-d="{k}"]').first.tap()
    wait(page)


def month(page):
    return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('.mday')].map(e =>
        [e.dataset.d, { lb: e.querySelector('.lb').textContent, dt: (e.querySelector('.dt') || {}).textContent || '', auto: e.classList.contains('auto') }]))""")


def t_basics(page):
    check("app version matches app.js", page.evaluate("APP_VERSION") == VERSION)
    check("sw.js and index.html carry the same version",
          f"train-{VERSION}" in (ROOT / "sw.js").read_text() and (ROOT / "index.html").read_text().count(f"?v={VERSION}") == 2)
    check("Today shows the planned session", page.locator(".hero h2").inner_text() == "Lower + pull")
    check("planned session is tagged PLANNED", page.locator(".hero .tag").first.inner_text().startswith("PLANNED"))
    rows = page.locator(".exlist li").all_inner_texts()
    pair = next(r for r in rows if "Leg press" in r)
    check("superset row shows each exercise's own sets (4 × 6–10 and 3 × 10/side)", "4 × 6–10" in pair and "3 × 10/side" in pair, pair)
    check("single exercise row still shows one label", any("Kettlebell swing" in r and r.count("×") == 1 and "3 × 8–10" in r for r in rows), rows[0])
    check("location button on Today", "Home gym" in page.locator(".herepill").inner_text())
    rc = page.locator(".card.rec")
    txt = rc.inner_text() if rc.count() else "missing"
    score = page.evaluate("recovery('2030-01-08')")
    check("recovery card on Today: score, HRV/RHR/sleep vs baseline", rc.count() == 1 and str(score["score"]) in txt and "HRV" in txt and "RHR" in txt and "Sleep" in txt, txt)
    check("bad night scores red with easy-day advice", score["band"] == "red" and "red" in (rc.get_attribute("class") or "") and "Make it easy" in txt, (score["score"], score["band"]))
    check("normal night scores green", page.evaluate("recovery('2030-01-06').band") == "green", page.evaluate("recovery('2030-01-06').score"))
    check("too few nights: baseline still building", page.evaluate("recovery('2029-12-12').hrv") is None)
    rc.tap(); wait(page, 450)
    sh = page.locator("#sheet.on")
    stx = sh.inner_text() if sh.count() else ""
    parts = page.evaluate("recovery('2030-01-08').contrib")
    total = 60 + sum(x["pts"] for x in parts)
    check("tapping the card opens Recovery details", sh.count() == 1 and "what made the score" in stx.lower() and "how it works" in stx.lower(), stx[:120])
    check("breakdown adds up exactly to the score", total == score["score"], (total, score["score"], parts))
    check("14-day charts for HRV, resting HR and sleep with normal range", sh.locator("svg.chart").count() == 3 and "normal" in stx)
    page.locator('#sheet [data-a="closeSheet"]').tap(); wait(page, 300)
    # no data for last night yet → waiting card; HRV only → sleep "waiting"
    page.evaluate("S.data.cardio.health = S.data.cardio.health.filter((x) => x.date !== '2030-01-08'); invalidate(); render()"); wait(page, 200)
    wc = page.locator(".card.rec.wait")
    check("no data yet: waiting card instead of nothing", wc.count() == 1 and "Waiting for last night" in wc.inner_text(), wc.inner_text() if wc.count() else "missing")
    page.evaluate("S.data.cardio.health.push({ date: '2030-01-08', hrv: 60, hrvType: 'sdnn' }); invalidate(); render()"); wait(page, 200)
    check("HRV in, sleep not yet: card shows HRV and 'Sleep waiting'", "HRV" in page.locator(".card.rec").inner_text() and "waiting" in page.locator(".card.rec").inner_text(), page.locator(".card.rec").inner_text())
    page.evaluate("S.data.cardio.health = S.data.cardio.health.filter((x) => x.date !== '2030-01-08'); invalidate(); render(); window.scrollTo(0, 0)"); wait(page, 200)
    page.evaluate("""() => { const el = document.querySelector('.head'); const x = 200, y0 = 140;
      const ev = (type, y) => { const e = new Event(type, { bubbles: true, cancelable: true }); const pt = [{ identifier: 1, target: el, clientX: x, clientY: y }];
        Object.defineProperty(e, 'touches', { value: type === 'touchend' ? [] : pt }); Object.defineProperty(e, 'changedTouches', { value: pt }); return e; };
      el.dispatchEvent(ev('touchstart', y0)); for (let i = 1; i <= 8; i++) el.dispatchEvent(ev('touchmove', y0 + i * 30)); el.dispatchEvent(ev('touchend', y0 + 240)); }""")
    wait(page, 150)
    check("pull down on Today starts a fetch", page.evaluate("S.fetching") is True and "Fetching" in page.locator(".card.rec").inner_text())
    wait(page, 1500)
    check("after the fetch the card fills in from the data files", page.locator(".card.rec.wait").count() == 0 and page.locator(".card.rec").count() == 1 and page.evaluate("S.fetching") is False)
    # type last night's HRV from the Zepp app
    check("'Add last night's HRV from Zepp' button under today's card", page.locator(".hrvadd").count() == 1)
    page.locator(".hrvadd").tap(); wait(page, 400)
    check("HRV sheet starts at a sensible value", page.locator("#hrvIn").input_value() == "60")
    page.locator('[data-a="hrvStep"][data-d="5"]').tap(); page.locator('[data-a="hrvStep"][data-d="-1"]').tap(); wait(page, 100)
    check("± buttons change the value", page.locator("#hrvIn").input_value() == "64", page.locator("#hrvIn").input_value())
    page.locator('[data-a="hrvSave"]').tap(); wait(page, 500)
    card = page.locator(".card.rec").inner_text()
    check("typed HRV shows on the card straight away", "HRV 64" in card.replace("\n", " "), card)
    check("typed HRV is its own measure with its own baseline", page.evaluate("recovery('2030-01-08').hrv") is None and "baseline" in card.lower())
    check("saved to hrv_manual.json (queued for GitHub)", page.evaluate("JSON.parse(localStorage.getItem('tr_devfiles') || '{}').hrv_manual.days['2030-01-08']") == 64)
    check("add button gone once entered", page.locator(".hrvadd").count() == 0)
    page.reload(); page.wait_for_selector(".day"); wait(page, 400)
    check("typed HRV survives a reload", "HRV 64" in page.locator(".card.rec").inner_text().replace("\n", " "))
    page.locator(".card.rec").tap(); wait(page, 400)
    page.locator('#sheet [data-a="hrvSheet"]').tap(); wait(page, 400)
    check("edit from the recovery sheet opens with the saved value", page.locator("#hrvIn").input_value() == "64")
    page.locator('[data-a="hrvClear"]').tap(); wait(page, 400)
    check("remove brings back the imported reading", page.locator(".hrvadd").count() == 1 and "HRV 48" in page.locator(".card.rec").inner_text().replace("\n", " "))
    check("lime labels really are lime", page.evaluate("getComputedStyle(document.querySelector('.label.acc') || document.body).color") in ("rgb(198, 244, 50)",)
          or page.locator(".label.acc").count() == 0)
    check("no sideways scrolling on Today", page.evaluate("document.scrollingElement.scrollWidth <= innerWidth"))
    card = page.locator(".card.cardio").first.inner_text()
    check("cardio card from the schedule's free text", "90 min endurance" in card and "BIKE" in card and "10:30" in card, card)
    check("cardio no longer repeated as 'Also:'", "Also:" not in page.locator(".hero").inner_text())
    cards = page.locator(".card.cardio")
    first = cards.nth(0).inner_text()
    check("planned ride ticked off from Strava", "DONE" in first and "92 min · 46.2 km · 178 W · HR 132" in first, first)
    check("unplanned activity shows as EXTRA; strength from Strava is left out", cards.count() == 2 and "EXTRA" in cards.nth(1).inner_text() and "Evening walk" in cards.nth(1).inner_text(),
          [cards.nth(i).inner_text() for i in range(cards.count())])
    pick_day(page, "2030-01-10")
    card = page.locator(".card.cardio").inner_text()
    check("structured cardio: sport, time, minutes, optional, detail", all(x in card for x in ("RUN", "07:00", "30 MIN", "OPTIONAL", "Easy run", "Zone 2")), card)
    check("not done yet: no DONE tag", "DONE" not in card)
    check("non-cardio notes stay in the note", "Also: Physio 12:00" in page.locator(".hero").inner_text())
    check("week strip labels a cardio-only day by its sport", page.locator('.day[data-d="2030-01-07"] .lb').inner_text() == "Ride")
    pick_day(page, "2030-01-08")
    check("day off: no duty line (the schedule note already says so)", page.locator(".loc.duty").count() == 0)
    pick_day(page, "2030-01-10")
    check("future day: no recovery card", page.locator(".card.rec").count() == 0)
    check("header follows the selected day", page.locator(".head h1").inner_text() == "Thursday" and "10 Jan" in page.locator(".head .sub").inner_text())
    check("Today button shows when away from today", page.locator(".todaybtn").count() == 1)
    check("no roster entry: no duty line and no prompt", page.locator(".loc.duty").count() == 0)
    page.locator(".todaybtn").tap(); wait(page)
    check("Today button jumps back", page.locator(".head h1").inner_text() == "Today" and page.locator(".todaybtn").count() == 0)
    box = page.locator(".hero").bounding_box()
    def swipe(x1, x2):
        y = box["y"] + 20
        page.evaluate("""([x1, x2, y]) => { const el = document.querySelector('.hero');
          const ev = (type, x) => { const e = new Event(type, { bubbles: true, cancelable: true }); const pt = [{ identifier: 1, target: el, clientX: x, clientY: y }];
            Object.defineProperty(e, 'touches', { value: type === 'touchend' ? [] : pt }); Object.defineProperty(e, 'changedTouches', { value: pt }); return e; };
          el.dispatchEvent(ev('touchstart', x1));
          for (let i = 1; i <= 6; i++) el.dispatchEvent(ev('touchmove', x1 + (x2 - x1) * i / 6));
          el.dispatchEvent(ev('touchend', x2)); }""", [x1, x2, y])
        wait(page, 450)
    swipe(300, 80)
    check("swipe left: next day", page.locator(".head h1").inner_text() == "Tomorrow", page.locator(".head h1").inner_text())
    swipe(80, 300); swipe(80, 300)
    check("swipe right twice: yesterday", page.locator(".head h1").inner_text() == "Yesterday", page.locator(".head h1").inner_text())
    check("week strip follows the swiped day", page.locator(".day.on").get_attribute("data-d") == "2030-01-07")
    page.locator(".todaybtn").tap(); wait(page, 500)
    pick_day(page, "2030-01-08")
    shot(page, "today")


def t_workout(page):
    page.locator('[data-a="start"]').tap(); wait(page, 500)
    n = page.evaluate("P().sessions.find((s) => s.id === 's1').blocks.reduce((k, b) => k + b.items.length, 0)")
    check("workout screen lists every exercise", page.locator(".excard").count() == n, (page.locator(".excard").count(), n))
    check("supersets are grouped", page.locator(".exglabel").count() == 2, page.locator(".exglabel").count())
    check("first set editor open on the first exercise", page.locator(".excard.cur h2").inner_text() == "Kettlebell swing")
    for _ in range(3):
        page.locator(".excard.cur [data-a='logSet']").tap(); wait(page, 250)
    check("after the last swing set the editor moves to the leg press", page.locator(".excard.cur h2").inner_text() == "Leg press")
    page.locator(".excard.cur [data-a='logSet']").tap(); wait(page, 250)
    check("superset alternates to the partner exercise", page.locator(".excard.cur h2").inner_text() == "Pallof press")
    check("sets logged counter", "4 of" in page.locator(".session").inner_text())
    check("rest timer shows", page.locator("#rest.on").count() == 1)
    shot(page, "workout")
    big = page.locator(".finishbtn")
    check("large Finish button at the end of the workout", big.count() == 1 and "Finish workout" in big.inner_text() and "4 of" in big.inner_text())
    check("…below the last exercise", page.evaluate("document.querySelector('.finishbtn').getBoundingClientRect().top > [...document.querySelectorAll('.excard')].pop().getBoundingClientRect().bottom"))
    big.scroll_into_view_if_needed(); big.tap(); wait(page, 400)
    check("it opens the finish sheet", "Finish session" in page.locator("#sheet.on").inner_text())
    page.locator('[data-a="rpe"][data-n="7"]').tap(); wait(page, 150)
    page.locator('[data-a="saveSession"]').tap(); wait(page, 500)
    check("saved workout appears on Today", "Lower + pull" in page.locator(".last").inner_text())
    # move a workout: 10 Jan (S2) → 12 Jan (nothing planned), then swap 12 Jan with 8 Jan
    pick_day(page, "2030-01-10")
    page.locator('[data-a="moveSheet"]').tap(); wait(page, 400)
    check("Move to another day opens a day list", page.locator('#sheet.on [data-a="moveTo"]').count() >= 10)
    page.locator('#sheet [data-a="moveTo"][data-d="2030-01-12"]').tap(); wait(page, 500)
    check("moved: the workout is on the new day", page.locator(".head h1").inner_text() == "Saturday" and page.locator(".hero h2").inner_text() == "Upper + hips")
    check("…marked 'Moved from Thu 10 Jan'", "Moved from Thu 10 Jan" in page.locator(".hero").inner_text())
    pick_day(page, "2030-01-10")
    check("…and the old day is free, saying where it went", page.locator(".hero h2").inner_text() == "No lifting planned" and "Moved to Sat 12 Jan" in page.locator(".hero").inner_text())
    sched = page.evaluate("JSON.parse(localStorage.getItem('tr_devfiles') || '{}').schedule.days")
    check("saved as a small change to schedule.json (other fields kept)", sched["2030-01-12"]["sid"] == "s2" and sched["2030-01-10"]["sid"] is None and sched["2030-01-10"].get("other") == "Physio 12:00", sched.get("2030-01-10"))
    pick_day(page, "2030-01-12")
    page.locator('[data-a="moveSheet"]').tap(); wait(page, 400)
    check("a day with a workout says it will swap", "swaps with it" in page.locator('#sheet [data-a="moveTo"][data-d="2030-01-11"]').inner_text())
    page.locator('#sheet [data-a="moveTo"][data-d="2030-01-11"]').tap(); wait(page, 500)
    m11 = page.evaluate("dayPlan(parseD('2030-01-11')).sid"); m12 = page.evaluate("dayPlan(parseD('2030-01-12')).sid")
    check("moving onto a day with a workout swaps the two", m11 == "s2" and m12 == "snack", (m11, m12))
    check("patch merges with other queued edits and applies on a fresh copy", page.evaluate("applyPatch({ updated: 'x', days: { a: { sid: 's1', note: 'n', cardio: [1] } } }, { a: { sid: null, moved: 'm' }, b: { sid: 's2' } })") == {"updated": "x", "days": {"a": {"sid": None, "note": "n", "cardio": [1], "moved": "m"}, "b": {"sid": "s2"}}})
    page.evaluate("localStorage.removeItem('tr_devfiles'); S.data.schedule = null"); page.reload(); page.wait_for_selector(".day"); wait(page, 400)
    page.evaluate("A.go({v:'progress'})"); wait(page, 400)
    check("Progress counts the session", page.locator(".tile b").first.inner_text() == "1")
    check("Progress rows use their own style (not .lift)", page.locator("#app .lift").count() == 0)
    fit = page.locator(".card:has(.legend)")
    check("Fitness: weekly hours by sport", fit.count() == 1 and fit.locator("svg.chart rect").count() >= 12, fit.locator("svg.chart rect").count() if fit.count() else 0)
    rows = page.locator(".fitrow")
    check("Fitness: bike watts per heartbeat with a trend", "W" in rows.nth(0).inner_text() and "%" in rows.nth(0).inner_text(), rows.nth(0).inner_text())
    check("Fitness: run metres per heartbeat and last pace", "m" in rows.nth(1).inner_text() and "/km" in rows.nth(1).inner_text(), rows.nth(1).inner_text())
    ff = page.locator(".fitrow:has-text('Fitness & fatigue')")
    check("Fitness: fitness/fatigue/form from intervals.icu", ff.count() == 1 and "form" in ff.inner_text() and ff.locator("polyline").count() == 2, ff.inner_text() if ff.count() else "missing")
    check("Fitness: intervals.icu estimated FTP beside COROS FTP", "eFTP 252" in fit.inner_text())
    def nav_swipe(x1, x2):
        page.evaluate("""([x1, x2]) => { const el = document.querySelector('#nav'); const y = el.getBoundingClientRect().top + 20;
          const ev = (type, x) => { const e = new Event(type, { bubbles: true, cancelable: true }); const pt = [{ identifier: 1, target: el, clientX: x, clientY: y }];
            Object.defineProperty(e, 'touches', { value: type === 'touchend' ? [] : pt }); Object.defineProperty(e, 'changedTouches', { value: pt }); return e; };
          el.dispatchEvent(ev('touchstart', x1)); for (let i = 1; i <= 5; i++) el.dispatchEvent(ev('touchmove', x1 + (x2 - x1) * i / 5)); el.dispatchEvent(ev('touchend', x2)); }""", [x1, x2])
        wait(page, 400)
    nav_swipe(300, 80)
    check("swipe left on the bottom bar: Progress → Plan", page.evaluate("S.view") == "plan")
    check("Plan screen shows the goal", "Sample race" in page.locator("#app").inner_text())
    nav_swipe(80, 300); nav_swipe(80, 300)
    check("swipe right on the bottom bar: back to Today", page.evaluate("S.view") == "today")
    check("bar swipe doesn't change the day", page.locator(".head h1").inner_text() == "Today")
    page.evaluate("A.go({v:'progress'})"); wait(page, 300)
    check("Fitness: 30-day recovery strip", page.locator(".fitrow:has-text('Recovery') svg rect").count() >= 20)
    check("Fitness: sleep, resting HR and HRV trends", all(page.locator(f".fitrow:has-text('{x}')").count() == 1 for x in ("Sleep", "Resting heart rate", "HRV")))
    check("same-day weight: the one logged in the app wins over Zepp", "79.5 kg" in page.locator(".card:has-text('Body')").first.inner_text())
    check("Zepp weight used when the app has none that day", page.evaluate("(() => { const k = S.data.body; S.data.body = { entries: [] }; invalidate(); const v = bodyKg(); S.data.body = k; invalidate(); return v; })()") == 78.9)
    check("Fitness: COROS VO2max/FTP with history lines", "VO2max" in fit.inner_text() and fit.locator(".coros svg").count() >= 2)
    shot(page, "progress-fitness")
    page.evaluate("A.go({v:'today'})"); wait(page)


def t_calendar(page):
    page.locator('[data-a="calMode"]').tap(); wait(page)
    check("month grid has 5 or 6 weeks", page.locator(".mday").count() in (35, 42), page.locator(".mday").count())
    check("month heading", "January 2030" in page.locator(".weekhead span").first.inner_text())
    pick_day(page, "2030-01-10")
    check("tapping a day shows its plan", page.locator(".hero h2").inner_text() == "Upper + hips")
    page.locator('[data-a="calMode"]').tap(); wait(page)
    check("back to the week strip on the picked day's week", page.locator(".day.on").get_attribute("data-d") == "2030-01-10")
    page.locator('[data-a="calMode"]').tap(); wait(page)


def t_roster(page):
    m = month(page)
    expect = {
        "2030-01-09": ("S2", True),     # home standby -> next session in the rotation (S1 was just logged)
        "2030-01-11": ("Snack", True),  # early report
        "2030-01-12": ("", False),      # normal report: no rule
        "2030-01-13": ("Hotel", True),  # layover
        "2030-01-14": ("Rest", True),   # overnight duty
        "2030-01-15": ("Rest", True),   # day after an overnight
        "2030-01-17": ("", False),      # 10:20 report: no rule
    }
    for k, (lb, auto) in expect.items():
        got = m.get(k, {})
        check(f"auto plan {k[-2:]} Jan = {lb or 'none'}", got.get("lb") == lb and got.get("auto") == auto, got)
    check("schedule wins over the roster (10 Jan stays PLANNED)", m["2030-01-10"]["lb"] == "S2" and not m["2030-01-10"]["auto"])
    check("duty markers", (m["2030-01-09"]["dt"], m["2030-01-11"]["dt"], m["2030-01-13"]["dt"], m["2030-01-16"]["dt"]) == ("SBH", "FLY", "ORD", "SBA"),
          [m[k]["dt"] for k in ("2030-01-09", "2030-01-11", "2030-01-13", "2030-01-16")])
    pick_day(page, "2030-01-11")
    duty = page.locator(".loc.duty").inner_text()
    check("duty line: report, leave-by, sectors, off", all(s in duty for s in ("report 05:45", "Leave by 03:45", "2 sectors", "off 12:30")), duty)
    check("auto day tagged AUTO", page.locator(".hero .tag").first.inner_text().startswith("AUTO"))
    pick_day(page, "2030-01-17")
    check("route shows on the duty line", "ORD-DEN" in page.locator(".loc.duty").inner_text())
    shot(page, "month")
    pick_day(page, "2030-01-18")
    d18 = page.locator(".loc.duty").inner_text()
    check("layover flying home: wake-up and pickup from the airport's pickup time", "Wake-up 14:15 · pickup 15:15" in d18 and "Leave by" not in d18, d18)
    pick_day(page, "2030-01-21")
    check("layover at an airport without a pickup time says so", "pickup time for DEN not set" in page.locator(".loc.duty").inner_text(), page.locator(".loc.duty").inner_text())
    pick_day(page, "2030-01-17")
    check("duty line is information only (no button, no sheet)", page.evaluate("document.querySelector('.loc.duty').tagName") == "DIV"
          and page.locator(".loc.duty [data-a]").count() == 0)
    check("no 'Duty changed' anywhere", "Duty changed" not in page.content())
    m = month(page)
    check("layover day with an overnight flight home: hotel session wins", m["2030-01-18"]["lb"] == "Hotel" and m["2030-01-18"]["auto"], m.get("2030-01-18"))
    check("…and the day after the overnight is rest", m["2030-01-19"]["lb"] == "Rest" and m["2030-01-19"]["auto"], m.get("2030-01-19"))


def t_helpers(browser, p, url):
    # US layover: a date-only string must not slip to the previous day (it used to be read as UTC midnight)
    ctx, page = open_app(browser, p, url, 8, hour=15, tz="America/New_York")
    check("dates don't slip a day west of UTC", page.evaluate("shortDate('2030-01-08')") == "8 Jan", page.evaluate("shortDate('2030-01-08')"))
    check("sleep never shows ':60' minutes", page.evaluate("hrs(7.999)") == "8 h 00", page.evaluate("hrs(7.999)"))
    check("comma decimals are read (74,5)", page.evaluate("num('74,5')") == 74.5)
    # a background sync must not wipe what you're typing in Settings
    page.evaluate("A.go({v:'settings'})"); page.wait_for_timeout(300)
    page.locator("#cOwner").fill("typed-but-not-saved"); page.locator("#cOwner").focus()
    page.evaluate("bgRender()"); page.wait_for_timeout(200)
    check("background refresh waits while you're typing", page.locator("#cOwner").input_value() == "typed-but-not-saved")
    ctx.close()


def t_layover_gym(browser, p, url):
    ctx, page = open_app(browser, p, url, 13)
    pill = page.locator(".herepill").inner_text()
    check("layover day: location switches to the ORD hotel", "Sample hotel ORD" in pill and "layover" in pill, pill)
    check("layover day: Hotel session suggested", page.locator(".hero h2").inner_text() == "Hotel – no gym")
    check("layover day: workout card uses the hotel's equipment", "Sample hotel ORD" in page.locator(".loc:not(.duty)").inner_text())
    page.locator('[data-a="start"]').tap(); wait(page, 400)
    check("workout started at the hotel", page.evaluate("S.active.gymId") == "ord-hotel")
    # wrong place? change the workout's gym: unstarted exercises follow, and swaps are remembered there
    page.locator('[data-a="sessGym"]').tap(); wait(page, 400)
    check("tap the gym name in the workout to change it", page.locator('#sheet.on [data-a="sessGymSet"]').count() >= 2)
    page.locator('#sheet [data-a="sessGymSet"][data-g="home"]').tap(); wait(page, 400)
    check("workout now at Home gym, exercises re-picked for its kit", page.evaluate("S.active.gymId") == "home" and page.evaluate("S.active.items.some((it) => it.ex === 'db_row')") is True)
    page.evaluate("A.swapSheet({ i: '1' })"); wait(page, 400)
    check("swap sheet remembers for the workout's gym", "Remember this swap for Home gym" in page.locator("#sheet.on").inner_text())
    page.evaluate("closeSheet()")
    page.evaluate("S.active = null; save('active'); A.go({v:'today'})"); wait(page)
    page.locator(".herepill").tap(); wait(page)
    page.locator('[data-a="setGym"][data-g="home"]').tap(); wait(page, 400)
    pill = page.locator(".herepill").inner_text()
    check("choosing a place yourself wins for the day", "Home gym" in pill and "layover" not in pill, pill)
    shot(page, "layover")
    ctx.close()
    ctx, page = open_app(browser, p, url, 12)
    pick_day(page, "2030-01-13")
    check("future layover day previews the hotel gym", "Sample hotel ORD" in page.locator(".loc:not(.duty)").inner_text())
    check("…while today's location is unchanged", "Home gym" in page.locator(".herepill").inner_text())
    pick_day(page, "2030-01-11")
    page.evaluate("document.querySelector('[data-a=\"genQuick\"][data-keep]').scrollIntoView({block:'center'})"); wait(page, 200)
    y0 = page.evaluate("scrollY")
    page.locator('[data-a="genQuick"][data-keep]').tap(); wait(page, 400)
    check("shuffle keeps your scroll position", y0 > 100 and abs(page.evaluate("scrollY") - y0) < 5, (y0, page.evaluate("scrollY")))
    ctx.close()


def t_dumbbells(page):
    out = page.evaluate("""() => {
      const g = gym('ord-hotel'), item = P().sessions.find((s) => s.id === 'hotel').blocks[0].items[1]; // A2: one-arm DB row, then push-up
      S.logs['zz.json'] = { id: 'zz', start: new Date(Date.now() - 86400000).toISOString(), end: new Date().toISOString(), minutes: 30, sid: 'hotel', name: 't', gymName: 't',
        sets: [{ ex: 'db_row', slot: 'A2', n: 1, kg: 30, reps: 10 }], volume: 300 };
      invalidate();
      const r = resolve('hotel', item, g);
      const capped = prefill({ sets: 3, lo: 8, hi: 10 }, 'db_press', Object.assign({}, g, { equip: ['dumbbells'] }));
      S.logs['zy.json'] = { ...S.logs['zz.json'], id: 'zy', sets: [{ ex: 'db_press', slot: 'B1', n: 1, kg: 26, reps: 8 }] }; invalidate();
      const cap2 = prefill({ sets: 3, lo: 8, hi: 10 }, 'db_press', g);
      delete S.logs['zz.json']; delete S.logs['zy.json']; invalidate();
      return { ex: r.ex, why: r.why, kgs: cap2.sets.map((s) => s.kg), tip: cap2.tip && cap2.tip.kind, first: capped.tip && capped.tip.kind };
    }""")
    check("over the hotel's heaviest dumbbell: slot moves on", out["ex"] == "pushup" and "only go to 20" in out["why"], out)
    check("…or the weight is capped with a tip", max(out["kgs"]) == 20 and out["tip"] == "cap", out)
    check("no history: nothing capped", out["first"] == "first", out)
    # kg/lb switch in the gym editor
    page.evaluate("A.go({v:'gyms'})"); wait(page)
    page.locator('[data-a="editGym"][data-g="ord-hotel"]').tap(); wait(page, 400)
    check("dumbbell field shows 20 kg", page.locator("#gMax").input_value() == "20")
    page.locator('[data-a="gymUnit"][data-u="lb"]').tap(); wait(page, 200)
    lb = page.locator("#gMax").input_value()
    page.locator('[data-a="gymUnit"][data-u="kg"]').tap(); wait(page, 200)
    check("kg → lb → kg without drift", lb == "44" and page.locator("#gMax").input_value() == "20", lb)
    check("a limit entered as 50 lb earlier (22.68 kg) opens in lb; 20 kg stays kg", page.evaluate("[dbUnit({ maxDB: 22.68 }), dbUnit({ maxDB: 20 }), dbUnit({ maxDB: 22.5 }), dbUnit({ maxDB: 22.68, dbUnit: 'kg' }), dbUnit({})]") == ["lb", "kg", "kg", "kg", "kg"])
    # the unit belongs to the gym: choosing lb here must not change the rest of the app
    page.locator('[data-a="gymUnit"][data-u="lb"]').tap(); wait(page, 200)
    check("choosing lb in the gym editor leaves the app-wide unit alone", page.evaluate("U()") == "kg")
    page.locator("#gMax").fill("50"); page.locator('[data-a="saveGym"]').tap(); wait(page, 400)
    g = page.evaluate("(() => { const g = gym('ord-hotel'); return { maxDB: g.maxDB, dbUnit: g.dbUnit }; })()")
    check("saved per gym: 50 lb stored as kg with the gym's unit", g["dbUnit"] == "lb" and abs(g["maxDB"] - 22.68) < 0.01, g)
    page.locator('[data-a="editGym"][data-g="ord-hotel"]').tap(); wait(page, 400)
    check("reopening shows that gym in lb", page.locator("#gMax").input_value() == "50" and page.locator('[data-a="gymUnit"].on').inner_text() == "lb")
    page.evaluate("closeSheet()"); wait(page, 200)
    page.locator('[data-a="editGym"][data-g="home"]').tap(); wait(page, 400)
    check("other gyms stay in kg", page.locator('[data-a="gymUnit"].on').inner_text() == "kg")
    check("hotels start in lb, home gyms and kg-entered limits in kg", page.evaluate("[dbUnit({ group: 'hotel' }), dbUnit({ group: 'home' }), dbUnit({ group: 'hotel', maxDB: 20 }), dbUnit({ group: 'hotel', maxDB: 22.68 })]") == ["lb", "kg", "kg", "lb"])
    page.evaluate("closeSheet(); A.go({v:'progress'})"); wait(page, 300)
    check("Progress still in kg", page.locator('.head [data-a="unit"].on').inner_text() == "kg" and "kg" in page.locator(".card:has-text('Body')").first.inner_text())
    page.evaluate("closeSheet(); A.go({v:'today'})"); wait(page)


def t_workouts(page):
    """view a programme session, create a random workout from equipment, edit, plan and delete it"""
    page.evaluate("closeSheet(); S.selDay = null; S.pick = null; A.go({v:'today'})"); wait(page)
    page.evaluate("A.go({v:'choose'})"); wait(page)
    page.locator('.pickcard[data-s="s3"]').tap(); wait(page)
    check("S3 opens with its exercises", page.locator(".wrow").count() > 3)
    shot(page, "w1-view")
    page.evaluate("A.back(); S.draft = null; A.newWorkout()"); wait(page)
    page.locator('[data-a="draftGym"][data-g=""]').tap(); wait(page)
    page.locator('[data-a="draftRandom"]').tap(); wait(page)
    ok = page.evaluate("S.draft.items.length > 0 && S.draft.items.every(i => hasEquip(EX(i.ex), {equip: []}))")
    check("bodyweight-only random workout needs no equipment", ok)
    page.locator("#wName").fill("Test circuit")
    page.locator('[data-a="draftSets"][data-i="0"][data-d="1"]').tap(); wait(page)
    check("sets stepper works and name is kept", page.evaluate("S.draft.items[0].sets") == 4 and page.locator("#wName").input_value() == "Test circuit")
    page.locator('[data-a="draftAddSheet"]').tap(); wait(page, 500)
    page.locator("#addSearch").fill("Sled push")
    page.locator('[data-a="draftAddCustom"]').tap(); wait(page, 500)
    shot(page, "w2-build")
    n = page.evaluate("S.draft.items.length")
    page.locator('[data-a="draftSave"]').tap(); wait(page)
    check("saved workout opens with every exercise", page.locator(".wrow").count() == n and "Test circuit" in page.locator(".shead").inner_text())
    sid = page.evaluate("S.viewSid")
    page.locator('[data-a="planSheet"]').tap(); wait(page, 500)
    page.locator('[data-a="planTo"][data-d="2030-01-10"]').tap(); wait(page)
    check("added to a day", page.locator(".hero h2").inner_text().startswith("Test circuit"))
    shot(page, "w3-today")
    page.locator('.btn-wrap [data-a="start"]').tap(); wait(page, 500)
    check("own workout starts", page.evaluate("S.active && S.active.name") == "Test circuit")
    page.evaluate("S.active = null; save('active'); S.view = 'today'; render()"); wait(page)
    page.evaluate(f"A.view({{s:'{sid}'}})"); wait(page)
    page.locator('[data-a="deleteWorkout"]').tap(); wait(page)
    page.locator('[data-a="deleteWorkout"]').tap(); wait(page)
    check("deleted workout leaves the list", page.evaluate("myWorkouts().length") == 0)
    check("a day that used it still opens", page.evaluate(f"!!session('{sid}')"))
    page.evaluate("A.go({v:'choose'})"); wait(page)
    shot(page, "w4-choose")


def main():
    srv, url = serve()
    with sync_playwright() as p:
        browser = p.webkit.launch()
        ctx, page = open_app(browser, p, url, 8)
        for t in (t_basics, t_workout, t_calendar, t_roster, t_dumbbells, t_workouts):
            try:
                t(page)
            except Exception as e:  # keep going so one failure doesn't hide the rest
                check(f"{t.__name__} ran to the end", False, repr(e)[:300])
        ctx.close()
        try:
            t_helpers(browser, p, url)
        except Exception as e:
            check("t_helpers ran to the end", False, repr(e)[:300])
        try:
            t_layover_gym(browser, p, url)
        except Exception as e:
            check("t_layover_gym ran to the end", False, repr(e)[:300])
        browser.close()
    srv.shutdown()
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok or detail == "" else f"  -> {str(detail)[:300]}"))
    print("page errors:", errors or "none")
    fails = sum(1 for _, ok, _ in results if not ok)
    print(f"{len(results) - fails}/{len(results)} passed")
    return 1 if fails or errors else 0


if __name__ == "__main__":
    sys.exit(main())
