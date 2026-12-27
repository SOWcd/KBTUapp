"""The app's own Telegram channel and topics group and the Forum's channel (@KBTUappNews, @KBTUappTop, @KBTUappForum):
whether I am in them, so Profile shows their rows only to who isn't, and the app's own asks to come in (below: ASKS). The bot is an admin in both and hears their joins and leaves (chat_member updates);
besides, /api/me asks Telegram (getChatMember) at most once a day per person, after its answer, never the app itself,
and for one person a second at most: the bot's calls are one budget, and everyone opening a broadcast at once would eat it.
Yes/no facts for the UI and nothing else: no message, no list of the chat; gone with the account."""
from __future__ import annotations

import time
from typing import Awaitable, Callable

from ..db import tx
from . import core
from .chatsync import in_chat
from .core import one, rows
from .stats import bump

CHATS = {"channel": "KBTUappNews", "group": "KBTUappTop", "forum": "KBTUappForum"}  # their t.me names (web lib/join.ts)
_COL = {"channel": "channel", "group": "grp", "forum": "forum"}
_BIT = {"channel": 1, "group": 2, "forum": 4}  # app_chats.known: Telegram has answered for this chat; nobody is asked on a guess
DAY = 86400
_LAST = "appchats_look"  # meta: the second of the last look, anyone's


def _kind(chat: dict) -> str | None:
    name = str(chat.get("username") or "").lower()
    return next((k for k, n in CHATS.items() if n.lower() == name), None)


def _set(con, uid: int, kind: str, member: bool) -> None:
    col = _COL[kind]
    con.execute(f"""INSERT INTO app_chats (user_id, {col}, known) VALUES (?, ?, ?)
        ON CONFLICT (user_id) DO UPDATE SET {col} = excluded.{col}, known = known | excluded.known""", (uid, int(member), _BIT[kind]))
    # came in after the app asked: counted once, by the look that asked
    if member and (a := con.execute("UPDATE join_asks SET joined = 1 WHERE user_id = ? AND kind = ? AND joined = 0 RETURNING look", (uid, kind)).fetchone()):
        bump(con, f"join.{kind}.{a[0]}.in")


def mine(con, uid: int) -> dict:
    """/api/me's flags."""
    r = one(con, "SELECT channel, grp, forum FROM app_chats WHERE user_id = ?", uid)
    return {"inChannel": bool(r and r["channel"]), "inGroup": bool(r and r["grp"]), "inForum": bool(r and r["forum"])}


def heard(con, upd: dict) -> bool:
    """A chat_member update: True when it was one of ours (recorded for whoever has an account; nobody else is kept)."""
    kind = _kind(upd.get("chat") or {})
    if not kind:
        return False
    new = upd.get("new_chat_member") or {}
    tg = int((new.get("user") or {}).get("id") or 0)
    if tg > 0 and (u := one(con, "SELECT id FROM users WHERE tg_id = ?", tg)):
        _set(con, u["id"], kind, in_chat(new))
    return True


def looked(con, uid: int, now: int) -> bool:
    """Whether my look was in the last day, or this second's went to someone (mine waits for my next /api/me): a plain
    read, so /api/me takes the write lock only when one is due."""
    r = one(con, "SELECT checked_at FROM app_chats WHERE user_id = ?", uid)
    return bool(r) and now - r["checked_at"] < DAY or bool(one(con, "SELECT 1 FROM meta WHERE key = ? AND CAST(value AS INTEGER) >= ?", _LAST, now))


def due(con, uid: int, now: float | None = None) -> int | None:
    """My Telegram id when a look is due (none in the last day), the look claimed at once so a burst of /api/me asks
    once; None otherwise. Inside a write transaction (db.maybe)."""
    now = int(now if now is not None else time.time())
    if looked(con, uid, now):
        return None
    u = one(con, "SELECT tg_id FROM users WHERE id = ?", uid)
    if not u or u["tg_id"] <= 0:
        return None
    con.execute("INSERT INTO app_chats (user_id, checked_at) VALUES (?, ?) ON CONFLICT (user_id) DO UPDATE SET checked_at = excluded.checked_at",
                (uid, now))
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (_LAST, str(now)))
    return u["tg_id"]


async def look(call: Callable[[str, dict], Awaitable[dict | None]], tg: int) -> dict[str, bool]:
    """Telegram's answer for each chat; a chat it didn't answer for (the network, the bot not an admin) is left out."""
    out = {}
    for kind, name in CHATS.items():
        r = await call("getChatMember", {"chat_id": f"@{name}", "user_id": tg})
        if r and r.get("ok"):
            out[kind] = in_chat(r.get("result") or {})
        elif r and r.get("error_code") == 400 and "not found" in str(r.get("description") or "").lower():
            out[kind] = False  # never was there
    return out


def save(con, uid: int, got: dict[str, bool]) -> None:
    for kind, member in got.items():
        _set(con, uid, kind, member)


# The app's own asks to come into these chats (web screens/join): never a wall, one small thing in the app's flow.
SWITCH = "join_ask"     # meta: 'a' a row in the page's flow, 'b' a sheet; no row (the default): nobody is asked (`admin join`)
NOTICE = "join_notice"  # meta 'on': the Forum's ask offers the phone's own notices too. Off until a notice about new posts exists: none does
ASKS = {"channel": 2, "group": 1, "forum": 1}  # how many times a person is asked, ever; a "no" ends it at once
AGAIN = 7 * DAY         # the channel's second ask: this long after one that got no "no"
SAID = ("go", "no", "push")  # opened Telegram, refused, took the phone's notices instead (the Forum's ask)
COUNTS = ("show", *SAID, "in")  # usage_days join.<kind>.<look>.<what>: totals a day, no person in them


def look_of(con) -> str | None:
    r = one(con, "SELECT value FROM meta WHERE key = ?", SWITCH)
    return r["value"] if r and r["value"] in ("a", "b") else None


def active(con, uid: int, now: int) -> bool:
    """Who the group is for: the app opened on 4 of the last 14 days, and in the last 30 days a Forum post of mine or an
    event I signed up for."""
    return one(con, "SELECT COUNT(*) FROM visits WHERE user_id = ? AND day > ?", uid, core.day_of(now) - 14)[0] >= 4 and bool(one(con, """SELECT 1
        WHERE EXISTS (SELECT 1 FROM fchan_posts WHERE user_id = ? AND created_at > ?)
        OR EXISTS (SELECT 1 FROM registrations WHERE user_id = ? AND created_at > ?)""", uid, now - 30 * DAY, uid, now - 30 * DAY))


def asks(con, uid: int, now: int | None = None) -> dict:
    """/api/me's `join`: what I may be asked now, {} when nothing. Only a chat Telegram said I am not in; never on the
    account's first day; after a "no" never again; one ask a day, whichever chat it is for. `ask`: the channel, or the
    group for who is active(); `forum`: the Forum's own, drawn on that tab."""
    look = look_of(con)
    if not look:
        return {}
    now = int(now if now is not None else core.now())
    r = one(con, """SELECT c.*, u.created_at FROM app_chats c JOIN users u ON u.id = c.user_id WHERE c.user_id = ? AND u.tg_id > 0""", uid)
    if not r or core.day_of(r["created_at"]) >= core.day_of(now):
        return {}
    had = {a["kind"]: a for a in rows(con, "SELECT * FROM join_asks WHERE user_id = ?", uid)}
    if any(now - a["at"] < DAY for a in had.values()):
        return {}

    def may(kind: str) -> bool:
        a = had.get(kind)
        return bool(r["known"] & _BIT[kind]) and not r[_COL[kind]] and (not a or a["said"] != "no" and a["shown"] < ASKS[kind] and now - a["at"] >= AGAIN)
    ask = "channel" if may("channel") else "group" if may("group") and active(con, uid, now) else None
    out = {**({"ask": ask} if ask else {}), **({"forum": True} if may("forum") else {})}
    notice = out.get("forum") and one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", NOTICE)
    return {"look": look, **out, **({"notice": True} if notice else {})} if out else {}


def said(con, uid: int, kind: str, what: str) -> None:
    """The app's word about an ask: 'show' (it was drawn: one of ASKS is spent, only when one was due), then one of SAID.
    Anything else, or with the switch off, is ignored."""
    with tx(con):
        look = look_of(con)
        if not look or kind not in CHATS:
            return
        if what == "show":
            a = asks(con, uid)
            if not (a.get("ask") == kind or kind == "forum" and a.get("forum")):
                return
            con.execute("""INSERT INTO join_asks (user_id, kind, look, at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id, kind) DO UPDATE SET shown = shown + 1, said = NULL, look = excluded.look, at = excluded.at""", (uid, kind, look, core.now()))
        elif what not in SAID or not con.execute("UPDATE join_asks SET said = ? WHERE user_id = ? AND kind = ? AND said IS NULL", (what, uid, kind)).rowcount:
            return
        bump(con, f"join.{kind}.{look}.{what}")


def counts(con) -> str:
    """`admin join`: the switch and every count so far, by chat and look."""
    got = {k: n for k, n in con.execute("SELECT key, SUM(n) FROM usage_days WHERE key LIKE 'join.%' GROUP BY key")}
    lines = [f"switch: {look_of(con) or 'off'}; the phone's notices in the Forum's ask: {'on' if one(con, 'SELECT 1 FROM meta WHERE key = ? AND value = ?', NOTICE, 'on') else 'off'}"]
    lines += [f"{kind} {look}: " + ", ".join(f"{w} {got.get(f'join.{kind}.{look}.{w}', 0)}" for w in COUNTS) for kind in CHATS for look in "ab"]
    return "\n".join(lines)
