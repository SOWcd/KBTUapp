"""A team event's organizer side (logic/evteams.py has the rules): Form teams, moving one person, the consent
reminder; and the hooks when a player leaves or the event is called off."""
from __future__ import annotations

from .. import texts
from ..db import tx
from . import tournament
from .core import ApiError, Viewer, one, rows
from .evteams import _CHECKED, CONSENT, OFF, _open_now, consented, staff_event, teams_list
from .evteams_own import _going, _new_team, name_key


def sizes(n: int, lo: int, hi: int) -> list[int]:
    """New teams for n people alone, each lo..hi, as even as possible, as few as possible; those who can't make a team
    of lo are left (fewer than lo of them). [] when n < lo."""
    k = -(-n // hi)              # the fewest teams that hold everyone
    if k * lo > n:               # too few to fill that many: as many full ones as there are lo's, the rest left
        k = n // lo
        return [hi] * k
    return [n // k + (i < n % k) for i in range(k)]


def _team_word(con, v: Viewer) -> str:
    lang = one(con, "SELECT lang FROM users WHERE id = ?", v.id)
    return texts.pick(texts.TEAM_NAME, lang[0] if lang else "ru")


def form(con, v: Viewer, eid: int, fill_all: object = False) -> dict:
    """"Form teams": the open teams filled up to max from those alone (the fullest short team first, so teams are
    completed rather than spread; people in the order they signed up); after the sign-up deadline every team under min, open
    or not, up to min; with fill_all (the organizer confirmed it) every short team up to max; then new teams of the rest (sizes(), no more than the cap leaves room for), each named "<Team> N" in the organizer's language, its first member
    captain. Existing teams are never broken up, nobody in a team moves; run again, it does what is left. A banned user
    is never placed, nor anyone without the teams consent (`noConsent`: how many), nor on a paid event anyone whose
    receipt the organizer hasn't checked (`unchecked` in the list). Everyone placed hears it from the bot.
    The answer: the list as teams_list, with `placed` and `left` (who couldn't be)."""
    with tx(con):
        e = staff_event(con, v, eid)
        _open_now(e)
        every = fill_all is True or bool(e["reg_until"] and e["reg_until"] <= core.now())
        alone = rows(con, """SELECT r.user_id, c.user_id IS NOT NULL AS ok FROM registrations r JOIN users u ON u.id = r.user_id AND u.banned_at IS NULL
            LEFT JOIN team_consents c ON c.user_id = r.user_id AND c.version = ?
            WHERE r.event_id = ? AND r.status = 'going' AND (? OR {_CHECKED})
            AND NOT EXISTS (SELECT 1 FROM event_team_members m WHERE m.event_id = r.event_id AND m.user_id = r.user_id)
            ORDER BY r.created_at, r.id""".replace("{_CHECKED}", _CHECKED), CONSENT, eid, int(not e["price"]))
        solo = [r[0] for r in alone if r[1]]
        placed: list[tuple[int, int]] = []
        teams = [dict(t) for t in rows(con, """SELECT t.id, t.open, COUNT(m.id) AS n FROM event_teams t JOIN event_team_members m ON m.team_id = t.id
                WHERE t.event_id = ? GROUP BY t.id ORDER BY n DESC, t.id""", eid)]
        # first every team under min up to min (a closed one only once sign-up closed or on "fill all": it can't play as
        # it is), then up to max the teams that asked (open), a closed one only on the explicit "fill all" (so
        # three friends' closed team of 3 of 3..5 gets no strangers by the deadline alone)
        for upto, who in ((e["team_min"], lambda t: t["open"] or every), (e["team_max"], lambda t: t["open"] or fill_all is True)):
            for t in sorted(teams, key=lambda t: (-t["n"], t["id"])):
                while who(t) and t["n"] < upto and solo:
                    placed.append((t["id"], solo.pop(0)))
                    t["n"] += 1
        word, n = _team_word(con, v), 0
        taken = {r[0] for r in rows(con, "SELECT name_key FROM event_teams WHERE event_id = ?", eid)}
        room = len(solo) if e["team_cap"] is None else max(0, e["team_cap"] - len(taken))
        for size in sizes(len(solo), e["team_min"], e["team_max"])[:room]:
            n += 1
            while name_key(f"{word} {n}") in taken:
                n += 1
            tid = _new_team(con, e, f"{word} {n}")
            placed += [(tid, solo.pop(0)) for _ in range(size)]
        con.executemany("INSERT INTO event_team_members (team_id, event_id, user_id) VALUES (?, ?, ?)", [(t, eid, u) for t, u in placed])
        for t, u in placed:
            notify(con, u, "team_placed", f"tp:{eid}:{t}")
    return {**teams_list(con, v, eid), "placed": len(placed), "left": len(solo), "noConsent": len(alone) - len(placed) - len(solo)}


def move(con, v: Viewer, eid: int, uid: int, team: object) -> dict:
    """The organizer moves one person into a team (not past its max; the bot tells them) or out to no team (team null).
    A banned user is not moved anywhere, nor into a team anyone without the teams consent."""
    if team is not None and type(team) is not int:
        raise ApiError("bad_input")
    with tx(con):
        e = staff_event(con, v, eid)
        _open_now(e)
        _going(con, e, uid)
        if one(con, "SELECT 1 FROM users WHERE id = ? AND banned_at IS NOT NULL", uid):
            raise ApiError("not_found")
        now_in = one(con, "SELECT team_id FROM event_team_members WHERE event_id = ? AND user_id = ?", eid, uid)
        if team is not None and not one(con, "SELECT 1 FROM event_teams WHERE id = ? AND event_id = ?", team, eid):
            raise ApiError("not_found", "team")
        if (now_in[0] if now_in else None) == team:
            return teams_list(con, v, eid)
        if team is not None and not consented(con, uid):
            raise ApiError("conflict", "team_consent")
        if team is not None and one(con, "SELECT COUNT(*) FROM event_team_members WHERE team_id = ?", team)[0] >= e["team_max"]:
            raise ApiError("full", "team_full")  # checked before the move: leaving its own last place mustn't drop the target
        con.execute("DELETE FROM event_team_members WHERE event_id = ? AND user_id = ?", (eid, uid))
        if team is not None:
            con.execute("INSERT INTO event_team_members (team_id, event_id, user_id) VALUES (?, ?, ?)", (team, eid, uid))
            notify(con, uid, "team_placed", f"tp:{eid}:{team}")
        elif now_in:
            notify(con, uid, "team_removed", f"tr:{eid}:{core.now()}")  # as the captain's remove
    return teams_list(con, v, eid)


def remind(con, v: Viewer, eid: int, uid: int) -> dict:
    """The organizer's "Remind about consent" on someone with a ticket and no team consent: the same template, at most
    once a day per person (the consent is one for all events), whoever queued the last one. queued: false when asked
    within the day, agreed meanwhile (consent) or withdrew it (off: never asked again until they say yes)."""
    with tx(con):
        e = staff_event(con, v, eid)
        _open_now(e)
        if not one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", eid, uid):
            raise ApiError("not_found")  # as the board: only a ticket waits for a team
        c = one(con, "SELECT version FROM team_consents WHERE user_id = ?", uid)
        if c:
            return {"queued": False, "consent": c[0] == CONSENT, "off": c[0] == OFF}
        if one(con, "SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'team_consent' AND send_after > ?", uid, core.now() - 86400):
            return {"queued": False, "consent": False, "off": False}
        notify(con, uid, "team_consent", f"tc:{eid}:{core.now()}")
    return {"queued": True, "consent": False, "off": False}


def left(con, eid: int, uid: int) -> None:
    """Before a player's ticket ends (a self-cancel, a rejected receipt; the trigger then takes them out): the team's
    captain hears a player left (the next in line if the captain is the one leaving). Who left isn't in the message."""
    m = one(con, "SELECT id, team_id FROM event_team_members WHERE event_id = ? AND user_id = ?", eid, uid)
    cap = m and one(con, "SELECT user_id FROM event_team_members WHERE team_id = ? AND user_id != ? ORDER BY id LIMIT 1", m["team_id"], uid)
    if cap:  # the ref's last part: the membership row that ended (one message per leaving, no user id)
        notify(con, cap[0], "team_left", f"tl:{eid}:{m['team_id']}:{m['id']}")


def cancelled(con, eid: int) -> None:
    """The event is called off: its teams go (the sign-ups stay, as for every cancelled event)."""
    con.execute("DELETE FROM ev_groups WHERE event_id = ?", (eid,))
    tournament.remove_bracket(con, eid)
    con.execute("DELETE FROM event_teams WHERE event_id = ?", (eid,))


# the other domains', imported last: they import evteams.py, which imports this one
from . import core  # noqa: E402
from .seats import notify  # noqa: E402
