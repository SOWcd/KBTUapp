"""An event cancelled or deleted: by its club, by the admin with a day's Undo, and the bot's round that deletes those
for good (organizing.py is the map)."""
from __future__ import annotations

import json

from ..db import tx

from .core import ApiError, Viewer, _admin, can, deleting, full, log_action, one, rows


def cancel_event(con, v: Viewer, eid: int) -> dict:
    """The club's Head+, or the admin (before deleting someone's event: Admin → Clubs; audited)."""
    with tx(con):
        e = one(con, "SELECT * FROM events WHERE id = ?", eid) if v.role == "admin" else None
        if e and not can(con, v, e["org_id"], "events"):
            log_action(con, v.id, "event_cancel", f"event:{eid}")
        e = e or _staff_event(con, v, eid, "events")
        if e["status"] != "published":
            raise ApiError("conflict")
        con.execute("UPDATE events SET status = 'cancelled', cancelled_at = ?, updated_at = ? WHERE id = ?", (core.now(), core.now(), eid))
        from .. import checkin as qr
        qr.cancelled(con, eid)
        evteams.cancelled(con, eid)
        # everyone it was for but who cancels it, each once: those signed up, its volunteers, door helpers whose right
        # still holds (crew.kind) and the leaders of a co-host still running it
        running = crew._RUNNING.replace(":e", str(int(eid)))
        notify_many(con, "event_cancelled", f"event:{eid}", f"""SELECT user_id FROM (SELECT user_id FROM registrations WHERE event_id = ? AND status IN ('going','hold','waitlist')
            UNION SELECT user_id FROM volunteers WHERE event_id = ? AND status != 'no' UNION SELECT w.user_id FROM event_crew w WHERE w.event_id = ? AND ?
            AND EXISTS (SELECT 1 FROM students s WHERE s.user_id = w.user_id AND s.manual = 0) AND w.org_id IN ({running}) AND NOT EXISTS (SELECT 1 FROM org_bans b WHERE b.user_id = w.user_id AND b.org_id IN ({running}))
            UNION SELECT m.user_id FROM event_cohosts c JOIN orgs o ON o.id = c.org_id AND o.status = 'active'
            JOIN org_members m ON m.org_id = c.org_id AND m.role IN ('president', 'vice')
            WHERE c.event_id = ? AND c.status = 'accepted') WHERE user_id != ?""", eid, eid, eid, crew._works(e), eid, v.id, payload=as_was(con, eid))
        con.execute("DELETE FROM bot_outbox WHERE kind = 'remind_2h' AND ref LIKE ? AND sent_at IS NULL", (f"event:{eid}:%",))
    return full(con, v, one(con, "SELECT * FROM events WHERE id = ?", eid))


def delete_event(con, v: Viewer, eid: int) -> tuple[list[str], list[str]]:
    """A draft, or a cancelled event (a test or a mistake shouldn't hang in Studio forever). Not one
    with payments: deleting it would take the receipts with it, the only record of money that changed hands.
    The admin may delete any event, paid and photographed too: a club asks him to remove a test (the
    button is in Admin only, its confirm names what goes). Returns the receipt images and photos to delete from disk:
    a receipt is personal and nobody could open it any more."""
    if v.role != "admin":
        e = _draft_event(con, v, eid)  # a member's own draft too
        if e["status"] not in ("draft", "cancelled"):
            raise ApiError("conflict")
        if one(con, "SELECT 1 FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE r.event_id = ?", eid):
            raise ApiError("conflict", "paid")
    return _delete_event(con, eid)


def _delete_event(con, eid: int) -> tuple[list[str], list[str]]:
    with tx(con):
        from .. import checkin as qr
        qr.cancelled(con, eid)
        con.execute("DELETE FROM meta WHERE key IN (?, ?, ?)", (f"evdel:{eid}", f"u18:{eid}", f"guests:{eid}"))
        con.execute("DELETE FROM bot_outbox WHERE kind = 'u18_leave' AND ref LIKE ?", (f"u18:{eid}:%",))
        # a cancel still in the queue outlives the event: its words stay on the row
        con.execute("""UPDATE bot_outbox SET payload = (SELECT json_object('event', json_object('title', e.title, 'i18n', e.i18n, 'starts_at', e.starts_at,
            'place', e.place, 'online', e.online, 'org_name', o.name)) FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ?)
            WHERE kind = 'event_cancelled' AND ref = ? AND sent_at IS NULL AND error IS NULL""", (eid, f"event:{eid}"))
        paid = [r[0] for r in rows(con, """SELECT c.file_id FROM receipts c JOIN registrations r ON r.id = c.registration_id
            WHERE r.event_id = ?""", eid)]
        pics = [r[0] for r in rows(con, "SELECT file_id FROM event_photos WHERE event_id = ?", eid)]
        pics += [f for f in _pictures(con, eid) if f not in pics]
        clips = one(con, "SELECT video_id, wide_video_id FROM events WHERE id = ?", eid)
        pics += [f for f in gallery.album_gone(con, eid) if f not in pics]  # a closed event's Gallery posts never turn public
        post = one(con, "SELECT channel_msg FROM events WHERE id = ?", eid)
        doc = _doc_paths(con, eid)
        for sl in rows(con, "SELECT slug, org_id FROM short_links WHERE event_id = ?", eid):  # they go with it (cascade)
            _keep_name(con, sl["slug"], sl["org_id"])
        if not con.execute("DELETE FROM events WHERE id = ?", (eid,)).rowcount:
            raise ApiError("not_found")
        retire_videos(con, *clips)
        # its channel post goes too (it stayed), with the copy in the discussion group: the bot's next
        # round deletes them (chores.post_channel), the event's row is gone by then
        thread = one(con, "DELETE FROM meta WHERE key = ? RETURNING value", f"thread:{eid}")
        if post and post[0]:
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"channel_gone:{post[0]}", thread[0] if thread else ""))
        receipts = [p for f in paid for p in _drop_photo(con, f)]
        photos = [p for f in pics for p in _drop_unused(con, f)] + doc  # the rules' pages: the cascade took their row
    return receipts, photos


EVENT_UNDO = 86400  # Admin's delete: hidden at once, gone for good a day later (Admin → Done has the Undo till then)


def admin_delete_event(con, v: Viewer, eid: int) -> None:
    """The admin deletes a club's event (a test, a mistake; paid and photographed too): hidden from everyone at once
    (hidden_at), deleted with its receipts and photos by the bot's round after EVENT_UNDO (events_gone)."""
    _admin(v)
    with tx(con):
        e = one(con, "SELECT id, title, status, hidden_at, COALESCE(ends_at, starts_at, 0) > ? AS ahead FROM events WHERE id = ?", core.now(), eid)
        if not e:
            raise ApiError("not_found")
        if deleting(con, eid):
            raise core.decided(con, f"event:{eid}")
        # people hold seats or paid for one still ahead: it's cancelled first (they hear it, seats and receipts stay); then deleted
        if e["status"] == "published" and e["ahead"] and one(con, """SELECT 1 FROM registrations WHERE event_id = ? AND status IN ('going', 'hold', 'waitlist')
                UNION ALL SELECT 1 FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE r.event_id = ?""", eid, eid):
            raise ApiError("conflict", "cancel_first")
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"evdel:{eid}", json.dumps({"due": core.now() + EVENT_UNDO, "hidden": e["hidden_at"]})))
        con.execute("UPDATE events SET hidden_at = COALESCE(hidden_at, ?) WHERE id = ?", (core.now(), eid))
        log_action(con, v.id, "event_delete", f"event:{eid}", json.dumps({"title": e["title"]}))


def undo_delete_event(con, v: Viewer, eid: int) -> None:
    _admin(v)
    with tx(con):
        k = one(con, "DELETE FROM meta WHERE key = ? RETURNING value", f"evdel:{eid}")
        if not k:
            raise ApiError("not_found")
        con.execute("UPDATE events SET hidden_at = ? WHERE id = ?", (json.loads(k[0])["hidden"], eid))
        log_action(con, v.id, "event_undo", f"event:{eid}")


def events_gone(con) -> tuple[list[str], list[str]]:
    """The bot's round: the admin's deletes past their Undo, gone for good; their receipts and photos (to delete)."""
    receipts: list[str] = []
    photos: list[str] = []
    for k, val in rows(con, "SELECT key, value FROM meta WHERE key LIKE 'evdel:%'"):
        if json.loads(val)["due"] <= core.now():
            con.execute("UPDATE events SET hidden_at = COALESCE(hidden_at, ?) WHERE id = ?", (core.now(), int(k[6:])))  # whatever undid the hide meanwhile
            try:
                r, p = _delete_event(con, int(k[6:]))
            except ApiError:  # gone meanwhile (its club's own delete)
                con.execute("DELETE FROM meta WHERE key = ?", (k,))
                continue
            receipts += r
            photos += p
    return receipts, photos


# the other domains' and organizing's, imported last (as organizing.py does): each needs their names only
# when a function runs
from . import core, crew, evteams, gallery  # noqa: E402
from .account.settings import _drop_photo, _drop_unused  # noqa: E402
from .clubs import _keep_name  # noqa: E402
from .seats import as_was, notify_many  # noqa: E402
from .organizing import _staff_event, _draft_event  # noqa: E402
from .evdoc import _doc_paths  # noqa: E402
from .evfields import _pictures  # noqa: E402
from .queues import retire_videos  # noqa: E402
