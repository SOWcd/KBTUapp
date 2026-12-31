"""One public rule for invitations: a request with fewer than two answers from other voices."""
from __future__ import annotations

from ..texts.channels import FORUM_REQUEST

# the founder's and admins' own words under a post, where the thread itself shows their name: a mask or a club's voice
# is an answer like any other, or a post still on top would tell who is behind it
_TEAM = "SELECT id FROM users WHERE is_founder = 1 OR role = 'admin'"
# under the present copy in the group alone, as _uncount: a republished post starts at 0 again, its old rows stay
_COPY = "(SELECT CAST(value AS INTEGER) FROM meta WHERE key = 'fchcopy:' || fchan_posts.tg_msg)"
# +r.status: by the post's index, never through every live reply
_TEAM_SAID = f"""(SELECT COUNT(*) FROM fchan_comments c WHERE c.post_id = fchan_posts.id AND c.gone = 0
        AND c.msg_id > {_COPY} AND c.user_id IN ({_TEAM}))
    + (SELECT COUNT(*) FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.post_id = fchan_posts.id
        AND +r.status = 'live' AND r.tg_msg > {_COPY} AND s.anon = 0 AND s.org_id IS NULL AND s.user_id IN ({_TEAM}))"""


# Count public rows as well as the channel total: a delivery may precede its counter update.
_COPY_P = _COPY.replace("fchan_posts", "p")
COMMENTS = f"""MAX(p.comments,
    (SELECT COUNT(*) FROM fchan_comments c WHERE c.post_id = p.id AND c.gone = 0 AND c.msg_id > COALESCE({_COPY_P}, 0))
    + (SELECT COUNT(*) FROM fchan_replies r WHERE r.post_id = p.id AND +r.status = 'live' AND r.tg_msg > COALESCE({_COPY_P}, 0)))"""
# Exclude the signed author's signed comments only once, even when that author is on the team.
_OWN = f"""CASE WHEN p.anon = 0 AND p.org_id IS NULL AND p.user_id NOT IN ({_TEAM}) THEN
    (SELECT COUNT(*) FROM fchan_comments c WHERE c.post_id = p.id AND c.gone = 0
        AND c.msg_id > COALESCE({_COPY_P}, 0) AND c.user_id = p.user_id)
    + (SELECT COUNT(*) FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id
        WHERE r.post_id = p.id AND +r.status = 'live' AND r.tg_msg > COALESCE({_COPY_P}, 0)
        AND s.anon = 0 AND s.org_id IS NULL AND s.user_id = p.user_id) ELSE 0 END"""
_TEAM_ANSWERS = _TEAM_SAID.replace("fchan_posts", "p").replace(_COPY_P, f"COALESCE({_COPY_P}, 0)")
# The post author's own words through the bot (no fchan_signed row, shown as the author's) are no answer, and p.comments
# never counts them.
_VOICES = COMMENTS.replace("AND +r.status = 'live'", "AND r.id IN (SELECT reply_id FROM fchan_signed) AND +r.status = 'live'")
ANSWERS = f"MAX(0, {_VOICES} - ({_TEAM_ANSWERS}) - ({_OWN}))"
RULE = f"""p.status = 'live' AND p.tg_msg > 0 AND p.sensitive = 0
    AND COALESCE(p.topic, '') NOT IN ('team', 'mc', 'psych', 'sensitive') AND forum_asks(p.body)
    AND COALESCE(p.help_until, :now + 1) > :now AND {ANSWERS} < 2
    AND NOT EXISTS (SELECT 1 FROM fchan_polls q WHERE q.post_id = p.id)
    AND NOT EXISTS (SELECT 1 FROM fchan_private r WHERE r.post_id = p.id AND r.deleted = 0)
    AND NOT EXISTS (SELECT 1 FROM fchan_guarantee g WHERE g.post_id = p.id AND (g.body IS NOT NULL OR g.finished_at IS NOT NULL))
    AND NOT EXISTS (SELECT 1 FROM fchan_replies r WHERE r.post_id = p.id
        AND (+r.status = 'held' OR +r.status = 'live' AND COALESCE(r.tg_msg, 0) <= 0))"""


def asks(body: str) -> bool:
    from .assistant import distress
    return bool(('?' in body or FORUM_REQUEST.search(body)) and not distress(body))


def prepare(con) -> None:
    con.create_function("forum_asks", 1, asks, deterministic=True)
