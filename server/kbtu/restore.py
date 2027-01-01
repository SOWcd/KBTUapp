"""A copy of the database put back in place of the live one (db.copy marks every copy it makes, meta `copied`): what the
deletion journal can't tell. settle runs before anyone is served, by itself at the app's start or by `admin redelete`;
hold, in the postman's first round after it; the Stars paid since come from Telegram's list (logic/stars.py again). The journal's part is logic/account/replay.py."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import db, logic, media
from .config import Config
from .logic.core import now, one, rows

log = logging.getLogger("kbtu.restore")


def _shown(con) -> set[str]:
    """Every picture in media/ the database keeps, from the columns only the server writes: a person's text naming one
    (a bio) must not keep it. A new column like these goes here (test_restore.py asks)."""
    found = {r[0] for r in con.execute("""SELECT path FROM files WHERE kind != 'receipt' UNION SELECT path FROM videos WHERE path IS NOT NULL
        UNION SELECT photo FROM chats WHERE photo IS NOT NULL UNION SELECT tg_photo_path FROM users WHERE tg_photo_path IS NOT NULL
        UNION SELECT path FROM fchan_photos""")}
    return found.union(*({p["path"] for p in json.loads(r[0])} for r in con.execute("SELECT pages FROM event_docs")))


def settle(cfg: Config, con) -> int:
    """Before anyone is served. Browsers signed out since the copy stay signed out (all of them). Pictures deleted before
    it, back from an older copy of media/, go again (their number); files newer than the copy stay: a later copy may
    still name them. What was due or on its way out when the copy was made is held: the lost server sent it. Every account
    waiting to be deleted gets its week again: calling it off may be what the lost server took with it."""
    root = Path(cfg.db_path).resolve().parent / "media"
    made = (one(con, "SELECT MAX(seen_at) FROM users")[0] or 0) - 3600  # the last anyone was seen in it, less an upload under way
    old = {str(f.relative_to(root)).split(".", 1)[0] for g in ("[0-9a-f][0-9a-f]/*.*", "doc/[0-9a-f][0-9a-f]/*.*")
           for f in root.glob(g) if f.stat().st_mtime < made}
    gone = old - _shown(con) if old else set()
    media.drop(root, gone)
    with db.tx(con):
        con.execute("DELETE FROM web_sessions")
        at = now() + logic.account.deletion.DELETE_WAIT
        for (uid,) in rows(con, "SELECT id FROM users WHERE delete_at < ?", at - 3600):  # not those the journal's replay just gave one
            con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (at, uid))
            logic.notify(con, uid, "delete_soon", f"del:{at}", after=now() + 3600)  # past the hold below and the first round's
        _hold_due(con)
        logic.fchannel.question_restored(con)
        logic.bday.restored(con)
        logic.friend_contact.restored(con)
        logic.timetable_photo.restored(con)
        logic.gpaquest.restored(con)
        logic.oidc.restored(con)
        # written seconds before the copy: 0 is a send whose answer was lost, a moderator looks at the channel (fchannel_bot.lost)
        posts = con.execute("UPDATE fchan_posts SET tg_msg = 0 WHERE status = 'live' AND tg_msg IS NULL").rowcount
        con.execute("UPDATE fchan_replies SET tg_msg = 0 WHERE status = 'live' AND tg_msg IS NULL AND send_at <= ?", (now(),))
        events = []
        try:
            for e, _, _, sig in logic.channel_due(con, cfg.bot_username, limit=1 << 30) if cfg.events_channel else ():
                if not e["channel_msg"]:  # as a post whose answer was lost (chores.post_channel): it goes once the event changes
                    con.execute("UPDATE events SET channel_sig = ? WHERE id = ?", (sig, e["id"]))
                    events.append(e["id"])
        except Exception:  # noqa: BLE001 - the channel's round fails the same way, and the app must start
            log.exception("restored copy: events channel")
        con.execute("DELETE FROM meta WHERE key = 'copied'")
        con.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                        (("restored", ""), ("stars_since", str(made - 86400)),  # a payment may have waited a day for its row (bot_ears.hear)
                         ("receipts_since", f"{made} {now()}")))
    log.warning("restored copy: %d deleted pictures removed again, browsers signed out; the Forum's daily question off (drop those already out before `question on`); maybe unsent, to look at: %d forum posts, events %s",
                len(gone), posts, events)
    return len(gone)


def copied(con) -> bool:
    """This database is a copy nobody was served from yet. One an older image (it doesn't know the mark) has served since
    is the live one: its mark goes."""
    if not (mark := one(con, "SELECT value FROM meta WHERE key = 'copied'")):
        return False
    if (one(con, "SELECT MAX(seen_at) FROM users")[0] or 0) <= int(mark[0]):
        return True
    con.execute("DELETE FROM meta WHERE key = 'copied'")
    return False


def _hold_due(con) -> None:
    """To send a kind after all: UPDATE bot_outbox SET error = NULL WHERE error = 'restored' AND kind = ..."""
    n = con.execute("UPDATE bot_outbox SET error = 'restored' WHERE sent_at IS NULL AND error IS NULL AND send_after <= ?", (now(),)).rowcount
    log.warning("restored copy: %d messages due were held back", n)


def pending(con) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = 'restored'") is not None


def before_chores(con) -> None:
    """What the round's chores queue is marked as they queue it, by a trigger of this connection alone: what people are sent
    meanwhile comes through others. In the row itself: a process killed after its chores still knows what they added."""
    if pending(con):
        con.execute("""CREATE TEMP TRIGGER IF NOT EXISTS restored_chores AFTER INSERT ON main.bot_outbox
            BEGIN UPDATE bot_outbox SET error = 'restoring' WHERE id = new.id; END""")


def hold(cfg: Config, con) -> None:
    """The postman's first round, its chores just done: what they queued again of today's is held too, and applicants'
    interview reminders due now are claimed unsent. Until this ran with room on the disk nothing is sent (outbox.send_due)."""
    if not pending(con):
        return
    from .akosend import mail_on  # it imports the bot, which this module's importers come before
    with db.tx(con):
        n = con.execute("UPDATE bot_outbox SET error = iif(send_after <= ?, 'restored', NULL) WHERE error = 'restoring'", (now(),)).rowcount
        log.warning("restored copy: %d messages of the first round's chores looked at", n)
        room = db.room(cfg.db_path)
        if room and cfg.ako_remind:
            try:
                for m in logic.ako.due(con, mail_on(cfg)):
                    logic.ako.claim(con, m)
                    logic.ako.sent(con, m, "restored")
                    log.warning("restored copy: %s reminder of package %s held back", m["kind"], m["app"])
            except Exception:  # noqa: BLE001 - its own round fails the same way, and the queue must not wait for it
                log.exception("restored copy: interview reminders")
        if room:
            con.execute("DELETE FROM meta WHERE key = 'restored'")
            con.execute("DROP TRIGGER IF EXISTS restored_chores")


def receipts_kept(con) -> tuple[int, int]:
    """Receipts uploaded between the copy and its restoring have no row, and are somebody's proof of payment: the nightly
    sweeps of files nobody names leave those (from, to) for 30 days."""
    r = one(con, "SELECT value FROM meta WHERE key = 'receipts_since'")
    since, back = map(int, r[0].split()) if r else (0, 0)
    return (since, back) if now() < back + 30 * 86400 else (0, 0)
