"""When an event really ended (EVENT_END=1, owner Nov 28; off until the owner has seen the bot's text). The app can't see
people leave, so it asks: at ends_at the bot asks ASK random guests who were checked in "has it ended? [Yes] [Still
on]". YES yeses since the last "still on" set events.ended_at; a "still on" asks ASK others AGAIN later; silence
changes nothing. A person is asked at most once a day, whatever the event; asking stops LATE after ends_at.
Asks only start at ends_at, so an ended_at before ends_at (the event moved later since) means not ended, and asks made
before ends_at are stale. The asks (who was asked, their answer) go after KEEP, and with the account."""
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

_OPEN = "e.status = 'published' AND e.hidden_at IS NULL AND COALESCE(e.ended_at, 0) < e.ends_at"  # not ended (see above)


def ask_round(con) -> None:
    """The postman's round (chores._chores, the switch on): events past ends_at, not ended, within LATE: up to ASK
    guests asked, topped up as more become reachable; after a "still on", ASK others AGAIN later."""
    t = core.now()
    for (eid,) in rows(con, f"""SELECT e.id FROM events e WHERE {_OPEN} AND e.ends_at <= ? AND e.ends_at > ?
            AND EXISTS (SELECT 1 FROM registrations r WHERE r.event_id = e.id AND r.checked_in_at IS NOT NULL)""", t, t - LATE):
        with tx(con):  # read and write in one IMMEDIATE transaction: two postmans (a deploy's overlap) never ask twice
            e = one(con, f"""SELECT e.ends_at, (SELECT MAX(answered_at) FROM end_asks a WHERE a.event_id = e.id AND a.answer = 'n'
                AND a.asked_at >= e.ends_at) AS still FROM events e WHERE e.id = ? AND {_OPEN}""", eid)
            since = e and (e["ends_at"] if e["still"] is None else e["still"])
            if not e or t < since + (0 if e["still"] is None else AGAIN):
                continue
            have = one(con, "SELECT COUNT(*) FROM end_asks WHERE event_id = ? AND asked_at >= ?",  # asked after the "still on"
                       eid, e["ends_at"] if e["still"] is None else since + 1)[0]
            for (uid,) in rows(con, """SELECT r.user_id FROM registrations r JOIN users u ON u.id = r.user_id
                    WHERE r.event_id = ? AND r.status = 'going' AND r.checked_in_at IS NOT NULL
                      AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL AND u.n_remind = 1
                      AND NOT EXISTS (SELECT 1 FROM qr_marks m JOIN qr_sessions q ON q.id = m.session_id  -- scanned out: gone, can't tell
                        WHERE q.event_id = r.event_id AND m.user_id = r.user_id AND m.left_at IS NOT NULL)
                      AND NOT EXISTS (SELECT 1 FROM end_asks x WHERE x.user_id = r.user_id
                        AND (x.event_id = ? AND x.asked_at >= ? OR x.asked_at > ?))
                    ORDER BY random() LIMIT ?""", eid, eid, e["ends_at"], t - DAY, max(0, ASK - have)):
                con.execute("""INSERT INTO end_asks (event_id, user_id, asked_at) VALUES (?, ?, ?) ON CONFLICT (event_id, user_id)
                    DO UPDATE SET asked_at = excluded.asked_at, answer = NULL, answered_at = NULL""", (eid, uid, t))  # a stale ask: anew
                con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'end_ask' AND ref = ?", (uid, f"ee:{eid}"))
                notify(con, uid, "end_ask", f"ee:{eid}")


def open_ask(con, uid: int, eid: int):
    """The event of my unanswered, current ask, while an answer still counts; else None."""
    return one(con, f"""SELECT e.* FROM events e JOIN end_asks a ON a.event_id = e.id AND a.user_id = ? AND a.answer IS NULL
        AND a.asked_at >= e.ends_at WHERE e.id = ? AND {_OPEN} AND e.ends_at > ?""", uid, eid, core.now() - ANSWER_BY)


def answer(con, uid: int, eid: int, yes: bool) -> bool:
    """My tap on the ask (bot_dm._tapped): the first answer to my own current ask counts. YES yeses after the latest
    "still on" end the event now. True: I was asked about this event (the buttons give way to thanks), counted or not."""
    t = core.now()
    with tx(con):
        if open_ask(con, uid, eid):
            con.execute("UPDATE end_asks SET answer = ?, answered_at = ? WHERE event_id = ? AND user_id = ?", ("y" if yes else "n", t, eid, uid))
            if yes and one(con, """SELECT COUNT(*) FROM end_asks a JOIN events e ON e.id = a.event_id WHERE a.event_id = ? AND a.answer = 'y'
                    AND a.asked_at >= e.ends_at AND a.answered_at > COALESCE((SELECT MAX(answered_at) FROM end_asks n
                    WHERE n.event_id = a.event_id AND n.answer = 'n' AND n.asked_at >= e.ends_at), -1)""", eid)[0] >= YES:
                con.execute("UPDATE events SET ended_at = ? WHERE id = ?", (t, eid))
            return True
        return bool(one(con, "SELECT 1 FROM end_asks WHERE event_id = ? AND user_id = ?", eid, uid))
