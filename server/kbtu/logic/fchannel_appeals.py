"""My post the AI hid, sent to a moderator; the AI's own reason kept on the row (fchannel.py is the map)."""
from __future__ import annotations

from ..db import tx
from .core import ApiError, Viewer, need_student, one
from .fchannel import HARM_SQL


APPEALS_A_DAY = 3      # an author's "Send to a moderator" a day: a human's time is the scarce thing


def appeals_left(con, uid: int) -> int:
    """My appeals left in the last day. Closing the case or removing its words keeps it in the count."""
    return APPEALS_A_DAY - one(con, "SELECT COUNT(*) FROM fchan_appeal_times WHERE user_id = ? AND at > ?", uid, core.now() - 86400)[0]


def appeal(con, v: Viewer, pid: int) -> dict:
    """The AI hid my post and I think it's wrong: it is in the moderators' queue already (mod_queue); this marks it as
    disputed and rings them. I hear as for any post they decide."""
    need_student(v)
    with tx(con):
        p = one(con, f"""SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND status = 'hidden' AND why IN {HARM_SQL}
                AND appealed_at IS NULL""", pid, v.id)
        if not p:
            raise ApiError("not_found")
        if _expired(p):  # an ask for help past its time: the next round wipes it, an appeal spent for nothing
            raise ApiError("conflict", "expired")
        if appeals_left(con, v.id) <= 0:
            raise ApiError("rate_limited", "appeals")
        when = core.now()
        con.execute("UPDATE fchan_posts SET appealed_at = ? WHERE id = ?", (when, pid))
        con.execute("INSERT INTO fchan_appeal_times (user_id, at) VALUES (?, ?)", (v.id, when))
        # the moderators hear: a template with the count and a button into Admin, at most once an hour each (the ref);
        # all of them, an appealing moderator too (as an anonymous author they'd get no notice otherwise)
        from .tgcomments import _mods
        notify_staff(con, _mods(con), "fch_appeal", f"fq:{core.now() // 3600}")
        return own_post(con, pid)


def forget_appeal_times(con) -> None:
    con.execute("DELETE FROM fchan_appeal_times WHERE at <= ?", (core.now() - 86400,))


def said(con, table: str, rid: int, got: dict | None, text: str, verdict: str) -> None:
    """Keep an explanation only while the same words are hidden for the same reason."""
    if not got:
        return
    with tx(con):
        if table == "fchan_posts":
            p = one(con, "SELECT body FROM fchan_posts WHERE id = ? AND status = 'hidden' AND why = ?", rid, verdict)
            if p and words(con, rid, p["body"]) == text:
                con.execute("UPDATE fchan_posts SET ai_reason = ?, ai_fix = ?, ai_quote = ? WHERE id = ?",
                            (got["reason"], got.get("fix"), got.get("quote"), rid))
        else:
            con.execute("UPDATE fchan_replies SET ai_reason = ? WHERE id = ? AND status = 'hidden' AND why = ?",
                        (got["reason"], rid, verdict))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .seats import notify_staff  # noqa: E402
from .fchannel_polls import _expired, words  # noqa: E402
from .fchannel_post import own_post  # noqa: E402
