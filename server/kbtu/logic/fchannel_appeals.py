"""My post the AI hid, sent to a moderator; the AI's own reason kept on the row (fchannel.py is the map)."""
from __future__ import annotations

from ..db import tx
from .core import ApiError, Viewer, need_student, one
from .fchannel import HARM_SQL


APPEALS_A_DAY = 3      # an author's "Send to a moderator" a day: a human's time is the scarce thing


def appeals_left(con, uid: int) -> int:
    """My appeals left today: the posts I sent to a moderator in the last day (a deleted one still counts, one a moderator brought back doesn't: the AI was wrong)."""
    return APPEALS_A_DAY - one(con, "SELECT COUNT(*) FROM fchan_posts WHERE user_id = ? AND appealed_at > ?", uid, core.now() - 86400)[0]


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
        con.execute("UPDATE fchan_posts SET appealed_at = ? WHERE id = ?", (core.now(), pid))
        # the moderators hear: a template with the count and a button into Admin, at most once an hour each (the ref);
        # all of them, an appealing moderator too (as an anonymous author they'd get no notice otherwise)
        from .tgcomments import _mods
        notify_staff(con, _mods(con), "fch_appeal", f"fq:{core.now() // 3600}")
        return own_post(con, pid)


def said(con, table: str, rid: int, got: dict | None) -> None:
    """The AI's validated reason (ai.explain) onto the row it hid: its author reads it, and the moderator who decides."""
    if not got:
        return
    # only while it is still hidden by the AI: an author's delete during the model's seconds wipes the words, and the
    # reason (it often quotes them) must not land after it
    live = f"status = 'hidden' AND why IN {HARM_SQL}"
    with tx(con):
        con.execute(f"UPDATE {table} SET ai_reason = ? WHERE id = ? AND {live}", (got["reason"], rid))  # table: the route's own literal
        if table == "fchan_posts":  # the tip and the marked words too (its author reads them on the next look at the feed:
            # nothing on the live feed moves for what only the author sees)
            con.execute(f"UPDATE fchan_posts SET ai_fix = ?, ai_quote = ? WHERE id = ? AND {live}", (got.get("fix"), got.get("quote"), rid))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .seats import notify_staff  # noqa: E402
from .fchannel_polls import _expired  # noqa: E402
from .fchannel_post import own_post  # noqa: E402
