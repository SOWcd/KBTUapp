"""The birthday card: the day and month someone gave, the card people sign with a ready wish, and who may see it.

Behind one switch (meta `bday`, `admin bday on`; no row = off): off, every route but "forget" refuses and nothing is sent.
Three yeses, each its own and each off until given: the date (`bday`), my friends (`friends_at`), each chat (`bday_yes`).
The date given, or the friends' yes, allows no chat: the chats' query starts from bday_yes. Never a year, an age or the full
birth date (birthdays.py, a feature apart: its consent allows nothing here).

A small chat (up to BIG people) hears on the day; a big one on Monday, of the week's people who wrote there lately. The
greetings are sent by bday_send.py; here is who may be named, asked again inside the transaction that writes the sent
row (`claim`). That row comes before the message: a crash between them is silence, never a second greeting."""
from __future__ import annotations

import re
import secrets
import time

from ..db import tx
from . import chatlist, core, friends, seats  # as modules: the package's import cycle may have them half loaded here
from .core import ApiError, Viewer, one, rows

SWITCH, SKIP = "bday", "bday_skip"  # meta: the switch; the day a restored copy sends nothing (restore.settle)
CONSENT = "2026-12-26"  # the feature's own consent, asked with the date
WISHES = range(1, 6)    # the ready wishes: numbers here, their words in the app (web/src/lib/i18n/bday.ts w1...)
BIG, SMALL = 150, 120   # more people than BIG: a big chat; it is small again only under SMALL, or it would flicker
WAIT = 7                # a date counts this many days after it was set
YEAR_GAP = 300          # days: no second card for a person sooner than this after the last
QUIET = 330             # days without a new card for someone who took back a birthday that had one
WROTE = 60              # days: a big chat greets only who wrote there within them
LATE = 3                # days after the birthday the card still takes signatures
KEEP = 365              # days a card, its signatures and the greetings' rows are kept
NAMES = 50              # shortcut: names in one greeting; a week with more leaves the rest out, split the message then
RUN_LIST = 10           # chats asked of Telegram for "chats I run"
MORNING, NOON = 11 * 3600, 13 * 3600        # when greetings go (Almaty); later the day is skipped
EVENING, NIGHT = 20 * 3600, 22 * 3600       # when the person's own notice goes
DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

# who may have a card at all: a confirmed student, here and not leaving
_HERE = "u.banned_at IS NULL AND u.delete_at IS NULL AND u.tg_id > 0 AND s.manual = 0"


def on(con) -> bool:
    return bool(one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", SWITCH))


def switch(con, value: bool) -> None:
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')" if value else "DELETE FROM meta WHERE key = ?", (SWITCH,))


def need_on(con, v: Viewer) -> None:
    if not on(con):
        raise ApiError("not_found")
    core.need_student(v)


def today() -> int:
    return core.day_of(core.now())


def clock() -> int:
    """Seconds into the Almaty day."""
    return (core.now() + core.TZ) % 86400


def monday(day: int) -> bool:
    return (day + 3) % 7 == 0  # day 0 was a Thursday


def md_of(day: int) -> list[str]:
    """The dates whose birthday this day is: February 28 is February 29's too in a year without one."""
    t = time.gmtime(day * 86400)
    md = time.strftime("%m-%d", t)
    return [md, "02-29"] if md == "02-28" and time.gmtime((day + 1) * 86400).tm_mon == 3 else [md]


def skipped(con, day: int) -> bool:
    return bool(one(con, "SELECT 1 FROM meta WHERE key = ? AND value = ?", SKIP, str(day)))


def restored(con) -> None:
    """A copy put back may have lost today's sent rows: nothing about birthdays is sent until tomorrow (restore.settle).
    And the switch is off: it may have been turned off since the copy; a person turns it on again."""
    switch(con, False)
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (SKIP, str(today())))


def minor(con, uid: int) -> bool:
    """The full birth date they gave elsewhere says under 18: no chats for them. Not known: they may choose."""
    from .penpal import _adult_born
    r = one(con, "SELECT birth_date FROM users WHERE id = ?", uid)
    return bool(r and r[0] and r[0] > _adult_born())


# ---- the person's own side ----

def _date(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}-[0-9]{2}", value):
        raise ApiError("bad_input", "date")
    m, d = int(value[:2]), int(value[3:])
    if not 1 <= m <= 12 or not 1 <= d <= DAYS[m - 1]:
        raise ApiError("bad_input", "date")
    return value


def offered(con, uid: int) -> bool:
    """The app may offer the card: no date yet and no final no."""
    return not one(con, "SELECT 1 FROM bday WHERE user_id = ?", uid) and not one(con, "SELECT 1 FROM bday_quiet WHERE user_id = ? AND no = 1", uid)


def summary(con, v: Viewer) -> dict | None:
    """/api/me's part: may the card be offered, is mine open today."""
    if not v.student or not on(con):
        return None
    return {"offer": offered(con, v.id), "today": bool(one(con, "SELECT 1 FROM bday_cards WHERE user_id = ? AND day = ?", v.id, today()))}


def mine(con, v: Viewer) -> dict:
    need_on(con, v)
    b = one(con, "SELECT * FROM bday WHERE user_id = ?", v.id)
    q = one(con, "SELECT until FROM bday_quiet WHERE user_id = ?", v.id)
    out = {"date": b["md"] if b else None, "friends": bool(b and b["friends_at"]), "offer": offered(con, v.id),
           "later": bool(q and q["until"] > today()), "chats": [], "card": None, "signed": signed(con, v.id)}
    if not b:
        return out
    if k := one(con, "SELECT day FROM bday_cards WHERE user_id = ? AND day > ? ORDER BY day DESC LIMIT 1", v.id, today() - YEAR_GAP):
        out["later"] = out["later"] or b["md"] not in md_of(k["day"])  # the date changed after its card: the new one waits a year
    if not minor(con, v.id):
        # the greeting chats the bot has seen me in, and those I said yes to
        for c in rows(con, """SELECT c.*, y.big AS yes FROM bday_chats c LEFT JOIN bday_yes y ON y.chat_id = c.chat_id AND y.user_id = ?1
                WHERE c.on_at IS NOT NULL AND (y.user_id IS NOT NULL
                  OR EXISTS (SELECT 1 FROM chat_seen x JOIN users u ON u.tg_id = x.tg_id WHERE u.id = ?1 AND x.chat_id = c.chat_id)
                  OR EXISTS (SELECT 1 FROM chat_seen_free x JOIN users u ON u.tg_id = x.tg_id WHERE u.id = ?1 AND x.chat_id = c.chat_id))
                ORDER BY c.title""", v.id):
            if _owned(con, c):  # grew: my yes was for the other size, it is asked again
                out["chats"].append({"id": c["chat_id"], "title": c["title"], "big": bool(c["big"]), "yes": c["yes"] == c["big"],
                                     "grew": c["yes"] is not None and c["yes"] != c["big"]})
    if card := one(con, "SELECT * FROM bday_cards WHERE user_id = ? AND day <= ? ORDER BY day DESC LIMIT 1", v.id, today()):
        out["card"] = {"day": card["day"], "today": card["day"] == today(), "signs": signs(con, card)}
    return out


def signs(con, card) -> list[dict]:
    """The signatures its owner sees: nobody blocked, banned or gone."""
    return [{"name": core.short_name(p), "photo": core.avatar_of(p), "id": p["id"], "wish": p["wish"]} for p in rows(con, f"""
        SELECT {core.PERSON_COLS}, g.wish FROM bday_signs g JOIN users u ON u.id = g.user_id JOIN students s ON s.user_id = u.id
        WHERE g.card_id = ? AND {_HERE} ORDER BY g.at, g.user_id""", card["id"]) if not friends.blocked(con, card["user_id"], p["id"])]


def signed(con, uid: int) -> list[dict]:
    """My own signatures, while the cards are kept: mine to take off, whoever the card's owner is to me now."""
    return [{"card": p["card"], "name": core.short_name(p), "photo": core.avatar_of(p), "id": p["id"], "wish": p["wish"]} for p in rows(con, f"""
        SELECT {core.PERSON_COLS}, g.wish, c.id AS card FROM bday_signs g JOIN bday_cards c ON c.id = g.card_id JOIN users u ON u.id = c.user_id
        JOIN students s ON s.user_id = u.id WHERE g.user_id = ? ORDER BY g.at DESC, c.id LIMIT 100""", uid)]


def save(con, v: Viewer, md: object, consent: object) -> dict:
    """The date, under the feature's own consent. A changed one waits WAIT days as a new one does."""
    md = _date(md)
    if consent is not True:
        raise ApiError("bad_input", "consent")
    with tx(con):
        need_on(con, v)
        core.need_current_student(con, v)
        core.rate_attempt(con, v.id, "bday_date", 10)
        b = one(con, "SELECT * FROM bday WHERE user_id = ?", v.id)
        if b and b["md"] != md:
            _taken_back(con, _date_id(v.id, b["at"]))  # a restored copy never greets on the old date
            _uncard(con, v.id, today() + 1)  # the week's greeting named the old day: that name goes, and no second one follows
        if not b or b["md"] != md:
            con.execute("""INSERT INTO bday (user_id, md, consent, at, set_day) VALUES (?, ?, ?, ?, ?) ON CONFLICT (user_id) DO UPDATE SET
                md = excluded.md, consent = excluded.consent, at = excluded.at, set_day = excluded.set_day""", (v.id, md, CONSENT, core.now(), today()))
        con.execute("UPDATE bday_quiet SET no = 0 WHERE user_id = ?", (v.id,))
    return mine(con, v)


def refuse(con, v: Viewer) -> None:
    """"No" to the offer: final, it is never offered again (Profile still has the page)."""
    with tx(con):
        need_on(con, v)
        core.need_current_student(con, v)
        if not one(con, "SELECT 1 FROM bday_quiet WHERE user_id = ? AND no = 1", v.id):
            _taken_back(con, _no_id(v.id))
        con.execute("INSERT INTO bday_quiet (user_id, no) VALUES (?, 1) ON CONFLICT (user_id) DO UPDATE SET no = 1", (v.id,))


def set_friends(con, v: Viewer, yes: object) -> dict:
    if not isinstance(yes, bool):
        raise ApiError("bad_input")
    with tx(con):
        need_on(con, v)
        b = one(con, "SELECT * FROM bday WHERE user_id = ?", v.id)
        if not b:
            raise ApiError("conflict", "date")
        if yes != bool(b["friends_at"]):
            if yes:
                core.rate_attempt(con, v.id, "bday_friends", 20)  # each "off" after it writes the journal; "off" itself is free
            else:
                _taken_back(con, _friends_id(v.id, b["friends_at"]))
            con.execute("UPDATE bday SET friends_at = ? WHERE user_id = ?", (core.now() if yes else None, v.id))
    return mine(con, v)


def chat_of(con, v: Viewer, chat: int) -> int:
    """My Telegram id, to ask Telegram whether I am in a chat that greets; else not found."""
    need_on(con, v)
    c = one(con, "SELECT * FROM bday_chats WHERE chat_id = ? AND on_at IS NOT NULL", chat)
    if not c or not _owned(con, c):
        raise ApiError("not_found")
    if minor(con, v.id):
        raise ApiError("forbidden")
    if not one(con, "SELECT 1 FROM bday WHERE user_id = ?", v.id):
        raise ApiError("conflict", "date")
    return one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)[0]


def set_chat(con, v: Viewer, chat: int, yes: bool, big: object = None) -> dict:
    """A chat may greet me, or may not any more. big: the size the person was shown (its kind of greeting depends on it).
    One small and one big at most: a new yes takes the other's place."""
    with tx(con):
        need_on(con, v)
        if yes:
            chat_of(con, v, chat)
            c = one(con, "SELECT big FROM bday_chats WHERE chat_id = ?", chat)
            if big is not bool(c["big"]):
                raise ApiError("conflict", "changed")
            for (old,) in rows(con, "SELECT chat_id FROM bday_yes WHERE user_id = ? AND (big = ? OR chat_id = ?)", v.id, c["big"], chat):
                if old != chat:
                    _unyes(con, v.id, old)
            # `at` stays the first yes's: the journal names it when it is taken back, and a copy may hold only that one
            con.execute("""INSERT INTO bday_yes (user_id, chat_id, big, at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id, chat_id) DO UPDATE SET big = excluded.big""", (v.id, chat, c["big"], core.now()))
        else:
            _unyes(con, v.id, chat)
    return mine(con, v)


def _unyes(con, uid: int, chat: int) -> None:
    y = one(con, "SELECT at FROM bday_yes WHERE user_id = ? AND chat_id = ?", uid, chat)
    if not y:
        return
    _taken_back(con, _chat_id(uid, chat, y["at"]))
    con.execute("DELETE FROM bday_yes WHERE user_id = ? AND chat_id = ?", (uid, chat))
    _unname(con, "p.chat_id = ? AND c.user_id = ?", chat, uid)


def _unname(con, where: str, *args) -> None:
    """Names out of greetings already sent: bday_send edits each message, or deletes the one with nobody left."""
    for p, c in rows(con, f"""SELECT n.post_id, n.card_id FROM bday_named n JOIN bday_posts p ON p.id = n.post_id
            JOIN bday_cards c ON c.id = n.card_id WHERE {where}""", *args):
        con.execute("DELETE FROM bday_named WHERE post_id = ? AND card_id = ?", (p, c))
        con.execute("UPDATE bday_posts SET redo = 1 WHERE id = ?", (p,))


def _uncard(con, uid: int, since: int = 0) -> None:
    """My cards from that day on, gone; one of the last YEAR_GAP days keeps a new one away for QUIET days."""
    cards = rows(con, "SELECT id, day FROM bday_cards WHERE user_id = ? AND day >= ?", uid, since)
    if any(c["day"] > today() - YEAR_GAP for c in cards):
        con.execute("INSERT INTO bday_quiet (user_id, until) VALUES (?, ?) ON CONFLICT (user_id) DO UPDATE SET until = excluded.until", (uid, today() + QUIET))
    _unname(con, "c.user_id = ? AND c.day >= ?", uid, since)
    con.execute("DELETE FROM bday_cards WHERE user_id = ? AND day >= ?", (uid, since))
    con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'bday_card' AND sent_at IS NULL", (uid,))


def forget(con, uid: int) -> None:
    """The date, every yes, the card and my name in greetings already sent. Signatures I put on others' cards stay theirs
    until I take them off. Works with the switch off."""
    with tx(con):
        b = one(con, "SELECT at FROM bday WHERE user_id = ?", uid)
        if b:
            _taken_back(con, _date_id(uid, b["at"]))
        _erase(con, uid)


def _erase(con, uid: int) -> None:
    _uncard(con, uid)
    con.execute("DELETE FROM bday_yes WHERE user_id = ?", (uid,))
    con.execute("DELETE FROM bday WHERE user_id = ?", (uid,))


def gone(con, uid: int) -> None:
    """The account is being deleted (account/deletion.py, whose own journal line covers this)."""
    _erase(con, uid)
    con.execute("DELETE FROM bday_quiet WHERE user_id = ?", (uid,))


# ---- what was taken back stays so in a restored copy (account/journal.py) ----

def _date_id(uid: int, at: int) -> str:
    return f"bday:{uid}:{at}"


def _friends_id(uid: int, at: int) -> str:
    return f"bdayfriends:{uid}:{at}"


def _chat_id(uid: int, chat: int, at: int) -> str:
    return f"bdaychat:{uid}:{chat}:{at}"


def _no_id(uid: int) -> str:
    return f"bdayno:{uid}"


def _sign_id(card: int, uid: int, at: int) -> str:
    return f"bdaysign:{card}:{uid}:{at}"


def _pause_id(chat: int, at: int) -> str:
    return f"bdaypause:{chat}:{at}"


def _taken_back(con, name: str) -> None:
    from .account.journal import gone_log
    gone_log(con, [name])


def replay(con, erased) -> None:
    """erased(name): the journal has it (account/replay.py)."""
    for b in rows(con, "SELECT user_id, at, friends_at FROM bday"):
        if erased(_date_id(b["user_id"], b["at"])):
            _erase(con, b["user_id"])
        elif b["friends_at"] and erased(_friends_id(b["user_id"], b["friends_at"])):
            con.execute("UPDATE bday SET friends_at = NULL WHERE user_id = ?", (b["user_id"],))
    for y in rows(con, "SELECT user_id, chat_id, at FROM bday_yes"):
        if erased(_chat_id(*y)):
            con.execute("DELETE FROM bday_yes WHERE user_id = ? AND chat_id = ?", (y["user_id"], y["chat_id"]))
            _unname(con, "p.chat_id = ? AND c.user_id = ?", y["chat_id"], y["user_id"])
    for g in rows(con, "SELECT card_id, user_id, at FROM bday_signs"):
        if erased(_sign_id(*g)):
            con.execute("DELETE FROM bday_signs WHERE card_id = ? AND user_id = ?", (g["card_id"], g["user_id"]))
    for (uid,) in rows(con, "SELECT id FROM users WHERE id NOT IN (SELECT user_id FROM bday) AND id NOT IN (SELECT user_id FROM bday_quiet WHERE no = 1)"):
        if erased(_no_id(uid)):
            con.execute("INSERT INTO bday_quiet (user_id, no) VALUES (?, 1) ON CONFLICT (user_id) DO UPDATE SET no = 1", (uid,))
    for c in rows(con, "SELECT chat_id, on_at FROM bday_chats WHERE on_at IS NOT NULL"):
        if erased(_pause_id(*c)):
            con.execute("UPDATE bday_chats SET on_at = NULL WHERE chat_id = ?", (c["chat_id"],))


# ---- cards and signatures ----

def _card(con, uid: int, day: int) -> int | None:
    """The person's card for that birthday, made at its first need; None: not due (inside the caller's transaction)."""
    if c := one(con, "SELECT id FROM bday_cards WHERE user_id = ? AND day = ?", uid, day):
        return c["id"]
    b = one(con, f"""SELECT b.md, b.set_day FROM bday b JOIN users u ON u.id = b.user_id JOIN students s ON s.user_id = u.id
        WHERE b.user_id = ? AND {_HERE}""", uid)
    if not b or b["md"] not in md_of(day) or day - b["set_day"] < WAIT \
            or one(con, "SELECT 1 FROM bday_cards WHERE user_id = ? AND day > ?", uid, day - YEAR_GAP) \
            or one(con, "SELECT 1 FROM bday_quiet WHERE user_id = ? AND until > ?", uid, day):
        return None
    return con.execute("INSERT INTO bday_cards (user_id, day) VALUES (?, ?)", (uid, day)).lastrowid


def open_today(con) -> None:
    """Today's cards: for the people themselves and for the friends they allowed. Once a day, any hour."""
    day = today()
    if one(con, "SELECT 1 FROM meta WHERE key = 'bday_cards' AND value = ?", str(day)):
        return
    with tx(con):
        if on(con) and core._once(con, "bday_cards", str(day)):
            mds = md_of(day)
            for (uid,) in rows(con, f"SELECT user_id FROM bday WHERE md IN ({', '.join('?' * len(mds))})", *mds):
                _card(con, uid, day)


def _shown(con, v: Viewer, c) -> dict | None:
    """A card as another person sees it: whose, my own signature, the day only on that day (a Monday greeting says no more
    than "this week"). Never how many signed or who."""
    p = one(con, core.PERSON + f" WHERE u.id = ? AND {_HERE}", c["user_id"])
    if not p or c["user_id"] != v.id and friends.blocked(con, v.id, c["user_id"]):
        return None
    s = one(con, "SELECT wish FROM bday_signs WHERE card_id = ? AND user_id = ?", c["id"], v.id)
    return {"id": c["id"], "userId": p["id"], "name": core.short_name(p), "photo": core.avatar_of(p), "day": c["day"] if c["user_id"] == v.id or c["day"] == today() else None, "me": c["user_id"] == v.id,
            "wish": s["wish"] if s else None}


def by_key(con, v: Viewer, key: str) -> list[dict]:
    """The cards behind a greeting's button; an unknown key or an old greeting: not found."""
    need_on(con, v)
    found = rows(con, """SELECT c.* FROM bday_posts p JOIN bday_named n ON n.post_id = p.id JOIN bday_cards c ON c.id = n.card_id
        WHERE p.key = ? AND c.day >= ? ORDER BY c.day, c.id""", key, today() - LATE)
    out = [x for c in found if (x := _shown(con, v, c))]
    if not out:
        raise ApiError("not_found")
    return out


def of_friend(con, v: Viewer, uid: int) -> dict | None:
    """A friend's card on its day, for the friends they allowed."""
    if uid == v.id or not v.student or not on(con) or friends.friendship(con, v.id, uid) != "friends":
        return None
    c = one(con, """SELECT c.* FROM bday_cards c JOIN bday b ON b.user_id = c.user_id WHERE c.user_id = ? AND c.day = ? AND b.friends_at IS NOT NULL""",
            uid, today())
    return _shown(con, v, c) if c else None


def sign(con, v: Viewer, card: object, wish: object, key: object = None) -> dict:
    """My name and a ready wish on a card I can see (by a greeting's key, or as a friend); wish None takes mine off."""
    if type(card) is not int or wish is not None and (type(wish) is not int or wish not in WISHES) or key is not None and not isinstance(key, str):
        raise ApiError("bad_input")
    with tx(con):
        if wish is None:  # mine to take back always, whatever I can still see, with the switch off too
            if g := one(con, "SELECT card_id, user_id, at FROM bday_signs WHERE card_id = ? AND user_id = ?", card, v.id):
                _taken_back(con, _sign_id(*g))
                con.execute("DELETE FROM bday_signs WHERE card_id = ? AND user_id = ?", (card, v.id))
            return {"wish": None, "offer": False}
        need_on(con, v)
        core.need_current_student(con, v)
        core.rate_attempt(con, v.id, "bday_sign", 60)
        if key is None:
            c = one(con, "SELECT user_id FROM bday_cards WHERE id = ?", card)
            seen = [x] if c and (x := of_friend(con, v, c["user_id"])) else []
        else:
            seen = by_key(con, v, key)
        if not any(x["id"] == card and not x["me"] for x in seen):
            raise ApiError("not_found")
        con.execute("""INSERT INTO bday_signs (card_id, user_id, wish, at) VALUES (?, ?, ?, ?)
            ON CONFLICT (card_id, user_id) DO UPDATE SET wish = excluded.wish""", (card, v.id, wish, core.now()))
        return {"wish": wish, "offer": offered(con, v.id)}


# ---- the chats ----

def _owned(con, c) -> bool:
    """The chat is still whose it was when switched on: that club's, or nobody's."""
    owners = core.chat_owners(con, c["chat_id"])
    if c["org_id"] is None:
        return not owners
    return c["org_id"] in owners and bool(one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'active'", c["org_id"]))


def org_target(con, v: Viewer, oid: int, cid: int) -> int:
    """A club's group for its switch (President, Vice): its Telegram id."""
    need_on(con, v)
    c = chatlist._org_chat(con, v, oid, cid)
    if c["kind"] != "group" or not c["tg_chat_id"]:
        raise ApiError("conflict", "rights")
    return c["tg_chat_id"]


def org_state(con, v: Viewer, oid: int) -> list[int]:
    """Which of the club's chats (their ids in Studio's list) greet."""
    need_on(con, v)
    chatlist.may_chats(con, v, oid)
    return [r[0] for r in rows(con, """SELECT c.id FROM chats c JOIN bday_chats b ON b.chat_id = c.tg_chat_id
        WHERE c.org_id = ?1 AND b.org_id = ?1 AND b.on_at IS NOT NULL""", oid)]


def run_list(con, v: Viewer) -> tuple[int, list[int]]:
    """Chats no club holds the bot saw me in lately: Telegram says next which of them I run."""
    need_on(con, v)
    tg = one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)[0]
    ids = [r[0] for r in rows(con, """SELECT chat_id FROM (SELECT chat_id, 0 AS n, 0 AS t FROM bday_chats WHERE by_user = ? AND org_id IS NULL
        UNION ALL SELECT chat_id, 1, seen_at FROM chat_seen_free WHERE tg_id = ? AND chat_id < 0) GROUP BY chat_id ORDER BY MIN(n), MAX(t) DESC LIMIT ?""",
        v.id, tg, RUN_LIST)]
    return tg, [c for c in ids if not core.chat_owners(con, c)]


def run_state(con, chats: dict[int, str]) -> list[dict]:
    return [{"id": c, "title": title, "on": bool(one(con, "SELECT 1 FROM bday_chats WHERE chat_id = ? AND on_at IS NOT NULL", c))}
            for c, title in chats.items()]


def started_by(con, uid: int, chat: int) -> bool:
    """Who switched a chat on may always pause it, an admin there or not any more."""
    return bool(one(con, "SELECT 1 FROM bday_chats WHERE chat_id = ? AND by_user = ? AND org_id IS NULL", chat, uid))


def put_chat(con, v: Viewer, chat: int, title: str, members: int, org: int | None) -> None:
    """Greetings on in a chat (its caller has asked Telegram: our bot and this person run it, or it is their club's)."""
    with tx(con):
        need_on(con, v)
        core.need_current_student(con, v)
        c = {"chat_id": chat, "org_id": org}
        if org is not None:
            chatlist.may_chats(con, v, org)
        if not _owned(con, c):
            raise ApiError("conflict", "taken")
        old = one(con, "SELECT * FROM bday_chats WHERE chat_id = ?", chat)
        lang = one(con, "SELECT lang FROM users WHERE id = ?", v.id)["lang"]
        con.execute("""INSERT INTO bday_chats (chat_id, title, lang, on_at, big, org_id, by_user) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (chat_id) DO UPDATE SET title = excluded.title, lang = excluded.lang, on_at = excluded.on_at, big = excluded.big,
              org_id = excluded.org_id, by_user = excluded.by_user""",
                    (chat, title[:120], lang if lang in ("ru", "kk", "en") else "ru", old["on_at"] if old and old["on_at"] else core.now(),
                     _size(old["big"] if old else 0, members), org, v.id))
        core.log_action(con, v.id, "bday_chat_on", f"chat:{chat}")


def pause(con, v: Viewer, chat: int) -> None:
    with tx(con):
        c = one(con, "SELECT on_at FROM bday_chats WHERE chat_id = ? AND on_at IS NOT NULL", chat)
        if c:
            _taken_back(con, _pause_id(chat, c["on_at"]))
            con.execute("UPDATE bday_chats SET on_at = NULL WHERE chat_id = ?", (chat,))
            core.log_action(con, v.id, "bday_chat_off", f"chat:{chat}")


def disown(con) -> None:
    """A greeting chat that changed hands is off: whoever runs it now switches it on themselves."""
    for c in rows(con, "SELECT * FROM bday_chats WHERE on_at IS NOT NULL"):
        if not _owned(con, c):
            con.execute("UPDATE bday_chats SET on_at = NULL WHERE chat_id = ?", (c["chat_id"],))


def _size(big: int, members: int) -> int:
    return int(members >= SMALL) if big else int(members > BIG)


def wrote(con, chat: int, tg: int) -> None:
    """A person wrote in a chat they allowed: the day only (bot_groups._seen)."""
    y = one(con, "SELECT y.user_id, y.wrote FROM bday_yes y JOIN users u ON u.id = y.user_id WHERE u.tg_id = ? AND y.chat_id = ?", tg, chat)
    if y and y["wrote"] != (day := today()):
        con.execute("UPDATE bday_yes SET wrote = ? WHERE user_id = ? AND chat_id = ?", (day, y["user_id"], chat))


def moved(con, old: int, new: int) -> None:
    """A group became a supergroup: everything under its new id, the greetings' rows too (no second one that day)."""
    for t in ("bday_chats", "bday_yes", "bday_posts"):
        con.execute(f"UPDATE OR IGNORE {t} SET chat_id = ? WHERE chat_id = ?", (new, old))
    con.execute("UPDATE bday_posts SET message_id = NULL WHERE chat_id = ?", (new,))  # the old group's message numbers mean others now


# ---- what goes to a chat ----

def _days(big: bool, day: int) -> list[int]:
    return ([*range(day, day + 7)] if monday(day) else []) if big else [day]


def _greeted(con, c, day: int) -> list:
    """(user_id, tg_id, day of the birthday) this chat may name today, by the rules our own data can tell. Starts from
    the person's yes to this very chat, for its size now."""
    out = []
    for d in _days(bool(c["big"]), day):
        mds = md_of(d)
        for r in rows(con, f"""SELECT b.user_id, u.tg_id FROM bday_yes y JOIN bday b ON b.user_id = y.user_id
                JOIN users u ON u.id = b.user_id JOIN students s ON s.user_id = u.id
                WHERE y.chat_id = ? AND y.big = ? AND b.md IN ({', '.join('?' * len(mds))}) AND ? - b.set_day >= {WAIT} AND {_HERE}
                  AND (y.big = 0 OR y.wrote >= ?)
                  AND NOT EXISTS (SELECT 1 FROM bday_named n JOIN bday_posts p ON p.id = n.post_id JOIN bday_cards k ON k.id = n.card_id
                    WHERE p.chat_id = y.chat_id AND k.user_id = b.user_id AND k.day = ?)
                ORDER BY b.user_id""", c["chat_id"], c["big"], *mds, d, day - WROTE, d):
            if not minor(con, r["user_id"]):
                out.append((r["user_id"], r["tg_id"], d))
    return out


def _open(con, chat: int | None = None) -> list:
    """The chats that may still be greeted today; none outside the morning, with the switch off or on a skipped day."""
    day = today()
    if not on(con) or not MORNING <= clock() < NOON or skipped(con, day):
        return []
    return [c for c in rows(con, """SELECT * FROM bday_chats c WHERE on_at IS NOT NULL AND (?1 IS NULL OR chat_id = ?1)
            AND NOT EXISTS (SELECT 1 FROM bday_posts p WHERE p.chat_id = c.chat_id AND p.day = ?2)""", chat, day) if _owned(con, c)]


def due(con) -> list[tuple[int, list[int]]]:
    """(chat, the Telegram ids to ask about) to greet now. Either size counts: Telegram says the size next (resize)."""
    out = []
    for c in _open(con):
        ask = {r[1] for big in (0, 1) for r in _greeted(con, {"chat_id": c["chat_id"], "big": big}, today())}
        if ask:
            out.append((c["chat_id"], sorted(ask)))
    return out


def claim(con, chat: int, members: int, inside: set[int]) -> dict | None:
    """The last check and the sent row, in one transaction: the switch, the hour, the chat, its owner and size, each
    person's yes, date and account, and that Telegram has just said they are in the chat (`inside`). What to send, or None."""
    with tx(con):
        c = next(iter(_open(con, chat)), None)
        if not c:
            return None
        big = _size(c["big"], members)
        con.execute("UPDATE bday_chats SET big = ? WHERE chat_id = ?", (big, chat))
        day = today()
        found = [(uid, d) for uid, tg, d in _greeted(con, {"chat_id": chat, "big": big}, day) if tg in inside][:NAMES]
        cards = [k for uid, d in found if (k := _card(con, uid, d))]
        if not cards:
            return None
        key = secrets.token_urlsafe(12)
        post = con.execute("INSERT INTO bday_posts (chat_id, day, big, lang, key) VALUES (?, ?, ?, ?, ?)", (chat, day, big, c["lang"], key)).lastrowid
        con.executemany("INSERT INTO bday_named (post_id, card_id) VALUES (?, ?)", [(post, k) for k in cards])
        return post_of(con, post)


def post_of(con, post: int) -> dict:
    p = one(con, "SELECT * FROM bday_posts WHERE id = ?", post)
    # confirmed names only: without a student row short_name falls back to the person's own Telegram words
    names = [core.short_name(r) for r in rows(con, core.PERSON + f""" JOIN bday_cards c ON c.user_id = u.id JOIN bday_named n ON n.card_id = c.id
        WHERE n.post_id = ? AND {_HERE} ORDER BY c.day, c.id""", post)]
    return {"id": post, "chat": p["chat_id"], "big": bool(p["big"]), "lang": p["lang"], "key": p["key"], "message": p["message_id"], "names": names}


def sent(con, post: int, message: int) -> None:
    con.execute("UPDATE bday_posts SET message_id = ? WHERE id = ?", (message, post))


def refused(con, post: int) -> None:
    """Telegram turned the send away ("too fast"): nothing went out, so the chat is due again and everything is checked anew."""
    con.execute("DELETE FROM bday_posts WHERE id = ?", (post,))


def redo(con) -> list[dict]:
    """Greetings a name left since: to edit. The switch does not matter here, a "no" is kept in any case."""
    return [post_of(con, r[0]) for r in rows(con, "SELECT id FROM bday_posts WHERE redo = 1 AND message_id IS NOT NULL LIMIT 20")]


def redone(con, post: dict) -> None:
    """Its message now says these names; one more left meanwhile keeps it on the list."""
    with tx(con):
        if post_of(con, post["id"])["names"] == post["names"]:
            con.execute("UPDATE bday_posts SET redo = 0 WHERE id = ?", (post["id"],))


# ---- the person's evening notice ----

def evening(con) -> None:
    """One bot message to whoever's card was signed today; an unsigned card says nothing."""
    day = today()
    if not EVENING <= clock() < NIGHT or not on(con) or skipped(con, day):
        return
    for c in rows(con, "SELECT * FROM bday_cards WHERE day = ? AND told = 0 AND EXISTS (SELECT 1 FROM bday_signs WHERE card_id = bday_cards.id)", day):
        with tx(con):
            if signs(con, c) and con.execute("UPDATE bday_cards SET told = 1 WHERE id = ? AND told = 0", (c["id"],)).rowcount:
                seats.notify(con, c["user_id"], "bday_card", f"bc:{day}")


def render(con, m):
    """Checked again at the send: still today, still on, still signed by someone I haven't blocked."""
    from .. import texts
    day = int(m["ref"].split(":")[1])
    c = one(con, "SELECT * FROM bday_cards WHERE user_id = ? AND day = ?", m["user_id"], day)
    if day != today() or not on(con) or skipped(con, day) or not c or not signs(con, c):
        return None
    return (*texts.bot_message(m["lang"], "bday_card"), "bday")


def sweep(con) -> None:
    """Nightly (daily.stats_day): a year after the birthday the card, its signatures and the greetings' rows go."""
    day = today()
    with tx(con):
        con.execute("DELETE FROM bday_cards WHERE day < ?", (day - KEEP,))
        con.execute("DELETE FROM bday_posts WHERE day < ?", (day - KEEP,))
        con.execute("DELETE FROM bday_quiet WHERE no = 0 AND until <= ?", (day,))
