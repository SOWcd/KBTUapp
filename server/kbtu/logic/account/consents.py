"""The policy in force and a person's acceptance of it: CONSENT, accepted, consent, the AI switch, the bot's DMs."""
from __future__ import annotations

from ...db import tx
from ..core import ApiError, Viewer, one, rows


CONSENT = "2026-12-22"  # web/src/lib/legal.ts says the same. One policy by data categories, one version, whatever the flags;
# a new category of personal data asks its own consent inside its feature (appeals.CONSENT), never a suffix here


def ai_on(cfg) -> bool:
    """A feature that sends students' texts to the AI providers of the policy's section 9 is open to everyone."""
    return cfg.forum or cfg.board == "all" or bool(cfg.tgc_chat) or bool(cfg.forum_channel)


CONSENT_VOL = "+vol1"  # historical volunteer-ledger consent, retained during re-acceptance
PREVIOUS = "2026-11-28"  # the policy before CONSENT: it already covered chat sync (chatsync._consents)
LEGACY_VOL_POLICY = "2026-11-unified1" + CONSENT_VOL  # the volunteer ledger's rollout consent (app.vol_viewer)


def on_policy(version: object, current: str) -> bool:
    """The earlier policy could also be accepted with its volunteer-ledger suffix."""
    return version == current or (current != CONSENT and version == current + CONSENT_VOL)


def accepted(con, uid: int, current: str = CONSENT) -> bool:
    """An explicit acceptance via the account gate or verified student sign-up."""
    r = one(con, """SELECT u.policy_version, s.consent_version FROM users u
        LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0 WHERE u.id = ?""", uid)
    return bool(r) and (r[0] == current or on_policy(r[1], current))


def consent(con, v: Viewer, version: object, current: str = CONSENT) -> dict:
    """Record explicit acceptance while preserving staff and admin admission markers."""
    if version != current:
        raise ApiError("bad_input")
    t = core.now()
    with tx(con):
        con.execute("UPDATE users SET policy_version = ?, policy_at = ? WHERE id = ? AND policy_version IS NOT ?",
                    (version, t, v.id, version))
        con.execute("UPDATE students SET consent_version = ?, consent_at = ? WHERE user_id = ? AND consent_version NOT IN (?, 'staff', 'admin')",
                    (version, t, v.id, version))
    chatsync.check_later(con, v.id)  # agreed: a club chat they're in already counts now
    return me(con, v)


def dm_on(con, v: Viewer, eid: object) -> dict:
    """Telegram's "allow messages" said yes inside the app: the bot may write from now on, not from the next launch
    (the launch data said no). The event just signed up for gets its confirmation with the ticket. A
    false yes costs nothing: the bot's first 403 turns it off again."""
    with tx(con):
        con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (v.id,))
        if type(eid) is int and one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", eid, v.id):
            notify(con, v.id, "going_ok", f"event:{eid}")
    return me(con, v)


def keep_me(con, v: Viewer) -> dict:
    with tx(con):
        # private answers that came while I was leaving were kept from me (fchannel_plus.thread): staying, I hear of them
        from ..fchannel_bot import _comment_note
        from .deletion import DELETE_WAIT
        for (pid,) in rows(con, """SELECT DISTINCT r.post_id FROM fchan_private r JOIN fchan_posts p ON p.id = r.post_id
                JOIN users u ON u.id = p.user_id WHERE p.user_id = ? AND r.deleted = 0 AND r.created_at >= u.delete_at - ?
                AND NOT EXISTS (SELECT 1 FROM blocks b WHERE b.user_id = u.id AND b.blocked_id = r.user_id AND r.anon = 0)""",
                v.id, DELETE_WAIT):
            _comment_note(con, pid, 0, False)
        u = one(con, "SELECT created_at, delete_at FROM users WHERE id = ?", v.id)
        if u["delete_at"] is not None:  # a copy from these days would delete me at its deadline
            gone_log(con, [keep_id(v.id, *u)])
        con.execute("UPDATE users SET delete_at = NULL WHERE id = ?", (v.id,))
        con.execute("DELETE FROM meta WHERE key = ?", (f"delphotos:{v.id}",))
    return me(con, v)


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, deletion, journal, me_page, prefill, schedules, settings, signin  # noqa: E402,F401
from .. import chatsync, core  # noqa: E402
from ..seats import notify  # noqa: E402
from .journal import gone_log, keep_id  # noqa: E402
from .me_page import me  # noqa: E402
