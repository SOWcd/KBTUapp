"""The daily rounds, the weekly memo to DMP, and the admin's numbers."""
from __future__ import annotations

import json
import logging
import re
import sqlite3

from .. import receipt, server_errors, texts
from ..db import tx

from . import notifications
from .core import TZ, ApiError, PERSON, Viewer, _admin, _may, _once, _org, _rights_from, can, day_of, day_start, evdel, one, rows, shown_name

log = logging.getLogger(__name__)

# a bot_outbox row of a broadcast sent by device kind (admin _broadcast --platform marks its payload); CASE guards json_extract
_DEVICE = "CASE WHEN kind = 'app_broadcast' THEN json_extract(payload, '$.p') END IS 1"
MEMO_ASKS = ("room", "guests", "provide", "promo", "gear", "print", "film")


def _memo(body: dict, keep: str | None) -> str | None:
    """The editor's "For the memo" block (what DMP is asked for, texts.memo_asks): absent keeps it, null clears it.
    Free-form inside each request, bounded: plain values, or a short list of them (printing, a promo's days, more times)."""
    if "memo" not in body:
        return keep
    m = body["memo"]
    if m is None or m == {}:
        return None
    plain = lambda x: x is None or isinstance(x, (bool, int)) or isinstance(x, str) and len(x) <= 1500  # noqa: E731
    ok = isinstance(m, dict) and set(m) <= set(MEMO_ASKS) and all(
        isinstance(a, dict) and all(plain(x) or isinstance(x, list) and len(x) <= 31 and all(plain(y) or isinstance(y, dict) and all(plain(z) for z in y.values()) for y in x)
                                    for x in a.values()) for a in m.values())
    out = json.dumps(m, ensure_ascii=False) if ok else ""
    if not ok or len(out) > 8000:
        raise ApiError("bad_input")
    return out


def _next_week() -> int:
    """Monday 00:00 (Almaty) of the week the coming Wednesday's memo covers: DMP takes next week's memos on Wednesdays,
    so from Thursday on it's the week after next (1970-01-01 was a Thursday: Monday = 0)."""
    day = day_of(core.now())
    return (day + (2 - (day + 3) % 7) % 7 + 5) * 86400 - TZ


def _room_no(place: str, url: str | None) -> str | None:
    """The room number in a campus place ("Aud. 305", "332b"), as the memo names it; none off campus."""
    m = None if url else re.search(r"(?<!\d)(\d{2,3}[a-z\u0430-\u044f\u0451]?)(?!\d)", place.lower())
    return m[1] if m else None


def _memo_sender(con, v: Viewer, oid: int) -> dict:
    """Who signs the memo: the sender's "First Last" (kk, ru), in Latin for en (passport style; fixed once by hand), the
    position in three languages from the club role (texts.memo_pos), the portal's phone; `memo_sign` keeps the fixes."""
    s = one(con, "SELECT * FROM students WHERE user_id = ?", v.id)
    m = one(con, "SELECT m.role, m.memo_sign, r.name, r.name_kk, r.name_en FROM org_members m LEFT JOIN org_roles r ON r.id = m.role_id WHERE m.org_id = ? AND m.user_id = ?", oid, v.id)
    fixed = json.loads(m["memo_sign"]) if m and m["memo_sign"] else {}
    name = f"{s['first_name']} {s['last_name']}" if s else ""
    lat = " ".join(w.capitalize() for w in "".join(receipt._LAT.get(c, c) for c in name.lower()).split())
    pos = texts.memo_pos(m["role"] if m else "member", m["name"] if m else None, m["name_kk"] if m else None, m["name_en"] if m else None)
    return {"name": name, "nameEn": fixed.get("nameEn") or lat, "phone": texts.phone_line(s["phone"]) if s else None,
            **{k: fixed.get(k) or pos[k] for k in ("kk", "ru", "en")}, "fixed": bool(fixed)}


def memo(con, v: Viewer, oid: int, later: bool = False) -> dict:
    """The week's memo for DMP: one memo of next week's events that ask DMP for something (drafts too:
    rooms are booked before the poster), with `later` the later ones too, signed once by the caller; events already
    sent are left out (listed in `sent`). The app opens it in Outlook to youth_policy@kbtu.kz or copies it. `without`: next
    week's events that ask for nothing, to check."""
    _may(con, v, oid, "memo")
    o = _org(con, oid)
    monday = _next_week()
    evs = rows(con, f"SELECT * FROM events WHERE org_id = ? AND status IN ('draft', 'published') AND memo_only = 0 AND NOT {evdel('events')} AND starts_at >= ? ORDER BY starts_at", oid, monday)
    week = [e for e in evs if e["starts_at"] < monday + 7 * 86400]
    todo = [e for e in evs if e["memo"] and not e["memo_sent_at"]]
    asked = [e for e in todo if later or e["starts_at"] < monday + 7 * 86400]
    me = _memo_sender(con, v, oid)
    sign = texts.memo_sign(o["name"], me, me["name"], me["nameEn"], me["phone"])
    shape = lambda e: {"title": e["title"], "starts_at": e["starts_at"], "ends_at": e["ends_at"], "place": texts.where(e["place"], e["online"] is not None, "ru"), "meeting": e["meeting"],  # noqa: E731
                       "room": _room_no(e["place"], e["place_url"]), "off": bool(e["place_url"]) or e["online"] is not None, "seats": e["seats"]}
    asks = [(shape(e), json.loads(e["memo"])) for e in asked]
    dmp = [(e, m) for e, m in asks if set(m) - {"print"}]  # an event asking only for printing has nothing for DMP
    text = texts.memo_text(o["name"], dmp, sign)
    prints = [(e, m) for e, m in asks if m.get("print")]
    pr = texts.print_letter(o["name"], prints, me["ru"], me["name"], me["phone"]) if prints else None
    who = lambda uid: (lambda p: shown_name(p) if p else None)(one(con, PERSON + " WHERE u.id = ?", uid)) if uid else None  # noqa: E731
    brief = lambda e: {"id": e["id"], "title": e["title"], "startsAt": e["starts_at"], "draft": e["status"] == "draft"}  # noqa: E731
    return {"to": texts.MEMO_TO, "subject": texts.memo_subject(o["name"], monday), "text": text, "from": monday, "until": monday + 7 * 86400,
            "print": {"to": texts.PRINT_TO, "subject": pr[0], "text": pr[1]} if pr else None, "guests": any("guests" in json.loads(e["memo"]) for e in asked),
            "events": [brief(e) for e in asked], "later": [brief(e) for e in todo if e["starts_at"] >= monday + 7 * 86400],
            "sent": [{**brief(e), "sentAt": e["memo_sent_at"], "sentBy": who(e["memo_sent_by"])} for e in evs if e["memo"] and e["memo_sent_at"]],
            "without": [brief(e) for e in week if not e["memo"]], "canEdit": can(con, v, oid, "events"),
            "opened": {"at": o["memo_opened_at"], "by": who(o["memo_opened_by"])} if o["memo_opened_at"] else None,
            "sign": {k: me[k] for k in ("name", "nameEn", "kk", "ru", "en", "fixed")},
            "signFrom": texts.MEMO2_SIGN["kk"][0]}  # the sheet's items go in before the signature


def memo_item(con, v: Viewer, oid: int, body: dict) -> str:
    """One item of the memo, written from the sheet's small form (a request needs no event): `kind` and its
    fields as the editor's memo block has them, the day and hours, the place. The sheet shows it and puts it in the text."""
    _may(con, v, oid, "memo")
    kind, place = body.get("kind"), " ".join(str(body.get("place") or "").split())[:80]
    try:
        starts, ends = int(body["startsAt"]), int(body["endsAt"]) if body.get("endsAt") else None
    except (KeyError, TypeError, ValueError):
        raise ApiError("bad_input")
    if kind not in MEMO_ASKS or kind == "print" or (ends is not None and ends <= starts):
        raise ApiError("bad_input")
    memo = json.loads(_memo({"memo": {kind: body.get("fields") or {}}}, None) or "{}")
    e = {"title": "", "starts_at": starts, "ends_at": ends, "place": place, "room": _room_no(place, None), "off": False, "seats": None, "meeting": 0}
    return (texts.memo_asks(e, memo) or [""])[0]


def memo_opened(con, v: Viewer, oid: int) -> None:
    """"Open in Outlook" or "Copy": the sheet shows it to the others, so nobody sends the week twice."""
    with tx(con):
        _may(con, v, oid, "memo")
        con.execute("UPDATE orgs SET memo_opened_at = ?, memo_opened_by = ? WHERE id = ?", (core.now(), v.id, oid))


def memo_sent(con, v: Viewer, oid: int, ids: object) -> None:
    """"Sent it to DMP?" -> Yes: these events leave the next memos (an edit of their requests brings them back)."""
    with tx(con):
        _may(con, v, oid, "memo")
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) or len(ids) > 100:
            raise ApiError("bad_input")
        for i in ids:
            con.execute("UPDATE events SET memo_sent_at = ?, memo_sent_by = ? WHERE id = ? AND org_id = ? AND memo IS NOT NULL", (core.now(), v.id, i, oid))


def memo_again(con, v: Viewer, oid: int, eid: int) -> None:
    """"Include again": a sent event goes back into the memo."""
    with tx(con):
        _may(con, v, oid, "memo")
        con.execute("UPDATE events SET memo_sent_at = NULL, memo_sent_by = NULL WHERE id = ? AND org_id = ?", (eid, oid))


def memo_sign(con, v: Viewer, oid: int, body: dict) -> dict:
    """The sender fixes the Latin name and the three positions once; an empty field goes back to the computed one."""
    with tx(con):
        _may(con, v, oid, "memo")
        keep = {k: " ".join(str(body.get(k) or "").split()) for k in ("nameEn", "kk", "ru", "en")}
        if any(len(x) > 120 for x in keep.values()):
            raise ApiError("bad_input")
        keep = {k: x for k, x in keep.items() if x}
        con.execute("UPDATE org_members SET memo_sign = ? WHERE org_id = ? AND user_id = ?", (json.dumps(keep, ensure_ascii=False) if keep else None, oid, v.id))
    return memo(con, v, oid)


def memo_week(con) -> None:
    """Wednesday 9:00-18:00 (Almaty), once a week: everyone with the club's "memo" right, where next week has events
    asking DMP for something not sent yet, hears the memo is ready (DMP takes them until 18:00 that day; later there's no
    point). The sheet shows who opened it already."""
    local = core.now() + TZ
    if (local // 86400 + 3) % 7 != 2 or not 9 * 3600 <= local % 86400 < 18 * 3600:
        return
    monday = _next_week()
    if one(con, "SELECT 1 FROM meta WHERE key = 'memo_week' AND value = ?", str(monday)):
        return
    with tx(con):  # a stop in the middle undoes the mark too
        _once(con, "memo_week", str(monday))
        for (oid,) in rows(con, f"""SELECT DISTINCT org_id FROM events WHERE status IN ('draft', 'published') AND memo IS NOT NULL
                AND memo_only = 0 AND NOT {evdel('events')} AND memo_sent_at IS NULL AND starts_at >= ? AND starts_at < ?
                AND org_id IN (SELECT id FROM orgs WHERE official = 1 OR top_at IS NOT NULL)""", monday, monday + 7 * 86400):
            for m in rows(con, "SELECT m.user_id, m.role, t.rights FROM org_members m LEFT JOIN org_roles t ON t.id = m.role_id WHERE m.org_id = ?", oid):
                if "memo" in _rights_from(m["role"], m["rights"]):
                    notify(con, m["user_id"], "memo_ready", f"memo:{oid}:{monday}")




def saved_day(con) -> None:
    """12:00 (Almaty) daily: whoever saved an event that's tomorrow and isn't going to it hears it once (all such events in
    one message), with the 2-hour reminders' switch: "Save" with a purpose (instead of a like)."""
    local = core.now() + TZ
    day = local // 86400
    if local % 86400 < 12 * 3600 or one(con, "SELECT 1 FROM meta WHERE key = 'saved_day' AND value = ?", str(day)):
        return
    with tx(con):  # a stop in the middle undoes the mark too
        _once(con, "saved_day", str(day))
        lo, hi = (day + 1) * 86400 - TZ, (day + 2) * 86400 - TZ
        for (uid,) in rows(con, """SELECT DISTINCT s.user_id FROM saved_events s JOIN events e ON e.id = s.event_id JOIN users u ON u.id = s.user_id
                WHERE e.status = 'published' AND e.hidden_at IS NULL AND e.starts_at >= ? AND e.starts_at < ? AND u.n_remind = 1
                AND NOT EXISTS (SELECT 1 FROM registrations r WHERE r.event_id = e.id AND r.user_id = s.user_id AND r.status IN ('going', 'hold', 'waitlist'))""",
                            lo, hi):
            notify(con, uid, "saved_tomorrow", f"sv:{day}")


def tba_day(con) -> None:
    """10:00 (Almaty) daily: whoever made a published event that still has no place hears it 7, 3 and 1 day before and
    on the day; all of theirs in one message (the bot lists them), until the room is typed in."""
    local = core.now() + TZ
    day = local // 86400
    if local % 86400 < 10 * 3600 or one(con, "SELECT 1 FROM meta WHERE key = 'tba_day' AND value = ?", str(day)):
        return
    with tx(con):  # a stop in the middle undoes the mark too
        _once(con, "tba_day", str(day))
        for e in rows(con, """SELECT created_by, starts_at FROM events WHERE status = 'published' AND hidden_at IS NULL AND place = '' AND online IS NULL
                AND created_by IS NOT NULL AND starts_at > ? AND id NOT IN (SELECT event_id FROM santa_events)""",
                      core.now()):  # a Santa game (santa.start) has no room to confirm
            if day_of(e["starts_at"]) - day in (7, 3, 1, 0):
                notify(con, e["created_by"], "place_tba", f"tba:{day}")


def visit(con, uid: int, t: int) -> None:
    """Someone opened the app today (the admin's chart, admin_day); written with seen_at, at most every 10 minutes."""
    con.execute("INSERT OR IGNORE INTO visits (day, user_id) VALUES (?, ?)", (day_of(t), uid))


def guest_age_round(con) -> None:
    cutoff = core.now() - 86400
    # Undated events have no end to keep the data against.
    active = "SELECT 1 FROM events e WHERE e.id = {event_id} AND COALESCE(e.ends_at, e.starts_at + ?) > ?"
    with tx(con):
        con.execute(f"""INSERT OR REPLACE INTO meta (key, value) SELECT 'guests:' || event_id, SUM(walk_in = 0) || ':' || COUNT(came_at)
            FROM event_guests WHERE NOT EXISTS ({active.format(event_id='event_guests.event_id')}) GROUP BY event_id""", (core.NO_END, cutoff))
        con.execute(f"DELETE FROM event_guests WHERE NOT EXISTS ({active.format(event_id='event_guests.event_id')})",
                    (core.NO_END, cutoff))
        con.execute(f"""DELETE FROM reg_age WHERE registration_id IN (SELECT r.id FROM reg_age a
            JOIN registrations r ON r.id = a.registration_id WHERE NOT EXISTS ({active.format(event_id='r.event_id')}))""",
                    (core.NO_END, cutoff))
        # The queue's recipient and kind also reveal the age mark.
        con.execute(f"""DELETE FROM bot_outbox WHERE kind = 'u18_leave'
            AND NOT EXISTS ({active.format(event_id='CAST(substr(bot_outbox.ref, 5) AS INTEGER)')})""", (core.NO_END, cutoff))
        con.execute(f"""DELETE FROM meta WHERE key >= 'u18:' AND key < 'u18;'
            AND NOT EXISTS ({active.format(event_id='CAST(substr(meta.key, 5) AS INTEGER)')})""", (core.NO_END, cutoff))


def _forget_old(con) -> None:
    """stats_day's own deletions, by age."""

    def execute(sql: str, args: tuple = ()) -> None:
        try:
            con.execute(sql, args)
        except sqlite3.Error:
            log.exception("stats_day: %s failed", " ".join(sql.split()[:3]))

    local = core.now() + TZ
    day = local // 86400 - 1
    # usage counters: 180 days, as the policy says and stats.forget does. How many students there were each night is no
    # usage: it stays, the growth line (deck_stats)
    execute("UPDATE stats_days SET active = 0, new = 0 WHERE day < ? AND (active != 0 OR new != 0)", (day + 1 - stats.KEEP_DAYS,))
    execute("DELETE FROM assist_care WHERE week < ?", ((core.now() - stats.KEEP_DAYS * 86400) // (7 * 86400),))
    execute("DELETE FROM meta WHERE key GLOB 'ai_use:*' AND substr(key, 8) < date(?, 'unixepoch') OR key GLOB 'ai_why:*' AND substr(key, 8) < date(?, 'unixepoch')",
                (local - stats.KEEP_DAYS * 86400,) * 2)  # local: the keys are Almaty's days (llm._count)
    execute("DELETE FROM visits WHERE day < ?", (day + 1 - 30,))  # 30 days before today, as the privacy policy says
    # private answers to a deleted author's anonymous post (a placeholder's: created_at 0): either account's deletion
    # removes them, here rather than in delete_me, so they never leave their writers' threads at that moment
    execute("""DELETE FROM fchan_private WHERE post_id IN
        (SELECT p.id FROM fchan_posts p JOIN users u ON u.id = p.user_id WHERE p.anon = 1 AND u.created_at = 0)""")
    execute("DELETE FROM user_platforms WHERE seen_at < ?", (core.now() - 90 * 86400,))  # 90 days, as the policy says
    execute("DELETE FROM android_app WHERE seen_at < ?", (core.now() - 90 * 86400,))  # the same device kind, the same 90
    execute("DELETE FROM roster_pending WHERE created_at <= ?", (core.now() - 90 * 86400,))
    execute("DELETE FROM event_updates WHERE body = ? AND created_at <= ?", (core.REMOVED_UPDATE, core.now() - 86400))
    from .account import PREFILL_KEEP
    for table in ("prefill", "prefill_rest"):
        execute(f"DELETE FROM {table} WHERE loaded_at <= ?", (core.now() - PREFILL_KEEP,))
    from . import memberlist
    execute("DELETE FROM member_list WHERE loaded_at <= ?", (core.now() - memberlist.KEEP,))  # never confirmed: as the freshmen list
    execute("DELETE FROM member_codes WHERE sent_at <= ?", (core.now() - 86400,))
    execute("DELETE FROM profile_views WHERE day < ?", (day,))  # strangers' profile counts: today's and yesterday's stay
    execute("DELETE FROM fchan_feed_pages WHERE expires_at <= ?", (core.now(),))
    # the bot's copy of a message older than 30 days loses its words; the row stays, its key keeps it from going twice.
    # A device-kind broadcast keeps its mark 'p' (admin _broadcast --platform) for the 90-day delete below
    execute(f"""UPDATE bot_outbox SET payload = CASE WHEN {_DEVICE} THEN '{{"p":1}}' ELSE '{{}}' END WHERE send_after < ?
        AND payload NOT IN ('{{}}', '{{"p":1}}') AND (sent_at IS NOT NULL OR error IS NOT NULL)""", (core.now() - 30 * 86400,))  # one still waiting keeps its words
    # a row that says someone used Android (the Play app's thanks, a --platform broadcast) goes with user_platforms at 90 days;
    # the thanks may then come again if they reinstall, a fair price for the policy's 90 days
    execute(f"""DELETE FROM bot_outbox WHERE kind IN ('android_welcome', 'app_broadcast')
        AND send_after < ? AND (kind = 'android_welcome' OR {_DEVICE})""", (core.now() - 90 * 86400,))
    execute("UPDATE audit_log SET data = '{}' WHERE action = 'registry_search' AND at < ? AND data != '{}'", (core.now() - 30 * 86400,))
    execute("DELETE FROM audit_log WHERE action IN ('web_sign_in', 'staff_sign_in', 'member_sign_in') AND at < ?", (core.now() - 90 * 86400,))  # the policy's 90 days
    execute("DELETE FROM bot_outbox WHERE kind = 'id_clash' AND send_after < ?", (core.now() - 30 * 86400,))  # the ref names a student ID
    # GPA Quest's notices are kept while the sign-in's yes to today's words stands (the policy); older words or a restored copy: gone
    from . import gpaquest, gpaquest_notices
    execute("DELETE FROM gpaquest_codes WHERE expires_at <= ?", (core.now(),))
    execute("DELETE FROM signin_codes WHERE expires_at <= ?", (core.now(),))
    execute(f"""DELETE FROM bot_outbox WHERE kind IN {gpaquest_notices.OUTBOX}
        AND user_id NOT IN (SELECT user_id FROM gpaquest_people WHERE version = ?)""", (gpaquest.CONSENT,))
    execute("DELETE FROM end_asks WHERE asked_at < ?", (core.now() - evend.KEEP,))  # has it ended? asks: 7 days
    execute("DELETE FROM chat_seen WHERE seen_at < ?", (core.now() - chatlist.SEEN_KEEP,))  # /all's memory: 180 days
    execute("DELETE FROM chat_seen_free WHERE seen_at < ?", (core.now() - chatlist.SEEN_KEEP,))
    # the answers to an event's questions at sign-up go 30 days after it (the privacy policy's promise for them)
    execute("""UPDATE registrations SET answers = NULL WHERE answers IS NOT NULL AND event_id IN
        (SELECT id FROM events WHERE COALESCE(ends_at, starts_at) < ?)""", (core.now() - 30 * 86400,))
    execute("DELETE FROM santa_people WHERE event_id IN (SELECT id FROM events WHERE COALESCE(ends_at, starts_at) < ?)", (core.now() - 30 * 86400,))  # Secret Santa's wishlists and pairs with them
    # a check-in screen's expected list (names, mails, phones) goes 30 days after its session ended, or 90 after one
    # never ended (never run, or left running); the session and its scans stay (they are the check-ins)
    execute("""DELETE FROM qr_expected WHERE session_id IN (SELECT id FROM qr_sessions WHERE ended_at < ?
        OR (ended_at IS NULL AND created_at < ?))""", (core.now() - 30 * 86400, core.now() - 90 * 86400))


def stats_day(con) -> None:
    """Just after midnight (Almaty), once: yesterday's row for the admin's chart, then the night's sweeps. seen_at is the
    last time someone opened the app, so seen_at >= yesterday's start counts exactly who opened it since (a few minutes of
    today included). A process stopped among the sweeps leaves meta stats_sweeps: the next one runs the batch again."""
    try:
        timetable_photo.forget(con)  # retention must catch up even when the statistics window was missed
    except Exception:  # noqa: BLE001 - retry next round without blocking the other sweeps
        log.exception("stats_day: timetable photo cleanup failed")
    local = core.now() + TZ
    day = local // 86400 - 1
    if local % 86400 < 3 * 3600 and not one(con, "SELECT 1 FROM meta WHERE key = 'stats_day' AND value = ?", str(day)):  # later in the day today's visits would count too
        lo, hi = day * 86400 - TZ, (day + 1) * 86400 - TZ
        with tx(con):
            _once(con, "stats_day", str(day))
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('stats_sweeps', ?)", (str(day),))
            con.execute("INSERT OR REPLACE INTO stats_days (day, active, new, students) VALUES (?, ?, ?, ?)",
                        (day, one(con, "SELECT COUNT(*) FROM users WHERE seen_at >= ?", lo)[0],
                         one(con, "SELECT COUNT(*) FROM users WHERE created_at >= ? AND created_at < ?", lo, hi)[0],
                         one(con, f"SELECT COUNT(*) FROM students s WHERE verified_at < ? AND NOT {core.staff_sql()}", hi)[0]))
    if not one(con, "SELECT 1 FROM meta WHERE key = 'stats_sweeps'"):
        return
    from .. import checkin  # imports logic: here, not at the top
    from . import friend_contact, receipts, spring
    # each on its own: one sweep raising skips no later one (the policy's retention among them), and waits for tomorrow
    # itself (Inkar's review, #349)
    for sweep in (friend_contact.sweep, spring.sweep, _forget_old, fchannel_streak.record_medals, notifications.forget, lambda c: web_auth.forget(c, core.now()), forum_sweep, server_errors.sweep,
                  fchannel.tg_words_forget,  # Telegram comments' words in the app: 30 days
                  fchannel_translate.sweep,
                  stats.forget,      # the anonymous usage counters: 180 days
                  forget_opens,      # who opened whose shared link: today only (the counts stay)
                  links_night,       # what each invite link brought, in whole fives (Admin's Statistics)
                  outside.sweep,     # who opened an outside event: today only; its unpublished cards: a week
                  appeals.forget,    # appeals to SG: 90 days after closing, 180 at most
                  mapflaws.sweep,
                  forget_past_weeks,  # a past term's timetable: 14 days after the student's own new term began
                  library.sweep,     # library seats: sits and reports a week
                  research.sweep,    # proposals: 180 days; survey answers: a year after closure
                  donations.sweep,
                  receipts.sweep_orphans,
                  helpus.sweep,      # anonymous lines to the creator: 90 days; offers to help: 180
                  forms.forget,      # public-form answers: one year after closure, or the last answer while open
                  ako.sweep,         # admissions: unsent drafts a week, sent packages a year, with their files
                  certs.sweep,       # certificates revoked 90 days ago
                  chatmod.sweep,     # swear warnings in clubs' groups: 90 days
                  groupev.sweep,     # drafts found in clubs' groups nobody saved: once their start has passed
                  groupfind.sweep,   # announcements found in groups: once their start has passed
                  assistant.sweep,
                  santa.forget,      # its chat: 3 days after the gifts day
                  mc_smp.forget,     # SMP applications, consents and codes: January 31, even when disabled
                  bday.sweep,        # birthday cards, signatures and greetings: a year
                  penpal.forget,     # the pen pal: send counts daily; everything on Jan 7 but open reports
                  chess.sweep,       # chess invitations, searches and completed games
                  rooms.sweep,       # game rooms: 3 hours after their last change
                  let_go,            # deleted accounts whose ban was lifted since: their Telegram ID
                  _prune_deletion_log,
                  checkin.sweep,     # check-ins left running (the organizers' list sweeps too, as it's read)
                  chatsync.night,    # linked clubs: their members against their chats again (updates missed while down)
                  roles_backfill):   # Batch titles without a source language so they don't flood the translation queue.
        try:
            sweep(con)
        except Exception:
            if con.in_transaction:
                con.execute("ROLLBACK")
            log.exception("stats_day: %s failed", getattr(sweep, "__qualname__", sweep))
    con.execute("DELETE FROM meta WHERE key = 'stats_sweeps'")


def admin_stats(con, v: Viewer) -> dict:
    """The admin panel's numbers: online now (opened in the last 10 minutes: seen_at is refreshed
    at most every 10), active in a day / week / month, students (DMP staff aside), new today; the last 30 days from the nightly rows."""
    _admin(v)
    t = core.now()
    since = lambda s: one(con, "SELECT COUNT(*) FROM users WHERE seen_at >= ?", t - s)[0]  # noqa: E731
    today = day_start(t)
    return {"online": since(600), "day": since(86400), "week": since(7 * 86400), "month": since(30 * 86400),
            "users": one(con, "SELECT COUNT(*) FROM users WHERE tg_id > 0")[0], "students": one(con, f"SELECT COUNT(*) FROM students s WHERE NOT {core.staff_sql()}")[0],
            "newToday": one(con, "SELECT COUNT(*) FROM users WHERE created_at >= ?", today)[0],
            # the number that matters: students who finished signing up, and how many of them today
            "studentsToday": one(con, f"SELECT COUNT(*) FROM students s WHERE verified_at >= ? AND NOT {core.staff_sql()}", today)[0],
            # Microsoft-confirmed students by the month their account was made (counts only; "" unknown): whether the
            # dates split by intake before MS_AGE_CUTOFF is turned on (core.first_year_free)
            "msMonths": {r[0]: r[1] for r in rows(con, f"""SELECT COALESCE(substr(json_extract(ms_profile, '$.createdDateTime'), 1, 7), ''), COUNT(*)
                FROM students s WHERE manual = 0 AND ms_oid IS NOT NULL AND NOT {core.staff_sql()} GROUP BY 1 ORDER BY 1""")},
            "msCutoff": core.MS_AGE_CUTOFF,
            "ai": ai_state(con), "today": one(con, "SELECT COUNT(*) FROM visits WHERE day = ?", day_of(t))[0],
            "notificationCounts": notifications.summary(con, t),
            "links": _links(con),
            "days": [{"day": r["day"], "active": r["active"], "new": r["new"], "students": r["students"]}
                     for r in rows(con, "SELECT * FROM stats_days WHERE day >= ? ORDER BY day", day_of(t) - 30)]}


def deck_stats(con, v: Viewer) -> dict:
    """The creator's slides at /smp (web screens/smp): the app's totals, counts only, never a person. Anyone else: not
    found, as any other unknown address."""
    if not one(con, "SELECT is_founder FROM users WHERE id = ?", v.id)["is_founder"]:
        raise ApiError("not_found")
    t = core.now()
    n = lambda sql, *a: one(con, "SELECT COUNT(*) FROM " + sql, *a)[0]  # noqa: E731
    return {"students": n(f"students s WHERE NOT {core.staff_sql()}"), "users": n("users WHERE tg_id > 0"),
            "week": n("users WHERE seen_at >= ?", t - 7 * 86400), "month": n("users WHERE seen_at >= ?", t - 30 * 86400),
            "events": n("events WHERE status = 'published'"), "tickets": n("registrations WHERE status = 'going'"),
            # at an event's door, and at a check-in session without tickets
            "checkins": n("registrations WHERE checked_in_at IS NOT NULL") + n("qr_marks"),
            "clubs": n("orgs WHERE kind = 'club' AND status = 'active'"), "members": n("org_members"),
            "friendships": n("friendships"),
            # students signed in by each night's end, oldest first: the growth line
            "growth": [r[0] for r in rows(con, "SELECT students FROM stats_days ORDER BY day")]}


def links_night(con, top: int = 50) -> None:
    """Nightly (stats_day), kept in meta for _links: every named invite link (signin.named_link) and every student's that
    brought someone or was opened: its opens, how many signed in with KBTU by it (medals.brought) and what those did since.
    Counts only, never who came, and only whole fives leave this function: under five signed in the row has no number at
    all, any other number under five is None. By night, so no number moves as one person opens the app or writes."""
    came = [r[0] for r in rows(con, "SELECT u.id FROM users u JOIN students s ON s.user_id = u.id AND s.manual = 0 WHERE u.referred_by IS NOT NULL")]
    got = rows(con, f"""WITH came AS (SELECT u.id, u.referred_by, u.seen_at, s.verified_at FROM users u
            JOIN students s ON s.user_id = u.id AND s.manual = 0 WHERE u.referred_by IS NOT NULL)
        SELECT l.id, n.name, l.link_opens AS opens, COUNT(c.id) AS signed,
            COUNT(*) FILTER (WHERE (c.seen_at + {TZ}) / 86400 > (c.verified_at + {TZ}) / 86400) AS back,
            COUNT(*) FILTER (WHERE c.seen_at >= ?) AS week,
            COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM qr_marks k JOIN qr_sessions q ON q.id = k.session_id
                    WHERE k.user_id = c.id AND k.done_at IS NOT NULL AND {core.GUESTS_SEEN.format(e='q.event_id')})
                OR EXISTS (SELECT 1 FROM registrations r WHERE r.user_id = c.id AND (r.status = 'going' OR r.checked_in_at IS NOT NULL)
                    AND {core.GUESTS_SEEN.format(e='r.event_id')})) AS events,
            COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM org_members m JOIN orgs o ON o.id = m.org_id AND o.kind = 'club' AND o.members_hidden = 0
                WHERE m.user_id = c.id)) AS clubs,
            COUNT(*) FILTER (WHERE c.id IN (SELECT value FROM json_each(?))) AS forum
        FROM users l LEFT JOIN named_links n ON n.user_id = l.id LEFT JOIN students me ON me.user_id = l.id LEFT JOIN came c ON c.referred_by = l.id
        -- a deleted account (its student row gone) keeps others' referred_by, never a place here; nor has a banned one
        WHERE n.user_id IS NOT NULL OR me.user_id IS NOT NULL AND l.banned_at IS NULL AND (l.link_opens > 0 OR c.id IS NOT NULL)
        GROUP BY l.id ORDER BY n.user_id IS NULL, COUNT(c.id) / 5 DESC, l.id LIMIT ?""",
               core.now() - 7 * 86400, json.dumps(list(fchannel_streak.writers(con, came))), top)
    out = [{"id": r["id"], "name": r["name"], **{k: r[k] // 5 * 5 or None if r["signed"] >= 5 else None
                                                for k in ("opens", "signed", "back", "week", "events", "clubs", "forum")}} for r in got]
    out.sort(key=lambda r: (-(r["signed"] or 0), -(r["opens"] or 0)))
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('invite_links', ?)", (json.dumps(out, ensure_ascii=False),))


def _links(con) -> list[dict]:
    """The invite links as the last night counted them (links_night); a sharer deleted or banned since is out at once."""
    saved = one(con, "SELECT value FROM meta WHERE key = 'invite_links'")
    got = json.loads(saved[0]) if saved else []
    ids = [r["id"] for r in got if r["name"] is None]
    who = {p["id"]: core.person_ref(p) for p in rows(con, PERSON + f" WHERE u.id IN ({','.join('?' * len(ids))}) AND s.user_id IS NOT NULL AND u.banned_at IS NULL", *ids)}
    return [{**r, "person": who.get(r["id"])} for r in got if r["name"] is not None or r["id"] in who]


def admin_day(con, v: Viewer, day: int) -> dict:
    """One day of the chart. Only the owner sees the people who visited, during the 30-day retention window."""
    _admin(v)
    lo = day * 86400 - TZ
    who = rows(con, """SELECT u.id, u.tg_first_name, u.tg_last_name, u.tg_username, u.nick, u.created_at >= ? AS new, s.user_id IS NOT NULL AS student,
        EXISTS (SELECT 1 FROM students p WHERE p.user_id = u.id) AS profile
        FROM visits x JOIN users u ON u.id = x.user_id LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0
        WHERE x.day = ? ORDER BY u.created_at DESC""", lo, day)
    kept = day <= day_of(core.now()) and one(con, "SELECT 1 FROM visits WHERE day <= ? LIMIT 1", day) is not None
    row = one(con, "SELECT active, new FROM stats_days WHERE day = ?", day)
    return {"day": day, "active": len(who) if kept else (row["active"] if row else 0), "new": sum(r["new"] for r in who) if kept else (row["new"] if row else 0),
            "people": [{"id": r["id"], "name": r["nick"] or " ".join(x for x in (r["tg_first_name"], r["tg_last_name"]) if x) or "—",
                        "username": r["tg_username"], "new": bool(r["new"]), "student": bool(r["student"]),
                        "profile": bool(r["profile"])} for r in who] if kept and _owner(con, v) else None}


# what the translator works on (ai_next's own conditions): what the AI page counts and its retry resets
_AI_EVENTS = """FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.status = 'published' AND e.visibility = 'public' AND e.meeting = 0
        AND e.hidden_at IS NULL AND o.status = 'active' AND COALESCE(e.ends_at, e.starts_at) > ?"""
_AI_ORGS = "FROM orgs WHERE status = 'active' AND trim(description) != ''"


def admin_ai(con, v: Viewer, chain: list[str] | None = None, *, kri: bool = True) -> dict:
    """The AI page in Admin: the translator's state, what it has done and what waits or failed; the AI
    chain (llm.py: app.py gives its links) and each link's answers and failures by day."""
    _admin(v)
    from .. import llm  # llm.py doesn't import logic
    ev, og = _AI_EVENTS, _AI_ORGS
    count = lambda sql, *a: one(con, "SELECT COUNT(*) " + sql, *a)[0]  # noqa: E731
    failed = [{"kind": "event", "id": r["id"], "title": r["title"]} for r in rows(con, f"SELECT e.id, e.title {ev} AND e.lang IS NULL AND e.ai_tries >= ?", core.now(), AI_TRIES)] \
        + [{"kind": "org", "id": r["id"], "title": r["name"]} for r in rows(con, f"SELECT id, name {og} AND lang IS NULL AND ai_tries >= ?", AI_TRIES)]
    return {**ai_state(con), "chain": chain or [], "usage": llm.usage(con), "health": llm.health(con),
            "events": {"done": count(f"{ev} AND e.lang IS NOT NULL", core.now()), "waiting": count(f"{ev} AND e.lang IS NULL AND e.ai_tries < ?", core.now(), AI_TRIES)},
            "clubs": {"done": count(f"{og} AND lang IS NOT NULL"), "waiting": count(f"{og} AND lang IS NULL AND ai_tries < ?", AI_TRIES)},
            "failed": failed, "assistant": assistant.seen(con) if kri else {
                "unknown": [], "down": [], "up": 0, "downs": 0, "sent": [], "care": []}}


def ai_retry(con, v: Viewer) -> None:
    """What failed three times gets three more tries."""
    _admin(v)
    with tx(con):
        con.execute(f"UPDATE events SET ai_tries = 0 WHERE lang IS NULL AND ai_tries >= ? AND id IN (SELECT e.id {_AI_EVENTS})", (AI_TRIES, core.now()))
        con.execute(f"UPDATE orgs SET ai_tries = 0 WHERE lang IS NULL AND ai_tries >= ? AND id IN (SELECT id {_AI_ORGS})", (AI_TRIES,))


def wipe_hidden_posts(con) -> list[str]:
    """Daily: a post hidden 30 days ago (moderation's undo window, TAKEDOWN_KEEP) is wiped (wipe_post). Files to
    remove from disk."""
    with tx(con):
        # anything left, not only a title: a comment or a translation that raced the delete is swept too
        return [f for r in rows(con, """SELECT id FROM posts p WHERE hidden_at <= ? AND (title != '' OR body != '' OR photo_file_id IS NOT NULL
                OR i18n IS NOT NULL OR EXISTS (SELECT 1 FROM comments c WHERE c.post_id = p.id))""", core.now() - TAKEDOWN_KEEP)
                for f in wipe_post(con, r[0])]


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core  # noqa: E402
from .account.deletion import let_go  # noqa: E402
from .account.journal import _prune_deletion_log  # noqa: E402
from .account.me_page import me  # noqa: E402
from .account.schedules import forget_past_weeks  # noqa: E402
from .account.signin import forget_opens  # noqa: E402
from .forum import asks, forum_sweep  # noqa: E402
from .moderation import TAKEDOWN_KEEP  # noqa: E402
from .newsfeed import wipe_post  # noqa: E402
from . import ako, appeals, assistant, bday, certs, chatlist, chess, chatmod, chatsync, donations, evend, fchannel, fchannel_streak, fchannel_translate, forms, groupev, groupfind, helpus, library, mapflaws, mc_smp, outside, penpal, research, rooms, santa, stats, timetable_photo, web_auth  # noqa: E402
from .oversight import _owner  # noqa: E402
from .queues import AI_TRIES, ai_state  # noqa: E402
from .seats import notify  # noqa: E402
from .teams import roles_backfill  # noqa: E402
