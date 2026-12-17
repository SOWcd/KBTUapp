"""Pilot setup by hand: the owner creates clubs and presidents himself (CONTEXT, priority 6). From server/:

  .venv/bin/python -m kbtu.admin mc whitelist                        private nick,code CSV on stdout for server sync
  .venv/bin/python -m kbtu.admin users                                  who opened the app
  .venv/bin/python -m kbtu.admin orgs                                   clubs and their teams
  .venv/bin/python -m kbtu.admin rename <slug> "<name>"                 an org's name as is (its slug and lanyard stay)
  .venv/bin/python -m kbtu.admin org-logo <slug> <https://t.me/channel> the channel's avatar as the org's logo, audited
  .venv/bin/python -m kbtu.admin logos-trim [--apply]                   every club logo's baked-in dark frame cut off, as an upload
                                now does (media.trim_frame); without --apply only which ones would change
  .venv/bin/python -m kbtu.admin org <slug> "<name>" <short> <emoji> [--official] [--school]   a school is official, never closes
  .venv/bin/python -m kbtu.admin office <slug> <short> <emoji> "<ru>" "<kk>" "<en>" <https://t.me/channel>   a KBTU service
                                (kind office): official, its name in the three languages as typed, its public channel the
                                main chat with the mirror on; who goes to its events never shows to other students
                                (org_flags.guests_private). Its found events stay drafts until auto-publish
  .venv/bin/python -m kbtu.admin ako <slug>                     the org takes applications (logic/ako.py): its programs from
                                i18n/ako.json added or updated; its head and up run them in Studio
  .venv/bin/python -m kbtu.admin ako-review <slug> <@username | telegram id> [off]   reads the org's packages, read-only
                                (Academic Programs); a role alone never does: the documents hold health data
  .venv/bin/python -m kbtu.admin ako-preview <@username | telegram id>   the applicants' interview reminders (bot, ru/kk/en
                                by the person's language) with sample data, to that person: the owner's yes before AKO_REMIND=1
  .venv/bin/python -m kbtu.admin auto-publish <slug> on | off   an org's events found in its channel published at once
                                (logic/autoev.py: a clear future date and time, a few a day; the rest drafts), audited
  .venv/bin/python -m kbtu.admin org-award <id | slug | "exact name"> <year> "<title>"   a KBTU Awards nomination it won,
                                on its card (the ceremony's English name); org-award-del with the same words removes it
  .venv/bin/python -m kbtu.admin org-role <role id> "<ru>" ["<kk>"]     a club role's title corrected: those languages count as typed
                                by hand, so the AI translator never overwrites them; English, level and rights stay; not Vice or Head
  .venv/bin/python -m kbtu.admin role <@username | telegram id> <slug> <member | head | vice | president | none>
  .venv/bin/python -m kbtu.admin links <slug> [https://… …]                 the club's socials (none = clear), up to 6
  .venv/bin/python -m kbtu.admin feeds                                  the clubs' socials in the Feed, counts only: YouTube and
                                Instagram links (each is the feed's source by itself, read hourly/half-hourly), read, found,
                                posts made; Telegram channels the mirror reads or not; TikTok links (none read)
  .venv/bin/python -m kbtu.admin founder <@username | telegram id> [--yes]  the Creator status (one person; card number 00000)
  .venv/bin/python -m kbtu.admin honor [--yes] <user id | @username> [reason]     give the contribution medal (reason visible on the profile)
  .venv/bin/python -m kbtu.admin honor-off [--yes] <user id | @username>          take it back; --yes confirms without stdin
  .venv/bin/python -m kbtu.admin look-grant <@username | telegram id> <look | all-dota>   an archived lanyard
                                (badges.ARCHIVE) theirs to wear, as the creator's; look-revoke with the same words takes it back
  .venv/bin/python -m kbtu.admin mark <@username | telegram id> <idea | none>  the idea author's blue seal (one person)
  .venv/bin/python -m kbtu.admin unlink <@username | telegram id> [--yes]  the KBTU account off this Telegram (a changed student ID,
                                                                         someone else's sign-in): the next sign-in links afresh
  .venv/bin/python -m kbtu.admin move <@from | telegram id> <@to | telegram id> [--merge-credits] [--yes]  a student signed in from a wrong Telegram:
                                the whole account (card, friends, clubs, tickets) moves to their real one, which must have
                                opened the app and hold nothing yet; check with the student that both are theirs first
  .venv/bin/python -m kbtu.admin staff <@username | telegram id> <first> <last> [<unit>] [--yes]
                                staff, not students (DMP, KBTU's IT testing the app): verified by hand,
                                they act as students but take no card number and aren't counted in stats; `unlink` takes it back
  .venv/bin/python -m kbtu.admin staff <@username | telegram id> [--yes]
                                one already signed in as a student turns staff: its card number is retired (a gap: moving
                                the later cards down would hand out a deleted account's burnt number)
  .venv/bin/python -m kbtu.admin staff-ok <@username | telegram id>       KBTU staff without a student ID (DMP): their own
                                Microsoft sign-in, then the policy, makes the staff row with the directory's names (no ID asked;
                                not if Microsoft calls them a student). staff-ok list | staff-ok revoke <@username | telegram id>
                                (revoke also takes back a row it made; `unlink` and deleting the account clear it too)
  .venv/bin/python -m kbtu.admin dmp add <@username | telegram id> [...]   DMP's staff, before they open the app: unverified,
                                they get a one-time "Hi, DMP" leading to Microsoft, and sign in as staff-ok does (a username
                                binds to the Telegram that first opens the app with it: check `dmp list`; ids are safer).
                                dmp list | dmp del <@username | telegram id> [...] (del, staff-ok revoke, unlink: its sign-in goes too)
  .venv/bin/python -m kbtu.admin confirm <@username | telegram id>        a typed-in student checked by hand (e.g. their
                                student card): marked confirmed (the number and First 500 come at sign-in already)
  .venv/bin/python -m kbtu.admin student <@username | telegram id> <student id> <first> <last> <course>
                                a student with no KBTU Microsoft account, checked by hand (their student card): the only
                                way in besides Microsoft
  .venv/bin/python -m kbtu.admin fix <@username | telegram id> <sid | last | first | middle | last-lat | first-lat | middle-lat> "<value>"
                                support: the student ID or a name changed (no once, no year rule, no name tolerance;
                                the old value to the audit log); "" clears the middle name
  .venv/bin/python -m kbtu.admin fix <@username | telegram id> reset   My data's one-time corrections allowed again
  .venv/bin/python -m kbtu.admin docs-qa                                the assistant's documents (DOCS_DB) get the students' Q&A
                                set from the repo (kbtu/kbtu-qa), replacing its earlier rows; the other documents stay
  .venv/bin/python -m kbtu.admin stats                                  usage in numbers (counts only), e.g. for a pitch
  .venv/bin/python -m kbtu.admin errors [--days N]                      server error counts by route and innermost app frame (default 7 days)
  .venv/bin/python -m kbtu.admin stats-usage [days]                     anonymous usage (default 7 days, today included): screens,
                                sources, errors, open time; the numbers of the Monday message to the creator
  .venv/bin/python -m kbtu.admin stats-week                             the last 7 whole days against the 7 before: what moved
                                most, each funnel's biggest drop, the slowest screens, errors, the newest features' use
  .venv/bin/python -m kbtu.admin stats-layout [days]                    the phones' layout (default 7 days, today included): per
                                platform and Telegram version, safe-area insets, env(), the nav's bottom gap, by px bucket
  .venv/bin/python -m kbtu.admin achstats                               each achievement's counter over the students (counts
                                only): the share reaching every level and the typical values, to set the levels by
  .venv/bin/python -m kbtu.admin roster load <rows.json> <map.json> | --gz <b64 of gzip {"rows", "map"}>   the clubs' rosters from DMP's sheet: rows from
                                tools/roster_convert.py, the map sheet -> slug or {"new": {"name", "short", "emoji"}};
                                a second run adds nothing; those already in the app whose rows they are join at once
  .venv/bin/python -m kbtu.admin grant session <sid> init26   the badge to everyone counted in a check-in session
  .venv/bin/python -m kbtu.admin broadcast <name> <https://t.me/...> [--platform android|ios|desktop|web] [--dry | <@who>]
                                creator only: queue a bot template once per reachable user. --dry counts new recipients;
                                @username or Telegram ID queues it for one person first; --platform: only people who
                                opened the app on that kind of device in the last 90 days (a preview goes regardless)
                                penpal_invite: fixed pen pal button, never-joined eligible students only, all bot
                                switches on (including project pings), once ever, shared daily notice cap and quiet
                                hours. Even a preview follows these rules; --platform and Android mode are refused.
  .venv/bin/python -m kbtu.admin notice <template> --to <file> [--param key=value ...] [--dry | --preview <@who>]   creator only,
                                audited: a template of texts.NOTICES (e.g. senate_note with place and contact) once per
                                listed person the bot can write to (once a day: ref <template>:<date>). The file: @usernames,
                                t.me/ links or Telegram IDs, one per line or comma-separated (or --gz at the end in its place).
                                --dry prints counts only; --preview queues it for one person first; a send prints those
                                not reachable or not found, for a person to write to by hand
  .venv/bin/python -m kbtu.admin broadcast-android <name> [--dry | <@who>]   the template <name> (e.g. android_test) with
                                a button to the deployment's /android.html, only to people seen on Android in the last 90 days
                                who never opened the installed Google Play app; the same rules as broadcast
  .venv/bin/python -m kbtu.admin android-welcome <@who> | on [--dry] | off   the bot's one thanks on the installed Android
                                app's first launch: <@who> a preview; on (after the creator's yes) also thanks whoever
                                opened it before; off stops new ones
  .venv/bin/python -m kbtu.admin forum-digest <@who> | on | off   the Forum's Friday card (counts only): <@who> this week's
                                card to that one person now (the owner's preview); on (after the owner's yes) every Friday
                                at 18:00 to students with something unread; off stops it
  .venv/bin/python -m kbtu.admin team add|del <@username | telegram id>   People of the app's Team (core developers), audited
  .venv/bin/python -m kbtu.admin credit add <telegram id | uid:app user id | gh:login> <idea | find | code> "<ru>" "<kk>" "<en>" [--gh <login>]   "People of the app"
                                (logic/credits.py): a line in OUR words about what they gave (an account isn't needed;
                                gh:login: a pull request's author, listed under the public login; --gh: the same person's
                                login beside a Telegram id, on their named card; a name and face only after the person's own
                                yes: `credit ask`, then the app's sheet; changed in Settings);
                                credit gh <id> <login> puts a login on a line already written;
                                gender-neutral, no name, handle, link or identifying detail: it is shown under "Student";
                                credit ship <id> [YYYY-MM-DD] lists it (today), credit list, credit del <id> [--yes];
                                `move ... --merge-credits` puts the target Telegram's lines under the moved account for good:
                                moving back does not undo it (re-add the lines by hand);
                                credit ask [--dry]: the bot's "shall we name you?" once per person (and consent text) with a
                                shipped line and no answer; prints how many were queued; a no is never asked again
  .venv/bin/python -m kbtu.admin donation add <telegram id> <amount KZT> [YYYY-MM-DD] [--again]   a Kaspi transfer the
                                creator checked by hand (outside the app): a confirmed donation, the sponsor medal follows;
                                the same amount on the same day again only with --again. Shown on the Sponsors list (name and
                                total) unless the donor hid it on the Support page. A donor who also uploaded this transfer's
                                receipt in the app would be counted twice: check `donation list` first.
                                donation list: id, user id (internal), amount, source, date, public (no names, no
                                Telegram ids); donation remove <id> [--yes]: a manual row typed wrong goes, the medal follows
  .venv/bin/python -m kbtu.admin came <@username | telegram id> <event id>   a guest the organizers let in by hand whose list
                                row the retention sweep already erased: a checked-in ticket (manual), audited as came_by_hand
  .venv/bin/python -m kbtu.admin seat <@username | telegram id> <event id>   a student seated on an event by hand, a paid
                                one too, with no receipt (the organizer vouches for the money); audited as seat_by_hand
  .venv/bin/python -m kbtu.admin guest-names <event id> --gz <b64>   the door's list by name (student_id,name,adult,username)
  .venv/bin/python -m kbtu.admin unseat <@username | telegram id> <event id>   a seat taken off by hand (an organizer's swap)
  .venv/bin/python -m kbtu.admin form new <slug> --gz <base64 gzip json>   a public form at /f/<slug>, open to anyone with no
                                account (logic/forms.py has the spec's shape); answers are anonymous. form close <slug> stops it,
                                form answers <slug> prints them as CSV (a column per question), form list counts them.
                                Spec research: true and about: "one line" makes an app-only student survey in Forum research.
                                Research answers are signed by default, with an anonymous option; CSV includes user_id/name.
  .venv/bin/python -m kbtu.admin guests <event id> < list.csv   the creator enables imported tickets and age checks.
                                CSV: student_id,adult,username,full_name (optional header, adult 1, 0 or blank).
                                The surname must match. A Telegram username is used only without a valid student ID.
                                The first import for an open event closes prior app sign-ups outside the list. Counts only.
  .venv/bin/python -m kbtu.admin guests came <event id> < list.csv   an ended event: the same CSV, of those who came;
                                each row counts as checked in at the start; students not in the app yet are not kept
                                (the sweep clears an ended event's list 24 h after its end).
  .venv/bin/python -m kbtu.admin guests claim <event id>   link pending tickets to matching student accounts.
                                After the event ends, only guests checked in at the door qualify. Counts only.
  .venv/bin/python -m kbtu.admin event-new <org slug or id> < event.json   publish a free guest-list event quietly.
                                (guests and event-new also take `--gz <base64 gzip>` at the end instead of stdin)
  .venv/bin/python -m kbtu.admin claims-import <org slug> < list.xlsx   an organisation's list (.xlsx with one sheet, or CSV):
                                each row asks its person "is this you?" on their Profile; nothing is saved before their
                                yes, a row waits for good, "not me" deletes it. The first row names the columns, any of:
                                telegram_id, username, phone, student_id, first_name, last_name, school, course (team and
                                instagram are skipped; any other refuses the file). A row needs a Telegram id, or both
                                names with a username, phone or student ID. 2,000 rows a file, 3 files a day per org,
                                audited. `--gz <base64 gzip>` at the end only where stdin can't be passed (the prod gate).
                                Prints the batch, the rows saved and the bad rows' numbers; never who has an account
  .venv/bin/python -m kbtu.admin claims-undo <batch>   a list loaded by mistake: its rows go (what a yes saved stays)
  .venv/bin/python -m kbtu.admin claims-forget < who.txt   a person asked: the lists' unanswered rows with that @username,
                                phone, student ID or Telegram id (on stdin, or --gz: never in the arguments) deleted
  .venv/bin/python -m kbtu.admin reg-until <event id> <ISO time with offset>   close an event's sign-up at that time (an organizer's ask)
  .venv/bin/python -m kbtu.admin event-form <event id> <https url|off>   an event's sign-up form elsewhere (an organizer's ask: a
                                form, tickets sold in a Telegram DM): no ticket in the app, its button opens the link (our own
                                startapp link inside the app); off brings the app's sign-up back. Not a partner's event
  .venv/bin/python -m kbtu.admin play-demo [revoke]   the store reviewers' link to the made-up demo account (PLAY_DEMO on;
                                android/README.md); revoke signs every demo session out (after changing PLAY_DEMO)
  .venv/bin/python -m kbtu.admin play-demo seed <event id>...   a demo ticket with its QR to each coming free event
                                (the owner's own; its door list shows "Demo Reviewer"; nobody messaged); unseed: all back
  .venv/bin/python -m kbtu.admin groups-draw <event id> <teams per group> <advance>   draw an event's group stage (an organizer's ask)
                                JSON: title, description, starts_at and optional ends_at (ISO with offsets), place,
                                optional poster_b64, guest_list: true, age_check: true. Prints the id and link.
  .venv/bin/python -m kbtu.admin round-nudge <round id> [--dry]   a recruitment round's "pick an interview time" nudge (due
                                48 hours after the invite) goes now to the invited without a time; --dry: the count only
  .venv/bin/python -m kbtu.admin mapflaws          the map's open flaws marked in the app (floor, plan units, words)
  .venv/bin/python -m kbtu.admin mapflaws-done <id> [<id> ...]   those flaws are fixed on the plan: their pins go
  .venv/bin/python -m kbtu.admin places            the assistant's campus facts, STALE where never checked or 180+ days
                                ago (edited by hand in campus_places)
  .venv/bin/python -m kbtu.admin ai-health [days]  the AI chain's links over the last 2 (up to 7) days: dead / sick / slow / ok,
                                answers, failures (unusable answers apart), average time, the top failure reasons; names only
  .venv/bin/python -m kbtu.admin checkin expect <sid> <base64 gzip json> [--only [--yes]]  add people to a session's expected list (--only: replace it)
  .venv/bin/python -m kbtu.admin checkin new "<title>" <people.json> [club-slug]   a QR check-in session (checkin.py) with
                                its expected people from tools/checkin_convert.py, run by the club's organizers (who run
                                events there) and the admin; /show is paired from their phone
  .venv/bin/python -m kbtu.admin channel-ask [--send]   the active clubs with no public main channel and whether their
                                President can get the ask (counts, club names); --send asks each by the bot to link it
                                (once per club: a second run reaches only those who started the bot since)
  .venv/bin/python -m kbtu.admin prefill-import --list <name> < list.csv   the freshmen list (Oct 31 2026 initiation)
                                for their sign-up form: a CSV with the header email,student_id,last,first,middle,school,phone,came
                                (came 0/1); each <name> runs once; came=1 of a student signed up already (same ID and name): the badge;
                                prints counts only, never a value
  .venv/bin/python -m kbtu.admin latin-names [--apply]   the Latin names KBTU's directory gives (Microsoft's displayName):
                                its shape in counts only; --apply fills the empty Latin columns of those linked already
  .venv/bin/python -m kbtu.admin prefill-rest --list <name> < list.csv   the same list's rows prefill-import didn't keep:
                                a student confirmed with the row's KBTU mail or ID and its name gets the badge (came) and
                                what their row lacks now; the rest wait in prefill_rest for their student's sign-in (the
                                mail or a valid ID, and the name; never the ID itself); counts only
  .venv/bin/python -m kbtu.admin claim new <code> --until YYYY-MM-DD   a link many open for an award (the volunteers'
                                init26 in their chat): each signed-in student gets it once, at once, until that day ends
                                (Almaty); prints the t.me link. claim close <token>: it stops now
  .venv/bin/python -m kbtu.admin meeting new "<title>" "<YYYY-MM-DD HH:MM>" <minutes> "<place>" "<description>"   a DMP leaders meeting
                                (Heads and up of every club; Almaty time), published as DMP by the creator, which invites them at once; prints its id
  .venv/bin/python -m kbtu.admin meeting call <event id> [--test|--send]   "in an hour" (bot meet_call) to the club boards it invites (never ordinary
                                students), once each, an hour before; --test: to the creator now; no flag: counts
  .venv/bin/python -m kbtu.admin event create <club slug> < event.json | --gz <base64 gzip json>   a club's event made for it, no role given: one JSON object,
                                the editor's own fields (title, place, description, startsAt, endsAt, emoji, color, "seats": a number or null for no limit, required, guestHost,
                                externalUrl, ...) and "cover": "<base64 jpg/png>"; a DRAFT by the creator, never a price (the
                                club sets it in Studio), in the audit log; prints `draft <id>`
  .venv/bin/python -m kbtu.admin event publish <event id>   that draft (any draft) out by the usual rules (followers hear by
                                the weekly rule), in the audit log; prints `published <id>`
  .venv/bin/python -m kbtu.admin event new <club slug> --json <file | -> | --gz <base64 gzip json>   event create and, by
                                default ("status": "published"), published QUIETLY in the same transaction: in Afisha, no
                                bot message to anyone, no channel post. The editor's fields as event create, and: startsAt/
                                endsAt may be ISO times with an offset, "form" the sign-up questions (kept whatever BOARD
                                says: the creator's own decision), "needsPhone", "coverPath" a picture file on this machine,
                                emoji, color and seats (no limit) have defaults; "status": "draft" keeps it a draft.
                                Prints `published <id>` (or `draft <id>`) and the event's t.me link
  .venv/bin/python -m kbtu.admin event edit <event id> --json <file | -> | --gz <base64 gzip json>   a draft's or a published
                                event's given fields changed by the editor's rules (event new's fields: startsAt/endsAt ISO with
                                an offset, "form" the sign-up questions, price/payToName/payPhone, "cover" or "coverPath"), the rest
                                kept; a published one tells those signed up of a new time or place as Studio does. In the audit
                                log (field names only); prints `edited <id>`
  .venv/bin/python -m kbtu.admin event list <club slug>   its events, newest first: id, status, start (Almaty), title
  .venv/bin/python -m kbtu.admin casting from-event <event id> "<YYYY-MM-DD HH:MM>"   its text, cover and place as the club's offline casting, from now to that time (Almaty); tells nobody
  .venv/bin/python -m kbtu.admin fill-categories               clubs with no category get one from the AI (name and description only)
  .venv/bin/python -m kbtu.admin photo-call <event id> [--send]   "add your photos to the album" (bot photo_call) to everyone
                                who came, once each (ref ph2:<event>); a dry run prints how many
  .venv/bin/python -m kbtu.admin vol import <file.xlsx> [--balance "<hours column>"] [--apply --source "<who gave it, when>"]
                                the volunteers ledger's club (VOLUNTEERS): its members and hours sheets (logic/vol.py MEMBERS, HOURS), every
                                column kept as is, people without an account too. Without --apply a dry run: counts, headers,
                                problems by row number (never a value). --balance: that column of the hours sheet (hours) is the
                                starting balance; nothing else is computed. The same file twice adds nothing
  .venv/bin/python -m kbtu.admin vol autolink       the import's records linked to the club's members by their current Telegram username and verified name
  .venv/bin/python -m kbtu.admin vol batches | vol undo <batch>   the imports; one undone (records used since stay)
  .venv/bin/python -m kbtu.admin appeals grant|revoke <@username | telegram id>   SG's queue of appeals (logic/appeals.py):
                                a right of its own, never a club role; at once, in the audit log
  .venv/bin/python -m kbtu.admin appeals list                    who has it
  .venv/bin/python -m kbtu.admin appeals reveal <appeal id>      the author (an anonymous one's too): the creator alone, audited
  .venv/bin/python -m kbtu.admin reveal <forum post id> --reason "<why>"   an anonymous forum post's author (Telegram name and
                                @username): the creator alone, the reason required, audited (the app's "revealed" count); no button in the app.
                                The reason is kept for good: the kind of violation, never a person's name
  .venv/bin/python -m kbtu.admin appeals funnel [days]           the composer's anonymous counters and the months' topics
  .venv/bin/python -m kbtu.admin help grant|revoke|list [<@username | telegram id>]   the help desk (KRI's questions handed to a person; ASK)
  .venv/bin/python -m kbtu.admin chatsync link <club slug> <chat id> main | dept "<department tag>"   a club's Telegram chat
                                mirrored into its members (CHAT_SYNC=1; the bot an admin there): main = the membership, dept =
                                that department (logic/chatsync.py). chatsync list | chatsync unlink <chat id>
  .venv/bin/python -m kbtu.admin chatsync auto                   the main groups linked by themselves, and those in doubt (logic/chatauto.py)
  .venv/bin/python -m kbtu.admin chatsync run <chat id> [--apply]   a sweep by the server's bot (resumes after a restart; a
                                paused link runs again): without --apply a dry run; waits and prints counts only, never names
  .venv/bin/python -m kbtu.admin redelete [--yes]                after restoring a copy: replay erasures and certificate
                                status changes. Before starting the app, put the newest surviving deletions.log and its
                                matching deletions.salt beside the database, even for a snapshot from before the first
                                deletion. The copy's own journal only covers changes present when that copy was taken.

A role counts once the person has signed in with KBTU or is staff (only students act). Role changes go to
the audit log. Prints Telegram names only, never the KBTU profile."""
from __future__ import annotations

import hmac
import json
import re
import shlex
import sqlite3
import sys
import time

from . import config, db, texts
from pathlib import Path

from .logic.account import move
from .logic.account.me_page import PLATFORMS
from .logic.account.signin import staff_row
from .logic import credits, guests
from .logic.core import NO_END, TZ, is_staff, staff_sql
from .logic.evfields import HTTPS
from .logic import ARCHIVE, RANK, STUDENT_ID, ApiError, Viewer, fix_identity, log_action, _slug_free, create_org, replay_deletions, find_user, notify, now, one, rows, set_role

# names and notes are users' words: no control or bidi characters reach the admin's terminal (escape codes, a title,
# text that reads backwards)
_UNSAFE, _print = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]"), print


def print(*a, **k) -> None:  # noqa: A001
    _print(*(_UNSAFE.sub("?", str(x)) for x in a), **k)


EVENT_STDIN = 8 << 20  # event JSON with a base64 picture
CLI_ID = re.compile(r"[0-9]{1,18}")  # ASCII digits that fit in a SQLite INTEGER


def _user(con, who: str):
    try:
        u = find_user(con, who)
    except ApiError as exc:
        sys.exit(exc.message or exc.code)
    if not u:
        sys.exit(f"{who}: not found — they must open the app once")
    return u


def _confirmed_user(con, u: sqlite3.Row) -> sqlite3.Row:
    # A concurrent account move can change which app account a confirmed Telegram ID belongs to.
    return one(con, "SELECT * FROM users WHERE id = ? AND tg_id = ?", u["id"], u["tg_id"]) or sys.exit("account changed; retry the command")


def _confirm(action: str, confirmed: bool) -> None:
    try:
        if not confirmed and input(f"{action}? [y/N] ").strip().lower() != "y":
            sys.exit("cancelled")
    except (EOFError, OSError):
        sys.exit("confirmation required (use --yes)")


def _checkin_people(raw: str | bytes) -> list[dict]:
    people = json.loads(raw)
    if not isinstance(people, list) or any(not isinstance(p, dict) for p in people):
        sys.exit("people: expected a JSON list of objects")
    return people


def _staff_undo(con, uid: int) -> int:
    """The row a staff-ok or DMP's-list sign-in made (a policy version, not 'staff': `staff` typed by hand stays)."""
    return con.execute("DELETE FROM students WHERE user_id = ? AND student_id = ? AND consent_version != 'staff'", (uid, f"staff{uid}")).rowcount


def _broadcast(con, name: str, url: str, target: str | None = None, platform: str | None = None, android: bool = False) -> None:
    """android (broadcast-android): to people seen on Android who haven't opened the installed app (android_app),
    the button to the configured android.html page in each one's language."""
    if name == "penpal_invite":
        cfg = config.load()
        if not cfg.enable_penpal or platform is not None or android or url != f"https://t.me/{cfg.bot_username}?startapp=pp":
            sys.exit("broadcast: penpal_invite needs ENABLE_PENPAL and the configured bot's ?startapp=pp URL, without platform filters")
    if platform is not None and platform not in PLATFORMS:
        sys.exit(f"broadcast: --platform is one of {', '.join(PLATFORMS)}")
    if not android and not re.fullmatch(r"https://t\.me/[^\s\x00-\x1f\x7f-\x9f\\]*", url):
        sys.exit("broadcast: expected an https://t.me/ URL")
    if not all(texts.broadcast_message(lang, name) for lang in texts.BOT):
        sys.exit("broadcast: expected a translated bot template with a button and no required fields")
    from .outbox import CAPTION, picture
    if picture(name) and any(len(texts.broadcast_message(lang, name)[0]) > CAPTION for lang in texts.BOT):
        sys.exit(f"broadcast: a template with a picture is a caption of at most {CAPTION} characters")
    dry = target == "--dry"
    with db.tx(con, write=not dry):
        if not one(con, "SELECT 1 FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0"):
            sys.exit("broadcast: needs the active creator admin")
        only = None
        if target is not None and not dry:
            if re.fullmatch(r"@[A-Za-z0-9_]+", target):
                matches = rows(con, "SELECT id FROM users WHERE lower(tg_username) = lower(?) LIMIT 2", target[1:])
            elif re.fullmatch(r"[0-9]+", target):
                matches = rows(con, "SELECT id FROM users WHERE tg_id = ?", target)
            else:
                sys.exit("broadcast: expected @username or Telegram ID")
            if len(matches) != 1:
                sys.exit("broadcast: no unique preview recipient; use their Telegram ID")
            only = matches[0]["id"]
        if name == "penpal_invite":
            from .logic.penpal import invite_queue
            count = invite_queue(con, only, dry)
            print(f"{'would queue' if dry else 'queued'} {count}")
            return
        # everyone who hasn't turned broadcasts off (Settings, or the broadcast's own button); a preview goes regardless.
        # --platform: only those who opened the app on that kind of device in the last 90 days (user_platforms); a
        # preview goes regardless of it too
        recipients = """FROM users u WHERE u.can_dm = 1 AND u.banned_at IS NULL AND u.tg_id > 0 AND (u.n_broadcasts = 1 OR ? IS NOT NULL)
            AND (? IS NULL OR u.id = ?) AND (? IS NOT NULL OR NOT EXISTS (SELECT 1 FROM bot_outbox b
                WHERE b.user_id = u.id AND b.kind = 'app_broadcast' AND b.ref = ? AND b.error IS NULL))
            AND (? IS NULL OR ? IS NOT NULL OR EXISTS (SELECT 1 FROM user_platforms p WHERE p.user_id = u.id AND p.kind = ?))
            AND (? = 0 OR ? IS NOT NULL OR NOT EXISTS (SELECT 1 FROM android_app a WHERE a.user_id = u.id))"""  # a failed one, or a preview, may go again
        args = (only, only, only, only, name, platform, only, platform, android, only)
        # 'p': the row tells someone's device kind, so the nightly sweep deletes it after 90 days like user_platforms
        p = ", 'p', 1" if platform else ""
        if dry:
            count = one(con, f"SELECT COUNT(*) {recipients}", *args)[0]
        else:
            count = con.execute(f"""INSERT OR REPLACE INTO bot_outbox (user_id, kind, ref, payload, send_after)
                SELECT u.id, 'app_broadcast', ?, json_object('url', ? || CASE WHEN ? THEN '?lang=' || u.lang ELSE '' END{p}), ?
                {recipients} ORDER BY u.id""", (name, url, android, now(), *args)).rowcount
    print(f"{'would queue' if dry else 'queued'} {count}")


def _notice_key(entry: str) -> str | None:
    """A list entry as a lowercase username or a Telegram ID: @Name, name, t.me/name, https://t.me/name; None: neither."""
    e = re.sub(r"^(?:https?://)?(?:www\.)?(?:t|telegram)\.me/", "", entry.strip(), flags=re.I).lstrip("@").split("?")[0].rstrip("/")
    return e.lower() if re.fullmatch(r"[0-9]{1,19}|[A-Za-z][A-Za-z0-9_]{3,31}", e) else None


def _notice(con, args: list[str], gz: bytes | None) -> None:
    name, rest, params, to, dry, who = args[1], args[2:], {}, None, False, None
    while rest:
        flag = rest.pop(0)
        if flag == "--to" and rest and to is None:
            to = rest.pop(0)
        elif flag == "--param" and rest and re.fullmatch(r"[a-z]+=.+", rest[0], re.S):
            k, v = rest.pop(0).split("=", 1)
            params[k] = v
        elif flag == "--dry" and not dry and who is None:
            dry = True
        elif flag == "--preview" and rest and not dry and who is None:
            who = rest.pop(0)
        else:
            sys.exit(__doc__)
    if name not in texts.NOTICES:
        sys.exit(f"notice: the template is one of {', '.join(texts.NOTICES)}")
    try:
        for lang in texts.BOT:
            texts.bot_message(lang, name, **params)
    except KeyError as exc:
        sys.exit(f"notice: needs --param {exc.args[0]}=...")
    payload = json.dumps({"t": name, "p": params}, ensure_ascii=False)
    with db.tx(con, write=not dry):
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0") \
            or sys.exit("notice: needs the active creator admin")
        if who is not None:  # a preview goes again each time (the owner checks a changed text), reachable or not
            key = _notice_key(who) or sys.exit("notice: expected @username or Telegram ID")
            matches = rows(con, "SELECT id FROM users WHERE tg_id = ?" if key.isdigit() else "SELECT id FROM users WHERE lower(tg_username) = ? LIMIT 2", key)
            if len(matches) != 1:
                sys.exit("notice: no unique preview recipient; use their Telegram ID")
            ref = f"p{time.time_ns()}"
            con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'notice', ?, ?, ?)", (matches[0]["id"], ref, payload, now()))
            log_action(con, owner[0], "notice", f"notice:{ref}", json.dumps({"template": name, "params": params, "preview": 1}, ensure_ascii=False))
            print("queued preview 1")
            return
        if gz is not None:
            raw = gz
        elif to is not None:
            try:
                raw = Path(to).read_bytes()
            except OSError:
                sys.exit(f"notice: can't read {to}")
        else:
            sys.exit("notice: --to <file> (or --gz) names the list")
        try:
            entries = [e for e in re.split(r"[\s,;]+", raw.decode("utf-8-sig")) if e]
        except UnicodeError:
            sys.exit("notice: the list must be UTF-8 text")
        ref = f"{name}:{time.strftime('%Y-%m-%d', time.gmtime(now() + TZ))}"  # one a day per person: a rerun queues nobody twice
        reach, unreachable, missing, seen = [], [], [], set()
        for entry in entries:
            key = _notice_key(entry)
            if key is not None and key in seen:
                continue
            seen.add(key)
            u = key and one(con, f"""SELECT id, can_dm = 1 AND banned_at IS NULL AND tg_id > 0 AS ok FROM users
                WHERE {'tg_id = ?' if key.isdigit() else 'lower(tg_username) = ?'} ORDER BY ok DESC, seen_at DESC LIMIT 1""", key)
            (missing if not u else reach if u["ok"] else unreachable).append(u["id"] if u and u["ok"] else entry)
        reach = list(dict.fromkeys(reach))
        if dry:
            print(f"reachable {len(reach)}, not reachable {len(unreachable)}, not found {len(missing)}")
            return
        queued = sum(con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'notice', ?, ?, ?)",
                                 (uid, ref, payload, now())).rowcount for uid in reach)
        log_action(con, owner[0], "notice", f"notice:{ref}", json.dumps({"template": name, "params": params, "queued": queued,
                   "unreachable": len(unreachable), "missing": len(missing)}, ensure_ascii=False))
    print(f"queued {queued} (already queued {len(reach) - queued}), not reachable {len(unreachable)}, not found {len(missing)}")
    for e in unreachable:
        print("not reachable", e)
    for e in missing:
        print("not found", e)


def _unpack_gz(encoded: str, label: str) -> bytes:
    """At most EVENT_STDIN + 1 bytes come out (a caller sees "too big"): a small bomb never inflates in memory whole."""
    import base64
    import zlib
    try:
        d = zlib.decompressobj(wbits=31)  # gzip framing
        out = d.decompress(base64.b64decode(encoded, validate=True), EVENT_STDIN + 1)
        if len(out) <= EVENT_STDIN and (not d.eof or d.unused_data):  # cut short, or a second member: refused, never half
            raise EOFError
        return out
    except (ValueError, OSError, EOFError, zlib.error):
        sys.exit(f"{label}: base64 of gzip expected")


def _gz_arg(args: list[str]) -> bytes | None:
    """`--gz <base64 gzip>` at the end instead of stdin: the prod gate passes arguments, not stdin (ssh claude-kbtu)."""
    if len(args) >= 2 and args[-2] == "--gz":
        return _unpack_gz(args[-1], "--gz")
    return None


def _event_input(given: bytes | None = None) -> dict:
    raw = given if given is not None else getattr(sys.stdin, "buffer", sys.stdin).read(EVENT_STDIN + 1)
    try:
        body = json.loads(raw) if len(raw) <= EVENT_STDIN else None
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        sys.exit(f"stdin: one JSON object, {EVENT_STDIN >> 20} MB at most")
    return body


def _office(con, slug: str, short: str, emoji: str, ru: str, kk: str, en: str, channel: str) -> None:
    """A KBTU service (admin office): kind office, official, named as typed in each language (no "KBTU" cut: it is
    KBTU's own), guests private; its public channel looked up on t.me and linked as the main chat, mirror on."""
    import asyncio
    import httpx
    from . import media, mirror
    from .logic import add_org_chat, chat_link
    from .logic.chatlist import MIRROR_VOUCHED
    names = [" ".join(x.split()) for x in (ru, kk, en)]
    if not re.fullmatch(r"[a-z0-9]{2,24}", slug) or not 1 <= len(short) <= 2 or not re.fullmatch(r"[a-z0-9_]{1,40}", emoji) \
            or not all(2 <= len(x) <= 80 for x in names):
        sys.exit("slug: [a-z0-9]{2,24}; short: 1-2 letters; emoji: a key of the 3D set; names: 2-80 characters each")
    url = chat_link(channel)
    if not url or not mirror.username(url):
        sys.exit("the channel: a public one, @name or https://t.me/name")
    if not _slug_free(con, slug, None):
        sys.exit(f"{slug}: taken")
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin'") or sys.exit("no owner (the founder admin) yet")

    async def peek() -> dict:
        async with httpx.AsyncClient(timeout=10) as http:
            return await media.chat_peek(http, url)
    p = asyncio.run(peek())
    if not p["ok"] or not p.get("channel"):
        sys.exit(f"{url}: Telegram shows no public channel there (try again later if t.me is down)")
    p.pop("image", None)  # its avatar comes with the chats' daily look
    with db.tx(con):
        oid = create_org(con, None, names[0], short, emoji, True, slug, "office")
        con.execute("UPDATE orgs SET name = ?, i18n = ?, lang = 'ru' WHERE id = ?",
                    (names[0], json.dumps({"kk": {"name": names[1]}, "en": {"name": names[2]}}, ensure_ascii=False), oid))
        con.execute("INSERT INTO org_flags (org_id, guests_private) VALUES (?, 1)", (oid,))
        try:
            add_org_chat(con, Viewer(boss["id"], "admin", True), oid, url, p)
        except ApiError as exc:
            sys.exit(f"{url}: {exc}")  # another org's already: the transaction rolls back, nothing is made
        c = one(con, "SELECT main, mirror FROM chats WHERE org_id = ? AND url = ?", oid, url)
        if not c or not c["main"]:
            sys.exit(f"{url}: not linked as the main channel")
        # on the admin's word (MIRROR_VOUCHED): an office runs its channel, but our bot isn't an admin there
        con.execute("UPDATE chats SET mirror = ? WHERE org_id = ? AND url = ?", (MIRROR_VOUCHED, oid, url))
    print(f"created office {slug} (id {oid}): {url} mirrored; auto-publish off (admin auto-publish {slug} on)")


def _org_logo(con, slug: str, channel: str, root: Path) -> None:
    """A public chat's avatar (its t.me page) as the org's logo, stored as an uploaded one is (dark frame cut off)."""
    import asyncio
    import httpx
    from . import media
    from .logic import chat_link
    o = one(con, "SELECT id FROM orgs WHERE slug = ?", slug) or sys.exit(f"{slug}: no such org")
    url = chat_link(channel) or sys.exit("the channel: @name or https://t.me/name")

    async def peek() -> dict:
        async with httpx.AsyncClient(timeout=10) as http:
            return await media.chat_peek(http, url)
    image = asyncio.run(peek())["image"] or sys.exit(f"{url}: no avatar there (try again later if t.me is down)")
    try:
        saved = media.save(image, root, logo=True)
    except media.BadImage:
        sys.exit(f"{url}: the avatar is not a readable picture")
    with db.tx(con):
        fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, created_at, color)
            VALUES (?, 'org_logo', 'image/webp', ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"],
                          saved["height"], saved["path"], now(), saved["color"])).lastrowid
        con.execute("UPDATE orgs SET logo_file_id = ? WHERE id = ?", (fid, o["id"]))
        log_action(con, None, "org_logo", f"org:{o['id']}", url)
    print(f"{slug}: logo set from {url} ({saved['width']}x{saved['height']})")


def _logos_trim(con, root: Path, apply: bool) -> None:
    """Every club's logo through media.trim_frame, as an upload now goes: one with a dark frame gets new files (named by
    content, cached forever) on the same files row, so everything pointing at the logo shows it; the old files leave the
    disk once nothing else shows them. Without apply: which ones would change, nothing written."""
    from . import media
    from .logic.chatlist import photo_free
    changed = 0
    for o in rows(con, "SELECT o.slug, f.id, f.path FROM orgs o JOIN files f ON f.id = o.logo_file_id ORDER BY o.id"):
        src = root / f"{o['path']}.webp"
        if not src.exists():
            continue
        im = media.decode(src.read_bytes())
        out = media.trim_frame(im)
        if out is im:
            continue
        changed += 1
        print(f"{o['slug']}: {im.width}x{im.height} -> {out.width}x{out.height}")
        if not apply:
            continue
        saved = media.store(out, out.tobytes(), root)
        with db.tx(con):
            con.execute("UPDATE files SET sha256 = ?, path = ?, width = ?, height = ?, bytes = ?, color = ? WHERE id = ?",
                        (saved["sha256"], saved["path"], saved["width"], saved["height"], saved["bytes"], saved["color"], o["id"]))
            if photo_free(con, o["path"]):
                media.drop(root, [o["path"]])
    print(f"{'trimmed' if apply else 'would trim'} {changed}")


def _event_picture(body: dict, field: str, root: Path) -> dict | None:
    import base64
    from . import media
    raw = body.pop(field, None)
    if raw is None:
        return None
    try:
        data = base64.b64decode(raw, validate=True)
        if not data or len(data) > media.MAX_BYTES:
            raise ValueError
        return media.save(data, root)
    except (TypeError, ValueError):
        sys.exit(f"{field}: not a base64 picture")


def _event_time(value: object, field: str) -> int:
    from datetime import datetime
    try:
        at = datetime.fromisoformat(value)
        if at.utcoffset() is not None:
            return int(at.timestamp())
    except (TypeError, ValueError, OverflowError):
        pass
    sys.exit(f"{field}: expected ISO date and time with an offset")


def _almaty_time(value: str) -> int:
    import calendar
    from datetime import datetime
    try:
        return calendar.timegm(datetime.strptime(value, "%Y-%m-%d %H:%M").timetuple()) - TZ
    except ValueError:
        sys.exit("date must be YYYY-MM-DD HH:MM (Almaty)")


def _staged_event(con, cfg: config.Config, v: Viewer, org_id: int, body: dict, src: dict, field: str, then=None, edit: int | None = None, **kw) -> int:
    """A club's event made (or, `edit`, that event changed) by the server, its picture (base64 in src[field]) staged beside
    the public media directory: `then(eid)` runs in the same transaction, and only a kept event moves its picture into the public one."""
    from tempfile import TemporaryDirectory
    from .logic import add_photo, staff_create_event, update_event
    photos = Path(cfg.db_path).resolve().parent / "media"
    with TemporaryDirectory(dir=photos.parent) as staged:
        saved = _event_picture(src, field, Path(staged))
        with db.tx(con):
            if saved:
                body["coverId"] = add_photo(con, v, saved)["id"]
            eid = update_event(con, v, edit, body)["id"] if edit else staff_create_event(con, v, org_id, body, "server", **kw)["id"]
            if then:
                then(eid)
            if saved:
                src_, dst = Path(staged) / saved["path"], photos / saved["path"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                for variant in src_.parent.glob(f"{src_.name}.*"):
                    variant.replace(dst.parent / variant.name)
    return eid


def _demo_seed(con, eids: list[int]) -> None:
    """The stores' reviewers see the app with something in it (android/README.md): the demo account gets a ticket with
    its QR to each event given (a coming, published, free one the owner's own club runs; its door list shows the made-up
    name). Only into a free seat, never one a student is waiting for; no bot message: nobody real is told.
    `play-demo unseed` takes them all back."""
    from .logic import seats, taken, web_auth
    t = now()
    with db.tx(con):
        uid = web_auth.demo_user(con, t)
        for eid in eids:
            e = one(con, "SELECT starts_at, status, price, hidden_at, seats FROM events WHERE id = ?", eid)
            if not e or e["status"] != "published" or e["hidden_at"] or e["starts_at"] <= t or e["price"]:
                sys.exit(f"event {eid}: not a coming, published, free event (nothing seeded)")
            if e["seats"] is not None and taken(con, eid) >= e["seats"] and not one(
                    con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", eid, uid):
                sys.exit(f"event {eid}: full, the seat is a student's (nothing seeded)")
            con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at)
                VALUES (?, ?, 'going', ?, ?, ?) ON CONFLICT (event_id, user_id) DO UPDATE SET status = 'going', cancel_reason = NULL""",
                        (eid, uid, seats._ticket_code(con, eid), t, t))
        log_action(con, None, "demo_seed", "demo", json.dumps({"events": eids}))
    print(len(eids), "demo tickets")


def _event_new(con, cfg: config.Config, org_ref: str, gz: bytes | None = None) -> None:
    from .logic import publish_event
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1")
    if not boss:
        sys.exit("needs the creator (`founder`)")
    org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", org_ref)
    if not org and re.fullmatch(r"[0-9]{1,19}", org_ref) and int(org_ref) < 2**63:
        org = one(con, "SELECT id FROM orgs WHERE id = ? AND status = 'active'", int(org_ref))
    if not org:
        sys.exit("no active organization (see `orgs`)")
    raw = _event_input(gz)
    if raw.get("guest_list") is not True or raw.get("age_check") is not True:
        sys.exit("guest_list and age_check must be true")
    fields = ("title", "description", "place")
    if any(not isinstance(raw.get(k), str) for k in fields):
        sys.exit("title, description and place must be strings")
    body = {k: raw[k] for k in fields}
    body.update(startsAt=_event_time(raw.get("starts_at"), "starts_at"), emoji="sparkles_3d", color="#3B6BFF", seats=None)  # a guest list: no cap
    if raw.get("ends_at") is not None:
        body["endsAt"] = _event_time(raw["ends_at"], "ends_at")
    v = Viewer(boss[0], "admin", True, staff_org=org[0])

    def publish(eid: int) -> None:
        publish_event(con, v, eid, announce=False)
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "publish", "via": "server"}))
    try:
        eid = _staged_event(con, cfg, v, org[0], body, raw, "poster_b64", publish, guest_list=True)
    except ApiError as exc:
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"published {eid}")
    print(f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")


def _event_new_quiet(con, cfg: config.Config, slug: str, raw: bytes) -> None:
    """`event new`: event create's draft, by the editor's own rules, then published in the same transaction with no
    word to anyone (silent_publish: no follower message, no channel post); a refused one leaves nothing behind."""
    import base64
    from .logic import publish_event
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1") or sys.exit("needs the creator (`founder`)")
    org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", slug) or sys.exit(f"no active club {slug!r} (see `orgs`)")
    body = _event_input(raw)
    status = body.pop("status", "published")
    if status not in ("draft", "published"):
        sys.exit("status: draft or published")
    for k in ("startsAt", "endsAt"):
        if isinstance(body.get(k), str):
            body[k] = _event_time(body[k], k)
    if (cover := body.pop("coverPath", None)) is not None:
        try:
            body["cover"] = base64.b64encode(Path(cover).read_bytes()).decode()
        except (OSError, TypeError):
            sys.exit("coverPath: no such file")
    body = {"emoji": "sparkles_3d", "color": "#3B6BFF", "seats": None} | body
    v = Viewer(boss[0], "admin", True, staff_org=org[0])

    def publish(eid: int) -> None:
        publish_event(con, v, eid, announce=False)
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "publish", "via": "server"}))
    try:
        eid = _staged_event(con, cfg, v, org[0], body, body, "cover", publish if status == "published" else None)
    except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"{status} {eid}")
    print(f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")


# the fields the editor's save always rewrites (evfields.clean_event): an edit starts from the event's own
EDIT_BASE = {"title": "title", "description": "description", "startsAt": "starts_at", "endsAt": "ends_at", "place": "place",
             "placeUrl": "place_url", "emoji": "emoji", "color": "color", "seats": "seats", "regUntil": "reg_until",
             "meetingTag": "meeting_tag", "volunteers": "volunteers", "visibility": "visibility", "leadersFrom": "leaders_from"}
EDIT_FLAGS = {"lateSignup": "late_signup", "firstYear": "first_year", "needsPhone": "needs_phone", "meeting": "meeting",
              "forBoard": "for_board", "volunteersSenior": "volunteers_senior"}


def _event_edit(con, cfg: config.Config, ref: str, raw: bytes) -> None:
    """`event edit`: the given fields of a draft or a published event changed by the editor's own rules (update_event),
    as the creator from Admin (a President's rights there: the price too); the rest kept. In the audit log by field name."""
    import base64
    e = one(con, "SELECT * FROM events WHERE id = ?", int(ref)) if CLI_ID.fullmatch(ref) else None
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1") or sys.exit("needs the creator (`founder`)")
    if not e:
        sys.exit("no such event")
    given = _event_input(raw)
    for k in ("startsAt", "endsAt", "regUntil"):
        if isinstance(given.get(k), str):
            given[k] = _event_time(given[k], k)
    if (cover := given.pop("coverPath", None)) is not None:
        try:
            given["cover"] = base64.b64encode(Path(cover).read_bytes()).decode()
        except (OSError, TypeError):
            sys.exit("coverPath: no such file")
    body = {k: e[c] for k, c in EDIT_BASE.items()} | {k: bool(e[c]) for k, c in EDIT_FLAGS.items()} | given
    v = Viewer(boss[0], "admin", True, staff_org=e["org_id"], lent_full=True)

    def log(eid: int) -> None:
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "edit", "via": "server", "fields": sorted(given)}))
    try:
        eid = _staged_event(con, cfg, v, e["org_id"], body, body, "cover", log, edit=e["id"])
    except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"edited {eid}")


def _vol_import(con, rest: list[str]) -> None:
    from . import xlsx
    from .logic import vol
    path, opts = rest[0], rest[1:]
    apply, vals = False, {}
    while opts:
        o = opts.pop(0)
        if o == "--apply":
            apply = True
        elif o in ("--balance", "--source") and opts:
            vals[o] = opts.pop(0)
        else:
            sys.exit(__doc__)
    org = vol.org_id(con) or sys.exit("VOLUNTEERS is off or names no club")
    try:
        p = vol.plan(Path(path).read_bytes(), vals.get("--balance"))
    except (OSError, xlsx.Bad) as exc:
        sys.exit(f"can't read it: {exc}")
    for name, info in p["sheets"].items():
        print(f"sheet {name!r}: {info['rows']} rows, {info['new']} new people, {info['matched']} matched to the first sheet")
        for head, role in info["headers"]:
            print(f"   {head!r} -> {role or 'kept raw'}")
    c = vol.counts(p)
    print(f"people {c['people']}, with a starting balance {c['withBalance']}, formula cells (their saved value taken) {c['formulas']}")
    for x in p["problems"]:
        print("problem:", x)
    if not apply:
        print("dry run: nothing written (--apply --source \"...\" to import)")
        return
    if not vals.get("--source", "").strip():
        sys.exit('--apply needs --source "<who gave the list, when>"')
    got = vol.apply(con, org, p, vals["--source"].strip())
    print(f"batch {got['batch']}: " + ("this file was imported already, nothing added" if got["again"] else f"{got['added']} added, {got['there']} already there"))


def _chatsync(con, cfg, rest: list[str]) -> None:
    from .logic import account, chatsync
    if not cfg.chat_sync:
        sys.exit("CHAT_SYNC is off")
    chatsync.POLICY = account.CONSENT
    sub, ids = rest[:1], [int(x) for x in rest[1:3] if re.fullmatch(r"-?\d+", x)]
    try:
        if sub == ["list"] and len(rest) == 1:
            for c in chatsync.links(con):
                print(c["chat_id"], c["slug"], c["kind"], c["tag"] or "", f"paused ({c['paused']})" if c["paused"] else "live",
                      f"sweep {c['sweep']} at {c['sweep_pos']}" if c["sweep"] else "", c["result"] or "")
        elif sub == ["link"] and len(rest) in (4, 5) and re.fullmatch(r"-?\d+", rest[2]) and (rest[3:] == ["main"] or rest[3] == "dept" and rest[4:]):
            chatsync.link(con, rest[1], int(rest[2]), rest[3], rest[4] if rest[4:] else None)
            print("linked: chatsync run", rest[2], "for a dry run")
        elif sub == ["auto"] and len(rest) == 1:
            from .logic import chatauto
            got = chatauto.state(con)
            print("linked by themselves:", len(got["linked"]), *got["linked"])
            for g in got["ask"]:
                print("in doubt:", one(con, "SELECT slug FROM orgs WHERE id = ?", g["org"])[0], g["chat"], g["title"], g["members"], g["why"])
        elif sub == ["unlink"] and len(rest) == 2 and ids:
            print("unlinked" if chatsync.unlink(con, ids[0]) else "no such link")
        elif sub == ["run"] and ids and rest[2:] in ([], ["--apply"]):
            if not chatsync.start(con, ids[0], bool(rest[2:])):
                sys.exit("no such link")
            print("queued: the server's bot runs it (Ctrl-C stops waiting, not the sweep)")
            while (c := one(con, "SELECT sweep, result FROM chat_sync WHERE chat_id = ?", ids[0])) and c["sweep"]:
                time.sleep(5)
            print(c["result"] if c else "unlinked meanwhile")
        else:
            sys.exit(__doc__)
    except ApiError as e:
        sys.exit(f"{e.code} {e.message}".strip())


def main(args: list[str]) -> None:
    cmd = args[0] if args else ""
    confirmed = False
    confirmation_at = 0
    if cmd in ("staff", "move", "founder", "redelete", "unlink") or args[:2] in (["checkin", "expect"], ["donation", "remove"], ["credit", "del"]):
        confirmation_at = 2 if cmd in ("checkin", "donation", "credit") else 1
    if confirmation_at and args[confirmation_at:confirmation_at + 1] == ["--yes"]:
        confirmed = True
        args = args[:confirmation_at] + args[confirmation_at + 1:]
    elif confirmation_at and args[-1:] == ["--yes"]:
        confirmed = True
        args = args[:-1]
    cfg = config.load()
    if cmd == "redelete":
        if len(args) != 1:
            sys.exit(__doc__)
        _confirm("Replay account deletions and sign out all web sessions", confirmed)
        db.init(cfg.db_path)  # the restored file can predate tables that erasure now covers
    con = db.connect(cfg.db_path)
    from .logic import vol
    vol.ORG, vol.KEY = cfg.volunteers, vol.key(cfg)  # as app.create: a deletion here hashes the same
    guests.KEY = hmac.digest(cfg.token_key, b"kbtu-guest-name", "sha256")
    if cmd == "mc":
        if args != ["mc", "whitelist"]:
            sys.exit("usage: admin mc whitelist")
        from .logic import mc_smp
        sys.stdout.write(mc_smp.whitelist(con, cfg))
        return
    gz = _gz_arg(args)
    if gz is not None:
        args = args[:-2]
    if cmd == "guests" and (len(args) == 2 or (len(args) == 3 and (args[1] == "claim" and gz is None or args[1] == "came"))):
        if not re.fullmatch(r"[0-9]{1,19}", args[-1]):
            sys.exit(__doc__)
        eid = int(args[-1])
        if eid >= 2**63:
            sys.exit("no such event")
        came = args[1] == "came"
        if came and not one(con, "SELECT 1 FROM events WHERE id = ? AND COALESCE(ends_at, starts_at + ?) <= ?", eid, NO_END, now()):
            sys.exit("only for an event that has ended")
        if len(args) == 3 and not came:
            with db.tx(con):
                if not one(con, "SELECT 1 FROM users WHERE is_founder = 1"):
                    sys.exit("needs the creator")
                if not one(con, "SELECT 1 FROM events WHERE id = ?", eid):
                    sys.exit("no such event")
                claimed = guests.claim_event(con, eid)
            print(f"claimed {claimed}")
            return
        try:
            lines = gz.decode("utf-8", "replace").splitlines(keepends=True) if gz is not None else list(sys.stdin)
            registered, pending, offline, bad = guests.import_csv(con, eid, lines, age=not came)  # a list of who came: no 18+ check
        except ApiError as exc:
            if exc.code == "bad_input":
                sys.exit(exc.message)
            sys.exit("needs the creator" if exc.code == "forbidden" else "no such event")
        except UnicodeError:
            sys.exit("guest CSV must be UTF-8")
        print(f"registered {registered}, pending {pending}, offline {offline}, bad rows {bad}")
        if came:  # the organizer's list of who came, after the event: each row counts as let in at the start
            with db.tx(con):
                # only this list's rows: an earlier sale list's no-shows stay not-come; read by the import's own
                # parser, so a BOM, quotes or a header row can't drop or add a row
                sids = sorted({sid for sid, *_ in guests.parse_csv(lines)[0] if sid}) or [""]
                marked = con.execute(f"""UPDATE event_guests SET came_at = (SELECT starts_at FROM events WHERE id = ?)
                    WHERE event_id = ? AND came_at IS NULL AND walk_in = 0 AND student_id IN ({",".join("?" * len(sids))})""",
                    (eid, eid, *sids)).rowcount
            print(f"came {marked}, claimed {guests.claim_event(con, eid)}")
    elif cmd in ("claims-import", "claims-undo") and len(args) == 2 or cmd == "claims-forget" and len(args) == 1:
        from .logic import claims
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0") \
            or sys.exit("needs the active creator admin: the audit log needs who did it")
        try:
            if cmd == "claims-undo":
                if not CLI_ID.fullmatch(args[1]):
                    sys.exit("claims-undo: a batch number")
                claims.undo(con, owner[0], int(args[1]))
                print(f"batch {args[1]} undone")
            elif cmd == "claims-forget":
                print(f"deleted {claims.forget(con, owner[0], (gz if gz is not None else sys.stdin.buffer.read(200))[:200].decode('utf-8', 'replace'))}")
            else:
                batch, saved, bad = claims.load(con, owner[0], args[1], gz if gz is not None else sys.stdin.buffer.read(EVENT_STDIN + 1))
                print(f"batch {batch}: {saved} rows saved")
                for why in sorted({w for _, w in bad}):
                    print(f"malformed ({why}): rows {', '.join(str(n) for n, w in bad if w == why)}")
        except ApiError as exc:
            sys.exit(f"refused: {exc.message or exc.code}")
    elif cmd == "docs-qa" and len(args) == 1:  # the students' Q&A set (kbtu/kbtu-qa) into the built docs file
        from . import docs
        print(docs.add_qa(Path(cfg.docs_db)))
    elif cmd == "groups-draw" and len(args) == 4 and all(re.fullmatch(r"[0-9]{1,4}", a) for a in args[1:]):
        from .logic import tournament
        boss, e = one(con, "SELECT id FROM users WHERE is_founder = 1"), one(con, "SELECT org_id FROM events WHERE id = ?", int(args[1]))
        if not boss or not e:
            sys.exit("needs the creator (`founder`) and an existing event")
        try:
            got = tournament.groups_draw(con, Viewer(boss[0], "admin", True, staff_org=e[0]), int(args[1]), {"size": int(args[2]), "advance": int(args[3])})
        except ApiError as exc:
            sys.exit(f"refused: {exc.code}")
        print("groups", " ".join(f"{g['name']}:{len(g['standings'])}" for g in got["groups"]))
    elif cmd == "reg-until" and len(args) == 3 and CLI_ID.fullmatch(args[1]):
        at = _event_time(args[2], "time")
        with db.tx(con):
            if not con.execute("UPDATE events SET reg_until = ?, late_signup = 0 WHERE id = ? AND starts_at > ?", (at, int(args[1]), at)).rowcount:
                sys.exit("no such event, or it starts before that time")
        print("sign-up closes", args[2])
    elif cmd == "event-form" and len(args) == 3 and CLI_ID.fullmatch(args[1]) and (args[2] == "off" or len(args[2]) <= 500 and HTTPS.fullmatch(args[2])):
        url = None if args[2] == "off" else args[2]
        with db.tx(con):  # audited like every admin edit
            if not con.execute("UPDATE events SET external_url = ? WHERE id = ? AND guest_host IS NULL", (url, int(args[1]))).rowcount:
                sys.exit("no such event, or it is a partner's (its link is in the editor)")
            log_action(con, None, "event_form", f"event:{args[1]}", json.dumps({"url": url}))
            held = con.execute("SELECT COUNT(*) FROM registrations WHERE event_id = ? AND status IN ('going', 'hold', 'waitlist')", (int(args[1]),)).fetchone()[0]
        print("form", args[2], f"(note: {held} already signed up in the app)" if held and url else "")
    elif cmd == "play-demo" and args[1:] in ([], ["revoke"]):
        from .logic import web_auth
        if not args[1:] and not cfg.play_demo:
            sys.exit("PLAY_DEMO is off: set it to 32+ random characters (python -c 'import secrets;print(secrets.token_urlsafe(32))')")
        with db.tx(con):
            if args[1:]:
                web_auth.revoke_demo(con)  # never refused: an odd demo row is when it's needed most
            else:
                web_auth.demo_user(con, now())
        print("demo sessions signed out" if args[1:] else f"https://{cfg.domain}/play-demo?k={cfg.play_demo}")
    elif cmd == "play-demo" and args[1:2] == ["seed"] and len(args) >= 3 and all(re.fullmatch(r"[0-9]{1,9}", a) for a in args[2:]):
        _demo_seed(con, [int(a) for a in args[2:]])
    elif cmd == "play-demo" and args[1:] == ["unseed"]:
        from .logic import promote, web_auth
        with db.tx(con):
            demo = "SELECT id FROM users WHERE tg_id = ?"
            coming = rows(con, f"""SELECT DISTINCT e.* FROM registrations r JOIN events e ON e.id = r.event_id
                WHERE r.user_id IN ({demo}) AND e.starts_at > ?""", web_auth.DEMO_TG_ID, now())
            n = con.execute(f"DELETE FROM registrations WHERE user_id IN ({demo})", (web_auth.DEMO_TG_ID,)).rowcount
            for e in coming:  # the seat it held goes to whoever waits (as a deleted account's, account.delete_me)
                if e["status"] == "published" and not e["hidden_at"]:
                    promote(con, e)
            log_action(con, None, "demo_unseed", "demo", json.dumps({"tickets": n}))
        print(n, "demo tickets removed")
    elif cmd == "event-new" and len(args) == 2:
        _event_new(con, cfg, args[1], gz)
    elif cmd == "roster" and args[1:2] == ["load"] and (len(args) == 4 or (len(args) == 2 and gz is not None)):
        from . import roster
        try:
            if gz is not None:  # the prod gate passes arguments only: {"rows": [...], "map": {...}} as `--gz`
                given = json.loads(gz)
                items, orgmap = given["rows"], given["map"]
            else:
                items, orgmap = json.loads(Path(args[2]).read_text(encoding="utf-8")), json.loads(Path(args[3]).read_text(encoding="utf-8"))
            got = roster.load(con, items, orgmap)
        except ValueError as exc:
            sys.exit(str(exc))
        print(f"rows {got['rows']}, new {got['added']}, clubs made {len(got['orgs_made'])}, joined now {got['joined']}, "
              f"a President on the sheet made Vice (the club has one in the app) {got['president_as_vice']}")  # counts only
    elif cmd == "checkin" and len(args) in (4, 5) and args[1] == "expect" and CLI_ID.fullmatch(args[2]) and args[4:] in ([], ["--only"]):
        # ponytail: a session's expected list from a base64 gzip JSON argument ([{"name", "studentId"}]), for a team
        # list wanted on the spot; no file reaches the container otherwise
        raw = _unpack_gz("".join(args[3].split()), "people")
        try:
            people = _checkin_people(raw)
            for p in people:
                for field in ("name", "studentId"):
                    if not isinstance(p.get(field), str) or not p[field].strip():
                        sys.exit("people: each row needs a name and studentId")
                    p[field].encode("utf-8")  # SQLite requires valid Unicode even for escaped JSON strings.
        except (ValueError, RecursionError):
            sys.exit("people: expected valid JSON and Unicode text")
        sid = int(args[2])
        if args[4:]:
            _confirm(f"Replace the expected list for session {sid}", confirmed)
        with db.tx(con):
            if not one(con, "SELECT 1 FROM qr_sessions WHERE id = ?", sid):
                sys.exit("no such session")
            if args[4:]:  # --only: this list replaces the one frozen before (the club's roster)
                con.execute("DELETE FROM qr_expected WHERE session_id = ?", (sid,))
            for p in people:
                con.execute("INSERT OR IGNORE INTO qr_expected (session_id, email, full_name, student_id) VALUES (?, ?, ?, ?)",
                            (sid, f"id:{p['studentId']}".lower(), p["name"], p["studentId"]))
        print(f"session {sid}, {con.execute('SELECT COUNT(*) FROM qr_expected WHERE session_id = ?', (sid,)).fetchone()[0]} expected")
    elif cmd == "checkin" and len(args) in (4, 5) and args[1] == "new":
        from . import checkin
        org = (one(con, "SELECT id FROM orgs WHERE slug = ?", args[4]) or sys.exit(f"no club {args[4]!r} (see `orgs`)"))[0] if len(args) == 5 else None
        try:
            people = _checkin_people(Path(args[3]).read_text(encoding="utf-8"))
        except (ValueError, OSError, RecursionError):
            sys.exit("people: expected a readable UTF-8 JSON file")
        if any(p.get("email") and not isinstance(p["email"], str) for p in people):
            sys.exit("people: email must be text")
        try:
            sid = checkin.new(con, args[2], people, org)
        except (UnicodeError, OverflowError, sqlite3.IntegrityError, sqlite3.ProgrammingError):
            sys.exit("could not create check-in session: check the people file and club")
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        n = con.execute("SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", (sid,)).fetchone()[0]
        who = f"{args[4]}'s organizers and the admin" if org else "the admin only"
        print(f"session {sid}, {n} expected; run by {who} (pair /show from the app)")
    elif cmd == "grant" and len(args) == 4 and args[1] == "session" and CLI_ID.fullmatch(args[2]):  # a badge to everyone counted in a check-in session
        from . import checkin
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin'")
        if not owner:
            sys.exit("no owner (the founder admin) yet")
        try:
            n = checkin.grant_all(con, Viewer(owner[0], 'admin', True), int(args[2]), args[3])["granted"]
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        print(f"granted {args[3]} to {n} people")
    elif cmd == "broadcast" and len(args) in (3, 4, 5, 6) and gz is None and len(args) - 2 * ("--platform" in args) in (3, 4):
        rest = args[1:]
        platform = None
        if "--platform" in rest:
            at = rest.index("--platform")
            if at < 2 or at + 1 >= len(rest):
                sys.exit("broadcast: --platform android | ios | desktop | web")
            platform = rest.pop(at + 1)
            rest.pop(at)
        _broadcast(con, *rest, platform=platform)
    elif cmd == "notice" and len(args) >= 2:
        _notice(con, args, gz)
    elif cmd == "broadcast-android" and len(args) in (2, 3) and gz is None:
        _broadcast(con, args[1], f"https://{cfg.domain}/android.html", *args[2:], platform="android", android=True)
    elif cmd == "android-welcome" and (len(args) == 2 or args[1:] == ["on", "--dry"]):
        from .logic.account import WELCOME
        if args[1] == "off":
            with db.tx(con):
                con.execute("DELETE FROM meta WHERE key = ?", (WELCOME,))
            print("off")
        elif args[1] == "on":  # from now on, and to whoever opened the installed app before the yes
            dry = args[2:] == ["--dry"]
            with db.tx(con, write=not dry):
                if dry:
                    n = one(con, """SELECT COUNT(*) FROM android_app a WHERE NOT EXISTS (SELECT 1 FROM bot_outbox b
                        WHERE b.user_id = a.user_id AND b.kind = ? AND b.ref = '')""", WELCOME)[0]
                else:
                    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')", (WELCOME,))
                    n = con.execute("""INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after)
                        SELECT user_id, ?, '', '{}', ? FROM android_app ORDER BY user_id""", (WELCOME, now())).rowcount
            print(f"{'would queue' if dry else 'on, queued'} {n}")
        else:  # a preview to one person, again each time (its own ref)
            with db.tx(con):
                notify(con, _user(con, args[1])["id"], WELCOME, f"p{now()}")
            print("queued 1")
    elif cmd == "forum-digest" and len(args) == 2:  # the Forum's Friday card (fchannel.digest_week)
        from .logic import fchannel
        with db.tx(con):
            if args[1] == "on":
                con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')", (fchannel.DIGEST,))
            elif args[1] == "off":
                con.execute("DELETE FROM meta WHERE key = ?", (fchannel.DIGEST,))
            else:
                fchannel.digest_preview(con, _user(con, args[1])["id"])
        print(args[1] if args[1] in ("on", "off") else "queued 1")
    elif cmd == "credit" and args[1:2] in (["add"], ["gh"], ["ship"], ["list"], ["del"], ["ask"]):  # the people of the app (logic/credits.py)
        try:
            if args[1] == "add" and len(args) >= 7:
                opts, rest = {}, args[7:]
                while rest:
                    opt = rest.pop(0)
                    if opt in opts:
                        sys.exit(__doc__)
                    if opt == "--gh" and rest and not rest[0].startswith("--"):
                        opts[opt] = rest.pop(0)
                    else:
                        sys.exit(__doc__)
                print(f"credit {credits.add(con, *args[2:7], gh=opts.get('--gh'))} (suggested; `credit ship` lists it)")
                print(f"check before shipping: {credits.REMIND}")
            elif args[1] == "gh" and len(args) == 4:
                credits.set_gh(con, int(args[2]), args[3])
                print(f"credit {int(args[2])}: gh {args[3]}")
            elif args[1] == "ship" and len(args) in (3, 4):
                print(f"credit {int(args[2])} shipped {credits.ship(con, int(args[2]), *args[3:])}")
            elif args[1] == "del" and len(args) == 3 and CLI_ID.fullmatch(args[2]):
                _confirm(f"Delete credit {int(args[2])}", confirmed)
                credits.delete(con, int(args[2]))
                print(f"credit {int(args[2])} deleted")
            elif args[1] == "ask" and args[2:] in ([], ["--dry"]):
                print(f"{'would queue' if args[2:] else 'queued'} {credits.ask(con, dry=bool(args[2:]))}")
            elif args[1] == "list" and len(args) == 2:
                for r in rows(con, f"""SELECT c.*, u.id AS uid, k.id AS rev, k.show, k.version FROM credits c
                        LEFT JOIN users u ON u.tg_id = c.tg_id AND u.tg_id > 0 {credits._LAST} ORDER BY c.id"""):
                    tg = None if r["tg_id"] is None else f"tg {r['tg_id']}" + ("" if r["uid"] else " (no account)")
                    who = " + ".join(x for x in (tg, r["gh"] and f"gh {r['gh']}", r["name"] and f"name {r['name']}") if x) or "deleted account"
                    said = {None: "no answer", True: "yes", False: "no"}[credits._said(r)]
                    print(f"#{r['id']}  {r['shipped_on'] or 'suggested'}  {r['kind']}  {who}, {said}  {r['ru']} | {r['kk']} | {r['en']}")
            else:
                sys.exit(__doc__)
        except ValueError as exc:
            sys.exit(str(exc))
    elif cmd == "team" and len(args) == 3 and args[1] in ("add", "del"):  # People of the app's Team (logic/credits.py)
        u = _user(con, args[2])
        changed = credits.team(con, u["id"], args[1] == "add")
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("on the Team (shown after their yes; `credit ask` asks)" if args[1] == "add" else "off the Team")
              + ("" if changed else " already"))
    elif cmd == "donation" and args[1:2] == ["add"] and 4 <= len(args) - ("--again" in args) <= 5 and args[2].isdigit() and args[3].isdigit():
        from .logic import donations
        u = one(con, "SELECT id FROM users WHERE tg_id = ? AND tg_id > 0", int(args[2]))
        if not u:
            sys.exit(f"{args[2]}: not found — they must open the app once")
        try:
            did = donations.add_manual(con, u["id"], int(args[3]), *[a for a in args[4:] if a != "--again"], again="--again" in args)
        except ValueError:
            sys.exit("date: YYYY-MM-DD")
        except ApiError as e:
            sys.exit(f"{e.code} {e.message}".strip())
        sum_ = donations.total(con, u["id"])
        print(f"donation {did}: total {sum_} KZT, tier {donations.tier(sum_)}, "
              + ("public" if donations.public(con, u["id"]) else "hidden (their own switch on the Support page)"))
    elif cmd == "donation" and args[1:2] == ["remove"] and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # a manual row typed wrong
        from .logic import donations
        _confirm(f"Remove donation {int(args[2])}", confirmed)
        try:
            uid = donations.remove_manual(con, int(args[2]))
        except ApiError as e:
            sys.exit(f"{e.code} {e.message}".strip())
        sum_ = donations.total(con, uid)
        print(f"donation {args[2]} removed: total {sum_} KZT, tier {donations.tier(sum_)}")
    elif cmd == "donation" and args[1:] == ["list"]:  # internal ids and amounts only: no name, no Telegram id
        from .logic import donations
        for r in rows(con, "SELECT id, user_id, amount, source, flags, status, created_at FROM donations ORDER BY id"):
            day = time.strftime("%Y-%m-%d", time.gmtime(r["created_at"] + 5 * 3600))
            print(f"#{r['id']}  user {r['user_id']}  {r['amount'] or '-'}  {'manual' if r['flags'] == 'manual' else r['source']}  {r['status']}  {day}  "
                  f"public {'yes' if donations.public(con, r['user_id']) else 'no'}")
    elif cmd == "came" and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # the creator alone, on the organizers' word
        uid, eid = _user(con, args[1])["id"], int(args[2])
        with db.tx(con):
            e = one(con, "SELECT starts_at FROM events WHERE id = ?", eid)
            if not e:
                raise SystemExit("no such event")
            guests._ticket(con, eid, uid, None)
            con.execute("""UPDATE registrations SET checked_in_at = COALESCE(checked_in_at, ?), checkin_manual = 1
                WHERE event_id = ? AND user_id = ?""", (e["starts_at"] or now(), eid, uid))
            log_action(con, None, "came_by_hand", f"event:{eid}", json.dumps({"user": uid}))
        print("came")
    elif cmd == "seat" and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # the creator alone, by hand: e.g. a bank that won't share the receipt
        from .logic import seats
        print(seats.seat_by_hand(con, _user(con, args[1])["id"], int(args[2])))
    elif cmd == "guest-names" and len(args) == 2 and args[1].isdigit():  # the door's list by name: student_id,name,adult,username
        named, added = guests.door_names(con, int(args[1]), gz.decode("utf-8", "replace").splitlines() if gz is not None else sys.stdin)
        print(f"named {named}, added {added}")
    elif cmd == "unseat" and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # the creator alone, by hand: an organizer's swap of a guest
        from .logic import seats
        uid, eid = _user(con, args[1])["id"], int(args[2])
        with db.tx(con):
            r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ? AND status != 'cancelled'", eid, uid)
            if not r:
                raise SystemExit("no seat")
            seats._seat_out(con, r, "removed")
            notify(con, uid, "seat_removed", f"event:{eid}:{now()}")  # the same template as an organizer's removal
            log_action(con, None, "unseat_by_hand", f"event:{eid}", json.dumps({"user": uid}))
        print("removed")
    elif cmd == "round-nudge" and len(args) in (2, 3) and args[1].isdigit() and args[2:] in ([], ["--dry"]):
        from . import casting
        n = casting.nudge_now(con, int(args[1]), dry=bool(args[2:]))
        print(f"{'would send now' if args[2:] else 'sending now'} {n}")
    elif cmd == "form" and args[1:2] in (["new"], ["close"], ["answers"], ["list"]):  # public forms (logic/forms.py)
        from .logic import forms
        try:
            if args[1] == "new" and len(args) == 3 and gz is not None:
                forms.create(con, args[2], json.loads(gz))
                print(f"form /f/{args[2]}")
            elif args[1] == "close" and len(args) == 3:
                forms.close(con, args[2])
                print(f"closed /f/{args[2]}")
            elif args[1] == "answers" and len(args) == 3:
                sys.stdout.write(forms.export(con, args[2]))  # CSV as is: its control characters went at the door
            elif args[1] == "list" and len(args) == 2:
                for slug, is_open, n in forms.listing(con):
                    print(f"{'open' if is_open else 'closed':<6} {n:>5}  /f/{slug}")
            else:
                sys.exit(__doc__)
        except ValueError:
            sys.exit("the spec: JSON expected")
        except ApiError as exc:
            sys.exit(f"{exc.code} {exc.message}".strip())
    elif cmd == "mapflaws":  # the map's open flaws for a map session: floor, the plan's units, the words
        for r in rows(con, "SELECT * FROM map_flaws WHERE done_at IS NULL ORDER BY floor, created_at"):
            at = f"plan {r['px']:.1f},{r['py']:.1f}" if r["px"] is not None else f"sheet {r['u']:.4f},{r['v']:.4f}"
            print(f"#{r['id']}  {r['ver']} floor {r['floor']}  {at}  {r['body']}")
    elif cmd == "mapflaws-done" and len(args) > 1 and all(CLI_ID.fullmatch(a) for a in args[1:]):
        with db.tx(con):
            for fid in args[1:]:
                if not con.execute("UPDATE map_flaws SET done_at = ? WHERE id = ? AND done_at IS NULL", (now(), int(fid))).rowcount:
                    sys.exit(f"no open flaw #{fid}")
        print("done", " ".join(args[1:]))
    elif cmd == "ai-health" and (len(args) == 1 or len(args) == 2 and re.fullmatch(r"[1-7]", args[1])):  # the AI chain's links: names, counts and reasons, never a key
        from . import llm
        got = llm.health(con, int(args[1]) if args[1:] else 2)
        for link, h in sorted(got.items(), key=lambda x: (x[1]["state"] != "dead", x[0])):
            whys = ", ".join(f"{k} {n}" for k, n in sorted(h["why"].items(), key=lambda x: -x[1])[:3])
            print(f"{h['state']:<5} {link:<52} ok {h['ok']:>4}  fail {h['fail']:>4} (bad answers {h['bad']})  {h['ms'] / 1000:.1f} s  {whys}")
        print(f"{len(got)} links, {sum(h['state'] == 'dead' for h in got.values())} dead")
    elif cmd == "places":  # the assistant's campus facts: what to check on campus
        from .logic import assistant
        got = assistant.places(con, Viewer(0, "admin", False))
        for f in got:
            names = " / ".join(x for x in (f["nameEn"], f["nameRu"], f["nameKk"]) if x) + (f" (also: {f['aliases']})" if f["aliases"] else "")
            checked = time.strftime("%Y-%m-%d", time.gmtime(f["verifiedAt"] + TZ)) if f["verifiedAt"] else "never"
            print(f"{'STALE' if f['stale'] else '':<5}  {f['code']:<12} {f['kind']:<6} {f['school'] or '':<6} {assistant.where(f):<28} checked {checked:<10}  {names}")
        print(f"{len(got)} facts, {sum(f['stale'] for f in got)} stale")
    elif cmd == "users":
        for u in rows(con, """SELECT u.tg_id, u.tg_username, u.tg_first_name, u.role, s.user_id IS NOT NULL AS student
                FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.tg_id > 0 ORDER BY u.created_at"""):
            print(f"{u['tg_id']:>12}  @{u['tg_username'] or '-':<20} {u['tg_first_name']:<16} {'student' if u['student'] else 'guest':<8} {u['role']}")
    elif cmd == "orgs":
        for o in rows(con, "SELECT * FROM orgs ORDER BY id"):
            team = rows(con, """SELECT m.role, u.tg_username, u.tg_first_name FROM org_members m JOIN users u ON u.id = m.user_id
                WHERE m.org_id = ?""", o["id"])
            team = sorted(team, key=lambda m: -RANK[m["role"]])
            print(f"{o['slug']:<12} {o['name']}{' ✓' if o['official'] else ''}: " +
                  (", ".join(f"{m['role']} @{m['tg_username'] or m['tg_first_name']}" for m in team) or "nobody yet"))
    elif cmd == "org" and len(args) >= 5:
        slug, name, short, emoji = args[1:5]
        if not re.fullmatch(r"[a-z0-9]{2,24}", slug) or not 1 <= len(short) <= 2 or not re.fullmatch(r"[a-z0-9_]{1,40}", emoji):
            sys.exit("slug: [a-z0-9]{2,24}; short: 1–2 letters; emoji: a key of the 3D set, e.g. laptop_3d")
        with db.tx(con):
            if not _slug_free(con, slug, None):  # nor a short link's, nor an old one's
                sys.exit(f"{slug}: taken")
            create_org(con, None, name, short, emoji, "--official" in args, slug, "school" if "--school" in args else "club")
        print(f"created {slug}")
    elif cmd == "office" and len(args) == 8:
        _office(con, *args[1:])
    elif cmd == "ako" and len(args) == 2:
        from .logic import ako
        o = one(con, "SELECT id FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such org")
        print(f"{args[1]}: {ako.seed(con, o['id'])} programs")
    elif cmd == "ako-review" and len(args) in (3, 4) and args[3:] in ([], ["off"]):
        o = one(con, "SELECT id FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such org")
        u = _user(con, args[2])
        with db.tx(con):
            if args[3:]:
                con.execute("DELETE FROM ako_reviewers WHERE org_id = ? AND user_id = ?", (o["id"], u["id"]))
            else:
                con.execute("INSERT OR IGNORE INTO ako_reviewers (org_id, user_id) VALUES (?, ?)", (o["id"], u["id"]))
            log_action(con, None, "ako_review", f"org:{o['id']}", json.dumps({"user": u["id"], "on": not args[3:]}))
        print(f"{args[1]}: {args[2]} {'no longer reviews' if args[3:] else 'reviews'} its packages")
    elif cmd == "ako-preview" and len(args) == 2:  # the applicants' reminders with sample data, before AKO_REMIND goes on
        uid, t = _user(con, args[1])["id"], now()
        with db.tx(con):
            for kind in ("ako_linked", "ako_d1", "ako_h1"):
                notify(con, uid, kind, f"p{t}")
        print("queued 3")
    elif cmd == "auto-publish" and len(args) == 3 and args[2] in ("on", "off"):
        with db.tx(con):
            o = one(con, "SELECT id FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such org")
            con.execute("""INSERT INTO org_flags (org_id, auto_publish) VALUES (?, ?)
                ON CONFLICT (org_id) DO UPDATE SET auto_publish = excluded.auto_publish""", (o["id"], int(args[2] == "on")))
            log_action(con, None, "org_auto_publish", f"org:{o['id']}", json.dumps({"on": args[2] == "on"}))
        print(f"{args[1]}: auto-publish {args[2]}")
    elif cmd == "org-logo" and len(args) == 3:
        _org_logo(con, args[1], args[2], Path(cfg.db_path).resolve().parent / "media")
    elif cmd == "logos-trim" and args[1:] in ([], ["--apply"]):
        _logos_trim(con, Path(cfg.db_path).resolve().parent / "media", "--apply" in args)
    elif cmd == "rename" and len(args) == 3 and args[2].strip():  # e.g. "Moments" without its sparkles
        o = one(con, "SELECT id, name FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such club")
        con.execute("UPDATE orgs SET name = ? WHERE id = ?", (args[2].strip(), o["id"]))
        print(f"{args[1]}: {o['name']} -> {args[2].strip()}")
    elif cmd in ("org-award", "org-award-del") and len(args) == 4 and args[2].isdigit():
        from .logic.clubs import set_award
        key = args[1].strip()
        o = one(con, "SELECT id, name FROM orgs WHERE id = ?", int(key)) if key.isdigit() else \
            one(con, "SELECT id, name FROM orgs WHERE slug = ? OR name = ? ORDER BY slug = ? DESC LIMIT 1", key, key, key)
        if not o:
            sys.exit(f"{key}: no such organization (see `orgs`)")
        on = cmd == "org-award"
        try:
            done = set_award(con, None, o["id"], int(args[2]), args[3], on)
        except ApiError:
            sys.exit("year: 2000-2100; title: 1-80 characters, one line")
        print(f"{o['name']}: {'added' if on else 'removed'} {args[2]} {args[3].strip()!r}" if done else f"{o['name']}: {'already has' if on else 'has no'} {args[2]} {args[3].strip()!r}")
    elif cmd == "org-role" and len(args) in (3, 4) and args[1].isdigit():
        from .logic.teams import SLOT, _also, normalize_role, role_tr
        try:
            titles = {k: _also({k: x}, k) for k, x in zip(("ru", "kk"), args[2:])}
        except ApiError:
            sys.exit("a title is 24 characters at most")
        if not all(titles.values()):
            sys.exit("a title can't be empty")
        rid = int(args[1])
        with db.tx(con):
            r = one(con, "SELECT * FROM org_roles WHERE id = ?", rid) or sys.exit(f"{rid}: no such role")
            if r["fixed"]:
                sys.exit(f"{rid}: Vice and Head keep their names")
            if r["src"] is None:
                normalize_role(con, r)
                r = one(con, "SELECT * FROM org_roles WHERE id = ?", rid)
            src, hand = role_tr(r)  # the typed language is never the translator's already (queues.ai_save)
            try:
                con.execute(f"UPDATE org_roles SET {', '.join(SLOT[k] + ' = ?' for k in titles)}, hand = ? WHERE id = ?",
                            (*titles.values(), ",".join(sorted(hand | set(titles) - {src})), rid))
            except sqlite3.IntegrityError:
                sys.exit(f"{titles['ru']}: another role of this club has this title")
            log_action(con, None, "org_role_fix", f"org:{r['org_id']}", json.dumps({"role": rid, "old": {k: r[SLOT[k]] for k in titles}, "new": titles}, ensure_ascii=False))
        print(f"role {rid}: " + ", ".join(f"{k} {r[SLOT[k]]} -> {x}" for k, x in titles.items()))
    elif cmd == "role" and len(args) == 4:
        u, role = _user(con, args[1]), args[3]
        o = one(con, "SELECT * FROM orgs WHERE slug = ?", args[2]) or sys.exit(f"{args[2]}: no such club")
        if role not in (*RANK, "none"):
            sys.exit("role: member, head, vice, president or none")
        set_role(con, None, u["id"], o["id"], role, "cli")  # one president per club: the old one steps down to vice
        student = one(con, "SELECT 1 FROM students WHERE user_id = ?", u["id"])
        print(f"@{u['tg_username'] or u['tg_id']} → {role} in {o['slug']}" + ("" if student else " (counts after they sign in with KBTU)"))
    elif cmd == "links" and len(args) >= 2:
        links = args[2:]
        if len(links) > 6 or any(not re.fullmatch(r"https://[^\s]{4,300}", x) for x in links):
            sys.exit("links: up to 6, each https://…")
        if not con.execute("UPDATE orgs SET links = ? WHERE slug = ?", (json.dumps(links), args[1])).rowcount:
            sys.exit(f"{args[1]}: no such club")
        print(f"{args[1]}: {len(links)} link(s)")
    elif cmd == "feeds" and len(args) == 1:
        from . import instagram, mirror, tiktokfeed, youtube
        for name, f in (("youtube", youtube.feed), ("instagram", instagram.feed)):
            t = f.tally(con)
            state = "" if name == "youtube" else " (off: no Graph credentials or Instagram cookies)" if not instagram.enabled(cfg) \
                else " (paused)" if instagram.paused(con, now()) else ""
            print(f"{name}{state}: {t['links']} link(s), {t['read']} read, {t['found']} found, {t['posts']} post(s)")
        t = mirror.socials(con)
        print(f"telegram: {t['public']} public channel(s), {t['mirrored']} mirrored, {t['not_mirrored']} not mirrored"
              f"; {t['invites']} invite link(s)")
        t = tiktokfeed.feed.tally(con)
        print(f"tiktok{'' if cfg.tiktok else ' (off: TIKTOK unset)'}: {t['links']} link(s), {t['read']} read, {t['found']} found, {t['posts']} post(s)")
    elif cmd in ("honor", "honor-off"):
        from .logic.profiles import grant, take_back
        confirmed = args[1:2] == ["--yes"]
        if confirmed:
            args = [cmd, *args[2:]]
        if len(args) < 2 or (cmd == "honor-off" and len(args) != 2):
            sys.exit("honor <user id or @username> [reason] | honor-off <user id or @username>")
        who = args[1]
        if re.fullmatch(r"id:[0-9]+", who):
            matches = rows(con, "SELECT id FROM users WHERE id = ? AND tg_id > 0", who[3:])
        elif who.isascii() and who.isdecimal():
            matches = rows(con, "SELECT id FROM users WHERE (id = ? OR tg_id = ?) AND tg_id > 0", who, who)
        elif who.startswith("@") and len(who) > 1:
            matches = rows(con, "SELECT id FROM users WHERE tg_username = ? COLLATE NOCASE AND tg_id > 0", who[1:])
        else:
            sys.exit("expected a user id or @username")
        if len(matches) != 1:
            sys.exit("no unique match for that account; use id:<app user id> or @username")
        uid = matches[0]["id"]
        _confirm(f"{cmd} for app user {uid}", confirmed)
        try:
            with db.tx(con):
                owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0")
                if not owner:
                    sys.exit("no active creator admin")
                v = Viewer(owner[0], "admin", True)
                if cmd == "honor":
                    grant(con, v, uid, "honor", reason=" ".join(args[2:]))
                    undo = ["honor-off", f"id:{uid}"]
                else:
                    prior = take_back(con, v, uid, "honor")["reason"]
                    undo = ["honor", f"id:{uid}"] + ([prior] if prior else [])
            print("Undo with", shlex.join(undo))
        except ApiError as e:
            sys.exit(f"refused: {e.code} {e.message}".strip())
    elif cmd == "founder" and len(args) == 2:
        u = _user(con, args[1])
        _confirm(f"Make Telegram {u['tg_id']} the sole Creator", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            con.execute("UPDATE users SET is_founder = (id = ?)", (u["id"],))  # one Creator
            log_action(con, None, "founder", f"user:{u['id']}")
        print(f"@{u['tg_username'] or u['tg_id']} is the Creator")
    elif cmd in ("look-grant", "look-revoke") and len(args) == 3 and (args[2] in ARCHIVE or args[2] == "all-dota"):
        u = _user(con, args[1])
        looks = [x for x in ARCHIVE if x.startswith("dota_")] if args[2] == "all-dota" else [args[2]]
        with db.tx(con):
            u = _confirmed_user(con, u)
            for x in looks:
                if cmd == "look-grant":
                    con.execute("INSERT OR IGNORE INTO look_grants (user_id, look) VALUES (?, ?)", (u["id"], x))
                else:
                    con.execute("DELETE FROM look_grants WHERE user_id = ? AND look = ?", (u["id"], x))
            log_action(con, None, cmd, f"user:{u['id']}", json.dumps({"looks": looks}))
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("granted " if cmd == "look-grant" else "revoked ") + ", ".join(looks))
    elif cmd == "mark" and len(args) == 3 and args[2] in ("idea", "none"):
        u = _user(con, args[1])
        with db.tx(con):
            if args[2] != "none":
                con.execute("UPDATE users SET mark = NULL WHERE mark = ?", (args[2],))  # one person each
            con.execute("UPDATE users SET mark = ? WHERE id = ?", (None if args[2] == "none" else args[2], u["id"]))
        print(f"@{u['tg_username'] or u['tg_id']}: mark {args[2]}")
    elif cmd == "move" and (len(args) == 3 or args[3:] == ["--merge-credits"]):  # the owner checked both Telegrams with the student: no in-app proof to phish
        a, b = _user(con, args[1]), _user(con, args[2])
        _confirm(f"Move the account from Telegram {a['tg_id']} to {b['tg_id']}", confirmed)
        with db.tx(con):
            a, b = _confirmed_user(con, a), _confirmed_user(con, b)
            try:  # the transaction rolls back on a refusal: nothing moved
                move.move(con, a, b, merge=len(args) == 4)
            except ValueError as exc:
                sys.exit(f"refused: {exc}")
            log_action(con, None, "account_move", f"user:{a['id']}", json.dumps({"other": b["id"]}))
        print(f"moved: the account is on @{b['tg_username'] or b['tg_id']} now (run move again the other way to undo)")
    elif cmd == "unlink" and len(args) == 2:  # the card number stays (users.card_no): signing in again gets it back
        u = _user(con, args[1])
        _confirm(f"Unlink the KBTU account from Telegram {u['tg_id']}", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            n = con.execute("DELETE FROM students WHERE user_id = ?", (u["id"],)).rowcount
            con.execute("DELETE FROM schedule_classes WHERE user_id = ?", (u["id"],))
            # a fresh start: staff again only by staff-ok (or DMP's list, added again)
            if con.execute("DELETE FROM staff_ok WHERE user_id = ?", (u["id"],)).rowcount + con.execute(
                    "DELETE FROM dmp_list WHERE tg_id = ?", (u["tg_id"],)).rowcount:
                log_action(con, None, "staff_ok_revoke", f"user:{u['id']}", json.dumps({"by": "unlink"}))
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("unlinked, signing in with KBTU links again" if n else "wasn't linked"))
    elif cmd == "dmp" and args[1:] == ["list"]:  # by the id alone (a username can be stale); signed in: confirmed by Microsoft
        for r in rows(con, """SELECT d.*, u.tg_first_name, s.user_id AS signed FROM dmp_list d LEFT JOIN users u ON u.tg_id = d.tg_id
                LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0 ORDER BY d.id"""):
            who = " = ".join(x for x in ("@" + r["tg_username"] if r["tg_username"] else "", str(r["tg_id"] or "")) if x)
            print(who + (f" ({r['tg_first_name']})" if r["tg_first_name"] else "") + ": "
                  + ("waiting: binds to whoever opens the app with this username first" if r["tg_id"] is None
                     else "signed in" if r["signed"] else "greeted" if r["greeted_at"] else "not greeted yet"))
    elif cmd == "dmp" and len(args) > 2 and args[1] in ("add", "del"):
        keys = []
        for w in (a.strip() for a in args[2:]):  # the whole batch checked before anything is written
            if re.fullmatch(r"[1-9][0-9]{0,15}", w):
                keys.append(("tg_id", int(w)))
            elif re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,31}", w):
                keys.append(("tg_username", w.lstrip("@")))
            else:
                sys.exit(f"not a Telegram id or @username: {w!r}")
        undone = 0
        with db.tx(con):
            if args[1] == "add":
                n = sum(con.execute(f"INSERT OR IGNORE INTO dmp_list ({c}, added_at) VALUES (?, ?)", (x, now())).rowcount for c, x in keys)
            else:  # by id: its waiting username row too (one person, one removal)
                gone = [t for c, x in keys for (t,) in con.execute(
                    "DELETE FROM dmp_list WHERE tg_id = ? OR tg_id IS NULL AND tg_username = (SELECT tg_username FROM users WHERE tg_id = ?) RETURNING tg_id"
                    if c == "tg_id" else "DELETE FROM dmp_list WHERE tg_username = ? RETURNING tg_id", (x, x) if c == "tg_id" else (x,)).fetchall()]
                n, ids = len(gone), [t for t in gone if t is not None]
                # the sign-in the list let in goes with it, unless staff-ok still says so
                for (uid,) in rows(con, f"""SELECT id FROM users WHERE tg_id IN ({','.join('?' * len(ids))})
                        AND id NOT IN (SELECT user_id FROM staff_ok)""", *ids) if ids else []:
                    undone += _staff_undo(con, uid)
            log_action(con, None, f"dmp_{args[1]}", "dmp_list", json.dumps({"n": n, **({"undone": undone} if undone else {})}))
        print(f"{n} {'added' if args[1] == 'add' else 'removed'}" + (f" ({undone} sign-in undone)" if undone else "")
              + f", {one(con, 'SELECT COUNT(*) FROM dmp_list')[0]} on the list")
    elif cmd == "staff-ok" and args[1:] == ["list"]:
        for r in rows(con, """SELECT u.tg_id, u.tg_username, u.tg_first_name, k.granted_at, s.student_id FROM staff_ok k JOIN users u ON u.id = k.user_id
                LEFT JOIN students s ON s.user_id = u.id ORDER BY k.granted_at"""):
            print(f"@{r['tg_username'] or r['tg_id']} ({r['tg_first_name']}) since {time.strftime('%Y-%m-%d', time.gmtime(r['granted_at']))}: "
                  + ("signed in" if r["student_id"] else "not signed in yet"))
    elif cmd == "staff-ok" and len(args) in (2, 3) and (len(args) == 2 or args[1] == "revoke"):
        u = _user(con, args[-1])
        who = f"@{u['tg_username'] or u['tg_id']}"
        if len(args) == 2:
            s = one(con, "SELECT student_id FROM students WHERE user_id = ?", u["id"])
            if s and not s["student_id"].startswith("staff"):
                sys.exit(f"{who}: signed in as a student already (unlink first, or `staff {who}`)")
            with db.tx(con):
                if con.execute("INSERT OR IGNORE INTO staff_ok (user_id, granted_at) VALUES (?, ?)", (u["id"], now())).rowcount:
                    log_action(con, None, "staff_ok", f"user:{u['id']}")
            print(f"{who}: staff, signs in with Microsoft alone")
        else:
            with db.tx(con):
                n = con.execute("DELETE FROM staff_ok WHERE user_id = ?", (u["id"],)).rowcount
                n += con.execute("DELETE FROM dmp_list WHERE tg_id = ?", (u["tg_id"],)).rowcount  # DMP's list says the same: off it too
                gone = _staff_undo(con, u["id"])  # the next sign-in is a student's
                if n or gone:
                    log_action(con, None, "staff_ok_revoke", f"user:{u['id']}", json.dumps({"row": bool(gone)}))
            print(f"{who}: " + ("revoked" + (", its sign-in undone" if gone else "") if n or gone else "had no staff-ok"))
    elif cmd == "confirm" and len(args) == 2:
        u = _user(con, args[1])
        with db.tx(con):
            n = con.execute("UPDATE students SET manual = 0, verified_at = ? WHERE user_id = ? AND manual = 1", (now(), u["id"])).rowcount
            if n:
                guests.claim(con, u["id"])
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("confirmed" if n else "nothing typed in to confirm"))
    elif cmd == "staff" and len(args) in (4, 5):  # the student ID can't be a real one, so a KBTU sign-in is refused
        u = _user(con, args[1])
        _confirm(f"Make Telegram {u['tg_id']} staff", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            if one(con, "SELECT 1 FROM students WHERE user_id = ?", u["id"]):
                sys.exit(f"@{u['tg_username'] or u['tg_id']}: already signed in with KBTU or staff")
            staff_row(con, u["id"], args[2], args[3], args[4] if len(args) == 5 else None)
        print(f"@{u['tg_username'] or u['tg_id']}: staff, acts as a student")
    elif cmd == "staff" and len(args) == 2:
        u = _user(con, args[1])
        _confirm(f"Convert Telegram {u['tg_id']} to staff and retire their card number", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            s = one(con, "SELECT student_id, consent_version FROM students WHERE user_id = ?", u["id"])
            if not s or is_staff(s):
                sys.exit(f"@{u['tg_username'] or u['tg_id']}: " + ("already staff" if s else "not signed in: use staff <who> <first> <last>"))
            con.execute("UPDATE students SET consent_version = 'staff' WHERE user_id = ?", (u["id"],))
            con.execute("UPDATE users SET card_no = NULL WHERE id = ?", (u["id"],))
            con.execute("DELETE FROM achievement_grants WHERE user_id = ? AND code = 'first50'", (u["id"],))
            log_action(con, None, "staff_convert", f"user:{u['id']}")
        # its number stays a gap: moving the later ones down would hand someone a deleted account's burnt number
        print(f"@{u['tg_username'] or u['tg_id']}: staff now, card {u['card_no']} retired")
    elif cmd == "student" and len(args) == 6:
        u, sid, t = _user(con, args[1]), args[2].upper(), now()
        if not STUDENT_ID.fullmatch(sid) or args[5] not in "123456" or len(args[5]) != 1:
            sys.exit("student id like 24B031234; course 1-6")
        if one(con, "SELECT 1 FROM students WHERE user_id = ? OR student_id = ?", u["id"], sid):
            sys.exit("this person or this student ID is linked already: unlink first")
        with db.tx(con):
            con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at,
                verified_at, synced_at) VALUES (?, ?, ?, ?, ?, 'admin', ?, ?, ?)""", (u["id"], sid, args[3], args[4], int(args[5]), t, t, t))
            guests.claim(con, u["id"])
        print(f"@{u['tg_username'] or u['tg_id']}: student {sid}")
    elif cmd == "fix" and len(args) == 3 and args[2] == "reset":  # support: My data's one-time corrections again
        u = _user(con, args[1])
        with db.tx(con):
            n = con.execute("UPDATE students SET fixed = '', once_was = '{}' WHERE user_id = ?", (u["id"],)).rowcount
            if n:
                log_action(con, None, "identity_fix_reset", f"user:{u['id']}")
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("can correct the student ID and name once more" if n else "not a student"))
    elif cmd == "fix" and len(args) == 4 and args[2] in ("sid", "last", "first", "middle", "last-lat", "first-lat", "middle-lat"):
        u = _user(con, args[1])
        col = {"sid": "student_id", "last": "last_name", "first": "first_name", "middle": "middle_name",
               "last-lat": "last_lat", "first-lat": "first_lat", "middle-lat": "middle_lat"}[args[2]]
        try:
            fix_identity(con, u["id"], col, args[3], admin=True)  # no once, no year rule, no name tolerance; the old value to the audit log
        except ApiError as e:
            sys.exit(f"refused: {e.code} {e.message}".strip())  # sid_taken: unlink the holder first
        print(f"@{u['tg_username'] or u['tg_id']}: {args[2]} changed")
    elif cmd == "stats":  # people are students only: staff aren't counted
        real = f"user_id NOT IN (SELECT user_id FROM students s WHERE {staff_sql()})"
        for name, sql in (("opened the app", "SELECT count(*) FROM users WHERE tg_id > 0"),
                          ("signed in with KBTU", f"SELECT count(*) FROM students WHERE {real}"),
                          ("staff", f"SELECT count(*) FROM students s WHERE {staff_sql()}"),
                          ("clubs", "SELECT count(*) FROM orgs WHERE kind = 'club' AND status = 'active'"),
                          ("official clubs", "SELECT count(*) FROM orgs WHERE kind = 'club' AND status = 'active' AND official"),
                          ("people in a club's team", f"SELECT count(DISTINCT user_id) FROM org_members WHERE {real}"),
                          ("events published", "SELECT count(*) FROM events WHERE status = 'published' AND hidden_at IS NULL"),
                          ("sign-ups (going)", f"SELECT count(*) FROM registrations WHERE status = 'going' AND {real}"),
                          ("came (checked in)", f"SELECT count(*) FROM registrations WHERE checked_in_at IS NOT NULL AND {real}"),
                          ("posts", "SELECT count(*) FROM posts WHERE hidden_at IS NULL"),
                          ("first KBTU sign-in", f"SELECT date(min(verified_at), 'unixepoch', '+5 hours') FROM students WHERE {real}")):
            print(f"{one(con, sql)[0]!s:>10}  {name}")
    elif cmd == "achstats":  # levels set by real numbers, not guesses (some need too many, some too few)
        from .logic.profiles import ACHIEVEMENTS, _counts
        counts = [_counts(con, uid) for (uid,) in rows(con, f"SELECT user_id FROM students s WHERE NOT {staff_sql()}")]
        came = [c for c in counts if c["regular"]]
        print(f"{len(counts)} students, {len(came)} came to an event at least once; each level: share of all / of those who came")
        for code, _, needs, _ in ACHIEVEMENTS:
            if code in ("first50", "creator_laugh", "creator_found", "bugs", "dmp", "init26", "init26f", "sponsor"):
                continue  # given by hand or at sign-in: no counter to tune
            vals = sorted(c[code] for c in counts)
            at = lambda q: vals[min(len(vals) - 1, int(q * len(vals)))] if vals else 0  # noqa: E731
            share = lambda n, of: f"{sum(c[code] >= n for c in of) * 100 / max(1, len(of)):.1f}%"  # noqa: E731
            print(f"{code:>8}  p50 {at(.5)}  p90 {at(.9)}  p99 {at(.99)}  max {vals[-1] if vals else 0}  |  "
                  + "  ".join(f"{n}: {share(n, counts)} / {share(n, came)}" for n in needs))
    elif cmd == "channel-ask" and args[1:] in ([], ["--send"]):  # run it only while meta userbot_ok is fresh
        from . import mirror
        clubs = [o for o in rows(con, """SELECT o.id, o.name, u.id AS uid, u.can_dm, u.banned_at FROM orgs o
                LEFT JOIN org_members m ON m.org_id = o.id AND m.role = 'president' LEFT JOIN users u ON u.id = m.user_id
                WHERE o.kind = 'club' AND o.status = 'active' AND o.can_broadcast = 0 ORDER BY o.name""") if not mirror.has_channel(con, o["id"])]
        nobody = [o["name"] for o in clubs if not o["uid"]]
        mute = [o["name"] for o in clubs if o["uid"] and (not o["can_dm"] or o["banned_at"])]
        asked = {o["id"] for o in clubs if o["uid"] and one(con, "SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'channel_ask' AND ref = ?",
                                                             o["uid"], f"ca:{o['id']}")}
        todo = [o for o in clubs if o["uid"] and o["can_dm"] and not o["banned_at"] and o["id"] not in asked]
        print(f"clubs without a public channel {len(clubs)}: to ask {len(todo)}, asked before {len(asked)}, "
              f"President can't get DMs {len(mute)}, no President {len(nobody)}")
        for title, names in (("to ask", [o["name"] for o in todo]), ("no DMs (Studio shows them the row)", mute), ("no President", nobody)):
            if names:
                print(f"{title}: " + ", ".join(names))
        if "--send" in args:
            for o in todo:
                notify(con, o["uid"], "channel_ask", f"ca:{o['id']}")
            print(f"queued {len(todo)}")
        else:
            print("nothing sent (add --send)")
    elif cmd in ("prefill-import", "prefill-rest") and len(args) == 3 and args[1] == "--list" and re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", args[2]):
        # values never printed: an error names the line, not what's on it
        import csv
        import io
        from .logic.account import PREFILL_COLS, prefill_import, prefill_rest_import
        reader = csv.reader(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8-sig", newline=""))
        try:
            got = list(reader)
        except (csv.Error, UnicodeDecodeError):
            sys.exit(f"line {reader.line_num + 1}: not a UTF-8 CSV line; nothing imported")
        if not got or tuple(c.strip().lower() for c in got[0]) != PREFILL_COLS:
            sys.exit("the first line must be: " + ",".join(PREFILL_COLS))
        for i, r in enumerate(got[1:], 2):
            if len(r) != len(PREFILL_COLS) or r[-1].strip() not in ("0", "1", ""):
                sys.exit(f"line {i}: {len(PREFILL_COLS)} columns wanted, came 0 or 1; nothing imported")
        if len(got) < 2:
            sys.exit("no rows")
        rest = cmd == "prefill-rest"
        try:
            n = (prefill_rest_import if rest else prefill_import)(con, [dict(zip(PREFILL_COLS, r)) for r in got[1:]], args[2])
        except ValueError:
            sys.exit(f"list {args[2]!r}: its rest was stored already, or prefill-import never ran it (run that first)" if rest
                     else f"list {args[2]!r} was imported already: each list runs once (a deleted account's row must not come back)")
        print("  ".join(f"{k} {n.get(k, 0)}" for k in (("rows", "in_prefill", "gone", "matched", "badged", "stored", "sits") if rest else (
            "rows", "kept", "same", "badged", "bad_email", "bad_id", "dup_email", "dup_id", "signed_up", "id_held", "bad_phone"))))
        table = "prefill_rest" if rest else "prefill"
        print(f"{one(con, f'SELECT COUNT(*) FROM {table}')[0]} rows wait in {table}")
    elif cmd == "latin-names" and args[1:] in ([], ["--apply"]):  # counts only, never a name
        from .logic.account import latin_names
        n = latin_names(con, "--apply" in args)
        for k in sorted(n):
            print(f"{n[k]:>8}  {k}")
        print("written" if "--apply" in args else "nothing written (add --apply)")
    elif cmd == "claim" and len(args) == 5 and args[1] == "new" and args[3] == "--until":
        import calendar
        from .logic.profiles import claim_link
        try:  # the end of that day in Almaty (UTC+5)
            token = claim_link(con, args[2], calendar.timegm(time.strptime(args[4], "%Y-%m-%d")) + 86400 - TZ)
        except (ValueError, ApiError):
            sys.exit("claim new <init26 | creator_laugh | creator_found> --until YYYY-MM-DD (today or later; the owner set: founder)")
        print(f"https://t.me/{cfg.bot_username}?startapp=gl_{token}")
        print(f"until {args[4]} 23:59 Almaty; to stop it early: claim close {token}")
    elif cmd == "claim" and len(args) == 3 and args[1] == "close":
        n = con.execute("UPDATE grant_links SET expires_at = ? WHERE token = ? AND multi = 1 AND expires_at > ?", (now(), args[2], now())).rowcount
        print("closed" if n else "no open claim link with that token")
    elif cmd == "meeting" and len(args) == 7 and args[1] == "new" and CLI_ID.fullmatch(args[4]):
        from .logic import create_event, publish_event
        at = _almaty_time(args[3])
        try:
            with db.tx(con):
                boss = one(con, "SELECT id FROM users WHERE is_founder = 1")
                org = one(con, "SELECT id FROM orgs WHERE slug = 'dmp'")
                if not boss or not org:
                    sys.exit("needs the creator and the dmp office")
                v = Viewer(boss[0], "admin", True, staff_org=org[0])
                e = create_event(con, v, org[0], {"title": args[2], "startsAt": at, "endsAt": at + int(args[4]) * 60, "place": args[5],
                                                  "description": args[6], "emoji": "megaphone_3d", "color": "#2F5BEA", "visibility": "leaders", "leadersFrom": "head", "seats": None})
                publish_event(con, v, e["id"])
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        print(f"published event {e['id']}")
    elif cmd == "event" and args[1:2] == ["new"] and (len(args) == 3 and gz is not None or len(args) == 5 and args[3] == "--json"):
        try:
            raw = gz if gz is not None else getattr(sys.stdin, "buffer", sys.stdin).read(EVENT_STDIN + 1) if args[4] == "-" else Path(args[4]).read_bytes()
        except OSError:
            sys.exit(f"{args[4]}: can't read it")
        _event_new_quiet(con, cfg, args[2], raw)
    elif cmd == "event" and args[1:2] == ["edit"] and (len(args) == 3 and gz is not None or len(args) == 5 and args[3] == "--json"):
        try:
            raw = gz if gz is not None else getattr(sys.stdin, "buffer", sys.stdin).read(EVENT_STDIN + 1) if args[4] == "-" else Path(args[4]).read_bytes()
        except OSError:
            sys.exit(f"{args[4]}: can't read it")
        _event_edit(con, cfg, args[2], raw)
    elif cmd == "event" and len(args) == 3 and args[1] == "list":
        org = one(con, "SELECT id FROM orgs WHERE slug = ?", args[2]) or sys.exit(f"no club {args[2]!r} (see `orgs`)")
        for e in rows(con, "SELECT id, status, starts_at, title FROM events WHERE org_id = ? ORDER BY starts_at DESC", org[0]):
            print(e["id"], e["status"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(e["starts_at"] + TZ)), e["title"], sep="\t")
    elif cmd == "event" and len(args) == 3 and args[1] in ("create", "publish"):
        from .logic import publish_event
        boss = one(con, "SELECT id FROM users WHERE is_founder = 1")
        if not boss:
            sys.exit("needs the creator (`founder`)")
        try:
            if args[1] == "publish":
                e = one(con, "SELECT org_id FROM events WHERE id = ?", int(args[2])) if CLI_ID.fullmatch(args[2]) else None
                if not e:
                    sys.exit("no such event")
                with db.tx(con):
                    publish_event(con, Viewer(boss[0], "admin", True, staff_org=e["org_id"]), int(args[2]))
                    log_action(con, boss[0], "staff_event", f"event:{int(args[2])}", json.dumps({"do": "publish", "via": "server"}))
                print(f"published {int(args[2])}")
                return
            org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", args[2])
            if not org:
                sys.exit(f"no active club {args[2]!r} (see `orgs`)")
            body = _event_input(gz)  # a refused event keeps no cover row or public file
            print(f"draft {_staged_event(con, cfg, Viewer(boss[0], 'admin', True, staff_org=org[0]), org[0], body, body, 'cover')}")
        except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    elif cmd == "casting" and len(args) == 4 and args[1] == "from-event" and CLI_ID.fullmatch(args[2]):
        # Reuse the casting post text, cover and place for its event without sending a follower notification.
        from .logic.newsfeed import _casting_input
        until = _almaty_time(args[3])
        try:
            with db.tx(con):
                e = one(con, "SELECT * FROM events WHERE id = ?", int(args[2]))
                if not e or not e["place"]:
                    sys.exit("no such event, or it has no place")
                boss = one(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'president'", e["org_id"]) or one(con, "SELECT id FROM users WHERE is_founder = 1")
                if not boss:
                    sys.exit("needs the club's president or the creator")
                t = now()
                start, end, place = _casting_input({"from": t, "to": until, "place": e["place"]})
                if one(con, "SELECT 1 FROM posts WHERE org_id = ? AND hidden_at IS NULL AND casting_cancelled_at IS NULL AND casting_to > ?", e["org_id"], t):
                    sys.exit("this club already has a casting on")
                pid = con.execute("""INSERT INTO posts (org_id, author_id, audience, title, body, photo_file_id, created_at, casting_from, casting_to, casting_place)
                    VALUES (?, ?, 'public', ?, ?, ?, ?, ?, ?, ?)""", (e["org_id"], boss[0], e["title"], e["description"][:2000], e["cover_file_id"], t, start, end, place)).lastrowid
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        print(f"casting post {pid}")
    elif cmd == "meeting" and len(args) in (3, 4) and args[1] == "call" and args[2].isdigit() and args[3:] in ([], ["--test"], ["--send"]):
        from .logic.organizing import _invited_leaders
        e = one(con, """SELECT e.* FROM events e JOIN orgs o ON o.id = e.org_id AND o.slug = 'dmp'
            WHERE e.id = ? AND e.status = 'published' AND e.visibility = 'leaders' AND e.starts_at > ?""", int(args[2]), now())
        if not e:
            sys.exit("no upcoming DMP leaders meeting with that id")
        if args[3:] == ["--test"]:
            with db.tx(con):
                for (uid,) in rows(con, "SELECT id FROM users WHERE is_founder = 1"):
                    notify(con, uid, "meet_call", f"mc:{e['id']}:test{int(time.time())}")
            print("queued to the creator")
        else:
            ref = f"mc:{e['id']}"
            told = {r[0] for r in rows(con, "SELECT user_id FROM bot_outbox WHERE kind = 'meet_call' AND ref = ?", ref)}
            to = [r[0] for r in _invited_leaders(con, e) if r[0] not in told]
            if args[3:]:
                with db.tx(con):
                    for uid in to:
                        notify(con, uid, "meet_call", ref, after=max(now(), e["starts_at"] - 3600))
            print(f"club boards invited, not told yet: {len(to)}" + (" (queued for an hour before)" if args[3:] else " (dry run)"))
    elif cmd == "fill-categories" and len(args) == 1:
        import asyncio
        import httpx
        from . import ai

        async def fill():
            async with httpx.AsyncClient() as http:
                return await ai.fill_categories(con, cfg, http)
        print("filled %d, left empty %d" % asyncio.run(fill()))
    elif cmd == "photo-call" and len(args) in (2, 3) and CLI_ID.fullmatch(args[1]) and args[2:] in ([], ["--send"]):
        e = one(con, "SELECT id, title FROM events WHERE id = ? AND status = 'published'", int(args[1]))
        if not e:
            sys.exit("no published event with that id")
        to = [r[0] for r in rows(con, """SELECT r.user_id FROM registrations r JOIN users u ON u.id = r.user_id WHERE r.event_id = ?
            AND r.checked_in_at IS NOT NULL AND u.can_dm = 1 AND u.banned_at IS NULL AND u.tg_id > 0
            AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = 'photo_call' AND b.ref = ?)""", e["id"], f"ph2:{e['id']}")]
        if args[2:]:
            with db.tx(con):
                for uid in to:
                    notify(con, uid, "photo_call", f"ph2:{e['id']}")
        print(f"{e['title']!r}: came and not called yet {len(to)}" + (" (queued)" if args[2:] else " (dry run; --send queues)"))
    elif cmd == "errors":
        from . import server_errors
        days = 7
        if args[1:]:
            if len(args) != 3 or args[1] != "--days" or not re.fullmatch(r"[0-9]{1,2}", args[2]):
                sys.exit(f"usage: admin errors [--days 1..{server_errors.DAYS}]")
            days = int(args[2])
            if not 1 <= days <= server_errors.DAYS:
                sys.exit(f"--days must be between 1 and {server_errors.DAYS}")
        grouped = server_errors.groups(con, days)
        for route, frame, count in grouped:
            print(count, route, frame, sep="\t")
        if not grouped:
            print("No server errors in that time range.")
    elif cmd in ("stats-week", "stats-layout", "stats-usage") and len(args) <= 1 + (cmd != "stats-week") and all(a.isdigit() for a in args[1:]):
        from .logic import stats
        days = int(args[1]) if args[1:] else 7
        print(stats.week(con) if cmd == "stats-week" else stats.layout(con, days) if cmd == "stats-layout"
              else texts.bot_message("en", "usage_week", **stats.fields(con, days))[0])
    elif cmd == "vol" and args[1:2] == ["import"] and len(args) >= 3:
        _vol_import(con, args[2:])
    elif cmd == "vol" and args[1:] == ["autolink"]:
        org = vol.org_id(con) or sys.exit("VOLUNTEERS is off or names no club")
        print(f"linked {vol.autolink(con, org)}")
    elif cmd == "vol" and args[1:] == ["batches"]:
        for b in rows(con, "SELECT * FROM vol_batches ORDER BY id"):
            print(b["id"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(b["created_at"] + TZ)), "undone" if b["undone_at"] else "", b["source"], b["counts"])
    elif cmd == "vol" and len(args) == 3 and args[1] == "undo" and args[2].isdigit():
        org = vol.org_id(con) or sys.exit("VOLUNTEERS is off or names no club")
        try:
            print(vol.undo(con, org, int(args[2])))
        except ApiError:
            sys.exit(f"no batch {args[2]} to undo")
    elif cmd in ("appeals", "help") and len(args) >= 2:  # SG's appeals queue, or the help desk (desk "help")
        from .logic import appeals, stats
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin'") \
            or sys.exit("no owner (the founder admin) yet" + (": the audit log needs who did it" if cmd == "appeals" else ""))
        if args[1] in ("grant", "revoke") and len(args) == 3:
            u = _user(con, args[2])
            appeals.grant(con, owner[0], u["id"], args[1] == "grant", "sg" if cmd == "appeals" else "help")
            print(f"{args[1]}: @{u['tg_username'] or '-'} {u['tg_first_name']}")
        elif args[1] == "list":
            for u in rows(con, f"""SELECT u.tg_id, u.tg_username, u.tg_first_name FROM {'appeal_staff' if cmd == 'appeals' else 'help_staff'} a
                    JOIN users u ON u.id = a.user_id ORDER BY a.at"""):
                print(f"{u['tg_id']:>12}  @{u['tg_username'] or '-':<20} {u['tg_first_name']}")
        elif cmd == "help":
            sys.exit(__doc__)
        elif args[1] == "reveal" and len(args) == 3 and args[2].isdigit():
            p = appeals.reveal(con, owner[0], int(args[2])) or sys.exit(f"appeal {args[2]}: none (deleted, or its author deleted the account)")
            u = one(con, "SELECT tg_id, tg_username FROM users WHERE id = ?", p["id"])
            print(f"appeal {args[2]}: {p['first_name'] or p['tg_first_name']} {p['last_name'] or ''}  @{u['tg_username'] or '-'}  tg {u['tg_id']}")
        elif args[1] == "funnel" and len(args) <= 3 and all(a.isdigit() for a in args[2:]):
            days = int(args[2]) if args[2:] else 30
            day = stats._today() + 1
            for k in stats.APPEALS:
                print(f"{k:<10} {one(con, 'SELECT COALESCE(SUM(n), 0) FROM usage_days WHERE key = ? AND day >= ?', k, day - days)[0]}")
            for m in appeals.months(con):
                print(m["month"], m["total"], " ".join(f"{k} {n}" for k, n in sorted(m["topics"].items())))
        else:
            sys.exit(__doc__)
    elif cmd == "reveal" and len(args) == 4 and args[1].isdigit() and args[2] == "--reason":
        from .logic import fchannel
        reason = args[3].strip() or sys.exit("--reason: why, in words")
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0") \
            or sys.exit("no owner (an active founder admin)")
        p = fchannel.reveal(con, owner[0], int(args[1]), reason) or sys.exit(f"post {args[1]}: no anonymous post (gone, signed, or its author deleted the account)")
        print(f"post {args[1]}: {p['tg_first_name']} {p['tg_last_name'] or ''}  @{p['tg_username'] or '-'}")
    elif cmd == "chatsync":
        _chatsync(con, cfg, args[1:])
    elif cmd == "redelete":
        con.execute("DELETE FROM web_sessions")  # a restored copy must not bring signed-out sessions back
        n, total = replay_deletions(con)
        print(f"{n} deleted again ({total} in deletions.log)")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
