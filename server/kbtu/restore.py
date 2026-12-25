"""A copy of the database put back in place of the live one (db.copy marks every copy it makes, meta `copied`): what the
deletion journal can't tell. settle runs before anyone is served, by itself at the app's start or by `admin redelete`;
hold, in the postman's first round after it; the Stars paid since come from Telegram's list (logic/stars.py again). The journal's part is logic/account/replay.py."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from . import db, logic, media
from .config import Config
from .logic.core import now, one, rows

log = logging.getLogger("kbtu.restore")

_PATH = re.compile(r"(?:doc/)?[0-9a-f]{2}/[0-9a-f]{64}")  # media.store's names; an event's document keeps its pages under doc/
_LIKE = f"*[0-9a-f][0-9a-f]/{'[0-9a-f]' * 8}*"


def _shown(con) -> set[str]:
    """Every saved picture any text of the database names, whichever table: a new one can't be forgotten here."""
    found: set[str] = set()
    for (t,) in rows(con, "SELECT name FROM sqlite_master WHERE type = 'table'"):
        for c in rows(con, f'PRAGMA table_info("{t}")'):
            if c["type"].upper() == "TEXT" and (t, c["name"]) != ("meta", "key"):  # those are the ones waiting to be deleted
                for (text,) in con.execute(f'SELECT CAST("{c["name"]}" AS TEXT) FROM "{t}" WHERE "{c["name"]}" GLOB ?', (_LIKE,)):
                    found.update(_PATH.findall(text))
    return found


def settle(cfg: Config, con) -> int:
    """Before anyone is served. Browsers signed out since the copy stay signed out (all of them). Pictures deleted before
    it, back from an older copy of media/, go again (their number); files newer than the copy stay: a later copy may
    still name them. What was due or on its way out when the copy was made is held: the lost server sent it."""
    root = Path(cfg.db_path).resolve().parent / "media"
    made = (one(con, "SELECT MAX(seen_at) FROM users")[0] or 0) - 3600  # the last anyone was seen in it, less an upload under way
    old = {str(f.relative_to(root)).split(".", 1)[0] for g in ("[0-9a-f][0-9a-f]/*.*", "doc/[0-9a-f][0-9a-f]/*.*")
           for f in root.glob(g) if f.stat().st_mtime < made}
    gone = old - _shown(con) if old else set()
    media.drop(root, gone)
    with db.tx(con):
        con.execute("DELETE FROM web_sessions")
        _hold_due(con)
        # written seconds before the copy: 0 is a send whose answer was lost, a moderator looks at the channel (fchannel_bot.lost)
        con.execute("UPDATE fchan_posts SET tg_msg = 0 WHERE status = 'live' AND tg_msg IS NULL")
        con.execute("UPDATE fchan_replies SET tg_msg = 0 WHERE status = 'live' AND tg_msg IS NULL AND send_at <= ?", (now(),))
        try:
            for e, _, _, sig in logic.channel_due(con, cfg.bot_username, limit=1 << 30) if cfg.events_channel else ():
                if not e["channel_msg"]:  # as a post whose answer was lost (chores.post_channel): it goes once the event changes
                    con.execute("UPDATE events SET channel_sig = ? WHERE id = ?", (sig, e["id"]))
        except Exception:  # noqa: BLE001 - the channel's round fails the same way, and the app must start
            log.exception("restored copy: events channel")
        con.execute("DELETE FROM meta WHERE key = 'copied'")
        con.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                        (("restored", "1"), ("stars_since", str(made)), ("receipts_since", f"{made} {now()}")))
    log.warning("restored copy: %d deleted pictures removed again, browsers signed out", len(gone))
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


def hold(cfg: Config, con) -> None:
    """The postman's first round, its chores just done: what they queued again of today's is held too, and applicants'
    interview reminders due now are claimed unsent. Until this ran nothing is sent (outbox.send_due)."""
    if not pending(con):
        return
    from .akosend import mail_on  # it imports the bot, which this module's importers come before
    with db.tx(con):
        _hold_due(con)
        if cfg.ako_remind:
            try:
                for m in logic.ako.due(con, mail_on(cfg)):
                    logic.ako.sent(con, m, "restored")
            except Exception:  # noqa: BLE001 - its own round fails the same way, and the queue must not wait for it
                log.exception("restored copy: interview reminders")
        con.execute("DELETE FROM meta WHERE key = 'restored'")


def receipts_kept(con) -> tuple[int, int]:
    """Receipts uploaded between the copy and its restoring have no row, and are somebody's proof of payment: the nightly
    sweeps of files nobody names leave those (from, to) for 30 days."""
    r = one(con, "SELECT value FROM meta WHERE key = 'receipts_since'")
    since, back = map(int, r[0].split()) if r else (0, 0)
    return (since, back) if now() < back + 30 * 86400 else (0, 0)
