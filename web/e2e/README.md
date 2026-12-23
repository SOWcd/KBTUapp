# E2E

The built app (`web/dist`) on real servers (`server/tools/qa.py`, a fresh seeded database per test), opened as qa.py's
made-up people the way Telegram opens a Mini App. `fixtures.ts` is the harness; every screen a test looks at is checked
for console errors, failed requests, sideways scroll and text out of its buttons.

Each Playwright worker owns a temporary seed-image cache (`qa.py --media-cache`): the same 22 album photos, eight
Gallery photos and nine club logos are encoded once, then copied into each test's separate media folder. Databases,
servers, clocks, sessions and browser contexts are still fresh per test. The worker deletes its cache on teardown;
never reuse it across runs or share it between workers. Uploaded pictures and `--covers` still use the real encoder.

## Run

```bash
cd server && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt   # once
cd web && npm run build
npx playwright test --project=chromium-375-dark        # the flows, one browser (all 8 projects: no --project)
npm run e2e:snap                                       # the screen snapshots (needs Docker)
```

## Sheet opening measurements

`sheet-open.perf.ts` uses qa.py's Ali, a held paid seat and a fresh browser context for each open. Build the revision
being measured, then run `QA_PYTHON=../server/.venv/bin/python xvfb-run -a npx playwright test -c sheet-open.config.ts`
from `web/`. Keep this same probe/config when measuring the base revision; set `BASELINE=1` for that run so the
new regression assertions do not reject the old behavior. Save each run's `e2e/results/sheet-open.json` separately.

`map-open.perf.ts` times the campus map the same way (the click to its first frame, its opening over, MapLibre
idle): add `map-open` to that command; `sheet-open` runs the sheets alone.

Five samples per sheet, Android/iPhone profile, 375/320 px and dark/light theme run sequentially in a visible tab,
with motion enabled and 4x CPU throttle. Both profiles use Chromium: the iPhone profile is device emulation, not
WebKit or a physical iPhone. Each report attaches the tap-to-first-frame number, first/settled height, chunk and
API requests, image counts, main-thread layout/decode/script time, the Chrome timeline and a settled screenshot.
Compare the five samples' median and p75 on the same machine; production's histogram buckets are separate evidence.

## Screen snapshots

`snap.spec.ts` takes the key screens at 375x812 in both themes (projects `snap-dark`, `snap-light`): the Afisha, an
event (with no cover, over a dark and a near-white poster, cancelled, and its end over the island; its three looks, `?look=`, as pictures only in `results/ux`), a club's sheet (its footer in place before its page lands; one on its own badge; applying to its round and the sent application), Clubs (its top, its list, its end, and with clubs of my own), the Forum (also at 320 px, and its writing window), Profile (with the badge, its cards, its end, and a guest's), someone else's profile (a stranger with its ⋯ menu, a friend, and at 320 px), the anthem sheet, the creator's AI accounts (qa.py `--owner`), the
assistant's welcome, the campus map (its search and its menu open too), a club's Studio, the Afisha once more at 320x568, the Games picker, Alias's and Mafia's setups and Spy's states (from a made-up
room, its clock stopped). The clock is fixed
(Wednesday 25 Nov 2026, 10:00 in Almaty: `qa.py --now` and Playwright's clock), motion is reduced, and a picture may
differ from its baseline in `snapshots/` by 300 pixels at most. Each screen is also checked for anything running past
the screen's sides.

Pixels depend on the machine (fonts, the GPU), so the browser always comes from Playwright's own Linux image:
`e2e/linux.sh` starts it in Docker and the tests reach it over a socket, the same way locally and in CI. Without it
(`npx playwright test --project=snap-dark`) the layout checks run but no picture is compared.

**Accept an intended change** (rewrite the baselines, then commit `web/e2e/snapshots/`):

```bash
cd web && npm run build && npm run e2e:snap -- --update-snapshots
```

Without Docker (a low-memory laptop): `gh workflow run snapshots.yml --ref <branch>` retakes them all in CI;
`gh run download <run> -n snapshots -D web/e2e/snapshots` brings them back to commit.

Review-only UX pictures are written under ignored `web/e2e/results/ux` when `PW_WS` is set; they are never compared
or committed. The snapshots workflow uploads them separately as `ux`, before the wide-screen run clears results.
Download them with `gh run download <run> -n ux -D web/e2e/results/ux`. The `snapshots` artifact keeps the baselines.

Look at the new pictures before committing them. A new screen: a `test` in `snap.spec.ts` that calls `shot()`.

## Real posters

The snapshots' posters are drawn; real ones (bright, busy, text-heavy) are what break the Afisha's hero.
`tools/real-posters.mjs` seeds one event per picture in a folder (`qa.py --covers DIR`, stored as an upload is) and
takes, per poster at 375 px in both themes, the Afisha's first screen with the hero on it and its Event sheet. Nothing
is compared or committed: never commit the posters or the shots.

```bash
cd web && npm run build && node tools/real-posters.mjs --covers <dir>   # PNGs in e2e/results/real-posters
```

CI (`.github/workflows/real-posters.yml`, on a PR that touches `web/src/`, or `gh workflow run real-posters.yml --ref <branch>`)
fetches the posters listed in the repo secret `REAL_POSTERS` (a secret: a variable would be printed in the log) from
production's `/media/`. A designer downloads the
shots with `gh run download <id> -n real-posters` (kept 3 days). When the posters can't be fetched it notes
"real posters unreachable" and passes; it is never a required check.

## Accessibility

`a11y.spec.ts` runs axe-core on the Afisha, Clubs, Forum and Me tabs and the event, ticket and person sheets, in the
same `snap-*` projects (375 px, both themes, the fixed clock), with the app in English. Serious and critical
violations only; a new one fails the test. What the app had when the check came in is listed in `a11y-allow.txt`, one
line per element (`<theme> <screen> <rule> <element>`). Fixed one? Strike its line: the test names lines that no
longer occur in its annotations (`a11y fixed: ...`). Never add a line for something new.

```bash
npx playwright test e2e/a11y.spec.ts --project=snap-dark --project=snap-light   # no Docker needed
```

## CI

`standalone-*` projects run `standalone-launch.spec.ts` in Chromium with an iPhone user agent at 375 and 320 px,
both themes, with motion enabled. Fresh entrance and signed-in launches must fill the configured viewport on every
handoff frame: root, page surface, splash background, bottom hit targets and document scroll are checked. The fixture
holds `innerHeight` 140 px short past the keyboard height settlement, then restores it. Signed-in tests use qa.py's
demo cookie; a transient upward fault also verifies the anonymous counter. The standalone APIs and safe-area tokens
are fixtures: desktop browsers have no SpringBoard or real notch and cannot detect an OS window smaller than the
physical screen. These checks still require a fresh Home Screen install on an iPhone; the on-device 1.2-second root
counter in `admin stats-layout` compares against another fixed box and cannot detect that OS-level gap either.

`.github/workflows/ci.yml`, job `e2e`, on PRs selected by its `changes` job and every push to main: the flows in
Chromium 375 dark in three shards, snapshots and a11y in six shards (both themes), the four `standalone-*` projects,
and Telegram Desktop, `/kit` and `/join` alongside Telegram on Android (`android` project,
`android.spec.ts`: Telegram's Android launch at 360x800 on a 4x slower CPU; the tab bar under Telegram's insets, the
LOW phone's light look, a 100-post News's tap-to-frame and main-thread numbers in the job summary), all through `linux.sh`. When it fails, the run's artifact `e2e-<n>` has
`results/` (for a snapshot: `*-expected.png`, `*-actual.png`, `*-diff.png`; a trace per failed test) and the HTML
report.
Snapshot shards also upload review-only pictures as `ux-<n>` on success or failure, when any were produced.
