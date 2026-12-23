# Train – workout tracker (project notes for Claude)

A personal strength-training tracker that runs as an iPhone home-screen web app (PWA), hosted on GitHub Pages
at `https://process-falcons.github.io/train/`. Plain HTML/CSS/JS, no build step, no framework.

## Rules
- **Never add Claude attribution to commits** (no `Co-Authored-By: Claude…`, no `Claude-Session:` links). The owner asked for this.
- **No personal data in this repository.** It is public. Names, locations, rosters, health notes and training data belong in the private data repo.
- Every change that ships: bump `APP_VERSION` in `app.js`, `VERSION` in `sw.js`, and the `?v=` on `app.js`/`styles.css` in `index.html` (all the same number). Settings shows the version, so the owner can confirm the phone updated.
- Commit to `main` and push **only after the owner has seen the change and said to push** (in dev mode or the iOS Simulator). GitHub Pages publishes in 1–3 minutes.
- Keep the look: near-black background, one lime accent (`--accent #C6F432`), amber for power/warnings, Inter + Space Grotesk, big touch targets (≥44 px), steppers instead of typing where possible.

## Working alongside other chats
Several Claude chats touch these repos: the coaching chat edits `train-data`, and other chats sometimes change this app. To stay out of each other's way:
1. **Pull before starting** (`git pull`) so you build on the latest `main`.
2. **Pull again just before pushing** (`git pull --rebase`). If someone else changed the same lines, keep both changes – never overwrite theirs, never force-push.
3. **Version numbers:** take the next number after whatever is now on `main` (they changed while you worked? bump again).
4. **Run the tests** (`python3 tests/run.py`) after the final pull, and push only if they pass. Add or update tests for what you changed.
5. **No attribution** in commits (see Rules), and commit as the repo's usual author `Train <train@users.noreply.github.com>`.

## Files
| File | Purpose |
|---|---|
| `index.html` | Shell, iOS meta tags, service-worker registration (reloads once when a new worker takes over) |
| `app.js` | Everything: state, GitHub sync, views, actions |
| `styles.css` | All styles; colour tokens on `:root` |
| `sw.js` | Offline support. Versioned files (`?v=`, icons, manifest) cache-first – a release changes their URL; the page itself network-first with a 2.5 s limit, cache fallback. Fonts cache-first. Never caches api.github.com |
| `manifest.webmanifest`, `icons/` | Home-screen app metadata and icons |
| `tests/run.py`, `tests/fixtures/` | Automated tests and the made-up data they run on (public: never put real data here) |

## How app.js is organised
- **State `S`**: `cfg` (GitHub owner/repo/token, rest seconds, sound, unit kg/lb), `data` (the data-repo JSON files), `logs`, `queue` (unsynced writes), `active` (in-progress session), view state. Persisted to `localStorage` with the `tr_` prefix.
- **Sync**: `GH` wraps the GitHub contents API. `pushQueue()` uploads queued logs/files, then `pullAll()` refreshes. Local queued file changes win over pulled copies until uploaded. Offline: everything queues and syncs on `online`/app open.
- **Programme helpers**: `EX(id)` exercise lookup (ids starting `custom:` are user-typed), `resolve()` picks the first exercise in a slot whose equipment the current gym has (or the gym's remembered swap), `session(sid)` also returns generated sessions (`gen-*`, daily `snack`).
- **Metrics**: `stats()` (cached until `invalidate()`): per-exercise history, PR scores. `score()`/`e1rm()` use Epley; body-weight lifts add body weight (or 75 kg if none logged).
- **Units**: everything is stored in kg. `W(kg)` converts for display, `toKg(v)` converts input, `stepU()` gives kg or lb stepper increments.
- **Roster**: `rosterDay(d)` reads `roster.json`; `autoPlan(d)` suggests a session for days `schedule.json` leaves empty, from `plan.json` → `rosterRules` (defaults in `RULES_DEFAULT`); `dayPlan(d)` = schedule entry, else the suggestion (`auto: true`, shown as AUTO). `dutyRow()` is the Today duty line, shown for working days only: leave-by (report − `leaveMinutes`) from home, or on a layover day flying home wake-up and pickup (`pickup()`: departure − `rosterRules.pickupBeforeDeparture[airport]`, wake-up − `wakeBeforePickup`). The app never writes `roster.json`: it is built from the AIMS eCrew and Wingman events in the Work Roster Google calendar by `train-data/tools/roster_import.py` on GitHub Actions (see that repo's README).
- **Where you are**: `gym()` = the gym in use: on a LAYOVER day the hotel whose `airport` matches the roster's `nightstop`, unless the owner picked a place that day (`tr_hereSet`); otherwise `gyms.current`. `dayGym(d)` previews another day's gym. A gym's `maxDB` (heaviest dumbbell, always stored in kg; `dbUnit` 'kg'|'lb' is only how that gym's editor shows it – separate from the app-wide `cfg.unit`; unset, hotels show lb and home gyms kg) makes `resolve()` skip dumbbell options whose last top weight is higher, and `prefill()` caps weights at it.
- **Cardio**: `cardioFor()` reads the day's planned cardio; `matchCardio()` pairs it with that day's activities from `cardio.json` (`acts()`, same sport) so cards show DONE with time/power/HR, and unplanned activities show as EXTRA (strength activities are ignored – strength is logged in the app). `vFitness()` on Progress: weekly hours by sport (12 weeks), bike watts per heartbeat and run metres per heartbeat (last 4 weeks vs the 4 before), fitness/fatigue/form (CTL/ATL from `cardio.load`), and COROS VO2max/FTP/threshold with `history` sparklines.
- **Recovery**: `healthDays()` = `cardio.health` (sleep, sleepScore, rhr, hrv, hrvType, weight per day, from intervals.icu) with HRV typed in from the Zepp app (`hrv_manual.json`, written by the app's HRV sheet `vHrvSheet`/`hrvWrite`) on top as `hrvType: "zepp"`; baselines never mix HRV types. `recovery(k)` scores 0–100: HRV vs a 30-day log-normal baseline (½), resting HR vs baseline (¼), sleep score or hours (¼); a component needs 5 earlier days; green ≥ 67, amber 34–66, red ≤ 33. `recoveryCard()` on Today (today and past days), 30-day strip on Progress. `weights()` merges Zepp weights with `body.json` (the app wins on the same day).
- **Fresh data**: `freshData()` asks GitHub to run `train-data`'s `cardio.yml` now (`workflow_dispatch`; the phone's key needs **Actions: Read and write**), waits for the run, then syncs. It runs by itself when the app opens or comes back (04:00–15:00, today's sleep or HRV missing, at most every 20 min) and on pull-down on Today (`pullRefresh`) or tapping the waiting card (`A.refresh`). Dev mode just re-reads the local files. GitHub's own schedule is unreliable (runs can be hours late), so this is how the morning card fills in. `waitingCard()` shows while today has no health data; a partial day shows what's there.
- **Today navigation**: `daySwipe` (swipe left/right on Today = next/previous day, `A.shiftDay`), header shows the selected day (`dayTitle`), `todayBtn()`/`A.goToday` when away from today. Swipe handlers swallow the click that follows a swipe using `performance.now()` (not `Date.now()`, which tests freeze).
- **Views**: `vToday` (location button, week strip or month grid with duty markers, planned/AUTO session, duty line, chooser button), `vSession` (logging, supersets/circuits, skip, swap, rest timer), `vChoose` (programme cards + quick 10-min generator by location), `vProgress`, `vPlan`, `vGyms`, `vSettings`. Sheets (`SHEETS`): swap, finish, lift detail, log detail, body weight, gym editor, recovery details, HRV entry, move workout, workout gym.
- **Shared helpers** (use these rather than writing markup again): `ghApi(path)` for every GitHub call (`GH.get/put` build on it); `memo(key, fn)` caches derived data until `invalidate()` (health days + index `healthOn(k)`, `recovery(k)`, weights, logs by day); `ring(size, r, stroke, frac, col)` for gauges; `sheetHead(sub, title)` for sheet headers (`renderSheet` adds the drag handle itself); `unitSeg(action)`; `saveGyms()`; `goStep(i, r, editing)`; `shortDate`/`toDate` (a `YYYY-MM-DD` string is that local day), `hrs`/`hm2` (no ":60"), `num()` (accepts comma decimals); `swallowClick()` for the click that follows a swipe; `bgRender()` for background updates (waits while you type, mid-workout or in Settings). Views and sheets are lookup tables (`VIEWS`, `SHEETS`).
- **Moving workouts**: Today's "Move to another day" (`vMoveSheet`/`moveWorkout`) changes `schedule.json` days' `sid` (and adds `moved`); a target day with a workout swaps with it. It's queued as a `patch` (`{ kind: 'patch', name, days }`, merged by `applyPatch`) that pushQueue replays on the latest copy of the file, so edits the coaching chat made meanwhile survive. Prefer patches over whole-file writes for files other chats also edit.
- **Own workouts**: `workouts.json` in the data repo (`{ updated, workouts: [{ id: 'my-…', name, items: [{ ex, sets, lo, hi }], deleted? }] }`), written only by the app (`saveWorkouts`). `mySession()` turns one into a normal session. Delete only flags, so planned days and logs still resolve. `vWorkout` shows any session; `vBuild` creates/edits one, with `randomItems()` from ticked equipment.
- **Workout gym**: the session header's gym name (`sessGym` → `sessionGym(id)`) moves an in-progress workout to another gym; exercises not yet started are re-picked for its equipment, and swaps are remembered for that gym.
- **Events**: one delegated click handler; elements carry `data-a="<action>"` and the action lives in object `A`.
- **iOS notes**: the page scrolls on `body`; `nudgeViewport()` does a 1 px scroll on open/return because iOS home-screen apps can start with the viewport one status bar short (lifts the bottom tab bar). Don't make `body` non-scrolling or move the tab bar with `100lvh` tricks; both were tried and looked wrong on the device.

## Data repository (private): `process-falcons/train-data`
`programme.json` (exercises with `type`, `equip` alternatives, `pattern`, `inc`; sessions with blocks/slots), `gyms.json`,
`schedule.json` (date → planned session `sid`, `note`, optional `cardio` items, free-text `other`; `cardioFor()` reads `cardio` or pulls the cardio out of `other` for the Today cardio cards), `plan.json` (phases, races, optional `rosterRules`), `roster.json` (date → duty FLY/LAYOVER/OFF/STBH/STBA, report, off, sectors, nightstop, overnight; generated – never hand-edit), `coros.json` (snapshot written by the coaching chat, optional `history` for trends), `cardio.json` (activities and daily fitness/fatigue from intervals.icu, which COROS syncs to; generated by `train-data/tools/intervals_import.py` – never hand-edit),
`body.json`, `logs/*.json` (one file per workout, written by the app). See that repo's README for formats.
The coaching side (training plans, COROS, calendar) is handled in a separate Claude chat that also edits the data repo – always pull before editing it.

## Testing
- **Automated:** `python3 tests/run.py` (add `--shots` for screenshots in `tests/shots/`). It starts its own server, opens `/?dev=fixtures` in WebKit with an iPhone profile, fixes the clock to 8 Jan 2030 and checks Today, workouts, calendar, roster rules, layover gyms, dumbbell limits, recovery/HRV, moving workouts and more. There is no per-test filter: tests are the `t_*` functions called from `main()`. One-time setup: `pip install playwright && python3 -m playwright install webkit`.
- **By hand:** serve the parent folder of both repos and open `/train/?dev=1`. Dev mode reads `../train-data/*.json` (or `tests/fixtures/` with `?dev=fixtures`), skips GitHub and the service worker, and keeps file edits (roster, gyms…) in this browser only (`tr_devfiles`; Settings → Clear this phone resets them).
- Playwright covers layout and logic. Real home-screen behaviour (status bar, safe areas, viewport) needs the iOS Simulator (Xcode on the owner's Mac) or the phone itself.
