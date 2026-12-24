# Forum, menus and translations review

Reviewed against GitHub `main` at `94f3995b`. “Fixed” means implemented in the branch and reviewed from source. CI and the visual checks are still pending.

## Forum publishing

| Finding | Verdict and disposition |
| --- | --- |
| Publish 1 · AI capacity and failed checks | **Real, partly fixed.** Screening and explanations share four slots per worker, screening uses provider health and requests a short verdict, and a failed or skipped check reaches Admin. A provider outage can still leave a post live pending human review by design. No per-account posting or edit cap was added because Forum explicitly permits immediate, unpaced publishing, and account-dependent behavior is under separate review. The proposed provider-specific failure sequence was not verified. |
| Publish 2 · Restart during a check | **Real, fixed for review.** A pending marker is written with every published text or changed edit. After 60 seconds an unfinished check reaches Admin, including after a restart. This uses human review as the fallback and avoids replaying a request with different provider permissions. |
| Publish 3 · Poll options in Admin | **Real, fixed.** The options were in the queue data and missing from both Inbox and Forum cards. Both now show them. |
| Publish 4 · Ban and queued submissions | **Mixed, partly fixed.** Unsent signed posts from banned authors no longer displace entries in Admin Forum. Bans deliberately leave posts in place, and anonymous send eligibility deliberately avoids an author-dependent signal. Left anonymous eligibility, queued signed backlog after unban, and ban-specific edit policy to the existing Forum and `anon-oracles` work. |
| Publish 5 · Undo an AI hide confirmation | **Real, fixed for new decisions.** The confirmation records the prior harm reason and Undo reopens that review with the item still hidden. Older confirmations did not store the prior reason. |
| Publish 6 · Reply restoration and unknown sends | **Real, partly fixed.** A restored AI-hidden reply detaches its old Telegram messages. Late deletion callbacks cannot overwrite the replacement. Hidden sends with no receipt now show a lost-send note. Telegram still supplies no message ID for manual cleanup, and a retried, partly deleted album hidden for reasons other than AI can still look eligible for an in-place Undo. |
| Publish 7 · Caption size and refused edits | **Real, fixed.** Photo captions count UTF-16 units, like comment captions. A terminal text or caption edit refusal sends the post to the moderator's refused-send queue instead of marking it synced. |
| Publish 8 · Photo post report abuse | **Real, fixed for photo posts.** Closed reporters cannot file Forum post reports. Auto-hide requires two long-verified eligible reporters and leaves the Telegram messages intact for a minute. The existing report card is identified as hidden in Inbox. Photo replies have their own report rule. |
| Publish 9 · Telegram receives edits after take-down | **Real, fixed before dispatch.** The bot selects only live edits and checks the current state before each Telegram update. An update already handed to Telegram can still finish. |
| Publish 10 · Banned or posing Telegram comment edits | **Real, fixed.** Removed edits withdraw the mirrored comment, attached photo and count. The banned case still takes the existing Telegram ban path. Author visibility and posing rules are unchanged. |
| Publish 11 · Inbox mismatches | **Real, partly fixed.** Replies waiting for a decision are queued while their parent is live. Replies hidden by reports now reach Inbox and the shield count. A report dismissal can still be followed by separate AI review. Displaying that note on the report card before combining the decisions belongs with the report-window work. Live reply notes still share the existing 50-card queue. |
| Publish 12 · Publishing state and stale appeal | **Real, fixed.** Own unsent cards refresh through the existing live poll. Recent private explanations get a short refresh window. Restoring a post opens the next take-down to a fresh appeal, preserving the rolling daily count. Upgrade cleanup can identify stale appeals on live posts or posts with a provably newer edit. Same-second legacy cases can remain ambiguous. |

## Menus, glass and accessibility

| Finding | Verdict and disposition |
| --- | --- |
| Menu 1 · Desktop fullscreen overlap | **Real, partly fixed.** The capsule and desktop controls use shared insets, with a second row below Telegram's controls in narrow windows. The map's independently centered floor rail remains for the map job. |
| Menu 2 · Dark scrims in light theme | **Real, fixed.** The photo viewer, ticket and unlock use their own dark tokens, including solid-glass fallback. |
| Menu 3 · App menu clipping | **Real, fixed.** Five tiles wrap, labels can wrap, and the panel scrolls inside the visible viewport when space is short. |
| Menu 4 · QR and result screens clip above the scroll origin | **Real, fixed.** Event QR, award QR and check-in result use safe flex centering. |
| Menu 5 · Desktop search results under the side rail | **Real, fixed.** Global results use the same centered column as the surrounding tabs on desktop. |
| Menu 6 · Play banner eligibility and timing | **Mixed, partly fixed.** The chunk no longer loads for ordinary browsers, the installed Android app, demo accounts or unsigned viewers. A direct Afisha action and a sheet closed before the chunk mounts can still defer the banner. Its placement deliberately waits until it can appear without moving visible cards. |
| Menu 7 · Large text in desktop chrome and menu tiles | **Real, fixed in shared chrome.** Pill and search field heights grow with text. The shelf and pull-down tiles can wrap, and the rail gives enlarged labels more room. |
| Menu 8 · Large ticket text and map keypad | **Real, partly fixed.** The checked-in stamp and ticket controls have room to wrap and grow. The map keypad remains for the map job. |
| Menu 9 · Design system controls at double font size | **Real, fixed in the shared controls.** Buttons, badges and search bars size to their text. The Today hero can exceed its height ceiling when its content needs the room. |
| Menu 10 · Map floor targets and Basement | **Real, left.** The top rail formula yields 19.3 px per button at 320 px. RouteUI explicitly lists Basement even when the selected map has no such floor. |
| Menu 11 · Search keyboard and mobile tab dock | **Real, fixed.** Search results and the active tab scroll area get keyboard clearance. The mobile dock steps away while the top search is open. |
| Menu 12 · Reduced motion | **Real, partly fixed.** The guest map button skips its bounce, and the QR and unlock overlays skip their script-driven flights. Map floor and camera animations remain for the map job. Global motion token durations are unchanged because these surfaces can use the existing reduced-motion guard. |

Map marks fixed or cleared: **none**. The required read-only `admin mapflaws` SSH command was blocked by SSH configuration and hostname resolution. There was no production check or mark change.

## Kazakh and English wording

| Finding | Verdict and disposition |
| --- | --- |
| Text 1 · `mc.codeHelp` | **Real, fixed in KK.** The instruction says to save the code and keep it private, using the same informal address. |
| Text 2 · `cast.ivBooked` | **Real, fixed in KK.** Reminders are the previous evening and an hour before. The sender schedules the evening reminder at 19:00 Almaty time if that time is still ahead. |
| Text 3 · `fcr.st.missing` | **Real, fixed in KK and EN.** The comment was deleted and the reply was not sent. |
| Text 4 · `op.top` | **Real, fixed in KK and EN.** Ten distinct guests is a minimum. |
| Text 5 · `forumb.emptyText` | **Real, fixed in the KK dictionary.** Uses the app's informal imperative. |
| Text 6 · Five `fc.poll*` strings | **Real, fixed in KK.** Uses informal address, makes the character limit per option, and preserves the voting and result rules. EN now also states that the vote was accepted. |
| Text 7 · `mc.taken` | **Real, fixed in KK.** Uses the informal imperative. |
| Text 8 · `mc.syncOnce` | **Real, fixed in KK.** Uses informal address and retains the one-time token and file instructions. |
| Text 9 · `studio.forwardHint` | **Real, fixed in KK.** Uses the informal imperative. |
| Text 10 · `oc.allNote` | **Real, fixed in KK and EN.** Separates who the command calls from who can use it. |
| Text 11 · `adm.presQrNote` | **Real, fixed in KK and EN.** Whoever scans with their camera becomes president. The code is single-use within seven days. |
| Text 12 · `nc.lead` | **Real, fixed in KK.** Names KBTU App so the existing rebranding rule works in all three languages. |

Russian wording changes: **none**. Bot and push wording changes: **none**.

## Verification and delivery

- Code and text changes are separate. The text branch includes a regression test for rebranding. The code branch includes regression tests for moderation fallback, Inbox Undo, reply restoration, report eligibility, captions, refused edits, renewed appeals, desktop geometry and the short mobile menu.
- The second-agent review covered defensive correctness, author privacy, account erasure and the QR and ticket changes. Schema generation used an isolated stub for the missing roster import, with a guard that would abort if the empty-schema generator tried to evaluate a roster name.
- No local tests, type checks or builds ran. The Svelte MCP was unavailable in the session. The branch pushes, PRs, CI and snapshot inspection are blocked by connectivity and the write-approval policy. No production changes were made.
