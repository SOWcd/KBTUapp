"""The Forum without barriers and its switches (fchannel.py is the map). With `free` on (the default; `admin forum free
off` brings every old rule back) no link, mention, number, short or repeated text is refused and nobody is
messaged about a doubt. Four things stay guarded, each by a switch of its own: a threat,
someone's private data, sexual words about a person (these hide at once) and the help path of a person in distress."""
from __future__ import annotations

from ..db import tx
from . import core
from .core import one

GUARDS = ("threat", "private", "sexual", "help")
SWITCHES = ("free", *GUARDS)  # meta forum_rule:<name>, 'off'; no row: on
AGAIN = 86400  # a post sent `again` (the app's retry after a lost answer) is looked for this far back, word for word
FLOOD = 10    # times the counts that stay (photos, private answers): past any person, short of a script


def on(con, name: str) -> bool:
    return not one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'off'", f"forum_rule:{name}")


def switch(con, name: str, yes: bool) -> None:
    with tx(con):
        con.execute("DELETE FROM meta WHERE key = ?" if yes else "INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'off')", (f"forum_rule:{name}",))


def guarded(con, name: str) -> bool:
    """One of the GUARDS holds: its own switch, which counts only while the rest is free."""
    return not on(con, "free") or on(con, name)
