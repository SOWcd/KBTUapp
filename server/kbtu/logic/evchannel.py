"""Public events in the events channel (@KBTUevents): posts to make, fix or delete (seats.py is the map)."""
from __future__ import annotations

import hashlib
import sqlite3

from .. import texts
from ..db import tx

from .core import one, rows


# ------------------------------------------------------------ the events channel (@KBTUevents)
# Public events go to the channel once published: the cover, title, club, when, where, price and "Sign up"; a change of
# any of that edits the post, a cancel marks it. A few a round, so the first run fills the channel without a flood.
# ponytail: one post per event; a morning digest when there are many a day.

def channel_due(con, bot: str = "", limit: int = 3) -> list[tuple[sqlite3.Row, str, str | None, str]]:
    """Posts to make or fix: (event, caption, the cover's path or None, its signature). bot: our bot's username, for
    the sign-up link in the text. Who may be in the channel: an active official club or KBTU's own office; an
    initiative's free event while an official club co-hosts it ("Official × Initiative": the post then
    hangs on that club, channel_via); a post made before the ✓ went is kept in step. A post that may no longer be
    there (its official co-host left or lost the ✓, its club is archived or hidden) is deleted; it comes back with a
    new yes. A new post is for an event still to come; one already there is kept in step until its event ends."""
    out = []
    t = core.now()
    for e in rows(con, """SELECT e.*, CASE WHEN o.kind = 'school' THEN COALESCE(json_extract(o.i18n, '$.ru.abbr'), o.name) ELSE o.name END AS org_name,  -- a school by its Russian abbreviation
            o.official AS h_off, o.kind AS h_kind, o.status AS h_status,
            c.id AS co_id, CASE WHEN c.kind = 'school' THEN COALESCE(json_extract(c.i18n, '$.ru.abbr'), c.name) ELSE c.name END AS co_name, c.official AS co_off, f.path AS cover,
            (e.starts_at > ? OR e.channel_msg IS NOT NULL AND COALESCE(e.ends_at, e.starts_at + ?) > ?) AND e.visibility = 'public' AND e.meeting = 0 AND e.hidden_at IS NULL AND e.school IS NULL
              AND e.silent_publish = 0
              AND (e.guest_host IS NULL OR e.channel_msg IS NOT NULL)  -- a partner's event isn't announced; one posted before it became one is kept in step
              AND (e.status = 'published' OR e.status = 'cancelled' AND e.channel_msg IS NOT NULL) AS live
            FROM events e JOIN orgs o ON o.id = e.org_id
            LEFT JOIN event_cohosts x ON x.event_id = e.id AND x.status = 'accepted'
            LEFT JOIN orgs c ON c.id = x.org_id AND c.status = 'active' AND c.kind = 'club'
            LEFT JOIN files f ON f.id = e.cover_file_id
            WHERE (e.starts_at > ? OR e.channel_msg IS NOT NULL AND COALESCE(e.ends_at, e.starts_at + ?) > ?) AND (e.status != 'draft' OR e.channel_msg IS NOT NULL) OR e.channel_via IS NOT NULL
            ORDER BY e.published_at""", t, core.NO_END, t, t, core.NO_END, t):
        on = e["h_status"] == "active"
        own = on and (e["h_off"] or e["h_kind"] != "club")
        kept = on and e["channel_msg"] and e["channel_via"] is None
        vouch = on and e["co_off"] and not e["price"]  # free only
        if not e["live"] or not (own or kept or vouch):
            # one still to come that may not be there, or a past one that hung on a co-host now gone
            # (a collab a moderator hid goes too: the official club's name stays on nothing taken down)
            # a school's own event never: one posted before it was made so goes too
            upcoming = e["starts_at"] is not None and e["starts_at"] > t
            if e["channel_msg"] and (upcoming or e["school"] or e["channel_via"] is not None
                                     and (e["hidden_at"] or not (own or vouch and e["co_id"] == e["channel_via"]))):
                _unpost(con, e)
            continue
        via = None if own or kept else e["co_id"]
        if via != e["channel_via"]:
            con.execute("UPDATE events SET channel_via = ? WHERE id = ?", (via, e["id"]))
        # a co-hosted event names both clubs, the official one first
        names = [e["org_name"]] + ([e["co_name"]] if e["co_id"] else [])
        if e["co_id"] and e["co_off"] and not e["h_off"]:
            names.reverse()
        text = texts.channel_post(e["title"], " × ".join(names), e["starts_at"], e["ends_at"], texts.where(e["place"], e["online"] is not None, "en"), e["price"],
                                  e["status"] == "cancelled", f"https://t.me/{bot}?startapp=ev_{e['id']}" if bot else "")
        sig = hashlib.sha256(f"{text}|{e['cover']}".encode()).hexdigest()[:16]
        if sig != e["channel_sig"] and len(out) < limit:
            out.append((e, text, e["cover"], sig))
    return out


def _unpost(con, e: sqlite3.Row) -> None:
    """The event's channel post (and its copy in the discussion group) goes on the bot's next round (channel_gone)."""
    with tx(con):
        thread = one(con, "DELETE FROM meta WHERE key = ? RETURNING value", f"thread:{e['id']}")
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"channel_gone:{e['channel_msg']}", thread[0] if thread else ""))
        con.execute("""UPDATE events SET channel_msg = NULL, channel_photo = 0, channel_sig = NULL, channel_via = NULL, channel_link = NULL
            WHERE id = ?""", (e["id"],))


def channel_gone(con) -> list[tuple[int, str]]:
    """Channel posts of deleted events, still to delete: (the post's id, "chat_id message_id" of its discussion copy or "")."""
    return [(int(k.split(":")[1]), v) for k, v in rows(con, "SELECT key, value FROM meta WHERE key >= 'channel_gone:' AND key < 'channel_gone;'")]


def channel_discussion(con, post: int) -> sqlite3.Row | None:
    """The channel's post reached its discussion group (Telegram forwards it there by itself): the event whose post it is
    and that has no first comment yet, else None. The bot then writes the rules under it (bot_groups._discussion)."""
    return one(con, "SELECT * FROM events WHERE channel_msg = ? AND channel_link IS NULL", post)


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
