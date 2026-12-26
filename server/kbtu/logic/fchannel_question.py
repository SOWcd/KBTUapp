"""The team's question: once a day a poll from the admin's queue, signed texts.FCH_TEAM_SIGN (fchannel.py is the map)."""
from __future__ import annotations

import json

from .. import texts
from ..db import tx
from .core import ApiError, one, rows


# An ordinary signed poll of the nameless placeholder (account.deletion.ghost): on nobody's profile, in nobody's medals or
# counts, no account's deletion takes it. topic TEAM (a student can't send it) is what keeps the placeholder off its cards
# and the post out of every notice. Waiting: held, why 'queue', in no moderators' list.
TEAM = "team"
QUESTION = "forum_question"  # meta: 'on' once switched on (admin question on)
QUESTION_HOUR = 19  # Almaty; 19:00-20:00, a day that missed it is skipped
QUESTION_DAYS = 1   # open for votes until the next one


def question_add(con, text: str, options: list[str]) -> int:
    from .account.deletion import ghost  # here: account imports this package
    text = _clean(text)
    opts, days = _poll_in({"options": options, "days": QUESTION_DAYS})
    if not _meaningful(text) or len(text) > QUESTION_MAX:
        raise ApiError("bad_input", "poll")
    with tx(con):
        pid = _post_id(con, False)
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, why, created_at, sign, topic)
            VALUES (?, ?, ?, 0, 'held', 'queue', ?, ?, ?)""", (pid, ghost(con), text, core.now(), texts.FCH_TEAM_SIGN, TEAM))
        con.execute("INSERT INTO fchan_polls (post_id, options, days) VALUES (?, ?, ?)", (pid, json.dumps(opts, ensure_ascii=False), days))
        if _linky(words(con, pid, text)):
            raise ApiError("bad_input", "links")
    return pid


def question_drop(con, pid: int) -> bool:
    """Only one still waiting: one that went out is a moderator's to hide."""
    with tx(con):
        if not one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND topic = ? AND why = 'queue'", pid, TEAM):
            return False
        con.execute("DELETE FROM fchan_polls WHERE post_id = ?", (pid,))
        con.execute("DELETE FROM fchan_posts WHERE id = ?", (pid,))
        return True


def question_list(con) -> list:
    return rows(con, """SELECT p.*, q.options, (SELECT COALESCE(SUM(n), 0) FROM fchan_tally t WHERE t.post_id = p.id) AS votes
        FROM fchan_posts p JOIN fchan_polls q ON q.post_id = p.id WHERE p.topic = ? ORDER BY p.why IS 'queue', p.id""", TEAM)


def question_switch(con, on: bool) -> None:
    with tx(con):
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')" if on else "DELETE FROM meta WHERE key = ?", (QUESTION,))


def question_restored(con) -> None:
    """A copy of the database put back (restore.settle, its transaction): what went out since the copy waits in its queue
    again, today's maybe too. Off until the admin has dropped those, and never today."""
    con.execute("DELETE FROM meta WHERE key = ?", (QUESTION,))
    core._once(con, "forum_question_day", str((core.now() + core.TZ) // 86400))


def question_past(p) -> bool:
    """A team question of an earlier day: sent anew by a moderator, it would be that day's second (fchannel_mod)."""
    return p["topic"] == TEAM and p["created_at"] < (core.now() + core.TZ) // 86400 * 86400 - core.TZ


def question_round(con) -> None:
    """The bot's round (chores): the oldest waiting question goes live in the day's hour, the next send publishes it."""
    day, second = divmod(core.now() + core.TZ, 86400)
    today = day * 86400 - core.TZ
    # Telegram was down till midnight: back to the queue, or it would go out late beside today's
    late = f"topic = '{TEAM}' AND status = 'live' AND tg_msg IS NULL AND posted_at IS NULL AND created_at < ?"
    if one(con, f"SELECT 1 FROM fchan_posts WHERE {late}", today):
        with tx(con):
            con.execute(f"UPDATE fchan_posts SET status = 'held', why = 'queue' WHERE {late}", (today,))
    if second // 3600 != QUESTION_HOUR or not one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", QUESTION):
        return
    with tx(con):
        q = one(con, "SELECT id FROM fchan_posts WHERE topic = ? AND why = 'queue' ORDER BY id LIMIT 1", TEAM)
        out = one(con, "SELECT 1 FROM fchan_posts WHERE topic = ? AND why IS NOT 'queue' AND MAX(created_at, COALESCE(posted_at, 0)) >= ?", TEAM, today)
        if q and not out and core._once(con, "forum_question_day", str(day)):
            con.execute("UPDATE fchan_posts SET status = 'live', why = NULL, created_at = ? WHERE id = ?", (core.now(), q["id"]))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .fchannel import _clean, _linky, _meaningful  # noqa: E402
from .fchannel_polls import QUESTION_MAX, _poll_in, words  # noqa: E402
from .fchannel_post import _post_id  # noqa: E402
