"""An event's life in Studio: a draft made (by staff too), edited, sent to the President and Vices, published and its
followers told; the room changed on the spot, sign-up closed (organizing.py is the map)."""
from __future__ import annotations

import json
import sqlite3

from ..db import tx

from .core import FULL_TOOLS, ApiError, Viewer, _org, at_least, can, full, log_action, one, rights_of, role_in, rows, taken


DRAFTS_A_DAY = 5  # a member's own (without the "events" right): each one is the President's and the Vices' to read


def create_event(con, v: Viewer, oid: int, body: dict, *, guest_list: bool = False, capped: bool = True) -> dict:
    """A draft. The "events" right publishes it; any other member of the club sends theirs to its President and Vices
    (submit_event), and it stays theirs to edit until one of them approves it."""
    member = not can(con, v, oid, "events")
    if member and not at_least(role_in(con, v, oid), "member"):
        raise ApiError("forbidden")
    org = _org(con, oid)
    f = {**clean_event(body, bool(org["can_oversee"])), **_pay(con, v, body, org), **_partner(con, v, body, org), **evteams.settings(body)}
    f |= online_fields(body, None)
    if body.get("schoolOnly"):
        f["school"] = _school_only(org, True)
    _partner_ok(f)
    evteams.settings_ok(con, f)
    _meeting_ok(con, v, oid, f, bool(f.get("price")))
    f["cover_file_id"], f["cover_focus"], f["memo"] = _cover(con, v, body, None), _focus(body, None), _memo(body, None) if org["official"] or org["top_at"] else None
    f["video_id"], f["wide_video_id"] = _video(con, v, body, None), _video(con, v, body, None, "wideVideoId")
    f.update(_own_tr(body, f))
    if guest_list:
        f.update(guest_list=1, age_check=1)
    with tx(con):  # bad slides leave no draft behind
        if not (at_least(role_in(con, v, oid), "member") if member else can(con, v, oid, "events")):
            raise ApiError("forbidden")  # out of the club, or the right gone, a moment ago
        if member and one(con, "SELECT COUNT(*) FROM events WHERE org_id = ? AND created_by = ? AND created_at > ?", oid, v.id, core.now() - 86400)[0] >= DRAFTS_A_DAY:
            raise ApiError("rate_limited", "drafts")
        if capped:  # not the server's own import (kbtu.admin)
            core.rate_attempt(con, v.id, "event_draft", 20)  # a leader sets up a term's sessions in one sitting
        cur = con.execute(f"""INSERT INTO events (id, org_id, status, {', '.join(f)}, tint, created_by, created_at, updated_at)
            VALUES (?, ?, 'draft', {', '.join('?' * len(f))}, ?, ?, ?, ?)""", (core.next_id(con, "events"), oid, *f.values(), shade(f["color"]), v.id, core.now(), core.now()))
        e = one(con, "SELECT * FROM events WHERE id = ?", cur.lastrowid)
        _slides(con, v, body, e, f["cover_file_id"])
        _cover_by(con, v, body, e["id"], f["cover_file_id"], None)
        if "santa" in body:
            santa.set_on(con, e["id"], body["santa"])
        santa.check_event(con, e["id"], f)
    return full(con, v, e)


def staff_create_event(con, v: Viewer, oid: int, body: dict, via: str = "admin", *, guest_list: bool = False) -> dict:
    """A club's draft made for it by the app's admin (Admin, X-Staff-Org) or the operator (kbtu.admin, via "server"):
    v carries staff_org = oid. Every rule is create_event's; never the money (the club sets its price and Kaspi details
    itself in Studio), whatever v's own role in the club. The owner's log names who, the club and the event."""
    if v.role != "admin" or v.staff_org != oid:
        raise ApiError("forbidden", "staff")
    # the creator (lent_full) has every option its President has; anyone else makes a plain public free event alone: the
    # money, the team's meetings, its volunteers, a leaders' call and the DMP memo are the club's own
    if not v.lent_full and any(body.get(k) is not None for k in ("price", "payToName", "payPhone", "freeFirst")):
        raise ApiError("forbidden", "price")
    if not v.lent_full and (body.get("visibility") not in (None, "public") or any(body.get(k) for k in ("meeting", "forBoard", "meetingTag", "leadersFrom", "volunteers"))):
        raise ApiError("forbidden", "plain")
    org = _org(con, oid)
    partner = bool(body.get("guestHost"))
    if org["status"] != "active" or partner and not (org["official"] or org["top_at"]):  # a partner's link out: a recognised club's alone here
        raise ApiError("forbidden", "partner" if org["status"] == "active" else "staff")
    with tx(con):
        e = create_event(con, v, oid, body if v.lent_full else {k: x for k, x in body.items() if k != "memo"}, guest_list=guest_list, capped=via != "server")
        log_action(con, v.id, "staff_create", f"event:{e['id']}", json.dumps({"org": oid, "via": via, **({"partner": True} if partner else {})}))
        _log_full(con, v, oid, e["id"], body)
    return e


# what the creator's lent_full adds to staff's plain event: each one set names him and the club in the owner's log
FULL_ONLY = ("price", "freeFirst", "volunteers", "guestHost", "memo", "videoId", "wideVideoId", "meeting", "forBoard", "meetingTag", "leadersFrom")


def _log_full(con, v: Viewer, oid: int, eid: int, body: dict) -> None:
    got = {k: body[k] for k in FULL_ONLY if body.get(k)} | ({"visibility": body["visibility"]} if body.get("visibility") not in (None, "public") else {})
    if v.lent_full and got:
        log_action(con, v.id, "staff_full", f"org:{oid}", json.dumps({"event": eid, **got}, ensure_ascii=False))


SLIDES = 9   # Limit the carousel to ten photos including the cover.


def _slides(con, v: Viewer, body: dict, e: sqlite3.Row, cover: int | None) -> None:
    """The editor's slideIds: absent keeps, [] clears; each one already on this event (a co-organizer's) or my own upload."""
    if "slideIds" not in body:
        return
    ids = body["slideIds"]
    if not isinstance(ids, list) or len(ids) > SLIDES or len(set(ids)) != len(ids) \
            or any(not isinstance(i, int) or isinstance(i, bool) for i in ids) or (cover is not None and cover in ids):
        raise ApiError("bad_input")
    for i in ids:
        if not one(con, """SELECT 1 FROM event_slides WHERE event_id = ? AND file_id = ?
                UNION ALL SELECT 1 FROM files WHERE id = ? AND kind = 'event_cover' AND owner_id = ?""", e["id"], i, i, v.id):
            raise ApiError("bad_input")
    con.execute("DELETE FROM event_slides WHERE event_id = ?", (e["id"],))
    con.executemany("INSERT INTO event_slides (event_id, pos, file_id) VALUES (?, ?, ?)", [(e["id"], n, i) for n, i in enumerate(ids)])
    core._SHARED.pop(("event", e["id"]), None)  # the Afisha's card shows them (other workers: core.SHARED_TTL)


def update_event(con, v: Viewer, eid: int, body: dict) -> dict:
    org = one(con, "SELECT o.* FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ?", eid)
    f = clean_event(body, bool(org and org["can_oversee"]))
    with tx(con):
        e = _draft_event(con, v, eid)
        if e["status"] == "cancelled":
            raise ApiError("closed")
        if e["late_signup"] and f["late_signup"] and (f["starts_at"], f["ends_at"]) == (e["starts_at"], e["ends_at"]) and e["reg_until"] is not None and e["reg_until"] <= core.now():
            f["reg_until"] = e["reg_until"]  # an unrelated save does not undo Close registration
        f |= _pay(con, v, body, org, e) | _partner(con, v, body, org, e) | evteams.settings(body) | online_fields(body, e["online"])
        if "schoolOnly" in body:
            f["school"] = _school_only(org, body["schoolOnly"])
        _partner_ok(f, e)
        evteams.settings_ok(con, f, e)
        get = lambda k: f[k] if k in f else e[k]  # noqa: E731
        if (get("visibility") != "public" or get("meeting") or get("guest_host")) \
                and one(con, "SELECT 1 FROM event_cohosts WHERE event_id = ? AND status != 'declined'", eid):
            raise ApiError("bad_input", "cohost")  # a co-host only on a public event (cohosts.py): remove it first
        if e["visibility"] == "public" and get("visibility") != "public" and e["price"] and one(con,
                """SELECT 1 FROM registrations WHERE event_id = ? AND free = 0
                AND (status = 'going' OR status = 'hold' AND hold_until >= ?)""", eid, core.now()):
            raise ApiError("conflict", "paid_audience")  # a ticket or transfer in progress keeps its audience
        _meeting_ok(con, v, e["org_id"], f, bool(f["price"] if "price" in f else e["price"]), (e["meeting"], e["meeting_tag"], e["for_board"]), e["visibility"])
        if f["seats"] is not None and f["seats"] < taken(con, eid):
            raise ApiError("conflict")  # seats can't drop below who is already in
        if f["needs_phone"] and not e["needs_phone"] and one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND status != 'cancelled'", eid):
            raise ApiError("conflict", "needs_phone")  # those in never agreed to give it here (the export sends it)
        worn = _pictures(con, eid)
        f["cover_file_id"], f["cover_focus"], f["memo"] = _cover(con, v, body, e["cover_file_id"]), _focus(body, e["cover_focus"]), _memo(body, e["memo"]) if org and (org["official"] or org["top_at"]) and (v.lent_full or not v.staff_org) else e["memo"]  # the admin from Admin never touches the club's memo (the creator as its President)
        f["video_id"], f["wide_video_id"] = _video(con, v, body, e["video_id"]), _video(con, v, body, e["wide_video_id"], "wideVideoId")
        _slides(con, v, body, e, f["cover_file_id"])
        _cover_by(con, v, body, eid, f["cover_file_id"], e["cover_file_id"])
        if "santa" in body:  # Secret Santa's switch (santa.py); left out: kept
            santa.set_on(con, eid, body["santa"])
        santa.check_event(con, eid, f)
        if (f["memo"], f["starts_at"], f["ends_at"]) != (e["memo"], e["starts_at"], e["ends_at"]):
            f["memo_sent_at"] = f["memo_sent_by"] = None  # changed requests go to DMP again
        if (f["title"], f["description"]) != (e["title"], e["description"]):
            f["i18n"], f["lang"], f["ai_tries"] = None, None, 0  # translated again (ai.py)
        f.update(_own_tr(body, f))
        con.execute(f"UPDATE events SET {', '.join(k + ' = ?' for k in f)}, tint = ?, updated_at = ? WHERE id = ?",
                    (*f.values(), shade(f["color"]), core.now(), eid))
        after = one(con, "SELECT * FROM events WHERE id = ?", eid)
        if e["price"] and not after["price"]:  # free now: whoever was about to pay is simply in
            sweep_holds(con, eid)  # expire old holds under the new price so promoted waiters get free tickets
            con.execute("UPDATE registrations SET hold_until = NULL WHERE event_id = ? AND status = 'going' AND hold_until IS NOT NULL", (eid,))
            for (uid,) in rows(con, "SELECT user_id FROM registrations WHERE event_id = ? AND status = 'hold'", eid):
                con.execute("UPDATE registrations SET status = 'going', hold_until = NULL, updated_at = ? WHERE event_id = ? AND user_id = ?", (core.now(), eid, uid))
                evteams.paid(con, one(con, "SELECT id FROM registrations WHERE event_id = ? AND user_id = ?", eid, uid)[0])
                _remind(con, uid, after)
        _changed(con, v, e, after)
        _log_full(con, v, e["org_id"], eid, body)
        cohost_changed(con, e, after)
        promote(con, after)
        retire(con, *worn)  # those it still wears stay
        retire_videos(con, e["video_id"], e["wide_video_id"])
    return full(con, v, after)


def _changed(con, v: Viewer, e: sqlite3.Row, after: sqlite3.Row) -> None:
    """Who hears that a published event moved: the room DMP gave for a place to be confirmed,
    or one KBTU room for another, tells nobody (the 2-hour reminder shows it; at once for those with reminders off);
    another venue or a new time tells them, edits within 10 minutes in one message (the bot reads the event when it
    sends); within 2 hours of the start or during it, at once and only to those not checked in. A new place also gets a
    line in the event's Updates."""
    eid, moved = e["id"], e["starts_at"] != after["starts_at"]
    placed = (e["place"], e["place_url"], e["online"]) != (after["place"], after["place_url"], after["online"])
    if e["status"] != "published" or not (moved or placed):
        return
    if v:  # a person, not the system; fixing a room several times in a row is normal
        core.rate_attempt(con, v.id, "event_move", 30)
    soon = core.now() >= after["starts_at"] - 2 * 3600
    # a room of the main building: TBA -> room, room -> room
    quiet = not moved and e["online"] is None and not e["place_url"] and not after["place_url"] and in_main(after["place"]) and (not e["place"] or in_main(e["place"]))
    if moved:  # one statement for every registration's old reminder, not one per person
        con.execute("""DELETE FROM bot_outbox WHERE kind = 'remind_2h' AND ref LIKE ? AND sent_at IS NULL AND user_id IN
            (SELECT user_id FROM registrations WHERE event_id = ? AND status IN ('going','hold','waitlist'))""", (f"event:{eid}:%", eid))
        # a leaders meeting's "in an hour" (admin meeting call) follows the new start
        con.execute("""UPDATE bot_outbox SET send_after = MAX(?, ?) WHERE kind = 'meet_call' AND ref = ? AND sent_at IS NULL AND error IS NULL""",
                    (core.now(), after["starts_at"] - 3600, f"mc:{eid}"))
    if moved and not soon:  # holds and the waitlist get a reminder once paid or seated
        notify_many(con, "remind_2h", f"event:{eid}:{after['starts_at']}", """SELECT r.user_id FROM registrations r
            JOIN users u ON u.id = r.user_id WHERE r.event_id = ? AND r.status = 'going' AND u.n_remind""",
            eid, after=after["starts_at"] - 7200)
    notify_many(con, "event_changed", f"event:{eid}:{after['updated_at']}", """SELECT r.user_id FROM registrations r
        JOIN users u ON u.id = r.user_id WHERE r.event_id = ? AND r.status IN ('going','hold','waitlist')
        AND (NOT ? OR COALESCE(r.checked_in_at, 0) = 0) AND NOT (? AND u.n_remind)
        AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = r.user_id AND b.kind = 'event_changed'
            AND b.ref LIKE ? AND b.sent_at IS NULL AND b.error IS NULL)""",
        eid, soon, quiet and not soon, f"event:{eid}:%", after=core.now() if soon or moved else core.now() + 600)  # always on
    if placed and after["place"]:
        con.execute("INSERT INTO event_updates (id, event_id, author_id, body, created_at) VALUES (?, ?, ?, ?, ?)",
                    (core.next_update_id(con), eid, v.id, f"📍 → {after['place']}", core.now()))


def change_place(con, v: Viewer, eid: int, place: object) -> dict:
    """Studio's "Change room" during an event (rooms change on the spot): a KBTU room in one tap, the rules above."""
    text = " ".join(str(place or "").split())
    if len(text) <= 80:
        text = campus_place(text) or text
    if not 0 < len(text) <= 80:
        raise ApiError("bad_input")
    with tx(con):
        e = _staff_event(con, v, eid, "events")
        if e["status"] != "published" or end_of(e) < core.now():
            raise ApiError("closed")
        con.execute("UPDATE events SET place = ?, place_url = NULL, online = NULL, updated_at = ? WHERE id = ?", (text, core.now(), eid))
        after = one(con, "SELECT * FROM events WHERE id = ?", eid)
        _changed(con, v, e, after)
        cohost_changed(con, e, after)
    return full(con, v, after)


REVIEW_REASONS = ("details", "when", "cover", "repeat", "later")  # why a member's draft comes back: a list, never typed words


def submit_event(con, v: Viewer, eid: int) -> dict:
    """A member's own draft goes to the club's President and Vices: the bot tells each, Studio shows it on top."""
    with tx(con):
        e = _draft_event(con, v, eid)
        if e["status"] != "draft" or e["created_by"] != v.id or can(con, v, e["org_id"], "events"):
            raise ApiError("conflict")  # an organizer publishes theirs
        if e["starts_at"] <= core.now():
            raise ApiError("closed")
        con.execute("""INSERT INTO event_reviews (event_id, asked_at) VALUES (?, ?)
            ON CONFLICT (event_id) DO UPDATE SET asked_at = excluded.asked_at, reason = NULL, returned_at = NULL""", (eid, core.now()))
        for (uid,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role IN ('president', 'vice') AND user_id != ?", e["org_id"], v.id):
            if "events" in rights_of(con, uid, e["org_id"]):  # only who may answer it (review_event)
                notify(con, uid, "event_review", f"er:{eid}:{core.now() // 86400}")  # sent again after a return: one ping a day
    return full(con, v, e)


def review_event(con, v: Viewer, eid: int, ok: object, reason: object = None) -> dict:
    """The club's President or a Vice answers a member's draft: yes publishes it as their own Publish would, no sends it
    back with a reason from the list."""
    with tx(con):
        e = one(con, "SELECT * FROM events WHERE id = ?", eid)
        if not e or e["hidden_at"]:
            raise ApiError("not_found")
        # the "events" right publishes, as Publish would; nobody passes their own draft
        if role_in(con, v, e["org_id"]) not in ("president", "vice") or not can(con, v, e["org_id"], "events") or e["created_by"] == v.id:
            raise ApiError("forbidden")
        if e["status"] != "draft" or not one(con, "SELECT 1 FROM event_reviews WHERE event_id = ? AND asked_at IS NOT NULL", eid):
            raise ApiError("conflict")
        if ok is True:
            out = _publish(con, v, e, True)
            if e["created_by"] and e["created_by"] != v.id:
                notify(con, e["created_by"], "event_approved", f"ea:{eid}")
            return out
        if ok is not False or reason not in REVIEW_REASONS:
            raise ApiError("bad_input")
        con.execute("UPDATE event_reviews SET asked_at = NULL, reason = ?, returned_at = ? WHERE event_id = ?", (reason, core.now(), eid))
        if e["created_by"] and e["created_by"] != v.id:
            notify(con, e["created_by"], "event_returned", f"eb:{eid}:{core.now() // 86400}")
    return full(con, v, e)


def publish_event(con, v: Viewer, eid: int, *, announce: bool = True) -> dict:
    with tx(con):
        return _publish(con, v, _staff_event(con, v, eid, "events"), announce)


def _publish(con, v: Viewer, e: sqlite3.Row, announce: bool) -> dict:
    """A draft goes out (inside the caller's transaction): who hears it, and whether the club's followers did."""
    eid = e["id"]
    if e["status"] != "draft":
        raise ApiError("conflict")
    if e["starts_at"] <= core.now():
        raise ApiError("closed")
    if announce:
        core.rate_attempt(con, v.id, "event_publish", 40)  # a term's sessions go out together, and approved members' drafts count too
    con.execute("""UPDATE events SET status = 'published', published_at = ?, updated_at = ?, silent_publish = ?
        WHERE id = ?""", (core.now(), core.now(), int(not announce), eid))
    con.execute("DELETE FROM event_reviews WHERE event_id = ?", (eid,))  # a member's draft: answered, whoever published it
    from .. import roll  # imports logic: here, not at the top
    roll.seatless(con, eid)
    told = None
    if announce:
        if e["visibility"] == "leaders":  # every invited leader hears at once (always on)
            for (uid,) in _invited_leaders(con, e, exclude=v.id):
                notify(con, uid, "leaders_invite", f"li:{eid}")
        if e["meeting"]:  # everyone expected hears at once (always on)
            for uid in _expected(con, e):
                if uid != v.id:
                    notify(con, uid, "meeting_invite", f"mi:{eid}")
        if e["visibility"] == "public" and not e["guest_host"]:  # subscribers hear about it (can be turned off); a partner's: the feed only
            after = _tell_after(con, e)
            told = after is None
            if told:
                tell_followers(con, e, e["org_id"], v.id)
        cohost_tell(con, one(con, "SELECT * FROM events WHERE id = ?", eid), v.id)  # an accepted co-host's followers, by its own week
    out = full(con, v, one(con, "SELECT * FROM events WHERE id = ?", eid))
    # Studio's toast says whether the followers heard, and if not, from when a next event may tell them
    return out if told is None else {**out, "told": told, "tellAfter": after}


TELL_EVERY = 7 * 86400  # a student initiative's followers hear of a new event once a week at most; an official club's of each


def tell_followers(con, e, oid: int, actor: int, payload: str = "{}") -> None:
    q = """SELECT s.user_id FROM subscriptions s JOIN users u ON u.id = s.user_id
        WHERE s.org_id = ? AND u.n_new_events = 1 AND s.user_id != ?"""
    if e["school"]:  # a school's own event: each follower's school checked one by one
        subscribers = rows(con, q, oid, actor)
        for (uid,) in subscribers:
            if sees_school(con, uid, e):
                notify(con, uid, "new_event", f"event:{e['id']}", payload)
    else:
        subscribers = one(con, q + " LIMIT 1", oid, actor)
        notify_many(con, "new_event", f"event:{e['id']}", q, oid, actor, payload=payload)
    # The cooldown depends on the subscriber list before school filtering. Zero overrides the historical fallback.
    if subscribers:
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"told:{oid}", str(core.now())))
    else:
        con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '0')", (f"told:{oid}",))


def _tell_after(con, e: sqlite3.Row) -> int | None:
    """None: an event published now may tell the club's followers; else when the next one may. A club without the ✓:
    once per rolling week, from the last time they were told (meta told:<org>, so deleting a cancelled event buys no
    other), or before that was kept, its last public event published (cancelled ones too)."""
    if one(con, f"SELECT {FULL_TOOLS} FROM orgs WHERE id = ?", e["org_id"])[0]:  # a club at the top too; an office (DMP, the app's) is KBTU's own
        return None
    t = one(con, """SELECT COALESCE((SELECT CAST(value AS INTEGER) FROM meta WHERE key = ?), (SELECT MAX(published_at) FROM events
        WHERE org_id = ? AND id != ? AND visibility = 'public' AND guest_host IS NULL AND status != 'draft' AND silent_publish = 0))""",
            f"told:{e['org_id']}", e["org_id"], e["id"])[0]
    return t + TELL_EVERY if t and t + TELL_EVERY > core.now() else None


def set_reg_until(con, v: Viewer, eid: int, until: object) -> dict:
    """Registration closes now ("now"), at a time up to the start, or stays open to the start (null): Admin's "Close
    registration" and its Undo (the editor's "Sign-up until" sets the same column)."""
    with tx(con):
        e = _staff_event(con, v, eid, "events")
        if e["status"] == "cancelled":
            raise ApiError("closed")
        at = core.now() if until == "now" else until
        # a late sign-up event takes sign-ups until its end: "now" closes it while it runs too
        last = end_of(e) if until == "now" and e["late_signup"] else e["starts_at"]
        if not (at is None or isinstance(at, int) and not isinstance(at, bool) and 0 < at <= last):
            raise ApiError("bad_input")
        if until != "now":  # a Santa game's deadline: an hour before its gifts day at the latest
            santa.check_event(con, eid, {"reg_until": at, "starts_at": e["starts_at"]})
        con.execute("UPDATE events SET reg_until = ?, updated_at = ? WHERE id = ?", (at, core.now(), eid))
    return full(con, v, one(con, "SELECT * FROM events WHERE id = ?", eid))


# the other domains' and organizing's, imported last (as organizing.py does): each needs their names only
# when a function runs
from . import core, evteams, santa  # noqa: E402
from .cohosts import changed as cohost_changed, tell as cohost_tell  # noqa: E402
from .seats import _remind, end_of, notify, notify_many, promote, sees_school, sweep_holds  # noqa: E402
from .daily import _memo  # noqa: E402
from .queues import _video, retire_videos  # noqa: E402
from .account.settings import retire  # noqa: E402
from .organizing import _staff_event, _draft_event, shade, _invited_leaders, _expected  # noqa: E402
from .evfields import (campus_place, clean_event, in_main, online_fields, _meeting_ok, _cover, _focus, _pictures, _cover_by, _pay, _partner, _partner_ok,  # noqa: E402
    _school_only, _own_tr)
