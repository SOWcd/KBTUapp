"""A club's members mirrored from its Telegram chats (CHAT_SYNC=1).

A leader links the club's main group (Studio -> Chats, chattree.follow), the creator any chat (admin chatsync), chatauto.py the biggest one: a club's main chat is its membership, a department's chat that
department. The bot is an admin there (no rights needed) and hears chat_member updates: someone in the chat who is a
verified student (Microsoft, students.manual = 0) on the policy in force joins the club as a Member, or the department
if already in the club; leaving or kicked takes them out the way a manual removal does (teams._remove; set_dept), audited
with actor None and {"sync": chat}. Only a plain Member is ever taken out: leaders stay. A person taken out by hand (or who left in
the app, or banned) is not added back until they join the chat again after that; still in the chat, the club's Vice+ see
them in Team and may add them back (in_group, add_back). A sweep (getChatMember for each candidate, paced by the bot)
finds what updates missed; its findings wait in chat_sync_todo and go at its end, unless more than half would leave: then
the link pauses and nothing is removed. Any doubt (the bot not an admin, a Telegram error) pauses the link: no removals at
all until the creator runs it again. Nothing about people without an account, no update or message is stored."""
from __future__ import annotations

import json
import logging

from ..db import tx
from . import core
from .core import ApiError, Viewer, log_action, one, rows

log = logging.getLogger("kbtu.chatsync")

POLICY = ""   # the privacy policy in force with CHAT_SYNC on (app.create, admin); empty: all of this is off
STEP = 40     # people a sweep checks per step; the bot paces the calls (bot.SYNC_GAP)
ODD = 3       # a sweep may remove this many whatever the club's size; more than half of it pauses instead
GONE = ("user not found", "participant_id_invalid", "user_id_invalid")  # Telegram can't tell about this one (a deleted account, or one the bot never met)
SKIP = "skip"  # _look's answer then: nothing is known, so nothing changes for them (never read as "left")


def in_chat(m: dict) -> bool:
    """A ChatMember is in the chat: restricted ones too while is_member."""
    st = m.get("status")
    return st in ("creator", "administrator", "member") or st == "restricted" and bool(m.get("is_member"))


def _consents() -> tuple[str, str, str, str]:
    """The policy in force, and the one before it: that one already named the sync, so a member who hasn't accepted
    the rewrite yet stays synced (accepting queues a look anyway: check_later)."""
    from .account import CONSENT_VOL, PREVIOUS
    return POLICY, POLICY + CONSENT_VOL, PREVIOUS, PREVIOUS + CONSENT_VOL


# who the sync may act on: a verified student (not typed in by hand, not staff), not banned or leaving, on the policy in force
# (2**52 and up: no Telegram behind it, logic/apple.py SYNTH; Telegram refuses such an ID, and any refusal pauses the link)
OK = f"""u.tg_id > 0 AND u.tg_id < {2**52} AND u.banned_at IS NULL AND u.delete_at IS NULL AND s.manual = 0 AND NOT {core.staff_sql()}
    AND (s.consent_version IN (?, ?, ?, ?) OR u.policy_version = ?)"""


def _student(con, tg_id: int) -> int | None:
    r = one(con, f"SELECT u.id FROM users u JOIN students s ON s.user_id = u.id WHERE u.tg_id = ? AND {OK}", tg_id, *_consents(), POLICY)
    return r[0] if r else None


def _eligible(con, uid: int) -> bool:
    """Still someone the sync may act on, checked inside the transaction that acts (deleted, banned, consent taken back
    while a lookup was in flight: nothing)."""
    return bool(one(con, f"SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = ? AND {OK}", uid, *_consents(), POLICY))


def _held(con, link, uid: int) -> int:
    """When the club last took them out by hand, if that was the last change by anyone (0: not held). A department's:
    its last hand-made "off"."""
    if link["kind"] == "main":
        r = one(con, """SELECT at, json_extract(data, '$.sync') AS s FROM audit_log WHERE target = ? AND action = 'role_change'
            AND json_extract(data, '$.org') = ? AND json_extract(data, '$.role') = 'none' ORDER BY id DESC LIMIT 1""", f"user:{uid}", link["org_id"])
        return r["at"] if r and r["s"] is None else 0
    r = one(con, """SELECT at, json_extract(data, '$.sync') AS s, json_extract(data, '$.on') AS x FROM audit_log WHERE target = ?
        AND action = 'member_dept' AND json_extract(data, '$.tag') = ? ORDER BY id DESC LIMIT 1""", f"user:{uid}", link["tag_id"])
    return r["at"] if r and r["s"] is None and not r["x"] else 0


def _role(con, oid: int, uid: int) -> str | None:
    r = one(con, "SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid)
    return r[0] if r else None


def _has(con, link, uid: int) -> bool:
    return bool(one(con, "SELECT 1 FROM member_tags WHERE tag_id = ? AND user_id = ?", link["tag_id"], uid))


def _wants(con, link, uid: int, inside: bool, at: int | None = None) -> str | None:
    """What the chat says to do with them: 'add', 'drop' or nothing. at: when they joined the chat (an update's date);
    None: a sweep, which never knows it, so one held stays out."""
    oid, role = link["org_id"], _role(con, link["org_id"], uid)
    if link["kind"] == "main":
        if role and not inside:
            return "drop" if role == "member" else None  # leaders untouched
        if not role and inside and not banned(con, oid, uid):
            h = _held(con, link, uid)
            return "add" if not h or at is not None and at > h else None
        return None
    if not role:
        return None
    has = _has(con, link, uid)
    if has and not inside:
        return "drop"
    if not has and inside:
        h = _held(con, link, uid)
        return "add" if not h or at is not None and at > h else None
    return None


def _do(con, link, uid: int, op: str) -> bool:
    """One change, inside the caller's transaction, exactly as by hand."""
    oid, chat = link["org_id"], link["chat_id"]
    if link["kind"] == "dept":
        return set_dept(con, None, oid, uid, link["tag_id"], op == "add", sync=chat)
    if op == "drop":
        if _role(con, oid, uid) != "member":
            return False
        try:
            _remove(con, None, oid, uid, False, "sync", {"sync": chat})
        except ApiError as exc:
            if (exc.code, exc.message) != ("conflict", "paid_audience"):
                raise
            return False  # keep this reservation reachable; the rest of the chat still syncs
        stats.bump(con, "sync.drop")
        return True
    if not con.execute("INSERT OR IGNORE INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)", (oid, uid, core.now())).rowcount:
        return False
    con.execute("UPDATE join_requests SET status = 'accepted', decided_at = ? WHERE org_id = ? AND user_id = ? AND status = 'pending'", (core.now(), oid, uid))
    log_action(con, None, "role_change", f"user:{uid}", json.dumps({"org": oid, "role": "member", "by": "sync", "sync": chat}))
    stats.bump(con, "sync.add")
    return True


def pause(con, chat: int, why: str) -> None:
    """Something's off: no more changes from this chat until the creator runs it again; a sweep's findings go."""
    with tx(con):
        if con.execute("UPDATE chat_sync SET paused = ?, sweep = NULL, sweep_pos = 0, result = ? WHERE chat_id = ?", (why, f"paused: {why}", chat)).rowcount:
            con.execute("DELETE FROM chat_sync_todo WHERE chat_id = ?", (chat,))
            log_action(con, None, "chat_sync_pause", f"chat:{chat}", json.dumps({"why": why}))
            log.warning("chat sync %d paused: %s", chat, why)


def bot_status(con, chat: int, status: str | None) -> None:
    """my_chat_member: the bot demoted, kicked or gone from a linked chat pauses it (updates stop, a sweep can't see)."""
    if POLICY and status != "administrator" and one(con, "SELECT 1 FROM chat_sync WHERE chat_id = ? AND paused IS NULL", chat):
        pause(con, chat, "the bot is not an admin")


def member_update(con, upd: dict, update_id: int) -> None:
    """A chat_member update: someone joined or left a linked chat. Strangers, bots and changes inside the chat are ignored.
    Applied once: the chat's newest applied update (id and date) is kept in the same transaction, so a batch replayed
    after a restart is skipped (Telegram picks a random id after a week of silence: a newer date still counts), and a
    sweep's lookup that was in flight meanwhile is dropped (its version moved)."""
    if not POLICY:
        return
    chat = (upd.get("chat") or {}).get("id")
    new, old = upd.get("new_chat_member") or {}, upd.get("old_chat_member") or {}
    user, date = new.get("user") or {}, int(upd.get("date") or 0)
    if not chat:
        return
    with tx(con):
        link = one(con, "SELECT * FROM chat_sync WHERE chat_id = ?", chat)
        if not link or update_id <= link["last_update"] and date <= link["last_date"]:
            return
        con.execute("UPDATE chat_sync SET last_update = ?, last_date = max(last_date, ?) WHERE chat_id = ?", (update_id, date, chat))
        if link["paused"] or user.get("is_bot") or in_chat(old) == in_chat(new):
            return
        uid = _student(con, int(user.get("id") or 0))
        if not uid:
            return
        con.execute("DELETE FROM chat_sync_todo WHERE chat_id = ? AND user_id = ?", (chat, uid))  # newer than a sweep's look
        if op := _wants(con, link, uid, in_chat(new), date):
            _do(con, link, uid, op)


# ---------------------------------------------------------------- the sweep (bot_jobs._chat_sync runs it, admin chatsync run starts it)

def _candidates(con, link, after: int, n: int) -> list:
    """Whom a sweep checks next, by id: for a main chat every verified student (the nightly look: only the club's members
    and whoever was seen in the chat), for a department's chat only the club's members."""
    only, args = "", []
    if link["kind"] == "dept" or link["sweep"] == "night":
        only, args = "AND (u.id IN (SELECT user_id FROM org_members WHERE org_id = ?)", [link["org_id"]]
        if link["kind"] == "main":
            only, args = only + " OR u.tg_id IN (SELECT tg_id FROM chat_seen WHERE chat_id = ?)", [*args, link["chat_id"]]
        only += ")"
    return rows(con, f"""SELECT u.id, u.tg_id FROM users u JOIN students s ON s.user_id = u.id
        WHERE {OK} {only} AND u.id > ? ORDER BY u.id LIMIT ?""", *_consents(), POLICY, *args, after, n)


def to_list(con) -> int | None:
    """The main chat whose nightly look starts next: the bot lists its members first (mtbot, then `listed`)."""
    c = one(con, "SELECT * FROM chat_sync WHERE sweep IS NOT NULL AND paused IS NULL ORDER BY chat_id LIMIT 1") if POLICY else None
    return c["chat_id"] if c and c["kind"] == "main" and c["sweep"] == "night" and not c["sweep_pos"] else None


def listed(con, chat: int, ids: list[int]) -> None:
    """Telegram's own list of a linked chat's people: those with an account here are remembered as seen there, so the
    nightly look asks about them too; nobody else is kept."""
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for (tg,) in rows(con, f"SELECT tg_id FROM users WHERE tg_id IN ({core._qs(part)})", *part):
            chatlist.seen(con, chat, {"id": tg})


def _note(con, chat: int, uid: int, tg_id: int, inside: bool | str) -> bool:
    """What a lookup told, kept for Team's "in the group" (chat_seen); False: nothing to act on (Telegram didn't know, or
    the sync may not act on them any more)."""
    if inside == SKIP or not _eligible(con, uid):
        return False
    if inside:
        chatlist.seen(con, chat, {"id": tg_id})
    else:
        chatlist.unseen(con, chat, tg_id)
    return True


async def step(con, call, bot_id: int, n: int = STEP) -> bool:
    """One sweep a few people further. call(method, params): Telegram's answer (a dict), None when it couldn't be asked
    (the network: the same people next time). False: no sweep waiting."""
    link = one(con, "SELECT * FROM chat_sync WHERE sweep IS NOT NULL AND paused IS NULL ORDER BY chat_id LIMIT 1") if POLICY else None
    if not link:
        return False
    chat = link["chat_id"]
    me = await call("getChatMember", {"chat_id": chat, "user_id": bot_id})
    if me is None:
        return True
    if not me.get("ok") or (me.get("result") or {}).get("status") != "administrator":
        pause(con, chat, "the bot is not an admin")
        return True
    batch = _candidates(con, link, link["sweep_pos"], n)
    for u in batch:
        seen = one(con, "SELECT last_update FROM chat_sync WHERE chat_id = ?", chat)
        inside = await _look(con, call, chat, u["tg_id"])
        if inside is None:
            return True
        with tx(con):
            now_link = one(con, "SELECT * FROM chat_sync WHERE chat_id = ? AND paused IS NULL AND sweep IS NOT NULL", chat)
            if not now_link or not seen or now_link["last_update"] != seen[0]:
                return True  # paused or unlinked, or an update came while we asked: this one is asked again
            con.execute("DELETE FROM chat_sync_todo WHERE chat_id = ? AND user_id = ?", (chat, u["id"]))  # a fresh look replaces any older one
            if _note(con, chat, u["id"], u["tg_id"], inside) and (op := _wants(con, now_link, u["id"], inside)):
                con.execute("INSERT OR REPLACE INTO chat_sync_todo (chat_id, user_id, op) VALUES (?, ?, ?)", (chat, u["id"], op))
            con.execute("UPDATE chat_sync SET sweep_pos = ? WHERE chat_id = ?", (u["id"], chat))
    if len(batch) < n:
        finish(con, chat)
    return True


async def _look(con, call, chat: int, tg_id: int) -> bool | str | None:
    """Whether they are in the chat by getChatMember; None: not known, asked again (the network, or a refusal that paused
    the link); SKIP: Telegram knows no such user, left as they are."""
    r = await call("getChatMember", {"chat_id": chat, "user_id": tg_id})
    if r is None:
        return None
    if r.get("ok"):
        return in_chat(r.get("result") or {})
    if any(g in str(r.get("description")).lower() for g in GONE):
        return SKIP
    pause(con, chat, f"getChatMember: {str(r.get('description'))[:80]}")
    return None


def check_later(con, uid: int) -> None:
    """Someone just became someone the sync acts on (verified, agreed): looked up in the linked chats once (ask_step),
    so a join from before their sign-up counts. Inside the caller's transaction."""
    if POLICY and one(con, "SELECT 1 FROM chat_sync WHERE paused IS NULL"):
        con.execute("INSERT OR IGNORE INTO chat_sync_ask (user_id, at) VALUES (?, ?)", (uid, core.now()))


async def ask_step(con, call) -> bool:
    """One queued person against every live link, the main chats first (a department needs the club): each change as an
    update would make it, but a hand-made removal holds (no join time is known). False: nobody waiting."""
    a = one(con, "SELECT user_id FROM chat_sync_ask ORDER BY at LIMIT 1") if POLICY else None
    if not a:
        return False
    uid = a[0]
    u = one(con, "SELECT tg_id FROM users WHERE id = ?", uid)
    for link in rows(con, "SELECT chat_id FROM chat_sync WHERE paused IS NULL ORDER BY kind DESC, chat_id"):  # 'main' > 'dept'
        if not u or not _eligible(con, uid):
            break
        seen = one(con, "SELECT last_update FROM chat_sync WHERE chat_id = ?", link[0])
        inside = await _look(con, call, link[0], u[0])
        if inside is None:
            return True  # asked again later (a paused link is skipped then)
        with tx(con):
            now_link = one(con, "SELECT * FROM chat_sync WHERE chat_id = ? AND paused IS NULL", link[0])
            if not now_link or not seen or now_link["last_update"] != seen[0]:
                return True
            # a fresh look supersedes a sweep's older finding, even when it changes nothing
            con.execute("DELETE FROM chat_sync_todo WHERE chat_id = ? AND user_id = ?", (link[0], uid))
            if _note(con, link[0], uid, u[0], inside) and (op := _wants(con, now_link, uid, inside)):
                _do(con, now_link, uid, op)
    con.execute("DELETE FROM chat_sync_ask WHERE user_id = ?", (uid,))
    return True


def finish(con, chat: int) -> str | None:
    """A sweep's end: a dry run counts, otherwise the findings go in one transaction; an implausible drop pauses."""
    link = one(con, "SELECT * FROM chat_sync WHERE chat_id = ? AND sweep IS NOT NULL AND paused IS NULL", chat)
    if not link:
        return None
    todo = rows(con, "SELECT user_id, op FROM chat_sync_todo WHERE chat_id = ? ORDER BY user_id", chat)
    drops = sum(t["op"] == "drop" for t in todo)
    base = one(con, "SELECT COUNT(*) FROM org_members WHERE org_id = ?", link["org_id"])[0] if link["kind"] == "main" else \
        one(con, "SELECT COUNT(*) FROM member_tags WHERE tag_id = ?", link["tag_id"])[0]
    if drops > ODD and drops * 2 > base:
        pause(con, chat, f"implausible drop: {drops} of {base} would leave")
        return None
    with tx(con):
        if link["sweep"] == "dry":
            result = f"dry run: would add {len(todo) - drops}, would remove {drops}"
        else:
            done = {"add": 0, "drop": 0}
            for t in todo:
                if _eligible(con, t["user_id"]) and _wants(con, link, t["user_id"], t["op"] == "add") == t["op"] and _do(con, link, t["user_id"], t["op"]):
                    done[t["op"]] += 1
            result = f"{link['sweep']}: added {done['add']}, removed {done['drop']}"
        con.execute("DELETE FROM chat_sync_todo WHERE chat_id = ?", (chat,))
        con.execute("UPDATE chat_sync SET sweep = NULL, sweep_pos = 0, result = ? WHERE chat_id = ?", (result, chat))
    return result


def night(con) -> None:
    """Nightly (daily.stats_day): every live link looks at the club's current members (and who was seen in its main chat) again, for updates missed while the
    bot was down (Telegram keeps them 24 hours)."""
    if POLICY:
        con.execute("UPDATE chat_sync SET sweep = 'night', sweep_pos = 0 WHERE paused IS NULL AND sweep IS NULL")


def in_group(con, oid: int) -> list[int]:
    """Who is out of the club by hand (left in the app, or removed; never banned) but still in its main group."""
    link = one(con, "SELECT * FROM chat_sync WHERE org_id = ? AND kind = 'main'", oid) if POLICY else None
    found = rows(con, f"""SELECT u.id FROM chat_seen c JOIN users u ON u.tg_id = c.tg_id JOIN students s ON s.user_id = u.id
        WHERE c.chat_id = ? AND {OK} AND NOT EXISTS (SELECT 1 FROM org_members m WHERE m.org_id = ? AND m.user_id = u.id)
        AND NOT EXISTS (SELECT 1 FROM org_bans b WHERE b.org_id = ? AND b.user_id = u.id) ORDER BY u.id""",
                 link["chat_id"], *_consents(), POLICY, oid, oid) if link else []
    return [r[0] for r in found if _held(con, link, r[0])]


def add_back(con, v: Viewer, oid: int, uid: int) -> None:
    """A Vice+ puts someone still in the main group (in_group) back into the club as a Member."""
    with tx(con):
        if not core.can_vice_team(con, v, oid):
            raise ApiError("forbidden")
        if uid not in in_group(con, oid):
            raise ApiError("not_found")
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)", (oid, uid, core.now()))
        con.execute("UPDATE join_requests SET status = 'accepted', decided_by = ?, decided_at = ? WHERE org_id = ? AND user_id = ? AND status = 'pending'",
                    (v.id, core.now(), oid, uid))
        log_action(con, v.id, "role_change", f"user:{uid}", json.dumps({"org": oid, "role": "member", "by": "team"}))


# ---------------------------------------------------------------- the creator's commands (admin chatsync)

def link(con, slug: str, chat: int, kind: str, tag: str | None = None, actor: int | None = None) -> None:
    o = one(con, "SELECT id FROM orgs WHERE slug = ?", slug)
    if not o or kind not in ("main", "dept") or (kind == "dept") != bool(tag):
        raise ApiError("bad_input")
    t = one(con, "SELECT id FROM org_tags WHERE org_id = ? AND lower(name) = lower(?) AND department = 1", o[0], tag) if tag else None
    if tag and not t:
        raise ApiError("not_found", "department")
    with tx(con):
        try:
            con.execute("INSERT INTO chat_sync (chat_id, org_id, kind, tag_id, created_at) VALUES (?, ?, ?, ?, ?)", (chat, o[0], kind, t and t[0], core.now()))
        except Exception as exc:  # noqa: BLE001 - sqlite3.IntegrityError: the chat or the club's main chat linked already
            raise ApiError("conflict") from exc
        chatseen._unheld.pop(chat, None)  # seen there from now on as this club's
        log_action(con, actor, "chat_sync_link", f"chat:{chat}", json.dumps({"org": o[0], "kind": kind, "tag": t and t[0]}))


def unlink(con, chat: int, actor: int | None = None) -> bool:
    with tx(con):
        if r := con.execute("DELETE FROM chat_sync WHERE chat_id = ? RETURNING org_id, kind", (chat,)).fetchone():
            log_action(con, actor, "chat_sync_unlink", f"chat:{chat}", json.dumps({"org": r["org_id"], "kind": r["kind"]}))
            return True
    return False


def start(con, chat: int, apply: bool, actor: int | None = None) -> bool:
    """A sweep from the start (a paused link runs again: the creator looked)."""
    with tx(con):
        con.execute("DELETE FROM chat_sync_todo WHERE chat_id = ?", (chat,))
        n = con.execute("UPDATE chat_sync SET sweep = ?, sweep_pos = 0, paused = NULL, result = NULL WHERE chat_id = ?",
                        ("apply" if apply else "dry", chat)).rowcount
        if n:
            log_action(con, actor, "chat_sync_run", f"chat:{chat}", json.dumps({"apply": apply}))
    return bool(n)


def links(con) -> list:
    return rows(con, """SELECT c.*, o.slug, g.name AS tag FROM chat_sync c JOIN orgs o ON o.id = c.org_id
        LEFT JOIN org_tags g ON g.id = c.tag_id ORDER BY o.slug, c.kind DESC, g.name""")


from . import chatlist, chatseen, stats  # noqa: E402
from .teams import _remove, banned, set_dept  # noqa: E402
