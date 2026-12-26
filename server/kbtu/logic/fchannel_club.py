"""A club's own voice in the Forum: a post or a comment signed as the club (fchannel.py is the map).

Who may: whoever writes the club's posts (the right `posts`, Head+ unless the club's own role says otherwise): it already
means speaking for the club in public. A club's post keeps its writer's id on the row, as an anonymous one does; who wrote it
goes out to the club's team and the owner alone (`by`). It is never anonymous, never hidden by someone's block of its writer
(that would name them) and never counted as the writer's own."""
from __future__ import annotations

from ..db import tx
from . import core
from .core import ApiError, PERSON, Viewer, one, org_ref, person_ref, rows

SWITCH = "forum_clubs"  # meta: exactly 'on' (`admin forum clubs on`), off by default. Off: no new ones, the ones out stay


def enabled(con) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", SWITCH) is not None


def set_enabled(con, yes: bool) -> None:
    with tx(con):
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')" if yes else "DELETE FROM meta WHERE key = ?", (SWITCH,))


def mine(con, v: Viewer) -> list[dict]:
    """/api/me's forumClubs: the clubs I may write as, by name."""
    ids = [oid for oid, r in core._rights(con, v).items() if "posts" in r] if enabled(con) else []
    orgs = sorted((o for o in core._by_id(con, "orgs", ids).values() if o["status"] == "active"), key=lambda o: o["name"].casefold())
    files = core._by_id(con, "files", [o["logo_file_id"] for o in orgs])
    return [org_ref(con, o, files) for o in orgs]


def asked(body: dict) -> int | None:
    """The club a new post or comment is to be signed as (`org`); None: myself, or a mask. Never both a club and a mask."""
    org = body.get("org")
    if org is not None and (type(org) is not int or body.get("anon") not in (None, False)):
        raise ApiError("bad_input", "org")
    return org


def may(con, v: Viewer, oid: int) -> str:
    """The active club's name, once I may speak for it: my own membership's right, never one lent from Admin. Call it inside
    the write's transaction: a demotion a moment ago stands."""
    o = one(con, "SELECT name FROM orgs WHERE id = ? AND status = 'active'", oid)
    if not o or not v.student or "posts" not in core.rights_of(con, v.id, oid):
        raise ApiError("forbidden", "org")
    return o["name"]


def signature(con, v: Viewer, oid: int) -> str:
    """The club's name as the channel shows it, once I may write a new one as it."""
    if not enabled(con):
        raise ApiError("forbidden", "org")
    return may(con, v, oid)


def may_delete(con, v: Viewer, writer: int, oid: int | None) -> bool:
    """My own words; a club's while I hold its right `posts` (a teammate's too, never a writer's who lost it), the switch
    off or the club closed included."""
    return writer == v.id if oid is None else v.student and "posts" in core.rights_of(con, v.id, oid)


def taken(con, nick: str | None) -> bool:
    """A person's nick that reads as a club's signature: refused while clubs speak in the Forum (nobody poses as one)."""
    return bool(nick) and enabled(con) and nick.casefold() in {o["name"].casefold() for o in rows(con, "SELECT name FROM orgs WHERE status = 'active'")}


def voices(con, v: Viewer, said) -> dict[tuple[int, int], dict]:
    """What a reader sees of clubs' posts and comments, by (club, writer): org; `ours` to whoever may edit and
    delete them (the right `posts`); and `by`, the writer, for that club's team (anyone above a plain member, or with the
    right) and the owner."""
    said = {(o, w) for o, w in said if o is not None}
    if not said:
        return {}
    orgs = core._by_id(con, "orgs", [o for o, _ in said])
    files = core._by_id(con, "files", [o["logo_file_id"] for o in orgs.values()])
    ours = {o for o, r in core._rights(con, v).items() if "posts" in r}
    team = {o for o, role in core._roles(con, v).items() if role != "member"} | ours
    owner = _owner(con, v)
    ids = {w for o, w in said if owner or o in team}
    people = {p["id"]: p for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    return {(o, w): {"org": org_ref(con, orgs[o], files) if o in orgs else None, **({"ours": True} if o in ours else {}),
                     **({"by": person_ref(people[w])} if w in people and (owner or o in team) else {})} for o, w in said}


def moderated(clubs: dict, p, author: dict | None) -> dict:
    """Whose it is on a moderator's card: a signed one's author, nobody for a mask, the club for a club's (and who of the
    team wrote it only where any reader of `voices` may see that: moderating is not a reason to know)."""
    if p["org_id"] is None:
        return {"author": None if p["anon"] else author}
    voice = clubs.get((p["org_id"], p["user_id"]), {})
    return {"author": voice.get("by"), "org": voice.get("org")}


from .oversight import _owner  # noqa: E402  (last: it needs core's and this module's names only when a function runs)
