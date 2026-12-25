"""A copy of the database put back in place of the live one (db.copy marks every copy it makes, meta `copied`): what the
deletion journal can't tell. settle runs before anyone is served, by itself at the app's start or by `admin redelete`;
hold, in the postman's first round after it. The journal's part is logic/account/replay.py."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from . import db, media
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


def settle(con, home: Path) -> int:
    """Browsers signed out since the copy stay signed out (all of them), and pictures deleted before it, back from an
    older copy of media/, go again; their number. Files newer than the copy stay: a later copy may still name them."""
    root = home / "media"
    made = (one(con, "SELECT MAX(seen_at) FROM users")[0] or 0) - 3600  # the last anyone was seen in it, less an upload under way
    old = {str(f.relative_to(root)).split(".", 1)[0] for g in ("[0-9a-f][0-9a-f]/*.*", "doc/[0-9a-f][0-9a-f]/*.*")
           for f in root.glob(g) if f.stat().st_mtime < made}
    gone = old - _shown(con) if old else set()
    media.drop(root, gone)
    with db.tx(con):
        con.execute("DELETE FROM web_sessions")
        con.execute("DELETE FROM meta WHERE key = 'copied'")
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('restored', '1')")
    log.warning("restored copy: %d deleted pictures removed again, browsers signed out", len(gone))
    return len(gone)


def copied(con) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = 'copied'") is not None


def hold(con) -> None:
    """What is due in the queue, after the round's chores put in what they would today: the lost server may have sent it,
    so none of it goes. To send a kind after all: UPDATE bot_outbox SET error = NULL WHERE error = 'restored' AND kind = ..."""
    if not one(con, "SELECT 1 FROM meta WHERE key = 'restored'"):
        return
    with db.tx(con):
        n = con.execute("UPDATE bot_outbox SET error = 'restored' WHERE sent_at IS NULL AND error IS NULL AND send_after <= ?", (now(),)).rowcount
        con.execute("DELETE FROM meta WHERE key = 'restored'")
    log.warning("restored copy: %d messages due were held back", n)
