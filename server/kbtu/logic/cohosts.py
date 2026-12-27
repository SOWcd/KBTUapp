"""Co-hosted events (say, "Crystal & JCC do an Anime Quiz together"): the host club (the event's org) invites one
other club or school (faculty) of the app; its Vice+ accepts or declines. Until accepted nothing shows. Accepted, both clubs show on the
event, it is on both clubs' pages and both clubs' followers hear of it once; the co-host's people with the "events"
right work the door (the scanner, by name, /show), see the attendee list without receipts and may move the event to
another place (`place`). Everything else (editing, price, seats, receipts, cancelling, deleting) stays the host's;
the money goes to the host. Either side ends
it: the host removes, the co-host's Vice+ leaves. Not a partner's event (guest_host: an outside host, a link out)."""
from __future__ import annotations

import json
import sqlite3

from ..db import tx

from .core import FULL_TOOLS, ApiError, Viewer, at_least, can, evdel, full, one, org_ref, role_in, rows


COHOST_INVITES_A_DAY = 10  # a host club's invites (each one messages the other club's leaders)
INITIATIVE_INVITES_A_WEEK = 3  # an initiative's: its invites mostly go to official clubs' leaders
COHOST_MOVES_A_DAY = 10  # a co-host club's changes of place (each one may message everyone coming)
# the co-host's accepted row, its club still shown (hidden or archived later: gone from the card and the door)
ACCEPTED = """SELECT x.*, o.name FROM event_cohosts x JOIN orgs o ON o.id = x.org_id
    WHERE x.event_id = ? AND x.status = 'accepted' AND o.status = 'active'"""


def co_runs(con, v: Viewer, eid: int) -> bool:
    """I run this event as its co-host: the "events" right in its accepted co-host club."""
    x = v.student and one(con, ACCEPTED, eid)
    return bool(x and can(con, v, x["org_id"], "events"))


def runs(con, v: Viewer, e: sqlite3.Row) -> bool:
    """Whoever runs the event: the host's events right or the co-host's (the door's self check-in, full names)."""
    return can(con, v, e["org_id"], "events") or co_runs(con, v, e["id"])


def cohosts_of(con, ids: list[int]) -> dict[int, sqlite3.Row]:
    """The accepted, shown co-host club of each event, in one query (a list of cards)."""
    if not ids:
        return {}
    return {r["event_id"]: r for r in rows(con, f"""SELECT x.event_id, o.* FROM event_cohosts x JOIN orgs o ON o.id = x.org_id
        WHERE x.event_id IN ({','.join('?' * len(ids))}) AND x.status = 'accepted' AND o.status = 'active'""", *ids)}


def cohost_view(con, e: sqlite3.Row) -> dict | None:
    """The host team's view in the editor: the invited club and where it stands (pending, accepted, declined)."""
    x = one(con, """SELECT x.status, o.* FROM event_cohosts x JOIN orgs o ON o.id = x.org_id WHERE x.event_id = ?
        ORDER BY x.status = 'declined', x.created_at DESC LIMIT 1""", e["id"])
    return {"org": org_ref(con, x), "status": x["status"]} if x else None


def _fits(e: sqlite3.Row) -> bool:
    """A co-host only on a public event that is no meeting and no partner's."""
    return e["visibility"] == "public" and not e["meeting"] and not e["guest_host"]


def _free_ok(con, e: sqlite3.Row) -> bool:
    """A collab with an initiative is free: only an official host's event has a price."""
    return not e["price"] or bool(one(con, f"SELECT {FULL_TOOLS} FROM orgs WHERE id = ?", e["org_id"])[0])


def _over(e: sqlite3.Row) -> bool:
    return e["status"] == "cancelled" or end_of(e) <= core.now()


def _leaders(con, oid: int) -> list[int]:
    return [r[0] for r in rows(con, """SELECT m.user_id FROM org_members m JOIN students s ON s.user_id = m.user_id
        WHERE m.org_id = ? AND m.role IN ('president', 'vice')""", oid)]


def _touch(con, eid: int) -> None:
    """The card changed: Afisha's shared cache is keyed by the events row, so every worker rebuilds it."""
    con.execute("UPDATE events SET updated_at = ? WHERE id = ?", (core.now(), eid))
    core._SHARED.pop(("event", eid), None)


def invite(con, v: Viewer, eid: int, oid: object) -> dict:
    """The host's "Invite a club" (the events right): one active club, not ours, on a public event still ahead."""
    if not isinstance(oid, int) or isinstance(oid, bool):
        raise ApiError("bad_input")
    if v.staff_org and not v.lent_full:  # the admin from Admin: a partnership is the clubs' own choice (the creator: as its President)
        raise ApiError("forbidden", "staff")
    with tx(con):
        e = _staff_event(con, v, eid, "events")
        if _over(e):
            raise ApiError("closed")
        if not _fits(e) or not _free_ok(con, e):
            raise ApiError("bad_input", "cohost")
        if oid == e["org_id"] or not one(con, "SELECT 1 FROM orgs WHERE id = ? AND kind IN ('club', 'school') AND status = 'active'", oid):
            raise ApiError("bad_input")
        if one(con, "SELECT 1 FROM event_cohosts WHERE event_id = ? AND status != 'declined'", eid):
            raise ApiError("conflict", "cohost")  # ponytail: one co-host per event; more later
        if one(con, "SELECT 1 FROM event_cohosts WHERE event_id = ? AND org_id = ?", eid, oid):
            raise ApiError("conflict", "declined")  # they said no to this one: not asked again
        if one(con, "SELECT 1 FROM org_mutes WHERE org_id = ? AND muted_org_id = ?", oid, e["org_id"]):
            raise ApiError("conflict", "declined")  # "Don't suggest again": the same answer as a no
        if not one(con, f"SELECT {FULL_TOOLS} FROM orgs WHERE id = ?", e["org_id"])[0]:
            week = f"cohost_wk:{e['org_id']}:{(core.now() + core.TZ) // (7 * 86400)}"  # an Almaty week (from Thursday)
            sent = one(con, "SELECT value FROM meta WHERE key = ?", week)
            if sent and int(sent[0]) >= INITIATIVE_INVITES_A_WEEK:
                raise ApiError("rate_limited")
            con.execute("DELETE FROM meta WHERE key LIKE 'cohost_wk:' || ? || ':%' AND key != ?", (e["org_id"], week))
            con.execute("INSERT INTO meta (key, value) VALUES (?, '1') ON CONFLICT (key) DO UPDATE SET value = CAST(value AS INTEGER) + 1", (week,))
        # counted apart from the rows, which a withdrawal deletes: per host club and Almaty day
        day = f"cohost_inv:{e['org_id']}:{core.day_of(core.now())}"
        sent = one(con, "SELECT value FROM meta WHERE key = ?", day)
        if sent and int(sent[0]) >= COHOST_INVITES_A_DAY:
            raise ApiError("rate_limited")
        con.execute("DELETE FROM meta WHERE key LIKE 'cohost_inv:' || ? || ':%' AND key != ?", (e["org_id"], day))  # yesterday's
        con.execute("INSERT INTO meta (key, value) VALUES (?, '1') ON CONFLICT (key) DO UPDATE SET value = CAST(value AS INTEGER) + 1", (day,))
        con.execute("INSERT INTO event_cohosts (event_id, org_id, invited_by, created_at) VALUES (?, ?, ?, ?)", (eid, oid, v.id, core.now()))
        for uid in _leaders(con, oid):
            notify(con, uid, "cohost_invite", f"ch:{eid}:{oid}")  # once per event and club (the outbox key)
    return full(con, v, e)


def invites(con, v: Viewer, oid: int) -> list[dict]:
    """The invites waiting for this club's answer (its Vice+, Studio's To do): the event, its host, when and where.
    A host's draft is shown here so far, to decide on: its title, time and place only."""
    if not at_least(role_in(con, v, oid), "vice"):
        raise ApiError("forbidden")
    found = rows(con, f"""SELECT e.*, x.created_at AS asked FROM event_cohosts x JOIN events e ON e.id = x.event_id
        JOIN orgs h ON h.id = e.org_id JOIN orgs c ON c.id = x.org_id AND c.status = 'active'
        WHERE x.org_id = ? AND x.status = 'pending' AND e.status != 'cancelled' AND NOT {evdel()}
        AND COALESCE(e.ends_at, e.starts_at + ?) > ? AND h.status = 'active' ORDER BY e.starts_at""", oid, core.NO_END, core.now())
    hosts = core._by_id(con, "orgs", (e["org_id"] for e in found))
    files = core._by_id(con, "files", [*(e["cover_file_id"] for e in found), *(h["logo_file_id"] for h in hosts.values())])  # the hosts' logos too
    # what is being signed: the cover, the description, the price, and whether our name goes on the
    # @KBTUevents post (an official club vouching for an initiative)
    us = one(con, "SELECT official FROM orgs WHERE id = ?", oid)[0]
    return [{"event": {"id": e["id"], "title": e["title"], "startsAt": e["starts_at"], "place": e["place"], "status": e["status"],
                       "description": e["description"], "price": e["price"], "cover": core._event_cover(con, e, files)},
             "host": org_ref(con, hosts[e["org_id"]], files), "at": e["asked"],
             "channel": bool(us) and not hosts[e["org_id"]]["official"] and hosts[e["org_id"]]["kind"] == "club"} for e in found]


def answer(con, v: Viewer, eid: int, yes: object, mute: object = False) -> list[dict]:
    """The co-host's Vice+ says yes or no. Yes: the card shows both clubs, and if it's out already, our followers hear.
    No with `mute` ("Don't suggest again"): that host club's invites to us stop (unmute undoes it)."""
    if not isinstance(yes, bool) or mute not in (True, False) or yes and mute:
        raise ApiError("bad_input")
    with tx(con):
        x = one(con, """SELECT x.* FROM event_cohosts x JOIN orgs c ON c.id = x.org_id AND c.status = 'active'
            WHERE x.event_id = ? AND x.status != 'declined'""", eid)
        if not x or not at_least(role_in(con, v, x["org_id"]), "vice"):
            raise ApiError("not_found")  # someone else's invite says nothing; a hidden or archived club answers nothing
        if x["status"] != "pending":
            raise ApiError("conflict")  # another Vice answered first
        e = one(con, "SELECT * FROM events WHERE id = ?", eid)
        if yes and (_over(e) or not _fits(e) or not _free_ok(con, e)):
            raise ApiError("closed")
        if mute:
            con.execute("INSERT OR IGNORE INTO org_mutes (org_id, muted_org_id, by_id, created_at) VALUES (?, ?, ?, ?)",
                        (x["org_id"], e["org_id"], v.id, core.now()))
        con.execute("UPDATE event_cohosts SET status = ?, decided_by = ?, decided_at = ? WHERE event_id = ? AND org_id = ?",
                    ("accepted" if yes else "declined", v.id, core.now(), eid, x["org_id"]))
        if yes:
            _touch(con, eid)
            tell(con, one(con, "SELECT * FROM events WHERE id = ?", eid), v.id)
        if x["invited_by"]:
            notify(con, x["invited_by"], "cohost_yes" if yes else "cohost_no", f"chd:{eid}:{x['org_id']}")
    return invites(con, v, x["org_id"])


def unmute(con, v: Viewer, oid: int, muted: int) -> None:
    """The toast's Undo of "Don't suggest again" (our Vice+)."""
    with tx(con):
        if not at_least(role_in(con, v, oid), "vice"):
            raise ApiError("forbidden")
        con.execute("DELETE FROM org_mutes WHERE org_id = ? AND muted_org_id = ?", (oid, muted))


def end(con, v: Viewer, eid: int) -> None:
    """Either side ends it: the host's events right removes (or takes back an invite), the co-host's Vice+ leaves.
    People keep their tickets; the other side hears once. The row goes, so the club may be invited again."""
    with tx(con):
        e = one(con, "SELECT * FROM events WHERE id = ?", eid)
        x = e and one(con, "SELECT * FROM event_cohosts WHERE event_id = ? AND status != 'declined'", eid)
        if not x:
            raise ApiError("not_found")
        host = can(con, v, e["org_id"], "events")
        if not host and not (x["status"] == "accepted" and at_least(role_in(con, v, x["org_id"]), "vice")):
            raise ApiError("forbidden")
        con.execute("DELETE FROM event_cohosts WHERE event_id = ? AND org_id = ?", (eid, x["org_id"]))
        # the club's own report on this event goes with its part in it: nobody could open it again, and personal data
        # is not kept without a reader (the policy's section 10)
        con.execute("DELETE FROM club_report_marks WHERE event_id = ? AND org_id = ?", (eid, x["org_id"]))
        con.execute("DELETE FROM club_reports WHERE event_id = ? AND org_id = ?", (eid, x["org_id"]))
        if x["status"] != "accepted":
            return  # an invite taken back: its message renders to nothing now (outbox._render)
        _touch(con, eid)
        name = one(con, "SELECT name FROM orgs WHERE id = ?", x["org_id"])[0]
        # an earlier end of theirs still waiting: only this one is told
        con.execute("DELETE FROM bot_outbox WHERE kind IN ('cohost_removed', 'cohost_left') AND ref LIKE ? AND sent_at IS NULL AND error IS NULL",
                    (f"che:{eid}:{x['org_id']}:%",))
        to = x["org_id"] if host else e["org_id"]
        for uid in _leaders(con, to):  # the other side's leaders now (the inviter may have left)
            if uid != v.id:
                notify(con, uid, "cohost_removed" if host else "cohost_left", f"che:{eid}:{x['org_id']}:{core.now()}",  # each time: invited again, it may end again
                       as_was(con, eid, org=name, to=to))


def changed(con, e: sqlite3.Row, after: sqlite3.Row) -> None:
    """The host changed an event we co-host (our name may be on its channel post: any of what the post or the card
    shows): our leaders hear it once (a template, no words of the host's), edits within 10 minutes
    in one message, as event_changed (organizing._changed)."""
    x = one(con, ACCEPTED, e["id"])
    if not x or all(e[k] == after[k] for k in ("starts_at", "ends_at", "price", "title", "place", "place_url", "online", "description", "cover_file_id")):
        return
    _hear(con, e["id"], x["org_id"], _leaders(con, x["org_id"]))


def _hear(con, eid: int, oid: int, leaders: list[int], mark: str = "") -> None:
    """One cohost_changed each, edits within 10 minutes in one message. `mark` ":co": the co-host club made the change,
    so the message names it (outbox._render)."""
    for uid in leaders:
        if not one(con, "SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'cohost_changed' AND ref LIKE ? AND sent_at IS NULL AND error IS NULL",
                   uid, f"chc:{eid}:%"):
            notify(con, uid, "cohost_changed", f"chc:{eid}:{oid}:{core.now()}{mark}", after=core.now() + 600)


def place(con, v: Viewer, eid: int, body: dict) -> dict:
    """The co-host's event team moves the event (the "events" right in its accepted co-host club): a room, a venue and
    its 2GIS link, online and its link, or "to be confirmed", by the editor's own checks, and nothing else of the
    host's. Only an event that is out and not over. Who's coming hears as after the host's own save
    (evlife._changed); the host's leaders hear once, as ours do of the host's edits."""
    with tx(con):
        e = one(con, "SELECT * FROM events WHERE id = ?", eid)
        if not e or e["hidden_at"]:
            raise ApiError("not_found")
        x = one(con, ACCEPTED, eid)
        if not (x and v.student and can(con, v, x["org_id"], "events")):
            raise ApiError("forbidden")
        if e["status"] != "published" or _over(e):
            raise ApiError("closed")
        f = place_fields(body, e["online"])
        if all(e[k] == f[k] for k in f):
            return full(con, v, e)
        # each move messages who's coming: counted per co-host club and Almaty day (as the invites are)
        day = f"cohost_move:{x['org_id']}:{core.day_of(core.now())}"
        made = one(con, "SELECT value FROM meta WHERE key = ?", day)
        if made and int(made[0]) >= COHOST_MOVES_A_DAY:
            raise ApiError("rate_limited", "place")
        con.execute("DELETE FROM meta WHERE key LIKE 'cohost_move:' || ? || ':%' AND key != ?", (x["org_id"], day))  # yesterday's
        con.execute("INSERT INTO meta (key, value) VALUES (?, '1') ON CONFLICT (key) DO UPDATE SET value = CAST(value AS INTEGER) + 1", (day,))
        con.execute("UPDATE events SET place = ?, place_url = ?, online = ? WHERE id = ?", (f["place"], f["place_url"], f["online"], eid))
        _touch(con, eid)
        after = one(con, "SELECT * FROM events WHERE id = ?", eid)
        _changed(con, v, e, after)
        _hear(con, eid, x["org_id"], [uid for uid in _leaders(con, e["org_id"]) if uid != v.id], ":co")
    return full(con, v, after)


def tell(con, e: sqlite3.Row, actor: int) -> None:
    """The co-host's followers hear of a public event once it is out and accepted, under the co-host's own weekly limit
    (an initiative can't reach its followers twice a week through co-hosting). Someone following both clubs
    hears once: the outbox key (user, new_event, event:<id>) is the host's message's."""
    x = one(con, ACCEPTED, e["id"])
    if not x or e["status"] != "published" or e["silent_publish"] or e["hidden_at"] or not _fits(e) or e["starts_at"] <= core.now():
        return
    if _tell_after(con, {"org_id": x["org_id"], "id": e["id"]}) is not None:
        return
    tell_followers(con, e, x["org_id"], actor, json.dumps({"co": x["org_id"]}))


# the other domains', imported last: they import this one too
from . import core  # noqa: E402
from .organizing import _staff_event  # noqa: E402
from .evfields import place_fields  # noqa: E402
from .evlife import _changed, _tell_after, tell_followers  # noqa: E402
from .seats import as_was, end_of, notify  # noqa: E402
