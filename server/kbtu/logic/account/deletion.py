"""Deleting an account: the week's wait, what goes and what stays (_DEL_GONE, _DEL_KEEP: a test checks every table), a
President's clubs handed over, the files removed."""
from __future__ import annotations

import secrets

from ... import media
from ...db import tx
from ..core import NO_END, RANK, Viewer, in_ios, log, log_action, need_student, one, rows


DELETE_WAIT = 7 * 86400


def _paid_ahead(con, uid: int) -> bool:
    """A ticket paid for (a receipt sent or accepted) to an event still ahead: the deletion waits until it passes, so
    the money's only record isn't erased before the door."""
    return one(con, """SELECT 1 FROM registrations r JOIN events e ON e.id = r.event_id JOIN receipts c ON c.registration_id = r.id
        WHERE r.user_id = ? AND r.status IN ('going', 'hold') AND c.status != 'rejected' AND COALESCE(e.ends_at, e.starts_at + ?) > ?""",
               uid, NO_END, core.now()) is not None


def _may_delete(con, v: Viewer) -> None:
    """A student's account, or one an Apple sign-in made or reaches (App Store 5.1.1(v): an account the app creates can
    be deleted in it), a Telegram-only donor's, or a guest with a recorded policy acceptance; in the iPhone app any guest's (the same rule)."""
    if not v.student and not in_ios() and not one(con, """SELECT 1 FROM identities WHERE user_id = ? UNION ALL SELECT 1 FROM donations WHERE user_id = ?
                                         UNION ALL SELECT 1 FROM sponsor_consents WHERE user_id = ?
                                         UNION ALL SELECT 1 FROM users WHERE id = ? AND policy_version IS NOT NULL""", v.id, v.id, v.id, v.id):
        need_student(v)


def ask_delete(con, v: Viewer, photos: bool = False) -> dict:
    """"Delete my account" waits a week, then `delete_due` runs it (a change of heart, or someone
    holding my phone, shouldn't cost the awards; asking the KBTU password would shut out whoever no longer has it).
    The bot says so at once, with the way back; nothing is hidden meanwhile. `photos`: the album photos I added go
    too (by default they stay, without my name). A President's club passes on at the deletion (delete_due)."""
    with tx(con):
        _may_delete(con, v)
        at = core.now() + DELETE_WAIT
        if con.execute("UPDATE users SET delete_at = ? WHERE id = ? AND delete_at IS NULL", (at, v.id)).rowcount:
            notify(con, v.id, "delete_soon", f"del:{at}")
        con.execute("DELETE FROM meta WHERE key = ?", (f"delphotos:{v.id}",))
        if photos:
            con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"delphotos:{v.id}",))
    with tx(con):  # after the request is in: a journal ahead of a failed commit would delete someone who saw an error
        if one(con, "SELECT delete_at FROM users WHERE id = ?", v.id)[0] is not None:  # not called off meanwhile
            wait_log(con, v.id, " photos" if one(con, "SELECT 1 FROM meta WHERE key = ?", f"delphotos:{v.id}") else "")
    return me(con, v)


def delete_info(con, v: Viewer) -> dict:
    """What the delete sheet tells before: the album photos I added (they stay without my name unless I say so), and
    whether a paid ticket ahead makes the deletion wait."""
    _may_delete(con, v)
    return {"photos": one(con, "SELECT COUNT(*) FROM event_photos WHERE added_by = ?", v.id)[0], "paid": _paid_ahead(con, v.id)}



def _hand_over(con, uid: int) -> None:
    """A President leaving with the account: each club passes to its highest-ranked member (the earliest of them), a
    club with nobody else to the admin (deleting it would erase other people's events and photos)."""
    for (oid,) in rows(con, "SELECT org_id FROM org_members WHERE user_id = ? AND role = 'president'", uid):
        con.execute("UPDATE org_members SET role = 'member' WHERE org_id = ? AND user_id = ?", (oid, uid))
        heir = next((h for h in rows(con, f"""SELECT user_id FROM org_members WHERE org_id = ? AND user_id != ? ORDER BY CASE role
            {" ".join(f"WHEN '{r}' THEN {n}" for r, n in RANK.items())} END DESC, joined_at, user_id""", oid, uid)
                     if not signin.held_back(con, h["user_id"], oid, "president")), None)
        admin = one(con, """SELECT id FROM users WHERE role = 'admin' AND banned_at IS NULL AND id != ? AND tg_id > 0
            AND id IN (SELECT user_id FROM students) ORDER BY id LIMIT 1""", uid)
        new = heir["user_id"] if heir else admin["id"] if admin else None
        if new is None:
            continue  # no admin to take it: it waits for one (the admin panel's "Assign")
        con.execute("""INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'president', ?)
            ON CONFLICT (org_id, user_id) DO UPDATE SET role = 'president', role_id = NULL, probation = 0""", (oid, new, core.now()))
        log_action(con, None, "president_handover", f"org:{oid}")
        notify(con, new, "club_handover", f"ho:{oid}")


def delete_due(con) -> tuple[list[str], list[str]]:
    """The accounts whose week ran out, deleted; their files to remove from disk, as delete_me's. One that fails is
    logged and tried again next round; the rest go on."""
    gone: tuple[list[str], list[str]] = ([], [])
    for (uid,) in rows(con, "SELECT id FROM users WHERE delete_at <= ?", core.now()):
        try:
            with tx(con):
                u = one(con, "SELECT role, created_at FROM users WHERE id = ? AND delete_at <= ?", uid, core.now())
                if not u or _paid_ahead(con, uid):
                    continue
                photos_too = one(con, "SELECT 1 FROM meta WHERE key = ?", f"delphotos:{uid}") is not None
                dmp = rows(con, "SELECT d.* " + _DMP_GONE, uid)  # a copy from before the first open holds the grant with no account
                listed = list_ids(con, uid)
                listed += [payer_id(t) for (t,) in rows(con, """SELECT tg_id FROM users WHERE id = ? AND tg_id > 0
                    AND EXISTS (SELECT 1 FROM donations WHERE user_id = users.id AND source = 'stars')""", uid)]
                receipts, photos = delete_me(con, Viewer(uid, u["role"], True))
                # The journal must survive a crash before SQLite can commit the matching checkpoint.
                _deletion_log(con, uid, photos_too, [*(x for d in dmp for x in dmp_ids(d)), *listed], u["created_at"])
        except Exception:
            log.exception("deleting account %s failed", uid)
            continue
        gone[0].extend(receipts)
        gone[1].extend(photos)
    return gone


def drain_deleted_files(con) -> None:
    """Retry committed account erasures, including a crash before the caller could unlink their files."""
    home = _journal(con).parent
    with tx(con):  # a new reference cannot appear between the check and unlink
        for (key,) in rows(con, "SELECT key FROM meta WHERE key GLOB 'del-file:*'"):
            _, folder, path = key.split(":", 2)
            free = not one(con, "SELECT 1 FROM files WHERE path = ? AND kind = 'receipt'", path) if folder == "receipts" else chatlist.photo_free(con, path)
            if free:
                media.drop(home / folder, [path])
            con.execute("DELETE FROM meta WHERE key = ?", (key,))



# Every column that points at a person (the foreign keys to users, read from the schema at each deletion) is in one
# of these, or deleting an account refuses to run: a new table can't keep someone by being forgotten
# (tests/test_core.py checks the lists cover the schema). The nullable rest just lose the link.
_DEL_KEEP = {("org_bans", "user_id")}  # a club's ban stays on the Telegram account
_DEL_GONE = {
    ("spring_reports", "user_id"),
    ("spring_plans", "user_id"), ("spring_consents", "user_id"),
    ("fchan_private", "user_id"), ("forum_notice_state", "user_id"),
    ("donations", "user_id"), ("sponsor_consents", "user_id"),
    ("fchan_feed_pages", "user_id"), ("broadcast_votes", "user_id"), ("user_platforms", "user_id"), ("android_app", "user_id"),
    ("web_sessions", "user_id"), ("member_codes", "user_id"), ("look_grants", "user_id"),
    ("identities", "user_id"), ("push_devices", "user_id"),  # my Apple sign-in and my iPhones' push tokens (logic/apple.py)
    ("chess_invite_mutes", "user_id"), ("chess_invite_mutes", "from_id"),
    ("chess_search_attempts", "viewer_id"), ("chess_tournament_entries", "user_id"),
    ("chess_players", "user_id"), ("chess_invites", "from_id"), ("chess_invites", "to_id"), ("chess_invite_limits", "user_id"), ("chess_invite_limits", "to_id"),
    ("game_rooms", "host_id"), ("game_players", "user_id"),  # rooms.gone takes them first
    ("mc_applications", "user_id"), ("mc_sync_tokens", "created_by"), ("students", "user_id"), ("staff_ok", "user_id"), ("santa_people", "user_id"), ("santa_msgs", "giver_id"), ("santa_msgs", "to_id"), ("santa_sends", "user_id"), ("bday", "user_id"), ("bday_yes", "user_id"), ("bday_cards", "user_id"), ("bday_signs", "user_id"), ("bday_quiet", "user_id"), ("penpal_people", "user_id"), ("penpal_sends", "user_id"), ("penpal_never", "a"), ("penpal_never", "b"), ("penpal_bans", "user_id"), ("schedule_classes", "user_id"), ("org_members", "user_id"), ("join_requests", "user_id"),
    ("club_applications", "user_id"), ("subscriptions", "user_id"), ("registrations", "user_id"), ("saved_events", "user_id"),
    ("post_reactions", "user_id"), ("post_reads", "user_id"), ("achievement_grants", "user_id"),
    ("achievement_levels", "user_id"), ("chat_opens", "user_id"), ("chat_waits", "user_id"), ("bot_outbox", "user_id"), ("event_ratings", "user_id"), ("end_asks", "user_id"),
    ("roster_toasts", "user_id"), ("roster_rejections", "user_id"),
    ("member_tags", "user_id"), ("removal_requests", "user_id"), ("comment_reads", "user_id"), ("visits", "user_id"),
    ("volunteers", "user_id"), ("qr_marks", "user_id"), ("round_apps", "user_id"), ("round_votes", "user_id"), ("comments", "user_id"),
    ("friend_contacts", "asker_id"), ("friend_contacts", "owner_id"), ("friend_contact_attempts", "user_id"), ("friend_contact_attempts", "owner_id"),
    ("friend_contact_holds", "asker_id"), ("friend_contact_holds", "owner_id"),
    ("friendships", "a"), ("friendships", "b"), ("friend_requests", "from_id"), ("friend_requests", "to_id"),
    ("friend_invites", "from_id"), ("friend_invites", "to_id"), ("grant_links", "created_by"), ("door_misses", "user_id"),
    ("takedowns", "user_id"), ("user_skills", "user_id"), ("asks", "user_id"), ("contacts", "from_id"), ("contacts", "to_id"),
    ("blocks", "user_id"), ("blocks", "blocked_id"), ("ask_pings", "user_id"),
    ("assist_uses", "user_id"),
    ("appeal_authors", "user_id"), ("appeal_sends", "user_id"), ("appeal_consents", "user_id"), ("suggestion_consents", "user_id"), ("pending_claims", "user_id"), ("appeal_staff", "user_id"), ("help_staff", "user_id"), ("help_consents", "user_id"),  # my appeals go first (delete_me)
    ("tgc_comments", "author_id"), ("tgc_reports", "reporter_id"), ("tgc_closed", "user_id"),  # the channel's comments: copies of mine, my reports
    ("chat_asks", "user_id"),  # the chats I suggested, waiting to tell me
    ("fwd_events", "user_id"),  # the announcements I forwarded to the bot (the drafts stay the club's, nobody's)
    ("event_crew", "user_id"),  # my door-helper rights (crew.py)
    ("qr_helpers", "user_id"),  # my right to help run a check-in (checkin.py)
    ("qr_meet_scans", "user_id"),  # every scan of a team meetup, including membership exceptions
    ("fchan_hearts", "user_id"),  # my reactions
    ("fchan_voted", "user_id"),  # that I voted in a poll (the counts have no account on them and stay)
    ("fchan_coming", "user_id"),  # my "I'm coming" under others' asks for help
    ("fchan_signed", "user_id"),  # who my signed comments under channel posts are (the comments are deleted above, with their messages in the group)
    ("fchan_comments", "user_id"),  # my face under channel posts (the comments stay in Telegram, Telegram's own)
    ("fchan_reply_reports", "user_id"),  # my /report on an anonymous author's reply
    ("staff_mutes", "user_id"),  # the staff notifications I muted
    ("ako_reviewers", "user_id"),  # my reading of an org's admissions (logic/ako.py)
    ("research_requests", "user_id"),  # signed research proposals
    ("research_answers", "user_id"),  # delete signed answer contents; anonymous answers have no account link
    ("research_participants", "user_id"),  # only the fact that I answered, never a link to an answer
    ("app_chats", "user_id"),  # whether I am in the app's channel and group (logic/appchats.py)
    ("join_asks", "user_id"),  # the app's asks to come into them, and my answers
    ("helper_offers", "user_id"),  # my offers to help the app (helpus.py)
    ("team_asks", "user_id"),  # my asks to come to my club's event as a guest
    ("credit_team", "user_id"),  # my place in People of the app's Team
    ("credit_consents", "user_id"),  # my answers to "shall we name you?" (credits.py); my lines stay nameless (credits.gone)
    ("fchan_comment_photos", "user_id"),  # unused Forum comment attachments
    ("fchan_photos", "user_id"),  # my photos picked for a post and never posted (posted ones go with their post)
    ("fchan_posts", "user_id"),  # what's left of my channel posts: held, hidden or deleted ones (the live ones moved on)
    ("vol_people", "user_id"), ("vol_access", "user_id"), ("vol_ties", "user_id"), ("vol_hands", "user_id"),  # my record in a club's volunteers ledger (its shifts, misses, edits go with it), my right to read it, a session's door handed to me
    ("gallery_photos", "user_id"),  # my Gallery posts (delete_me took them out of the albums, their files from disk)
    ("gallery_consents", "user_id"),
    ("sunday_tries", "user_id"),  # my consent to the Sunday award's location check, its day's tries
    ("lib_reports", "reporter_id"), ("lib_sits", "user_id"), ("lib_consents", "user_id"),  # library seats: my seats (with others' reports on them), my reports, my yes
    ("chat_sync_todo", "user_id"), ("chat_sync_ask", "user_id"),  # a chat sync's finding about me, waiting for its sweep's end
    ("club_report_marks", "user_id"), ("report_consents", "user_id"),  # my marks, their comments and my consent; nullable author and editor links are cleared below
    ("event_team_members", "user_id"), ("team_consents", "user_id"),  # my place in an event's team (evteams.py; captaincy passes to who came next), my consent to teams
    ("tr_uses", "user_id"),  # my Forum translations' day count (fchannel_translate.py)
    ("subject_holds", "user_id"),  # a moderator's take-down of my listing on a subject (logic/subjects.py)
    ("kri_dislike", "user_id"),  # my choice for the assistant's thumbs down (assistant.DISLIKE_YES)
    ("timetable_yes", "user_id"), ("timetable_reads", "user_id"),  # my yes to reading my timetable's pictures, what they said (logic/timetable_photo.py)
    ("kri_voice", "user_id"),  # my yes to the assistant's voice input (assistant.VOICE_YES)
    ("kri_consents", "user_id"),  # my yes to Google answering the assistant first (assistant.GOOGLE_YES)
    ("appeal_ai_consents", "user_id"),  # my last opt-in to send an appeal draft abroad
    ("pymk_consents", "user_id"), ("pymk", "user_id"), ("pymk", "other_id"), ("pymk_dismissed", "user_id"), ("pymk_dismissed", "other_id"), ("mutual_names", "user_id"),  # People you may know: my switch, suggestions to me and of me, dismissals both ways
    ("career_people", "user_id"),  # my career recommendation consent and its directions (career_tracks cascades)
    ("named_links", "user_id"),  # never a person's row: a named invite link's own (signin.named_link)
    ("link_opens", "sharer_id"), ("link_opens", "opener_id"),  # today's opens of shared links, mine and of mine
    ("outside_opens", "user_id"), ("outside_going", "user_id"),  # the outside events I opened today and am going to (outside.py)
    ("swear_hits", "user_id"),  # the bot's swear warnings to me in clubs' groups (chatmod.py; by my Telegram id too, below)
    ("member_marks", "user_id"),  # my clubs' marks on me (marks.py); the ones I gave stay the club's word, without me
    ("mark_consents", "user_id"),  # my answer on showing them to other clubs (marks.CONSENT)
    ("gpaquest_people", "user_id"),  # my yes to signing in to GPA Quest and its number (gpaquest.py)
    ("signin_people", "user_id"), ("signin_codes", "user_id"),  # the same for other apps, and their codes (oidc.py)
    ("org_history", "user_id"),  # last: org_members' trigger writes it
}


# DMP's rows for me: by my id, and one still waiting for my username (I haven't opened the app since): dmp_bind would
# hand the grant back on my next open, as `admin dmp del` by id removes it too. ponytail: my stored username is from my
# last open; a handle I gave up meanwhile and its new holder's listing would go too (rare; `dmp list` shows it, re-add)
_DMP_GONE = """FROM dmp_list d JOIN users u ON u.id = ?
    AND (d.tg_id = u.tg_id OR d.tg_id IS NULL AND d.tg_username = NULLIF(u.tg_username, ''))"""


def _user_fks(con) -> list[tuple[str, str, bool]]:
    """(table, column, NOT NULL) of every foreign key to users."""
    out = []
    for (t,) in rows(con, "SELECT name FROM sqlite_master WHERE type = 'table'"):
        notnull = {r["name"]: bool(r["notnull"]) for r in rows(con, f"PRAGMA table_info({t})")}
        out += [(t, fk["from"], notnull[fk["from"]]) for fk in rows(con, f"PRAGMA foreign_key_list({t})") if fk["table"] == "users"]
    return out


def _no_tg(con) -> int:
    """A random negative tg_id: nothing derived from the account, a new one for each use."""
    while one(con, "SELECT 1 FROM users WHERE tg_id = ?", tg := -1 - secrets.randbelow(2**62)):
        pass
    return tg


def _placeholder(con) -> int:
    """The stand-in a deleted account's past leaves with: no name, no Telegram, never seen. What it holds keeps every
    count right (who came, ratings, casting stages, a friend's "brought N"), and nothing leads back."""
    return con.execute("""INSERT INTO users (tg_id, created_at, seen_at, can_dm, n_remind, n_new_events, n_friends, show_going)
        VALUES (?, 0, 0, 0, 0, 0, 0, 0)""", (_no_tg(con),)).lastrowid


def ghost(con) -> int:
    """The one placeholder all deleted accounts' anonymous posts share, and the team's questions (fchannel_question)."""
    g = one(con, "SELECT u.id FROM meta m JOIN users u ON u.id = CAST(m.value AS INTEGER) WHERE m.key = 'anon_ghost'")
    if g:
        return g[0]
    pid = _placeholder(con)
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('anon_ghost', ?)", (str(pid),))
    return pid


# SQL: a deleted account's row a ban keeps on its Telegram ID; coming back in the app is what fills it again
EMPTIED = "seen_at = 0 AND tg_first_name = ''"


def let_go(con, uid: int | None = None) -> None:
    """A deleted account's row lets go of its Telegram ID, unless a ban (the app's, a club's) stands on it. Nightly for
    all of them (daily.stats_day): a ban lifted since. One who came back has been seen, and keeps the row."""
    for (gone,) in rows(con, f"""SELECT u.id FROM users u WHERE u.tg_id > 0 AND {EMPTIED} AND u.banned_at IS NULL
            AND (? IS NULL OR u.id = ?) AND NOT EXISTS (SELECT 1 FROM org_bans b WHERE b.user_id = u.id)
            AND NOT EXISTS (SELECT 1 FROM students s WHERE s.user_id = u.id) AND NOT EXISTS (SELECT 1 FROM identities i WHERE i.user_id = u.id)""", uid, uid):
        con.execute("UPDATE users SET tg_id = ?, created_at = 0, lang = 'ru' WHERE id = ?", (_no_tg(con), gone))


def delete_me(con, v: Viewer) -> tuple[list[str], list[str]]:
    """Delete my data (consent withdrawn), run by delete_due after the week. The row lets go of
    the Telegram ID and the settings (opening the app again makes a new one), unless a ban stands on it: the app's or a
    club's stays on the Telegram ID. Future tickets are given up first, so
    seats free up and the waitlist moves. My part of what is over moves to a nameless placeholder, its free text
    blanked: who came to an ended event (or checked in at one going on), ratings, volunteering, done casting rounds, comments written as the club.
    Album photos I added stay without my name unless I asked them gone; everything else of mine is deleted.
    Returns the receipt images and photos to remove from disk."""
    me_, ended = {"u": v.id}, "SELECT id FROM events WHERE COALESCE(ends_at, starts_at + :end) <= :now"
    # a check-in at an event going on now stays too, as an ended one's (a seat nobody used yet goes: someone may take it)
    begun = "SELECT id FROM events WHERE starts_at <= :now"
    with tx(con):
        _hand_over(con, v.id)
        con.execute("DELETE FROM donations WHERE user_id = ?", (v.id,))
        # money: the receipts go, theirs is personal (the club saw them); the paid seat it was for, if over, moves on
        paid = [r[0] for r in rows(con, """SELECT c.file_id FROM receipts c JOIN registrations r ON r.id = c.registration_id
            WHERE r.user_id = ?""", v.id)]
        con.execute("DELETE FROM receipts WHERE registration_id IN (SELECT id FROM registrations WHERE user_id = ?)", (v.id,))
        con.execute("DELETE FROM receipt_replaced WHERE registration_id IN (SELECT id FROM registrations WHERE user_id = ?)", (v.id,))
        # Ended registrations move to an anonymous account, so their age marks need explicit deletion.
        con.execute("DELETE FROM reg_age WHERE registration_id IN (SELECT id FROM registrations WHERE user_id = ?)", (v.id,))
        from .. import guests
        guests.erase_pending(con, v.id)
        receipts = [p for f in paid + [r[0] for r in rows(con, "SELECT id FROM files WHERE owner_id = ? AND kind = 'receipt'", v.id)]
                    for p in _drop_unused(con, f)]
        # future seats first, so the waitlist moves: directly, an event he can no longer see (hidden, members-only) too
        for e in rows(con, """SELECT e.* FROM registrations r JOIN events e ON e.id = r.event_id
                WHERE r.user_id = ? AND r.status IN ('going', 'hold', 'waitlist') AND e.starts_at > ?""", v.id, core.now()):
            con.execute("DELETE FROM registrations WHERE event_id = ? AND user_id = ?", (e["id"], v.id))
            if e["status"] == "published" and not e["hidden_at"]:  # a cancelled or hidden event offers nobody a seat
                promote(con, e)
        pid = _placeholder(con)
        me_.update(p=pid, end=NO_END, now=core.now())
        for rid, eid in con.execute(f"""SELECT id, event_id FROM registrations WHERE user_id = :u AND status = 'going'
                AND (event_id IN ({ended}) OR checked_in_at IS NOT NULL AND event_id IN ({begun}))""", me_).fetchall():
            con.execute("""UPDATE registrations SET user_id = ?, note = NULL, answers = NULL, team_want = NULL,
                phone_shared = 0, rating_dismissed = 0, ticket_code = ? WHERE id = ?""", (pid, _ticket_code(con, eid), rid))
        con.execute("UPDATE event_ratings SET user_id = :p, comment = '' WHERE user_id = :u", me_)
        con.execute(f"UPDATE volunteers SET user_id = :p, note = '' WHERE user_id = :u AND event_id IN ({ended})", me_)
        done = "SELECT id FROM rounds WHERE status = 'done'"
        con.execute(f"UPDATE round_votes SET note = '' WHERE app_id IN (SELECT id FROM round_apps WHERE user_id = :u AND round_id IN ({done}))", me_)
        con.execute(f"UPDATE round_apps SET user_id = :p, answers = '{{}}', source = NULL WHERE user_id = :u AND round_id IN ({done})", me_)
        con.execute(f"""UPDATE round_votes SET user_id = :p, note = '' WHERE user_id = :u
            AND app_id IN (SELECT id FROM round_apps WHERE round_id IN ({done}))""", me_)
        # an anonymous post that was published: 'held' or 'hidden' only if it was out before (a moderator's Restore would publish it)
        stays = "(anon = 1 OR org_id IS NOT NULL) AND (status = 'live' OR status IN ('hidden', 'held') AND posted_at IS NOT NULL)"
        # Private answers leave before live posts are transferred to a nameless account (the policy: either account's
        # deletion removes them, an anonymous post's too)
        # (those to my anonymous posts that stay: in the nightly sweep with every placeholder's, daily.stats_day, so they
        # never leave their writers' threads at the moment of my deletion)
        con.execute(f"""DELETE FROM fchan_private WHERE user_id = ? OR post_id IN (SELECT id FROM fchan_posts WHERE user_id = ?
            AND NOT ({stays}))""", (v.id, v.id))
        # my posts out in the app but not yet sent to the channel (posts go out at once): they never reach it, and go with me
        con.execute("UPDATE fchan_posts SET status = 'gone' WHERE user_id = ? AND status = 'live' AND tg_msg IS NULL", (v.id,))
        # what I wrote stays, the person goes (as Telegram and Reddit): comments and the forum channel's live
        # posts move to the nameless placeholder, shown as a deleted account; a named post's signature in the channel
        # is rewritten (fch_resign), an anonymous one stays as it was, so nothing tells which posts were one person's
        # replies under my posts (fchan_replies: no user id, through the posts): sent ones under a post that stays live
        # follow it to the placeholder; those under a post that goes now leave the group too (the bot's round, with an
        # edit fallback for old messages), and what never went out goes now
        # (what I wrote as a club is the club's: it goes the anonymous ones' way, and nothing tells which leader left)
        # whatever of mine is anonymous and was published stays as it is, a taken-down one too (to its 30 days, the
        # sweep's), under the placeholder all deleted accounts share (anon_ghost): moderators see nothing change at my
        # deletion. What never went out (held, or taken down before it did) and waiting edits go with me, as the policy says
        kept_posts = f"SELECT id FROM fchan_posts WHERE user_id = ? AND {stays}"
        leaving = f"SELECT id FROM fchan_posts WHERE user_id = ? AND NOT ({stays})"
        con.execute(f"""INSERT OR REPLACE INTO meta (key, value) SELECT 'fchdrop:' || r.tg_msg, ? FROM fchan_replies r
            WHERE r.post_id IN ({leaving} AND status != 'live') AND r.tg_msg > 0""", (core.now(), v.id))
        # (under a kept post only my own replies that never went out, waiting, held or taken down; others' stay with the post)
        con.execute(f"""DELETE FROM fchan_replies WHERE tg_msg IS NULL AND (post_id IN ({leaving}) OR post_id IN ({kept_posts})
            AND (status = 'live' OR status IN ('held', 'hidden') AND published_at IS NULL) AND id NOT IN (SELECT reply_id FROM fchan_signed))""", (v.id, v.id))
        # my masked comments (anon = 1) out in the group, or taken down after, stay too: removed with the named ones in
        # one round, they would pair the mask with my name
        masked = """FROM fchan_signed WHERE user_id = ? AND (anon = 1 OR org_id IS NOT NULL) AND reply_id IN (SELECT id FROM fchan_replies
            WHERE status = 'hidden' AND (tg_msg IS NOT NULL OR published_at IS NOT NULL) OR status = 'live' AND tg_msg > 0)"""
        anon = one(con, kept_posts, v.id) or one(con, "SELECT 1 " + masked, v.id)
        shared = ghost(con) if anon else None
        if anon:
            con.execute("UPDATE fchan_signed SET user_id = ? WHERE reply_id IN (SELECT reply_id " + masked + ")", (shared, v.id))
        # my signed comments (fchan_signed, signed with my name; masked ones never sent): out of the group in the same round, then the rows go
        signed = "FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE s.user_id = ?"
        con.execute("""INSERT OR IGNORE INTO meta (key, value) SELECT 'fchdrop:' || r.tg_msg, ? """ + signed + """ AND r.tg_msg > 0
            AND NOT EXISTS (SELECT 1 FROM fchan_comment_photos f WHERE f.reply_id = r.id AND f.msg IS NOT NULL)""", (core.now(), v.id))
        con.execute("""INSERT OR REPLACE INTO meta (key, value) SELECT 'fchdrop:' || f.msg, ? || ':photo'
            FROM fchan_comment_photos f JOIN fchan_signed s ON s.reply_id = f.reply_id WHERE s.user_id = ? AND f.msg IS NOT NULL""", (core.now(), v.id))
        con.execute("DELETE FROM fchan_replies WHERE id IN (SELECT r.id " + signed + ")", (v.id,))
        con.execute("DELETE FROM comments WHERE user_id = :u AND deleted_at IS NOT NULL", me_)  # deleted or taken down: gone for good
        con.execute("UPDATE comments SET user_id = :p WHERE user_id = :u", me_)
        for (msg,) in rows(con, "SELECT tg_msg FROM fchan_posts WHERE user_id = ? AND status = 'live' AND anon = 0 AND org_id IS NULL AND tg_msg > 0", v.id):
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"fch_resign:{msg}",))
        # my posts' words as reported (a copy on an open report): gone with me, the kept ones' stay with them
        con.execute(f"UPDATE reports SET body = NULL WHERE target = 'fpost' AND target_id IN ({leaving})", (v.id,))
        # my edits of my posts (no user id: through the posts), waiting or kept for the pace: gone with me, their photos too
        con.execute("DELETE FROM fchan_photos WHERE edit_id IN (SELECT e.id FROM fchan_edits e JOIN fchan_posts p ON p.id = e.post_id WHERE p.user_id = ?)", (v.id,))
        con.execute("DELETE FROM fchan_edits WHERE post_id IN (SELECT id FROM fchan_posts WHERE user_id = ?)", (v.id,))
        # who came to my asks for help: a list for my eyes alone, nobody's once I'm gone
        con.execute("DELETE FROM fchan_coming WHERE post_id IN (SELECT id FROM fchan_posts WHERE user_id = ?)", (v.id,))
        # and my asks for help end now (the next round takes them down): nobody is left to come to
        con.execute("UPDATE fchan_posts SET help_until = ? WHERE user_id = ? AND help_until > ?", (core.now(), v.id, core.now()))
        con.execute("UPDATE fchan_posts SET user_id = :p, sign = :gone WHERE user_id = :u AND status = 'live' AND anon = 0 AND org_id IS NULL", {**me_, "gone": core.GONE["ru"]})
        # the anonymous ones to one placeholder all deleted accounts share (anon_ghost, above): never the named ones' (that would pair them)
        if anon:
            con.execute(f"UPDATE fchan_posts SET user_id = ? WHERE id IN ({kept_posts})", (shared, v.id))
        # album photos: without my name, or gone if I asked (ask_delete)
        drop = one(con, "DELETE FROM meta WHERE key = ? RETURNING 1", f"delphotos:{v.id}") is not None
        mine = [r[0] for r in rows(con, "SELECT file_id FROM event_photos WHERE added_by = ?", v.id)] if drop else []
        mine += gallery.mine_gone(con, v.id)  # posted under my name: they go whatever I chose, with their reports
        if drop:
            con.execute("DELETE FROM event_photos WHERE added_by = ?", (v.id,))
        uploads = [r[0] for r in rows(con, "SELECT id FROM files WHERE kind != 'receipt' AND owner_id = ?", v.id)]
        tgpic = one(con, "SELECT tg_photo_path FROM users WHERE id = ?", v.id)[0]  # our copy of the Telegram photo
        con.execute(f"DELETE FROM dmp_list WHERE id IN (SELECT d.id {_DMP_GONE})", (v.id,))  # off DMP's list: its own rows
        from .. import vol
        vol.gone(con, v.id)  # my volunteers-ledger records, including ones unlinked since and imported ones with my username: before it's cleared
        # Username-only guests have no student ID to match. Read it before clearing the account.
        con.execute("""DELETE FROM event_guests WHERE lower(username) =
            (SELECT lower(NULLIF(tg_username, '')) FROM users WHERE id = ?)""", (v.id,))
        # a roll call's pasted rows ('#…', roll.py) with my student ID or username: read before the username is cleared
        con.execute("""DELETE FROM qr_expected WHERE email LIKE '#%' AND (student_id = (SELECT student_id FROM students WHERE user_id = ?)
            OR tg = (SELECT lower(NULLIF(tg_username, '')) FROM users WHERE id = ?))""", (v.id, v.id))
        # A verified name protects against reused usernames and typo'd emails; an email claim is kept as before.
        for (key,) in rows(con, """DELETE FROM roster_pending WHERE
                (lower(email) = (SELECT lower(email) FROM students WHERE user_id = ?)
                 AND (claimed_by = ? OR EXISTS (SELECT 1 FROM students s WHERE s.user_id = ?
                   AND expected_name(full_name, s.ms_oid, s.ms_profile, s.manual, s.first_name, s.last_name))))
                OR (lower(tg) = (SELECT lower(NULLIF(tg_username, '')) FROM users WHERE id = ?)
                    AND EXISTS (SELECT 1 FROM students s WHERE s.user_id = ?
                      AND expected_name(full_name, s.ms_oid, s.ms_profile, s.manual, s.first_name, s.last_name)))
                RETURNING key""", v.id, v.id, v.id, v.id, v.id):
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (f"roster_done:{key}", str(core.now())))
        # organisations' list rows about me that no account has yet (claims.py; mine go by _DEL_GONE): read before the username is cleared
        con.execute("""DELETE FROM pending_claims WHERE +user_id IS NULL AND (tg_id = (SELECT tg_id FROM users WHERE id = ?)
            OR username = (SELECT lower(tg_username) FROM users WHERE id = ?) OR phone = (SELECT phone FROM students WHERE user_id = ?)
            OR student_id = (SELECT student_id FROM students WHERE user_id = ?))""", (v.id,) * 4)
        # my opens leave the counts of the links I opened: those still on record (today's), and the one that brought me (its
        # record went that night). A later day's repeat open names nobody by then, so nothing can tell it was mine
        con.execute("""UPDATE users SET link_opens = MAX(0, link_opens - MAX(id IS (SELECT referred_by FROM users WHERE id = :u),
                (SELECT COUNT(*) FROM link_opens o WHERE o.sharer_id = users.id AND o.opener_id = :u)))
            WHERE id IN (SELECT sharer_id FROM link_opens WHERE opener_id = :u UNION SELECT referred_by FROM users WHERE id = :u)""", me_)
        con.execute("""UPDATE users SET bio = '', showcase = '', qr_code = NULL, link_code = NULL, cal_token = NULL, nick = NULL, avatar_tg = 1,
            avatar_file_id = NULL, tg_username = NULL, tg_first_name = '', tg_last_name = '', tg_photo_url = NULL, tg_photo_path = NULL, tg_photo_src = NULL, tg_photo_at = NULL, mark = NULL,
            skin_org = NULL, skin_pick = NULL, skin_look = NULL, frame = NULL, card_no = NULL, delete_at = NULL, city = NULL, city_hidden = 0, referred_by = NULL, link_opens = 0, announce_ok = NULL,
            policy_version = NULL, policy_at = NULL, role = 'user', is_founder = 0, forum_seen_msg = 0,
            notification_undo = '{}', birth_date = NULL, birth_date_consent_at = NULL, birthday_notify = 0 WHERE id = ?""", (v.id,))  # a burnt number isn't given again
        con.execute("UPDATE roster_pending SET claimed_by = NULL WHERE claimed_by = ?", (v.id,))
        # what a moderator took down of mine, kept for an undo: gone now with its files, no 30 days
        kept = [r[0] for r in rows(con, "DELETE FROM takedowns WHERE user_id = ? RETURNING file_id", v.id)]
        photos = [p for f in mine + uploads + kept for p in _drop_unused(con, f)]
        photos += [tgpic] if tgpic and chatlist.photo_free(con, tgpic) else []
        # the freshmen list's row for my mail or my unfinished Microsoft sign-in's (keyed by email: no foreign key)
        con.execute("""DELETE FROM prefill WHERE email IN (SELECT lower(email) FROM students WHERE user_id = ?
            UNION SELECT lower(json_extract(value, '$.email')) FROM meta WHERE key = ? AND json_valid(value))""", (v.id, f"ms:{v.id}"))
        # the list's rest: by those mails, and by my student ID only where the name is mine (the ID may be a typo for mine)
        con.execute("""DELETE FROM prefill_rest WHERE email IN (SELECT lower(email) FROM students WHERE user_id = ?
            UNION SELECT lower(json_extract(value, '$.email')) FROM meta WHERE key = ? AND json_valid(value))""", (v.id, f"ms:{v.id}"))
        # the check-in screens' expected lists an organizer uploaded: my name, mail, phone (keyed by mail or ID, no foreign key)
        con.execute("""DELETE FROM qr_expected WHERE email IN (SELECT lower(email) FROM students WHERE user_id = ?
            UNION SELECT lower(json_extract(value, '$.email')) FROM meta WHERE key = ? AND json_valid(value))
            OR email = ?""", (v.id, f"ms:{v.id}", f"#u{v.id}"))  # '#u<id>': my row a roll call took from its event's sign-ups (roll.py)
        if s_ := one(con, "SELECT student_id, first_name, last_name FROM students WHERE user_id = ?", v.id):
            from ... import roster  # imports logic: here, not at the top
            # by my student ID only where the name is mine too (a typed ID may be a classmate's)
            for r in rows(con, "SELECT session_id, email, full_name FROM qr_expected WHERE student_id = ?", s_["student_id"]):
                if roster.same_person(r["full_name"], s_["first_name"] or "", s_["last_name"] or ""):
                    con.execute("DELETE FROM qr_expected WHERE session_id = ? AND email = ?", (r["session_id"], r["email"]))
            # by my ID, or with neither a mail nor an ID (they match nothing), where the name is mine
            for r in rows(con, "SELECT * FROM prefill_rest WHERE student_id = ? OR (email IS NULL AND student_id IS NULL)", s_["student_id"]):
                if prefill_mine(r, s_["first_name"], s_["last_name"]):
                    con.execute("DELETE FROM prefill_rest WHERE id = ?", (r["id"],))
        # the channel's comments by my Telegram id (no foreign key: kept before anyone signed in): my saved text, a
        # warning or a ban on record, a copy of mine reported before the account knew it
        tg = one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)[0]
        for t in ("tgc_saved", "tgc_strangers", "chat_seen", "chat_seen_free", "web_bot_logins"):  # chat_seen: /all's memory of me in clubs' chats
            con.execute(f"DELETE FROM {t} WHERE tg_id = ?", (tg,))
        # one still to come out of the group (deleting, or in the moderators' queue) still does: its ids, nothing more
        con.execute("""INSERT OR IGNORE INTO tgc_undel (chat_id, msg_id, at) SELECT chat_id, msg_id, ? FROM tgc_comments
            WHERE author_tg = ? AND status IN ('deleting', 'open', 'queued')""", (core.now(), tg))
        con.execute("DELETE FROM tgc_comments WHERE author_tg = ?", (tg,))
        con.execute("DELETE FROM swear_hits WHERE tg_id = ?", (tg,))
        credits.gone(con, tg)  # Keep the contribution while removing its link to the deleted account.
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"tgcedit:{tg}:%",))  # today's count of my edits' AI looks
        con.execute("DELETE FROM meta WHERE key = ?", (f"chpick:{tg}",))  # a club chat pick not used yet
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"qrshow:%:{v.id}",))  # the door QRs I showed (checkin.mark's "own")
        santa.gone(con, v.id)  # Secret Santa: my Santa gives to my person instead
        penpal.gone(con, v.id)  # the pen pal: my pair ends as a leave, my words go (reported threads too)
        rooms.gone(con, v.id)  # game rooms I host or play in, whole
        bday.gone(con, v.id)  # my birthday, its card, and my name in greetings already sent
        fks = _user_fks(con)
        # my appeals to SG, their words and answers with them (their author links go in the loop below)
        con.execute("DELETE FROM appeals WHERE id IN (SELECT appeal_id FROM appeal_authors WHERE user_id = ?)", (v.id,))
        chess.gone(con, v.id)  # hosted tournaments, participation, game records, Elo and queued chess links
        for t, c in sorted(_DEL_GONE, key=lambda x: x[0] == "org_history"):
            con.execute(f"DELETE FROM {t} WHERE {c} = ?", (v.id,))
        for t, c, notnull in fks:
            if not notnull and (t, c) not in _DEL_GONE:
                con.execute(f"UPDATE {t} SET {c} = NULL WHERE {c} = ?", (v.id,))
            elif (t, c) not in _DEL_KEEP and one(con, f"SELECT 1 FROM {t} WHERE {c} = ?", v.id):
                raise RuntimeError(f"deleting account {v.id}: {t}.{c} is in no list")  # the transaction rolls back
        con.execute("DELETE FROM profile_views WHERE viewer_id = ? OR user_id = ?", (v.id, v.id))  # no foreign keys either
        con.execute("DELETE FROM meta WHERE key IN (?, ?, ?)", (f"ms:{v.id}", f"ms_move:{v.id}", f"ms_joined:{v.id}"))  # unfinished Microsoft sign-ins and moves
        con.execute("""DELETE FROM meta WHERE key >= 'ms_claim:' AND key < 'ms_claim;'
            AND json_extract(value, '$.uid') = ?""", (v.id,))
        con.execute("""DELETE FROM meta WHERE key >= 'share:' AND key < 'share;'
            AND json_extract(value, '$.uid') = ?""", (v.id,))  # cards waiting for the bot (core.share_hold)
        con.execute("DELETE FROM meta WHERE key = ?", (f"terms:{v.id}",))  # the Terms accepted in the iPhone app (apple.accept_terms)
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"fsearch:{v.id}:%",))  # this hour's count of my searches for people
        con.execute("DELETE FROM meta WHERE key >= ? AND key < ?", (f"gsearch:{v.id}:", f"gsearch:{v.id};"))
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"flook:{v.id}:%",))
        con.execute("DELETE FROM meta WHERE key IN (?, ?)", (f"pymk_live:{v.id}", f"suggest_at:{v.id}"))  # today's own People you may know (pymk.switch), bot_dm's t.me look
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"subj:{v.id}:%",))  # this hour's count of my subject listings (logic/subjects)
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"upload:{v.id}:%",))
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"rate:{v.id}:%",))
        con.execute("DELETE FROM meta WHERE key LIKE ?", (f"fchup:{v.id}:%",))  # this hour's count of my forum photo uploads
        con.execute("DELETE FROM meta WHERE key LIKE 'rclaim:%' AND value = ?", (str(v.id),))  # a roster claim that let me in
        # the admins' "two people gave this student ID" messages carry my name and email
        con.execute("DELETE FROM bot_outbox WHERE kind = 'id_clash' AND (ref LIKE ? OR ref LIKE ?)", (f"ic:%:{v.id}:%", f"ic:%:%:{v.id}"))
        con.execute("""DELETE FROM bot_outbox WHERE kind LIKE 'prefill_%' AND (ref = ? OR ref LIKE ? OR ref LIKE ?)""",
                    (f"pf:{v.id}", f"ph:{v.id}:%", f"ph:%:{v.id}"))  # the owner's freshmen-list alerts name me by id
        con.execute("DELETE FROM bot_outbox WHERE kind = 'sid_page_clash' AND ref LIKE ?", (f"sp:{v.id}:%",))  # so does his schedule-page alert
        # other people's queues that name me by id, sent or not; who he was in the role history
        for kind, ref in (("friend_invite", f"fi:%:{v.id}"), ("friend_new", f"fn:{v.id}:%"), ("friend_request", f"fq:{v.id}:%"), ("join_request", f"jr:%:{v.id}:%"),
                          ("team_ask", f"ta:%:{v.id}:%"), ("roster_claim", f"rq:%:{v.id}"), ("tgc_good", f"gr:{v.id}"), ("org_ask", f"oa:%:{v.id}"),
                          ("birthday", f"bd:{v.id}:%")):
            con.execute("DELETE FROM bot_outbox WHERE kind = ? AND ref LIKE ?", (kind, ref))
        con.execute("UPDATE audit_log SET target = 'user', data = '{}' WHERE target IN (?, ?)", (f"user:{v.id}", f"tgreport:{v.id}"))
        con.execute("""UPDATE audit_log SET data = CASE WHEN json_extract(data, '$.undo') THEN '{"undo": true}' ELSE '{}' END WHERE action IN ('account_self_move', 'account_move') AND json_extract(data, '$.other') = ?""", (v.id,))
        con.execute("""UPDATE audit_log SET data = json_remove(data, '$.who') WHERE action IN ('checkin_hand', 'checkin_unhand')
            AND json_extract(data, '$.who') = ?""", (f"u{v.id}",))
        con.execute("UPDATE audit_log SET data = '{}' WHERE action = 'presidency_transfer' AND json_extract(data, '$.to') = ?", (v.id,))
        con.execute("""UPDATE audit_log SET data = '{}' WHERE action IN ('seat_remove', 'came_by_hand', 'unseat_by_hand', 'ako_review')
            AND json_extract(data, '$.user') = ?""", (v.id,))
        # a lifted take-down of my subject listing (logic/subjects.lift) names me and the subject: it and its undo go
        con.execute("""DELETE FROM audit_log WHERE action IN ('subject_lift', 'subject_unlift') AND target IN (SELECT target FROM audit_log
            WHERE action = 'subject_lift' AND json_extract(data, '$.user_id') = ?)""", (v.id,))
        # one I had placed as a moderator: without me, its undo still works (subjects.unlift reads by_id)
        con.execute("UPDATE audit_log SET data = json_set(data, '$.by_id', NULL) WHERE action = 'subject_lift' AND json_extract(data, '$.by_id') = ?", (v.id,))
        con.execute("UPDATE audit_log SET data = json_remove(data, '$.by') WHERE action IN ('team_link_join', 'grant_link_used') AND json_extract(data, '$.by') = ?", (v.id,))  # who made the link
        con.execute("UPDATE reports SET status = 'actioned', resolved_at = ? WHERE target = 'user' AND target_id = ? AND status = 'open'", (core.now(), v.id))
        con.execute("UPDATE reports SET note = NULL WHERE (target = 'user' AND target_id = ?) OR reporter_id IS NULL", (v.id,))
        # last, as the lines above still read tg_id: my settings, then the Telegram ID itself
        con.execute("""UPDATE users SET theme = NULL, lang = 'ru', seen_at = 0, notify_via = 'app', show_going = 1, show_board = 1, hide_first_year = 0,
            schedule_revision = 0, open_projects = 0, ask_pings = 0, can_friend = 1, friends_write = 0, n_remind = 1, n_new_events = 1, n_friends = 1, n_forum = 1, n_forum_comments = 1,
            n_forum_digest = 1, n_forum_hot = 1, n_broadcasts = 1, n_digests = 1, n_door = 1, n_outside = 0, can_dm = 0 WHERE id = ?""", (v.id,))  # can_dm: the bot writes again only once they come back
        let_go(con, v.id)
        log_action(con, None, "delete_my_data", "user")
        con.executemany("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')",
                        ((f"del-file:{folder}:{path}",) for folder, paths in (("receipts", receipts), ("media", photos)) for path in paths))
    return receipts, photos


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, consents, journal, me_page, prefill, schedules, settings, signin  # noqa: E402,F401
from .. import bday, chatlist, chess, core, credits, gallery, penpal, rooms, santa  # noqa: E402
from ..seats import notify, promote, _ticket_code  # noqa: E402
from .journal import _deletion_log, _journal, payer_id, wait_log  # noqa: E402
from .me_page import me  # noqa: E402
from .prefill import prefill_mine  # noqa: E402
from .settings import _drop_unused  # noqa: E402
from .signin import dmp_ids, list_ids  # noqa: E402
