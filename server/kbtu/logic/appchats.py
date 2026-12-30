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
from .core_cards import receipt_warnings
from .stats import bump

CHATS = {"channel": "KBTUappNews", "group": "KBTUappTop", "forum": "KBTUappForum"}  # their t.me names (web lib/join.ts)
_COL = {"channel": "channel", "group": "grp", "forum": "forum"}
_BIT = {"channel": 1, "group": 2, "forum": 4}
# The high bits require a ChatMember result or update. Older builds also set the low bits on a "not found" error.
_CONFIRMED = {kind: bit << 3 for kind, bit in _BIT.items()}
_STATUSES = ("creator", "administrator", "member", "restricted", "left", "kicked")
DAY = 86400
_LAST = "appchats_look"  # meta: the second of the last look, anyone's


def _kind(chat: dict) -> str | None:
    name = str(chat.get("username") or "").lower()
    return next((k for k, n in CHATS.items() if n.lower() == name), None)


def _set(con, uid: int, kind: str, member: bool) -> None:
    col = _COL[kind]
    con.execute(f"""INSERT INTO app_chats (user_id, {col}, known) VALUES (?, ?, ?)
        ON CONFLICT (user_id) DO UPDATE SET {col} = excluded.{col}, known = known | excluded.known""", (uid, int(member), _BIT[kind] | _CONFIRMED[kind]))
    # came in after the app asked: counted once, by the look that asked
    if member and (a := con.execute("""UPDATE join_asks SET joined = 1, offer_joined = (offer_shown = 1 AND offer_at >= at)
            WHERE user_id = ? AND kind = ? AND joined = 0 AND (shown > 0 OR offer_shown = 1)
            RETURNING look, offer_joined""", (uid, kind)).fetchone()):
        bump(con, f"join.{kind}.{'offer' if a['offer_joined'] else a['look']}.in")
        if a["offer_joined"] and not one(con, "SELECT 1 FROM join_asks WHERE user_id = ? AND offer_joined = 1 AND kind != ?", uid, kind):
            bump(con, "join.offer.in")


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
    if tg > 0 and new.get("status") in _STATUSES:
        with tx(con):
            if u := one(con, "SELECT id FROM users WHERE tg_id = ?", tg):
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
        m = r.get("result") if r and r.get("ok") else None
        if isinstance(m, dict) and m.get("status") in _STATUSES:
            out[kind] = in_chat(m)
    return out


def save(con, uid: int, got: dict[str, bool], tg: int | None = None) -> None:
    with tx(con):
        if tg is not None and not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", uid, tg):
            return  # the account changed Telegram while the lookup was in flight
        for kind, member in got.items():
            _set(con, uid, kind, member)


# The app's own asks to come into these chats (web screens/join): never a wall, one small thing in the app's flow.
SWITCH = "join_ask"     # meta: 'a' a row in the page's flow, 'b' a sheet; no row (the default): nobody is asked (`admin join`)
NOTICE = "join_notice"  # meta 'on': the Forum's ask offers the phone's own notices too. Off until a notice about new posts exists: none does
OFFER = "join_offer"    # meta 'on': the post-signup offer (`admin join offer on`), independent of the two older looks
OFFER_CHATS = ("channel", "group")
ASKS = {"channel": 2, "group": 1, "forum": 1}  # how many times a person is asked, ever; a "no" ends it at once
AGAIN = 7 * DAY         # the channel's second ask: this long after one that got no "no"
SAID = ("go", "no", "push")  # opened Telegram, refused, took the phone's notices instead (the Forum's ask)
COUNTS = ("show", *SAID, "in")  # usage_days join.<kind>.<look>.<what>: totals a day, no person in them


def look_of(con) -> str | None:
    r = one(con, "SELECT value FROM meta WHERE key = ?", SWITCH)
    return r["value"] if r and r["value"] in ("a", "b") else None


def offer_on(con) -> bool:
    return bool(one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", OFFER))


def active(con, uid: int, now: int) -> bool:
    """Who the group is for: the app opened on 4 of the last 14 days, and in the last 30 days a Forum post of mine or an
    event I signed up for."""
    return one(con, "SELECT COUNT(*) FROM visits WHERE user_id = ? AND day > ?", uid, core.day_of(now) - 14)[0] >= 4 and bool(one(con, """SELECT 1
        WHERE EXISTS (SELECT 1 FROM fchan_posts WHERE user_id = ? AND created_at > ?)
        OR EXISTS (SELECT 1 FROM registrations WHERE user_id = ? AND created_at > ?)""", uid, now - 30 * DAY, uid, now - 30 * DAY))


def _asked_recently(had: dict, now: int) -> bool:
    return any(now - max(a["at"], a["offer_at"] or 0) < DAY for a in had.values())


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
    if _asked_recently(had, now):
        return {}

    def may(kind: str) -> bool:
        a = had.get(kind)
        return bool(r["known"] & _BIT[kind]) and not r[_COL[kind]] and (not a or
            a["offer_said"] != "no" and a["said"] != "no" and a["shown"] < ASKS[kind] and now - a["at"] >= AGAIN)
    ask = "channel" if may("channel") else "group" if may("group") and active(con, uid, now) else None
    out = {**({"ask": ask} if ask else {}), **({"forum": True} if may("forum") else {})}
    notice = out.get("forum") and one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", NOTICE)
    return {"look": look, **out, **({"notice": True} if notice else {})} if out else {}


def draw(con, uid: int, kind: str) -> bool:
    """Claim the daily place before drawing, including when another device has an old /api/me."""
    with tx(con):
        now = core.now()
        a = asks(con, uid, now)
        if not (a.get("ask") == kind or kind == "forum" and a.get("forum")):
            return False
        look = a["look"]
        con.execute("""INSERT INTO join_asks (user_id, kind, look, at) VALUES (?, ?, ?, ?)
            ON CONFLICT (user_id, kind) DO UPDATE SET shown = shown + 1, said = NULL, look = excluded.look, at = excluded.at""", (uid, kind, look, now))
        bump(con, f"join.{kind}.{look}.show")
    return True


def draw_offer(con, uid: int, eid: int) -> list[str]:
    """Claim both rows at once, only when a recent sign-up is confirmed. Only the ask itself is kept."""
    if not offer_on(con):
        return []
    with tx(con):
        if not offer_on(con):
            return []
        now = core.now()
        r = one(con, """SELECT c.* FROM app_chats c JOIN users u ON u.id = c.user_id
            WHERE c.user_id = ? AND u.tg_id > 0""", uid)
        if not r:
            return []
        had = {a["kind"]: a for a in rows(con, "SELECT * FROM join_asks WHERE user_id = ?", uid)}
        if _asked_recently(had, now) or any(a["offer_at"] is not None for a in had.values()):
            return []
        kinds = [k for k in OFFER_CHATS if r["known"] & _CONFIRMED[k] and not r[_COL[k]]
                 and (k not in had or not had[k]["joined"] and had[k]["said"] != "no")]
        if not kinds or not (seat := one(con, """SELECT r.id, r.created_at, (e.price AND NOT r.free) AS paid
            FROM registrations r JOIN events e ON e.id = r.event_id
            WHERE r.event_id = ? AND r.user_id = ? AND r.status = 'going' AND r.updated_at >= ?
            AND r.waitlisted_at IS NULL AND r.walk_in = 0 AND e.status = 'published' AND e.guest_list = 0""", eid, uid, now - 1800)):
            return []
        if seat["paid"]:
            receipt = one(con, """SELECT status, flags, reviewed_at FROM receipts WHERE registration_id = ?
                AND created_at >= ? ORDER BY id DESC LIMIT 1""", seat["id"], seat["created_at"])
            if not receipt or receipt["status"] != "accepted" or receipt_warnings(receipt):
                return []
        for k in kinds:
            con.execute("""INSERT INTO join_asks (user_id, kind, look, shown, at, offer_at) VALUES (?, ?, 'b', 0, 0, ?)
                ON CONFLICT (user_id, kind) DO UPDATE SET offer_at = excluded.offer_at""", (uid, k, now))
    return kinds


def _offer_shown(con, uid: int) -> None:
    drawn = con.execute("""UPDATE join_asks SET offer_shown = 1
        WHERE user_id = ? AND offer_at IS NOT NULL AND offer_shown = 0 RETURNING kind""", (uid,)).fetchall()
    if drawn:
        for a in drawn:
            bump(con, f"join.{a['kind']}.offer.show")
        bump(con, "join.offer.show")


def said(con, uid: int, kind: str, what: str, offer: bool = False) -> None:
    """An answer applies only to the kind of ask that drew it. Already drawn offers can still be answered after switch-off."""
    if what == "show" and not offer and kind in CHATS:  # web builds from before the draw acknowledgement
        draw(con, uid, kind)
        return
    with tx(con):
        if offer:
            if what == "show" or what == "no" or what == "go" and kind in OFFER_CHATS:
                _offer_shown(con, uid)
            if what == "no":
                if con.execute("UPDATE join_asks SET offer_said = 'no' WHERE user_id = ? AND offer_at IS NOT NULL AND offer_said IS NULL", (uid,)).rowcount:
                    bump(con, "join.offer.no")
            elif what == "go" and kind in OFFER_CHATS and con.execute(
                "UPDATE join_asks SET offer_said = 'go' WHERE user_id = ? AND kind = ? AND offer_at IS NOT NULL AND offer_said IS NOT 'go'", (uid, kind)
            ).rowcount:
                bump(con, f"join.{kind}.offer.go")
                bump(con, "join.offer.go")
            return
        if kind not in CHATS or what not in SAID:
            return
        if a := con.execute("""UPDATE join_asks SET said = ? WHERE user_id = ? AND kind = ? AND shown > 0 AND said IS NULL
            RETURNING look""", (what, uid, kind)).fetchone():
            bump(con, f"join.{kind}.{a['look']}.{what}")


def counts(con) -> str:
    """`admin join`: the switch and every count so far, by chat and look."""
    got = {k: n for k, n in con.execute("SELECT key, SUM(n) FROM usage_days WHERE key LIKE 'join.%' GROUP BY key")}
    lines = [f"switch: {look_of(con) or 'off'}; the phone's notices in the Forum's ask: {'on' if one(con, 'SELECT 1 FROM meta WHERE key = ? AND value = ?', NOTICE, 'on') else 'off'}"]
    lines += [f"{kind} {look}: " + ", ".join(f"{w} {got.get(f'join.{kind}.{look}.{w}', 0)}" for w in COUNTS) for kind in CHATS for look in "ab"]
    lines.append(f"post-signup offer ({'on' if offer_on(con) else 'off'}): " + ", ".join(
        f"{label} {got.get(f'join.offer.{key}', 0)}" for label, key in zip(("shown", "taps", "no", "joined"), ("show", "go", "no", "in"))))
    lines += [f"{kind} offer: " + ", ".join(f"{w} {got.get(f'join.{kind}.offer.{w}', 0)}" for w in ("show", "go", "in")) for kind in OFFER_CHATS]
    return "\n".join(lines)
