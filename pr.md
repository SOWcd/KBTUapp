# Map: distinguish versions and clarify the campus screen

Owner asked: "I don't like the menu, it is a bit unclear there that these are different versions of one and the same map" (Dec 29)

Label: `hold`. Do not merge or deploy. The owner must review the new pictures first.

The map menu now presents three versions of one campus as preview rows, with one checked choice. Dark map and Free rooms are separate switches. Telegram keeps the existing anchored glass menu and spring; the web app keeps its expanding glass shelf. Both use the same content component, existing first-floor overview images, and ru/kk/en copy.

The screen has larger floor controls below the native/web header, clearer live labels, a restrained DIT label, and no redundant KBTU App caption. The native header takes the map's ground colour and restores the app colour on exit. #1513's default-map and route behaviour is unchanged.

| Weak spot | Change / remaining work |
| --- | --- |
| 1. Five equal tiles mix settings and versions | Three preview radio rows under Map versions; a separate Display group has two ink switches. Current version has a check and selected fill. Archive status is explicit. |
| 2. Floor uses about half the phone height | Recenter the whole floor between the controls and search. Left: the near-square floor already fills the phone width; a materially taller view would crop wings or change the opening/gesture contract. |
| 3. Few, faint numbers; tiny facilities | Stronger room-number ink and weight, less collision padding, readable entrance labels at overview. Left: narrow rooms still obey fit thresholds. Toilets/stair symbols are baked into tiles and need new tiles. |
| 4. Low separation and tiny place names | Stronger live place-name ink; outdoor landmarks get a readable size floor and wrapping. Room/corridor/ground fill separation still needs revised tiles; none generated here. |
| 5. DIT dominates | Staff-zone type capped at 12 px with much less tracking; no geometry or room-access change. |
| 6. Caption repeats the menu | Removed on our floors 1–5. Uni-Q, archive and basement attribution remain. |
| 7. Native strip differs from map ground | Paint native surfaces with the same ground after the opening and on the map theme switch; restore on unmount. Actual Telegram verification remains pending. |
| 8. Controls cover place names | Floors and local menu share a measured row; rest/search/route framing clears that row, and the opening view reserves the search dock. Deliberately panning/zooming content beneath floating chrome remains possible; short fullscreen cases need picture review. |

Updated `map-versions.spec.ts`, `snap.spec.ts`, `cut-snap.spec.ts`, `desktop.spec.ts`, and the shared `map-moves.ts` motion helper for the new roles and layout. No new dependency, tiles, data, routes or gesture handlers.

Validation: source/diff review and inspection of existing snapshots only. No tests, type checks, builds, browser runs or snapshot generation ran on this machine. Svelte MCP/autofixer is unavailable. No GitHub access was used.

Runner: commit the worktree (`report.md` is ignored by repository policy; use `git add -f report.md` if including the handoff report), push `map-look`, open this PR with `hold`, run `gh workflow run snapshots.yml --ref map-look`, inspect its pictures, and commit only intended map baseline changes before the final CI run. The exact snapshot inventory and review matrix are in `report.md`. Do not merge after CI until owner approval.

Blockers: Git staging fails because the parent worktree index is read-only, so this job could not create a commit. `ssh claude-kbtu 'admin mapflaws'` failed before connecting (SSH configuration permissions); no mark IDs were retrieved or cleared. Rerun the read-only inventory in the runner. Only clear verified IDs with `admin mapflaws-done <id>` together with a later approved production check, never during this held job.
