"""Around an event: its ratings, Bring a friend, the guests' album, the organizers' Updates (organizing.py is the map)."""
from __future__ import annotations

import sqlite3

from ..db import tx

from .core import ApiError, PERSON, Viewer, at_least, can, friend_ids, full, media_shape, need_student, one, person_ref, role_in, rows


RATE_FOR = 7 * 86400   # a rating is taken from the end of the event this long
RATE_SHOW = 3          # the club sees the ratings from this many on, so a small club can't tell who wrote what


def _rating_open(e: sqlite3.Row) -> bool:
    end = end_of(e)
    return end <= core.now() <= end + RATE_FOR


def _rating_view(con, v: Viewer, e: sqlite3.Row, head: bool) -> dict:
    """What the event sheet shows about ratings: mine (and whether I may still give one: checked in, ended, within 7
    days), and for the club's Head+ the anonymous summary — average, the five counts, the comments, no names; under
    RATE_SHOW of them, only how many."""
    mine = one(con, "SELECT score FROM event_ratings WHERE event_id = ? AND user_id = ?", e["id"], v.id) if v.student else None
    came = v.student and one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND checked_in_at IS NOT NULL", e["id"], v.id)
    out = {"myRating": mine["score"] if mine else None, "canRate": bool(came) and _rating_open(e), "ratings": None}
    if head:
        rs = rows(con, "SELECT score, comment, created_at FROM event_ratings WHERE event_id = ? ORDER BY created_at DESC", e["id"])
        if 0 < len(rs) < RATE_SHOW:  # so few the club could tell who wrote what: the count alone
            out["ratings"] = {"avg": None, "count": len(rs), "dist": [], "comments": []}
        elif rs:
            out["ratings"] = {"avg": round(sum(r["score"] for r in rs) / len(rs), 1), "count": len(rs),
                              "dist": [sum(1 for r in rs if r["score"] == s) for s in range(1, 6)],
                              "comments": [{"score": r["score"], "body": r["comment"], "at": r["created_at"]} for r in rs if r["comment"]][:50]}
    return out


def rate_event(con, v: Viewer, eid: int, score: object, comment: object) -> dict:
    """One tap after the event: only those checked in, from the end until 7 days later;
    changing one's mind is fine. Anonymous to the club."""
    need_student(v)
    if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
        raise ApiError("bad_input")
    text = str(comment or "").strip()[:300]
    if text:
        apple.need_terms(con, v)
    with tx(con):
        e = _event(con, v, eid)
        if not _rating_view(con, v, e, False)["canRate"]:
            raise ApiError("forbidden")
        public_after = end_of(e) + RATE_FOR if e["status"] == "published" and not e["hidden_at"] and e["visibility"] == "public" and not e["school"] else None
        # MAX keeps NULL for a private vote and never moves a vote's original publication deadline earlier.
        con.execute("""INSERT INTO event_ratings (event_id, user_id, score, comment, created_at, public_after) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (event_id, user_id) DO UPDATE SET score = excluded.score, comment = excluded.comment,
            created_at = excluded.created_at, public_after = MAX(event_ratings.public_after, excluded.public_after)""",
                    (eid, v.id, score, text, core.now(), public_after))
    return full(con, v, e)


def dismiss_rating(con, v: Viewer, eid: int) -> None:
    """Quiet the in-app prompt across devices. The event's rating form still works."""
    need_student(v)
    with tx(con):
        e = _event(con, v, eid)
        if e["status"] != "published" or e["hidden_at"] or not _rating_open(e):
            raise ApiError("forbidden")
        if not con.execute("""UPDATE registrations SET rating_dismissed = 1
            WHERE event_id = ? AND user_id = ? AND checked_in_at IS NOT NULL""", (eid, v.id)).rowcount:
            raise ApiError("forbidden")


def _ask_rating(con, uid: int, e: sqlite3.Row) -> None:
    """Checked in: an hour after the end the bot asks how it was (follows the reminders switch)."""
    notify(con, uid, "rate", f"rate:{e['id']}", after=end_of(e) + 3600)


INVITES_A_DAY = 30


def event_invites(con, v: Viewer, eid: int) -> list[dict]:
    """"Bring a friend": my friends and where each one stands with this event — to invite, invited by me, or
    going (only for those who show where they go; the rest look invitable and the bot simply stays quiet)."""
    need_student(v)
    e = _event(con, v, eid)
    out = []
    # who's coming and whom I asked: read once for the list, not per friend
    signed = {r[0] for r in rows(con, f"""SELECT user_id FROM registrations WHERE event_id = ? AND status IN ('going', 'hold', 'waitlist')
        AND {core.GUESTS_SEEN.format(e='event_id')}""", eid)}  # a private-guests org's: every friend looks invitable
    invited = {r[0] for r in rows(con, "SELECT to_id FROM friend_invites WHERE from_id = ? AND event_id = ?", v.id, eid)}
    for p in rows(con, PERSON + " WHERE u.id IN (SELECT b FROM friendships WHERE a = ? UNION SELECT a FROM friendships WHERE b = ?)", v.id, v.id):
        if not sees_school(con, p["id"], e):  # a school's own event: friends of another school aren't offered (no query for any other event)
            continue
        going, asked = p["show_going"] and p["id"] in signed, p["id"] in invited
        out.append({"person": person_ref(p), "state": "going" if going else "invited" if asked else "none"})
    rank = {"none": 0, "invited": 1, "going": 2}
    return sorted(out, key=lambda x: (rank[x["state"]], x["person"]["name"]))


def invite_friend(con, v: Viewer, eid: int, uid: object) -> list[dict]:
    """The bot brings my friend our card: "<name> invites you to <title>" + Open. Once per friend and event; public
    events that haven't started; 30 invites a day."""
    need_student(v)
    e = _event(con, v, eid)
    if not isinstance(uid, int) or isinstance(uid, bool) or uid not in friend_ids(con, v.id) or not sees_school(con, uid, e):
        raise ApiError("forbidden")
    if e["status"] != "published" or e["starts_at"] <= core.now() or e["visibility"] != "public":
        raise ApiError("closed")
    with tx(con):  # counted under the write lock: two taps at once never pass the cap together
        if one(con, "SELECT COUNT(*) FROM friend_invites WHERE from_id = ? AND created_at > ?", v.id, core.now() - 86400)[0] >= INVITES_A_DAY:
            raise ApiError("rate_limited")
        if con.execute("INSERT OR IGNORE INTO friend_invites (from_id, to_id, event_id, created_at) VALUES (?, ?, ?, ?)", (v.id, uid, eid, core.now())).rowcount:
            notify(con, uid, "friend_invite", f"fi:{eid}:{v.id}")  # the bot skips it if they're already in by then
    return event_invites(con, v, eid)


ALBUM_EACH, ALBUM_TEAM, ALBUM_MAX = 50, 50, 1000  # a guest's photos, the organizing team's (the photographer's set), all
ALBUM_FOR = 7 * 86400                            # photos are added from the start until a week after the end
PHOTO_REPORT_AT = 3                              # the third photo tells everyone who came (an hour after the end at the earliest)


# A photo a viewer may see, an album's or the Gallery's (its one ?: the viewer; `f` is the file): reported by me, or by
# PHOTO_HIDE people and not kept by a moderator, it's out. A photo taken down is out of event_photos altogether.
PHOTO_HIDE = 3  # three different people
PHOTO_SHOWN = f"""f.id NOT IN (SELECT r.target_id FROM reports r WHERE r.target = 'photo' AND r.status = 'open' GROUP BY r.target_id
                         HAVING (COUNT(DISTINCT CASE WHEN EXISTS (SELECT 1 FROM students st WHERE st.user_id = r.reporter_id AND st.manual = 0) THEN r.reporter_id END) >= {PHOTO_HIDE}  -- for everyone, unless a moderator already kept it
                                 AND NOT EXISTS (SELECT 1 FROM reports k WHERE k.target = 'photo' AND k.target_id = r.target_id AND k.status = 'dismissed'))
                             OR SUM(r.reporter_id = ?) > 0)"""


def _photo_by(f: sqlite3.Row) -> str | None:
    """Who added an album photo, all anyone is told: the nick or "First L."; nothing once their account is gone."""
    return f["nick"] or (f"{f['first_name']} {f['last_name'][:1]}" if f["first_name"] else None)


def _album_view(con, v: Viewer, e: sqlite3.Row) -> dict:
    """The guests' album. Students see it (guests don't: people's faces); who came adds
    photos, and so does the team; the one who added a photo or the club's Head+ take it out."""
    if not v.student:
        return {"photos": [], "canAddPhotos": False}
    head = can(con, v, e["org_id"], "events")
    # a Gallery post: its author (posted under their name, gallery.py) and when it was posted
    ps = rows(con, f"""SELECT f.*, p.added_by, g.user_id AS poster, g.created_at AS posted, s.first_name, s.last_name, u.nick
        FROM event_photos p JOIN files f ON f.id = p.file_id LEFT JOIN gallery_photos g ON g.file_id = p.file_id
        LEFT JOIN users u ON u.id = p.added_by LEFT JOIN students s ON s.user_id = p.added_by WHERE p.event_id = ?
        AND {PHOTO_SHOWN}
        ORDER BY COALESCE(f.taken_at, f.created_at), f.id""", e["id"], v.id)  # when each was taken, whoever added it when
    return {"photos": [{**media_shape(f), "canDelete": head or f["added_by"] == v.id, "by": _photo_by(f), "mine": f["added_by"] == v.id,
                        **({"uid": f["poster"], "at": f["posted"]} if f["poster"] else {})} for f in ps],
            "canAddPhotos": _album_room(con, v, e) > 0}


def _album_room(con, v: Viewer, e: sqlite3.Row) -> int:
    """How many more photos I may add to this event's album now."""
    if not v.student or e["status"] != "published" or not e["starts_at"] <= core.now() <= end_of(e) + ALBUM_FOR:
        return 0
    if not one(con, f"SELECT {core.GUESTS_SEEN.format(e='?')}", e["id"], e["id"])[0]:
        return 0  # a private-guests org's (a psychological service): no album, its faces and names would say who came
    co = one(con, ACCEPTED, e["id"])
    team = at_least(role_in(con, v, e["org_id"]), "member") or bool(co and at_least(role_in(con, v, co["org_id"]), "member"))
    # any student, not only the checked-in: whoever dropped by adds theirs (owner: a gallery with few limits lives)
    mine = one(con, "SELECT COUNT(*) AS n FROM event_photos WHERE event_id = ? AND added_by = ?", e["id"], v.id)["n"]
    total = one(con, "SELECT COUNT(*) AS n FROM event_photos WHERE event_id = ?", e["id"])["n"]
    return max(0, min((ALBUM_TEAM if team else ALBUM_EACH) - mine, ALBUM_MAX - total))


def can_add_album_photo(con, v: Viewer, eid: int) -> bool:
    return _album_room(con, v, _event(con, v, eid)) > 0


def event_photo_file(con, uid: int, saved: dict) -> int:
    f = one(con, "SELECT id FROM files WHERE sha256 = ? AND kind = 'event_photo' AND owner_id = ?", saved["sha256"], uid)
    if f:
        return f["id"]
    return con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color, taken_at)
        VALUES (?, 'event_photo', 'image/webp', ?, ?, ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"],
            saved["path"], uid, core.now(), saved["color"], saved.get("taken"))).lastrowid


def attach_album_photo(con, eid: int, fid: int, uid: int) -> None:
    con.execute("""INSERT OR IGNORE INTO event_photos (event_id, file_id, sort, added_by)
        VALUES (?, ?, (SELECT COALESCE(MAX(sort), 0) + 1 FROM event_photos WHERE event_id = ?), ?)""", (eid, fid, eid, uid))


def add_album_photo(con, v: Viewer, eid: int, saved: dict) -> dict:
    apple.need_terms(con, v)
    e = _event(con, v, eid)
    with tx(con):  # the room counted with the insert: two uploads at once never pass the caps together
        if _album_room(con, v, e) <= 0:
            raise ApiError("forbidden")
        attach_album_photo(con, eid, event_photo_file(con, v.id, saved), v.id)
        if one(con, "SELECT COUNT(*) FROM event_photos WHERE event_id = ?", eid)[0] == PHOTO_REPORT_AT:  # the album has a story now
            for (uid,) in rows(con, "SELECT user_id FROM registrations WHERE event_id = ? AND checked_in_at IS NOT NULL AND user_id != ?", eid, v.id):
                notify(con, uid, "photo_report", f"ph:{eid}", after=max(core.now(), end_of(e) + 3600))  # once per event
    return full(con, v, e)


def remove_album_photo(con, v: Viewer, eid: int, fid: int) -> tuple[dict, list[str]]:
    """Out of the album, by whoever added it or the club's team; its file goes from the disk when nothing else shows it
    (returned)."""
    with tx(con):
        e = _event(con, v, eid)
        p = one(con, "SELECT added_by FROM event_photos WHERE event_id = ? AND file_id = ?", eid, fid)
        if not p:
            raise ApiError("not_found")
        # the app's staff take a photo down through its reports (resolve_report: kept 30 days, with an Undo), not here
        if p["added_by"] != v.id and not can(con, v, e["org_id"], "events"):
            raise ApiError("forbidden")
        con.execute("DELETE FROM event_photos WHERE event_id = ? AND file_id = ?", (eid, fid))
        # a student's Gallery post of this event stays theirs, a plain KBTU photo now; of a closed event: gone with it
        gallery.album_gone(con, eid, fid)
    return full(con, v, e), _drop_unused(con, fid)


UPDATES_A_DAY = 3


def post_update(con, v: Viewer, eid: int, body: str) -> list[dict]:
    """An organizer's update (Head+): pinned under the event's title for everyone,
    and the bot tells the people going, holding a seat or waiting — with our template, never the organizer's words.
    Three a day per event at most, so it stays news and never spam."""
    apple.need_terms(con, v)
    e = _staff_event(con, v, eid, "events")
    text = str(body or "").strip()
    if e["status"] != "published" or not 2 <= len(text) <= 300 or text.startswith("📍 →"):  # that opening is a move's own line
        raise ApiError("bad_input")
    with tx(con):  # counted under the write lock: two taps at once never pass the cap together
        # a move's own line (evlife._changed) isn't the organizers' news: a co-host's moves must not use up the host's three
        if one(con, "SELECT COUNT(*) FROM event_updates WHERE event_id = ? AND created_at > ? AND body NOT LIKE '📍 → %'", eid, core.now() - 86400)[0] >= UPDATES_A_DAY:
            raise ApiError("rate_limited")
        core.rate_attempt(con, v.id, "event_update", 6)  # deleting a sent update never returns this slot
        uid = core.next_update_id(con)
        con.execute("INSERT INTO event_updates (id, event_id, author_id, body, created_at) VALUES (?, ?, ?, ?, ?)", (uid, eid, v.id, text, core.now()))
        for (who,) in rows(con, "SELECT user_id FROM registrations WHERE event_id = ? AND status IN ('going','hold','waitlist') AND user_id != ?", eid, v.id):
            notify(con, who, "event_update", f"upd:{uid}")
    return full(con, v, e)["updates"]


def delete_update(con, v: Viewer, eid: int, uid: int) -> None:
    with tx(con):
        _staff_event(con, v, eid, "events")
        if con.execute("DELETE FROM event_updates WHERE id = ? AND event_id = ? AND body LIKE '📍 → %'", (uid, eid)).rowcount:
            return  # automatic room updates never spend a news slot
        # Keep the day's slot but clear the text and author at once.
        if not con.execute("""UPDATE event_updates SET body = ?, author_id = NULL WHERE id = ? AND event_id = ?
                AND body != ?""", (core.REMOVED_UPDATE, uid, eid, core.REMOVED_UPDATE)).rowcount:
            raise ApiError("not_found")
        # SQLite gives a deleted newest id to the next update: its old outbox rows would swallow the new one's notice
        con.execute("DELETE FROM bot_outbox WHERE kind = 'event_update' AND ref = ?", (f"upd:{uid}",))


# the other domains' and organizing's, imported last (as organizing.py does): each needs their names only
# when a function runs
from . import apple, core, gallery  # noqa: E402
from .account.settings import _drop_unused  # noqa: E402
from .cohosts import ACCEPTED  # noqa: E402
from .seats import _event, end_of, notify, sees_school  # noqa: E402
from .organizing import _staff_event  # noqa: E402
