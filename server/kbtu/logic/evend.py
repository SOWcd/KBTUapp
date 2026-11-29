"""When an event really ended (EVENT_END=1, owner Nov 28; off until the owner has seen the bot's text). The app can't see
people leave, so it asks: at ends_at the bot asks ASK random guests who were checked in "has it ended? [Yes] [Still
on]". YES yeses since the last "still on" set events.ended_at; a "still on" asks ASK others AGAIN later; silence
changes nothing. A person is asked at most once a day, whatever the event; asking stops LATE after ends_at.
The asks (who was asked, their answer) go after KEEP, and with the account."""
from __future__ import annotations

from ..db import tx
from . import core  # core.now: the tests' clock
from .core import one, rows
from .seats import notify

ASK = 3                 # guests asked at once
YES = 2                 # yeses that end the event
AGAIN = 1800            # after a "still on", the next guests are asked this much later
LATE = 4 * 3600         # no asking this long after ends_at (a forgotten event isn't chased all night)
ANSWER_BY = LATE + 3600  # an answer still counts this long after ends_at (the last ask had an hour); later: ignored
DAY = 86400             # one ask per person per day
KEEP = 7 * 86400        # the asks are kept this long (daily.stats_day)


def ask_round(con) -> None:
    """The postman's round (chores._chores, the switch on): events past ends_at, not ended, within LATE: the first
    ASK guests, or ASK others AGAIN after the latest "still on" if nobody was asked since."""
    t = core.now()
    for e in rows(con, """SELECT e.id, COUNT(a.user_id) AS n, MAX(a.asked_at) AS last,
            MAX(CASE WHEN a.answer = 'n' THEN a.answered_at END) AS still
        FROM events e LEFT JOIN end_asks a ON a.event_id = e.id
        WHERE e.status = 'published' AND e.hidden_at IS NULL AND e.ended_at IS NULL AND e.ends_at <= ? AND e.ends_at > ?
          AND EXISTS (SELECT 1 FROM registrations r WHERE r.event_id = e.id AND r.checked_in_at IS NOT NULL)
        GROUP BY e.id""", t, t - LATE):
        if e["n"] and not (e["still"] is not None and e["last"] <= e["still"] and t >= e["still"] + AGAIN):
            continue
        guests = rows(con, """SELECT r.user_id FROM registrations r JOIN users u ON u.id = r.user_id
            WHERE r.event_id = ? AND r.status = 'going' AND r.checked_in_at IS NOT NULL
              AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL AND u.n_remind = 1
              AND NOT EXISTS (SELECT 1 FROM end_asks x WHERE x.user_id = r.user_id AND (x.event_id = ? OR x.asked_at > ?))
            ORDER BY random() LIMIT ?""", e["id"], e["id"], t - DAY, ASK)
        if guests:
            with tx(con):
                for (uid,) in guests:
                    con.execute("INSERT INTO end_asks (event_id, user_id, asked_at) VALUES (?, ?, ?)", (e["id"], uid, t))
                    notify(con, uid, "end_ask", f"ee:{e['id']}")


def open_ask(con, uid: int, eid: int):
    """The event of my unanswered ask, while an answer still counts; else None."""
    return one(con, """SELECT e.* FROM events e JOIN end_asks a ON a.event_id = e.id AND a.user_id = ? AND a.answer IS NULL
        WHERE e.id = ? AND e.status = 'published' AND e.hidden_at IS NULL AND e.ended_at IS NULL AND e.ends_at > ?""",
               uid, eid, core.now() - ANSWER_BY)


def answer(con, uid: int, eid: int, yes: bool) -> bool:
    """My tap on the ask (bot_dm._tapped): the first answer counts, only my own ask's. YES yeses after the latest
    "still on" end the event now. False: nothing to answer (never asked, answered, ended, too late)."""
    t = core.now()
    with tx(con):
        if not open_ask(con, uid, eid):
            return False
        con.execute("UPDATE end_asks SET answer = ?, answered_at = ? WHERE event_id = ? AND user_id = ?", ("y" if yes else "n", t, eid, uid))
        if yes and one(con, """SELECT COUNT(*) FROM end_asks WHERE event_id = ? AND answer = 'y' AND answered_at >
                COALESCE((SELECT MAX(answered_at) FROM end_asks WHERE event_id = ? AND answer = 'n'), -1)""", eid, eid)[0] >= YES:
            con.execute("UPDATE events SET ended_at = ? WHERE id = ? AND ended_at IS NULL", (t, eid))
    return True
