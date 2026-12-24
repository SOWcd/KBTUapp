"""The Afisha's lists, upcoming and past, and one event's page (seats.py is the map)."""
from __future__ import annotations

from .core import NO_END, ApiError, Viewer, cards, full, one, rows


def events(con, v: Viewer, frm: int | None = None, to: int | None = None, org: int | None = None, *,
           sweep: bool = True) -> list[dict]:
    if sweep:  # off for the read-only demo (app.is_demo): the worker sweeps anyway
        sweep_holds(con, wait=False)
    hide_first = v.student and one(con, "SELECT hide_first_year FROM users WHERE id = ?", v.id)[0]
    # Bound starts_at to use an index range. The lookback covers even stored events longer than the
    # 31-day cap in organizing.clean_event, so they stay visible while they run.
    sql = "SELECT * FROM events e WHERE starts_at > ? AND status != 'draft' AND hidden_at IS NULL AND COALESCE(ends_at, starts_at + ?) > ?"
    args: list = [core.now() - 366 * 86400, NO_END, core.now()]
    if org is None:
        sql += " AND " + on_afisha(); args += on_afisha_args(v)
        # a cancelled event stays a day, struck through, for those who meant to go; then it leaves the Afisha (owner)
        sql += " AND (status != 'cancelled' OR cancelled_at > ?)"; args.append(core.now() - CANCELLED_SHOWN)
    else:
        sql += " AND " + OF_ORG; args += [org, org]
    if frm is not None:
        sql += " AND starts_at >= ?"; args.append(frm)
    if to is not None:
        sql += " AND starts_at < ?"; args.append(to)
    if hide_first:
        sql += " AND first_year = 0"
    return cards(con, v, visible_events(con, v, rows(con, sql + " ORDER BY starts_at", *args)), share=True)


# a club's page: its own events and the ones it co-hosts (accepted, cohosts.py); args: the club twice
OF_ORG = """(org_id = ? OR id IN (SELECT x.event_id FROM event_cohosts x JOIN orgs c ON c.id = x.org_id AND c.status = 'active'
    WHERE x.org_id = ? AND x.status = 'accepted'))"""
CANCELLED_SHOWN = 86400  # a cancelled event's day on the Afisha
PAST_DAYS = 30  # the Afisha's "Past" reaches back a month


def past_events(con, v: Viewer, org: int | None = None, mine: bool = False, attended: bool = False) -> list[dict]:
    """The afisha's past events of the last PAST_DAYS (Afisha's "Past": what happened on campus, mine marked by the
    card's `my`), or a club's latest few (its page's "Recent": its own and the ones it co-hosts), or mine: the ones I
    was signed up for or came to. Attended: only my recent check-ins, including events off the Afisha."""
    # starts_at's bound (as events()'s lookback) lets the index stop: a quiet month no longer walks every event ever
    where, args, n = (f"{on_afisha()} AND COALESCE(ends_at, starts_at + ?) > ? AND starts_at > ?",
                      [*on_afisha_args(v), NO_END, core.now() - PAST_DAYS * 86400, core.now() - (PAST_DAYS + 366) * 86400], 50) \
        if org is None else (OF_ORG, [org, org], 6)
    if attended:
        if not v.student:
            return []
        where, args, n = ("""id IN (SELECT event_id FROM registrations WHERE user_id = ? AND checked_in_at IS NOT NULL)
                          AND COALESCE(ends_at, starts_at + ?) > ?""", [v.id, NO_END, core.now() - PAST_DAYS * 86400], -1)
    elif mine:
        where, args, n = ("id IN (SELECT event_id FROM registrations WHERE user_id = ? AND (status = 'going' OR checked_in_at IS NOT NULL))",
                          [v.id if v.student else 0], 50)
    found = rows(con, f"""SELECT * FROM events e WHERE status = 'published' AND hidden_at IS NULL AND COALESCE(ends_at, starts_at + ?) <= ?
        AND {where} ORDER BY starts_at DESC LIMIT {n}""", NO_END, core.now(), *args)
    return cards(con, v, visible_events(con, v, found), share=True)


def event(con, v: Viewer, eid: int, *, sweep: bool = True) -> dict:
    if sweep:  # my own hold ran out: its sheet asks once and must hear it, so only that look waits for the lock
        sweep_holds(con, wait=bool(one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'hold' AND hold_until < ?",
                                       eid, v.id, core.now())))
    try:
        e = _event(con, v, eid)
    except ApiError as x:
        if x.code == "not_found":
            members_only(con, v, eid)  # the page only: other routes keep not found
        raise
    return full(con, v, e)


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .seats import visible_events, sweep_holds, on_afisha, on_afisha_args, _event, members_only  # noqa: E402
