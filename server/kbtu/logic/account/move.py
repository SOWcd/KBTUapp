"""Moving an account to another Telegram: the creator's `admin move`, and a student's own after a fresh KBTU Microsoft
sign-in on the new Telegram (signin.ms_move). The two user rows swap their Telegram side, so the account keeps its id
and everything under it; the other row, empty, keeps the old Telegram."""
from __future__ import annotations

from ..core import one

# what a first open writes on its own: no reason to refuse a target
_CACHES = ("visits", "chat_opens", "bot_outbox", "post_reads", "comment_reads", "web_sessions", "app_chats", "fchan_feed_pages", "user_platforms", "outside_opens", "link_opens",
           "android_app", "push_devices")  # push tokens end with the sessions
# what self-service recovery may fold from the new Telegram's own fresh row (a duplicate of the account's own goes):
# follows, saved events, reactions, poll votes, blocks, the clubs that banned it, check-in scans. Anything else of its own refuses the move (the support's)
_FOLD = (("subscriptions", "user_id"), ("saved_events", "user_id"), ("outside_going", "user_id"), ("post_reactions", "user_id"), ("broadcast_votes", "user_id"),
         ("blocks", "user_id"), ("blocks", "blocked_id"), ("org_bans", "user_id"),
         ("qr_marks", "user_id"), ("qr_meet_scans", "user_id"))
_TG = ("tg_id", "tg_username", "tg_first_name", "tg_last_name", "tg_photo_url", "tg_photo_path", "tg_photo_src", "tg_photo_at", "can_dm")


def holds(con, uid: int, fold: bool, but: tuple = ()) -> str | None:
    """A table where this row has something of its own: such a row is never dropped into another account. fold: past what
    fold_into carries over; but: the tables the caller moves itself."""
    from . import deletion
    return next((t for t, c in sorted(deletion._DEL_GONE)
                 if t not in _CACHES and t not in but and not (fold and (t, c) in _FOLD) and one(con, f"SELECT 1 FROM {t} WHERE {c} = ?", uid)), None)


def fold_into(con, uid: int, frm: int) -> None:
    for t, c in _FOLD:
        con.execute(f"UPDATE OR IGNORE {t} SET {c} = ? WHERE {c} = ?", (uid, frm))
        con.execute(f"DELETE FROM {t} WHERE {c} = ?", (frm,))  # what the account had already
    con.execute("DELETE FROM blocks WHERE user_id = ? AND blocked_id = ?", (uid, uid))  # one had blocked the other
    if one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", uid):
        from ... import checkin  # imports logic: here, not at the top
        checkin.became_student(con, uid)  # a scan waiting for the sign-in counts now


def drop_offers(con, uid: int) -> None:
    """Every unfinished Microsoft sign-in of this row: none may land on what it becomes."""
    con.execute("DELETE FROM meta WHERE key IN (?, ?)", (f"ms:{uid}", f"ms_move:{uid}"))
    con.execute("DELETE FROM meta WHERE key >= 'ms_claim:' AND key < 'ms_claim;' AND json_extract(value, '$.uid') = ?", (uid,))


def move(con, a, b, merge: bool = False, fold: bool = False) -> None:
    """Account `a` (a users row) onto `b`'s Telegram, inside the caller's transaction; ValueError(why) refuses it."""
    from .. import credits, web_auth
    why = ("the same person" if a["id"] == b["id"] else "staff roles move by hand" if a["role"] != "user" or a["is_founder"] or b["role"] != "user" or b["is_founder"]
           else "the source is banned" if a["banned_at"] is not None
           else "the target is banned" if b["banned_at"] is not None
           else "both Telegrams are on DMP's list (dmp del one first)" if one(con, "SELECT COUNT(*) FROM dmp_list WHERE tg_id IN (?, ?)", a["tg_id"], b["tg_id"])[0] == 2
           else f"the target has its own {own}" if (own := holds(con, b["id"], fold)) else None)
    if why:
        raise ValueError(why)
    if fold:
        fold_into(con, a["id"], b["id"])
    ra, rb = (tuple(a[c] for c in _TG), tuple(b[c] for c in _TG))
    sets = ", ".join(f"{c} = ?" for c in _TG)
    con.execute("UPDATE users SET tg_id = (SELECT min(tg_id) FROM users) - 1 WHERE id = ?", (a["id"],))  # tg_id is UNIQUE: one steps aside first
    con.execute(f"UPDATE users SET {sets} WHERE id = ?", (*ra, b["id"]))
    con.execute(f"UPDATE users SET {sets} WHERE id = ?", (*rb, a["id"]))
    con.execute("UPDATE tgc_comments SET author_tg = ?, dm_id = NULL WHERE author_tg = ?", (rb[0], ra[0]))  # comments move; DMs stay in the old chat
    # a DMP grant follows the account to its Telegram (both listed: refused above, so tg_id's UNIQUE holds)
    con.execute("UPDATE dmp_list SET tg_id = CASE tg_id WHEN ? THEN ? ELSE ? END WHERE tg_id IN (?, ?)", (ra[0], rb[0], ra[0], ra[0], rb[0]))
    # his lines in People of the app go too, his yes there ends; the target's own lines: refused unless merge (ValueError)
    credits.moved(con, a["id"], ra[0], rb[0], merge=merge)
    for uid in (a["id"], b["id"]):
        drop_offers(con, uid)  # a browser sign-in waiting for either row would land on the swapped Telegram
        # signed in on the web or the iPhone under the other Telegram: out (the old Telegram's holder, maybe not the
        # student any more, keeps no way into the account; their push tokens go with the sessions)
        web_auth.revoke_all(con, uid)
