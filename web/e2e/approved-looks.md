# Looks the owner approved

A PR that changes or deletes a file listed here (or a row of this list) fails CI (`web/tools/looks.sh`) unless its
description has a line `Owner asked: <his words> (Dec 23)`: his words for this change, with their date. An edited
description counts after the failed `looks` job is re-run. Adding pictures and rows is free. One path or glob a row.

| Path | Brought by | His words |
|---|---|---|
| `web/e2e/snapshots/web-menu-snap-*.png` | #938, back in #1224 | Dec 23: "I had the new context menu brought back, and now some other update wiped it again." |
| `web/e2e/snapshots/map-menu-snap-*.png` | #1038, #1098 | Dec 17: the map's menu looks worse than the home one; make it the same glass menu. |
| `web/e2e/snapshots/map-web-menu-snap-*.png` | #1098 | the same |
| `web/e2e/snapshots/map-web-uniq-*.png` | #1098 | Dec 17: bring back the switch between map versions (Uni-Q and the 2023 plan). |
| `web/src/screens/map/mapDoor.ts` | #1088, polished in #1103 | Dec 17, the map's opening ring: "I want you to bring this animation back, and to polish it." |
| `web/e2e/map-ring.spec.ts` | #1088, #1103 | the same: the check that the ring opens and closes the map |
| `web/e2e/snapshots/afisha-circles-*.png` | #934, #943 | Dec 10: "I want the organisations' circles up there"; no day header and no next-class row. |
| `web/e2e/snapshots/profile-end-snap-*.png` | #942 | Dec 10: no "Build my CV"; the "Made together" line back at the bottom. |
| `web/e2e/snapshots/forum-snap-*.png` | #935, #1013 | Dec 10: the simplest feed, the other "looks like filters"; Dec 11: keep the thread look. |
| `web/e2e/snapshots/clubs-snap-*.png` | #603, #1012 | Nov 28: the recruiting badge cards on top are good, keep them; Dec 11: one filter button, no chips. |
| `web/src/ui/drop.ts` | #1250 | Dec 23, the assistant's opening, version 3 of three: "the third is the most beautiful, I liked it most, because it looks the most professional". |
| `web/src/ui/turn.ts` | #992, #1024 | Dec 12: the badge's flip is OK. |
