"""The Forum's week: one counts-only card on Friday evening, its owner preview (fchannel.py is the map)."""
from __future__ import annotations

import json

from .. import texts
from ..db import tx
from .core import one


# ---- the Forum's week: one template on Friday 18:00-24:00 (Almaty), counts only, never words: the posts out this week
# and the polls open now, with a button into the Forum and "Don't send" (its own switch, nForumDigest). Only to verified
# students with something unread (the channel moved past what they saw); none when it's all zero; a round that missed
# Friday evening sends nothing (once a week by its meta key, and the postman drops a card past its Saturday). Off until
# the owner's yes: `admin forum-digest <@who>` previews it, `forum-digest on` turns it on (owner preview, AGENTS).
DIGEST = "forum_digest"  # meta: 'on' once the owner said yes
DIGEST_DAY, DIGEST_HOUR = 4, 18  # Friday (Monday 0), 18:00


def digest_counts(con) -> dict:
    t = core.now()
    return {"posts": one(con, "SELECT COUNT(*) FROM fchan_posts WHERE status = 'live' AND tg_msg > 0 AND posted_at > ? AND topic IS NOT 'team'", t - 7 * 86400)[0],
            "polls": one(con, """SELECT COUNT(*) FROM fchan_polls q JOIN fchan_posts p ON p.id = q.post_id
                WHERE p.status = 'live' AND p.tg_msg > 0 AND q.closes_at > ? AND p.topic IS NOT 'team'""", t)[0]}


def digest_week(con) -> None:
    """The bot's round (chores): Friday evening, once a week, the week's card queued to each reader it is for."""
    local = core.now() + core.TZ
    day = local // 86400
    if (day + 3) % 7 != DIGEST_DAY or local % 86400 < DIGEST_HOUR * 3600:
        return
    if not one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", DIGEST):
        return
    with tx(con):  # the week's mark and its cards commit together: a failed queue retries on the next round
        if not core._once(con, "forum_week", str(day)):
            return
        counts = digest_counts(con)
        if not counts["posts"] and not counts["polls"]:
            return
        from .. import push  # here: push imports logic
        con.execute(f"""INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after)
            SELECT u.id, 'forum_week', ?, ?, ? FROM users u JOIN students s ON s.user_id = u.id
            WHERE s.manual = 0 AND u.n_forum_digest = 1 AND {push.reach(core.now())} AND u.banned_at IS NULL AND u.tg_id > 0
              AND u.forum_seen_msg < (SELECT COALESCE(MAX(tg_msg), 0) FROM fchan_posts WHERE status = 'live' AND tg_msg > 0 AND topic IS NOT 'team')""",
                    (f"fw:{day}", json.dumps(counts), core.now()))


def digest_render(lang: str, ref: str, payload: str) -> tuple[str, str | None, str] | None:
    """outbox._render: the card from the counts taken when it was queued; a week's card past its Saturday: nothing."""
    when = ref.split(":")[1]
    if when.isdigit() and (core.now() + core.TZ) // 86400 > int(when) + 1:
        return None
    n = json.loads(payload or "{}")
    key = ("forum_week_polls" if n.get("posts") else "forum_week_only_polls") if n.get("polls") else "forum_week"
    return (*texts.bot_message(lang, key, posts=n.get("posts", 0), polls=n.get("polls", 0)), "fp")


def digest_preview(con, uid: int) -> None:
    """The owner's look first: this week's card to one person now, on or off (its own ref each time)."""
    notify(con, uid, "forum_week", f"fw:p{core.now()}", json.dumps(digest_counts(con)))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .seats import notify  # noqa: E402
