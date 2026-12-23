"""A refused post sent to a moderator, and the AI's reason for a refusal asked afterwards (fchannel.py is the map)."""
from __future__ import annotations

from ..db import tx
from .core import ApiError, PERSON, Viewer, need_student, one
from .fchannel import _clean, _meaningful, _repeat, _shape


APPEALS_A_DAY = 3      # an author's "Send to a moderator" a day: a human's time is the scarce thing
APPEAL_WINDOW = 3600   # a refusal can be appealed this long after it (the app asks right away; a reload loses it anyway)


def appeals_left(con, uid: int) -> int:
    """My appeals left today: the refused posts I sent to a moderator in the last day (a deleted one still counts)."""
    return APPEALS_A_DAY - one(con, "SELECT COUNT(*) FROM fchan_posts WHERE user_id = ? AND appealed_at > ?", uid, core.now() - 86400)[0]


def _whole(path: str, p, text: str) -> str:
    """The words as the AI read them: a review's subject line is the server's, the app sends back only the author's."""
    from .subjects import review_topic
    head = review_topic(path, p["topic"])
    return f"{head}\n\n{text}" if head else text


def appeal(con, v: Viewer, pid: int, body: dict, path: str) -> dict:
    """The AI refused my post (noise, an ad) and I think it's wrong: the post waits for a moderator like any held one
    (mod_queue, the Admin inbox; why stays the AI's word), who publishes or declines it; I hear as for any held post.
    The words come back with the appeal (the refusal wiped them) and must be the ones the AI read (their hash); the
    cheap gates run again. Not the AI again: it already said no."""
    need_student(v)
    text = _clean(body.get("body"))
    if not _meaningful(text):
        raise ApiError("bad_input", "short")
    with tx(con):
        p = one(con, """SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND status = 'gone' AND why IN ('noise', 'ad')
                        AND appealed_at IS NULL AND created_at > ?""", pid, v.id, core.now() - APPEAL_WINDOW)
        if not p or _is_poll(con, pid):  # a refused poll's options are wiped: written anew, not appealed
            raise ApiError("not_found")
        text = _whole(path, p, text)
        if p["refused"] != _refused(pid, text):
            raise ApiError("bad_input", "changed")
        if _expired(p):  # an ask for help past its time: the next round would wipe it, an appeal spent for nothing
            raise ApiError("conflict", "expired")
        if appeals_left(con, v.id) <= 0:
            raise ApiError("rate_limited", "appeals")
        if _repeat(con, v.id, text):
            raise ApiError("bad_input", "duplicate")
        sign = None if p["anon"] else signature(one(con, PERSON + " WHERE u.id = ?", v.id))
        con.execute("UPDATE fchan_posts SET status = 'held', body = ?, sign = ?, appealed_at = ?, refused = NULL WHERE id = ?", (text, sign, core.now(), pid))
        _attach(con, v.id, pid, _pics(body))
        # the moderators hear: a template with the count and a button into Admin, at most once an hour each (the ref);
        # all of them, an appealing moderator too (as an anonymous author they'd get no notice otherwise)
        from .tgcomments import _mods
        notify_staff(con, _mods(con), "fch_appeal", f"fq:{core.now() // 3600}")
    return _shape(one(con, "SELECT * FROM fchan_posts WHERE id = ?", pid))


# The AI's reason for a refusal (ai.explain, phase 2) is asked apart from the post (the outcome shows at
# once, the reason comes in when ready): my own refused or held post or reply, fresh, once each (explained), so the
# endpoint is no free model for any text. A refused post's words were wiped: the app sends them back (checked as a
# post); a held one's are on the row.
WHY_OF = {"noise": "noise", "ad": "ad", "person": "person", "ai": "flag"}  # the row's why -> the AI's word


def why_post(con, v: Viewer, pid: int, body: dict, path: str) -> tuple[str, str]:
    """(the words, the AI's word) for ai.explain; not found if not mine, not refused or held by the AI, stale or asked."""
    need_student(v)
    with tx(con):
        p = one(con, """SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND explained IS NULL AND created_at > ?
                        AND (status = 'gone' AND why IN ('noise', 'ad') OR status = 'held' AND why IN ('person', 'ai'))""", pid, v.id, core.now() - APPEAL_WINDOW)
        if not p:
            raise ApiError("not_found")
        text = p["body"] or _whole(path, p, _clean(body.get("body")))
        if p["status"] == "gone" and p["refused"] != _refused(pid, text):  # only the words the AI refused
            raise ApiError("not_found")
        con.execute("UPDATE fchan_posts SET explained = 1 WHERE id = ?", (pid,))
    return text, WHY_OF[p["why"]]


def why_reply(con, v: Viewer, rid: int) -> tuple[str, str]:
    """The same for my reply the AI held (through the post: no user id on a reply)."""
    need_student(v)
    with tx(con):
        r = one(con, """SELECT r.* FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id
                        WHERE r.id = ? AND (s.user_id = ? OR s.user_id IS NULL AND p.user_id = ?) AND r.status = 'held' AND r.why IN ('person', 'ai') AND r.explained IS NULL AND r.created_at > ?""", rid, v.id, v.id, core.now() - APPEAL_WINDOW)
        if not r:
            raise ApiError("not_found")
        con.execute("UPDATE fchan_replies SET explained = 1 WHERE id = ?", (rid,))
    from .fchannel_replies import reply_body
    return reply_body(r), WHY_OF[r["why"]]


def said(con, table: str, rid: int, got: dict | None) -> None:
    """The AI's validated reason onto its row, for the moderator who decides on it (the Admin queue's reason line)."""
    if got:
        # only while the row still waits (held) or is a fresh refusal: an author's delete during the model's seconds wipes
        # the words, and the reason (it often quotes them) must not land after it
        live = "status = 'held'" if table == "fchan_replies" else "(status = 'held' OR status = 'gone' AND refused IS NOT NULL)"
        con.execute(f"UPDATE {table} SET ai_reason = ? WHERE id = ? AND {live}", (got["reason"], rid))  # table: the route's own literal
        if table == "fchan_posts":  # the tip and the marked words too: the author's held post keeps them across a reload
            con.execute(f"UPDATE fchan_posts SET ai_fix = ?, ai_quote = ? WHERE id = ? AND {live}", (got.get("fix"), got.get("quote"), rid))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .seats import notify_staff  # noqa: E402
from .fchannel_polls import _expired, _is_poll  # noqa: E402
from .fchannel_post import _attach, _pics, _refused, signature  # noqa: E402
