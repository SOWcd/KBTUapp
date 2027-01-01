"""Pilot setup by hand: the owner creates clubs and presidents himself (CONTEXT, priority 6). From server/:

  .venv/bin/python -m kbtu.admin mc whitelist                        private nick,code CSV on stdout for server sync
  .venv/bin/python -m kbtu.admin users                                  who opened the app
  .venv/bin/python -m kbtu.admin gpaquest key                          GPA Quest's sign-in: our PUBLIC key as a JWK, for the game
  .venv/bin/python -m kbtu.admin gpaquest export USER_ID                what is kept about that person for it and other apps signed in to (oidc.py)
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
  .venv/bin/python -m kbtu.admin grant bug [--yes] <@username | telegram id> "<note>"   Bug hunter +1, as the creator in
                                Admin (audited, the bot's card on a new level); shows who and the count first, then asks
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
                                a button to the deployment's /android.html (play_live: to the app's Google Play page), only to
                                people seen on Android in the last 90 days who never opened the installed Google Play app; the
                                same rules as broadcast
  .venv/bin/python -m kbtu.admin android-welcome <@who> | on [--dry] | off   the bot's one thanks on the installed Android
                                app's first launch: <@who> a preview; on (after the creator's yes) also thanks whoever
                                opened it before; off stops new ones
  .venv/bin/python -m kbtu.admin newcomer-notices <@who> | on | off   the one day-two notice to a newcomer who has not come back:
                                <@who> a preview to that person alone; on needs forum-notices on too; off stops what waits
  .venv/bin/python -m kbtu.admin forum [free | threat | private | sexual | help on|off]   the Forum's switches, all on by
                                default; alone: what is on. free on: no text is refused for links, names, numbers, length or
                                repeats, and nobody is messaged about a doubt; off: every old rule is
                                back. The other four count while free is on: a threat, someone's private data, sexual words
                                about a person hide at once (off: they stay up with a note in Admin); help: no AI answer to a
                                person in distress
  .venv/bin/python -m kbtu.admin bday [on | off]   the birthday card, off by default (logic/bday.py): the card, its signing and
                                the greetings in the chats that asked; alone: on or off, and how many chats greet
  .venv/bin/python -m kbtu.admin friend-write [on | off | export USER_ID]   Write on a friend's profile (logic/friend_contact.py), off by default: the
                                button, the question, opening a username and both notices; off: a No, taking a Yes back and
                                the export still work. Only turn on after the owner approves the wording
                                export: what is kept of one person, as JSON, on their request
  .venv/bin/python -m kbtu.admin forum clubs on|off   posts and answers signed as a club, by whoever may write that club's
                                posts; off by default: no new ones, the ones out stay
  .venv/bin/python -m kbtu.admin forum-streak flame | medal | off   the flame by a name: days in a row with a signed post or
                                comment in the Forum (never masked words); medal: its medal too; off (the default)
  .venv/bin/python -m kbtu.admin forum-notices on | off | stats | dry   smart Forum notices (logic/fchannel_notices.py), off
                                by default: on (after the owner's yes) one post worth joining a day at most, in
                                place of the hot post, and masked authors hear 1 to 3 minutes late; off drops what waits.
                                stats: four weeks, counts only; dry: how many would go today, by shape
  .venv/bin/python -m kbtu.admin recap on | staff | off   the semester recap: everyone; the app's admins and moderators
                                alone (to look at it on prod); off (the default). Sends nothing to anyone
  .venv/bin/python -m kbtu.admin join [a | b | off | notice on|off | offer on|off]   the app's asks to come into its Telegram channel and group
                                and the Forum's channel (logic/appchats.py): a, a row in the page's flow; b, a sheet; off (the
                                default). notice on: the Forum's ask offers the phone's own notices too; only once a notice
                                about new posts exists. offer on: once after a successful sign-up, off by default.
                                Sends nothing to anyone. Alone: the switches and the counts so far
  .venv/bin/python -m kbtu.admin question add "<text>" "<option>" "<option>" ... | list | drop <id> | on | off   the Forum's
                                daily question, signed "KBTU App": one waiting poll (2-6 options) a day at 19:00 Almaty, in the
                                app and the channel; list: what waits and what went out; drop: a waiting one; off by default
  .venv/bin/python -m kbtu.admin forum-answers on|off   invite a few helpers to unanswered questions; off by default.
                                Only turn on after the owner approves fch_answer in all three languages; off cancels pending sends.
  .venv/bin/python -m kbtu.admin team add|del <@username | telegram id>   People of the app's Team (core developers), audited
  .venv/bin/python -m kbtu.admin credit add <telegram id | uid:app user id | gh:login> <idea | find | code> "<ru>" "<kk>" "<en>" [--gh <login>] [--quiet]   "People of the app"
                                (logic/credits.py): a line in OUR words about what they gave (an account isn't needed;
                                gh:login: a pull request's author, listed under the public login; --gh: the same person's
                                login beside a Telegram id, on their named card; a name and face only after the person's own
                                yes: `credit ask`, then the app's sheet; changed in Settings);
                                --quiet keeps both recorded and shipped bot notices silent, even after enabling the switch;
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
  .venv/bin/python -m kbtu.admin event-link <event id> <https url>   set or change an event's "register elsewhere" link (an organizer's ask:
                                tickets sold in a Telegram DM, say); its sign-up in the app closes
  .venv/bin/python -m kbtu.admin play-demo [revoke]   the store reviewers' link to the made-up demo account (PLAY_DEMO on;
                                android/README.md); revoke signs every demo session out (after changing PLAY_DEMO)
  .venv/bin/python -m kbtu.admin play-demo unseed   the tickets to real events the demo account was given before Dec 2026: all back
                                (its tickets are made up in the browser now)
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
  .venv/bin/python -m kbtu.admin invite-link "<name>"   an invite link of its own for a contact, a channel or a poster:
                                prints its t.me link (the same name again: the same link); who came by each link and what
                                they did, in whole fives counted each night (a new link shows from the next one): Admin -> Statistics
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
  .venv/bin/python -m kbtu.admin appeals reveal <appeal id> --reason "<why>"   the author (an anonymous one's too): the creator alone,
                                the reason required, audited (counted in the app's "revealed" number)
  .venv/bin/python -m kbtu.admin reveal <forum post id> --reason "<why>"   an anonymous forum post's author (Telegram name and
                                @username): the creator alone, the reason required, audited (the app's "revealed" count); no button in the app.
                                The reason is kept for good: the kind of violation, never a person's name
  .venv/bin/python -m kbtu.admin help grant|revoke|list [<@username | telegram id>]   the help desk (KRI's questions handed to a person; ASK)
  .venv/bin/python -m kbtu.admin chatsync link <club slug> <chat id> main | dept "<department tag>"   a club's Telegram chat
                                mirrored into its members (CHAT_SYNC=1; the bot an admin there): main = the membership, dept =
                                that department (logic/chatsync.py). chatsync list | chatsync unlink <chat id>
  .venv/bin/python -m kbtu.admin chatsync auto                   the main groups linked by themselves, and those in doubt (logic/chatauto.py)
  .venv/bin/python -m kbtu.admin chatsync run <chat id> [--apply]   a sweep by the server's bot (resumes after a restart; a
                                paused link runs again): without --apply a dry run; waits and prints counts only, never names
  .venv/bin/python -m kbtu.admin redelete [--yes]                after restoring a copy, before starting the app: replay erasures,
                                removed Apple sign-ins, deletions asked for or called off and certificate status changes;
                                remove from media/ what was deleted before the copy; sign browsers out; hold back the
                                messages that were due (restore.py). First stop the app and remove kbtu.db-wal and
                                kbtu.db-shm: SQLite would write a leftover one over the copy. Then put media/, receipts/ and
                                the newest surviving deletions.log with its matching deletions.salt beside the database, even
                                for a snapshot from before the first deletion: the copy's own journal only covers changes
                                present when that copy was taken, the newest is the bucket's last journal/ object. A copy made
                                by db.copy gets all of this at the app's start too; an older one only here. A single post,
                                comment or photo deleted after the copy is in no journal: it comes back. The log names the
                                accounts whose old sign-in was taken back: their owners confirm KBTU again in Telegram, or
                                `move '#<account id>' @new`.

A role counts once the person has signed in with KBTU or is staff (only students act). Role changes go to
the audit log. Prints Telegram names only, never the KBTU profile."""
from __future__ import annotations

import hmac
import json
import sys

from . import (
    admin_accounts,
    admin_checkin,
    admin_common as cli,
    admin_events,
    admin_maintenance,
    admin_messages,
    admin_orgs,
    admin_recognition,
    config,
    db,
    media,
    restore,
)
from .admin_common import EVENT_STDIN as EVENT_STDIN
from .admin_common import print
from .admin_messages import PLAY_URL as PLAY_URL, _broadcast as _broadcast, _notice_key as _notice_key
from .logic import guests, replay_deletions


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
        cli._confirm("Replay account deletions, remove pictures deleted before this copy, hold back its due messages and sign out all web sessions", confirmed)
        db.init(cfg.db_path)  # the restored file can predate tables that erasure now covers
    con = db.connect(cfg.db_path)
    from .logic import mc_smp, vol
    mc_smp.ORG = cfg.mc_smp_org if cfg.enable_mc_smp else ""
    vol.ORG, vol.KEY = cfg.volunteers, vol.key(cfg)  # as app.create: a deletion here hashes the same
    guests.KEY = hmac.digest(cfg.token_key, b"kbtu-guest-name", "sha256")
    if cmd == "spring":
        from . import admin_spring
        print(json.dumps(admin_spring.run(con, cfg, args), ensure_ascii=False))
        return
    if cmd == "gpaquest":  # GPA Quest's sign-in (logic/gpaquest.py): the public key only, or what is kept about one person
        from .logic import gpaquest, oidc
        if args == ["gpaquest", "key"]:
            print(json.dumps(gpaquest.public_jwk(cfg.token_key)))
        elif len(args) == 3 and args[1] == "export" and args[2].isascii() and args[2].isdigit():
            if not 0 < (uid := int(args[2])) <= 2**53 - 1 or not con.execute("SELECT 1 FROM users WHERE id = ?", (uid,)).fetchone():
                sys.exit("gpaquest export: no such user id")  # a Telegram id by mistake is not "nothing kept"
            print(json.dumps({**gpaquest.export_account(con, uid), **oidc.export_account(con, uid)}))
        else:
            sys.exit("usage: admin gpaquest key | export USER_ID")
        return
    if cmd == "mc":
        if args != ["mc", "whitelist"]:
            sys.exit("usage: admin mc whitelist")
        from .logic import mc_smp
        sys.stdout.write(mc_smp.whitelist(con, cfg))
        return
    gz = cli._gz_arg(args)
    if gz is not None:
        args = args[:-2]
    if cmd in (
        "users", "founder", "look-grant", "look-revoke", "mark", "move", "unlink", "dmp", "staff-ok",
        "confirm", "staff", "student", "fix", "prefill-import", "prefill-rest", "latin-names",
        "claims-import", "claims-undo", "claims-forget", "appeals", "help",
    ):
        admin_accounts.run(con, args, gz, confirmed, __doc__)
    elif args[:2] == ["grant", "bug"]:
        admin_recognition.run(con, cfg, args, confirmed, __doc__)
    elif cmd in ("guests", "checkin", "grant", "came", "seat", "guest-names", "unseat"):
        admin_checkin.run(con, args, gz, confirmed, __doc__)
    elif cmd in (
        "event", "event-new", "groups-draw", "reg-until", "event-link", "play-demo", "round-nudge",
        "meeting", "casting", "photo-call",
    ):
        admin_events.run(con, cfg, args, gz, __doc__)
    elif cmd in ("broadcast", "notice", "broadcast-android", "android-welcome", "newcomer-notices", "forum-answers", "forum", "forum-notices", "forum-streak", "question", "recap", "reveal", "join", "bday", "friend-write"):
        admin_messages.run(con, cfg, args, gz, __doc__)
    elif cmd in ("credit", "team", "donation", "claim", "invite-link"):
        admin_recognition.run(con, cfg, args, confirmed, __doc__)
    elif cmd in (
        "orgs", "org", "office", "ako", "ako-review", "ako-preview", "auto-publish", "org-logo", "logos-trim",
        "rename", "org-award", "org-award-del", "org-role", "role", "links", "feeds", "channel-ask", "roster",
        "vol", "chatsync",
    ):
        admin_orgs.run(con, cfg, args, gz, __doc__)
    elif cmd in (
        "docs-qa", "form", "mapflaws", "mapflaws-done", "ai-health", "places", "stats", "achstats",
        "fill-categories", "errors", "stats-week", "stats-layout", "stats-usage",
    ):
        admin_maintenance.run(con, cfg, args, gz, __doc__)
    elif cmd == "redelete":
        n, total = replay_deletions(con)
        media.PURGE = media.cdn(cfg)
        pictures = restore.settle(cfg, con)
        print(f"{n} deleted again ({total} in deletions.log), {pictures} pictures")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
