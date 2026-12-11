"""A club's main Telegram group found by itself: once a day each club with no main group linked gets the biggest of its
groups linked (chatsync). Its groups: those on its page where our bot sits, and those titled with its name that its
President or Vice owns (Telegram says so now: anyone can type a title and make them an admin, so that alone links nothing).
Anything in doubt about the biggest one is kept for the creator (admin chatsync auto); the next one is never linked in
its place. A link starts with a dry run: when it would take out more than a few people, it pauses and changes nobody.
A club that stopped its sync is left alone. No person is kept here."""
from __future__ import annotations

import json
import re

from . import chatsync
from .appchats import CHATS
from .core import chat_owners, now, one, rows
from .groupfind import _KBTU
from .search import names

DAY = 86400
# applicants, alumni, open chats (Russian stems as escapes): never read as the club's people without someone saying so
_OTHERS = re.compile(r"recruit|casting|applicant|alumni|\u043e\u0442\u0431\u043e\u0440|\u043d\u0430\u0431\u043e\u0440|\u043a\u0430\u0441\u0442\u0438\u043d\u0433"
                     r"|\u0430\u0431\u0438\u0442\u0443\u0440|\u043a\u0430\u043d\u0434\u0438\u0434\u0430\u0442|\u0432\u044b\u043f\u0443\u0441\u043a\u043d\u0438\u043a", re.I)


def state(con) -> dict:
    """The last look: {"at", "linked": [chat ids it linked so far], "trial": [those in their dry run], "ask": [for the creator]}."""
    r = one(con, "SELECT value FROM meta WHERE key = 'chat_auto'")
    return json.loads(r[0]) if r else {"at": 0, "linked": [], "trial": [], "ask": []}


def _orgs(con) -> set[int]:
    """The clubs with no main group linked, but those that stopped following one."""
    return {r[0] for r in rows(con, """SELECT id FROM orgs WHERE status = 'active' AND kind IN ('club', 'school', 'council')
        AND id NOT IN (SELECT org_id FROM chat_sync WHERE kind = 'main')
        AND id NOT IN (SELECT json_extract(data, '$.org') FROM audit_log WHERE action = 'chat_sync_unlink'
            AND json_extract(data, '$.kind') = 'main')""")}


def _titled(con, title: str) -> set[int]:
    """The orgs this title names by their longest name in it ("SITE Senate" is never SITE's), linked already or not."""
    best: dict[int, int] = {}
    for o in rows(con, "SELECT id, name, abbr, i18n FROM orgs WHERE status = 'active'"):
        for n in names(o, "name", "abbr"):
            if len(n) >= 3 and n.casefold() not in _KBTU and re.search(rf"(?<!\w){re.escape(n.casefold())}(?!\w)", title.casefold()):
                best[o["id"]] = max(best.get(o["id"], 0), len(n))
    return {o for o, n in best.items() if n == max(best.values())}


async def _group(con, call, bot_id: int, chat: int, orgs: set[int]) -> dict | None:
    """One group as a club's likely main one; None: not one. ConnectionError: Telegram couldn't be asked."""
    async def ask(method: str, **params):
        r = await call(method, {"chat_id": chat, **params})
        if r is None:
            raise ConnectionError
        if not r.get("ok") and r.get("error_code") not in (400, 403):  # Telegram's own trouble, not "no such chat"
            raise ConnectionError
        return r.get("result") if r.get("ok") else None
    cards = rows(con, "SELECT c.org_id, c.status, p.place FROM chats c LEFT JOIN chat_place p ON p.chat_id = c.id AND p.org_id = c.org_id "
                      "WHERE c.tg_chat_id = ? AND c.org_id IS NOT NULL", chat)
    owners = chat_owners(con, chat)
    if len(owners) > 1 or owners and owners != {c["org_id"] for c in cards}:
        return None  # several clubs', or an event's alone
    if owners and (not owners & orgs or any(c["place"] in ("dept", "other") for c in cards)):
        return None  # its club has a main group, or says this one is not it
    tg = await ask("getChat")
    if not tg or tg.get("type") not in ("group", "supergroup") or str(tg.get("username") or "").lower() in {n.lower() for n in CHATS.values()}:
        return None
    title = str(tg.get("title") or "")
    mine = owners or _titled(con, title) & orgs
    if not mine:
        return None
    why = "" if len(mine) == 1 else "several clubs' name"
    oid = min(mine)
    if not owners and not why:
        admins = await ask("getChatAdministrators") or []
        owner = next((x["user"]["id"] for x in admins if x.get("status") == "creator"), 0)
        why = "" if one(con, """SELECT 1 FROM org_members m JOIN users u ON u.id = m.user_id WHERE m.org_id = ? AND u.tg_id = ?
            AND m.role IN ('president', 'vice') AND u.banned_at IS NULL""", oid, owner) else "titled like it, but not its President's or Vice's own"
    if not why:
        if tg.get("username") or any(c["status"] != "org" for c in cards):
            why = "open to everyone"
        elif one(con, "SELECT 1 FROM events WHERE chat_id = ?", chat):
            why = "an event's chat"
        elif _OTHERS.search(title):
            why = "maybe applicants or alumni"
        elif ((await ask("getChatMember", user_id=bot_id)) or {}).get("status") != "administrator":
            why = "the bot is not an admin"
    n = await ask("getChatMemberCount")
    return {"org": oid, "chat": chat, "title": title[:128], "members": n if isinstance(n, int) else None,
            "why": why or ("" if isinstance(n, int) else "its size is unknown")}


def _keep(con, st: dict) -> None:
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('chat_auto', ?)", (json.dumps(st),))


def _tried(con, st: dict) -> None:
    """The dry runs that ended: applied when only a few would go, else paused for a person to look (Studio or the creator)."""
    for chat in list(st["trial"]):
        c = one(con, "SELECT sweep, paused, result FROM chat_sync WHERE chat_id = ?", chat)
        if c and c["sweep"] == "dry":
            continue
        st["trial"].remove(chat)
        _keep(con, st)
        if c and not c["paused"] and (m := re.fullmatch(r"dry run: .*remove (\d+)", c["result"] or "")):
            if int(m[1]) > chatsync.ODD:
                chatsync.pause(con, chat, f"linked by itself, but {m[1]} members are not in the group")
            else:
                chatsync.start(con, chat, True)


async def daily(con, call, bot_id: int, skip: int = 0) -> bool:
    """The day's look (skip: the forum's group); False: not due, or Telegram couldn't be asked (tried again later)."""
    if not chatsync.POLICY:
        return False
    was = state(con)
    if was["trial"]:
        _tried(con, was)
    if now() - was["at"] < DAY:
        return False
    orgs, found = _orgs(con), {}
    for (chat,) in rows(con, """SELECT tg_chat_id FROM chats WHERE kind = 'group' AND tg_chat_id IS NOT NULL
            UNION SELECT chat_id FROM group_reads WHERE bot = 1 UNION SELECT chat_id FROM chat_seen_free
            EXCEPT SELECT chat_id FROM chat_sync""") if orgs else []:
        if chat >= 0 or chat == skip:
            continue
        try:
            g = await _group(con, call, bot_id, chat, orgs)
        except ConnectionError:
            _keep(con, {**was, "at": now() - DAY + 3600})  # again in an hour
            return False
        if g:
            found.setdefault(g["org"], []).append(g)
    linked, doubt = [], []
    for oid, gs in found.items():
        gs.sort(key=lambda g: -(g["members"] or 10**9))  # one of unknown size may be the biggest
        top = gs[0]
        said = one(con, "SELECT c.tg_chat_id FROM chat_place p JOIN chats c ON c.id = p.chat_id AND c.org_id = p.org_id WHERE p.org_id = ? AND p.place = 'main'", oid)
        why = top["why"] or (len(gs) > 1 and gs[1]["members"] == top["members"] and "two of one size") \
            or (said and said[0] != top["chat"] and "the club says another is its main") or ""
        if not why:
            try:  # our look took a while: linked by someone meanwhile, theirs stands
                chatsync.link(con, one(con, "SELECT slug FROM orgs WHERE id = ?", oid)[0], top["chat"], "main")
            except chatsync.ApiError:
                continue
            chatsync.start(con, top["chat"], False)
            linked.append(top["chat"])
        else:
            doubt.append({**top, "why": why})
    _keep(con, {"at": now(), "linked": was["linked"] + linked, "trial": was["trial"] + linked, "ask": doubt})
    return True
