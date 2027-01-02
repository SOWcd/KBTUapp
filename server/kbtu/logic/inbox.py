"""Admin → Inbox: everything that waits for the app's staff in one typed list, one request, filtered by
role (a moderator never gets club applications or roster claims; the admin also gets the map's open flaws as a count); its count is the Admin shield's
badge, real decisions only: a channel's draft (autoev) waits in the club's own Studio, so it never lights the badge. And "Done": what the staff decided lately, who and when, with the Undo where there is one."""
from __future__ import annotations

import json

from ..db import tx
from .core import ApiError, PERSON, Viewer, now, one, rows, shown_name

DONE_DAYS = 30  # the take-downs' own undo window (moderation.TAKEDOWN_KEEP)
DONE_MAX = 100
HARM = ("danger",)  # a report's reasons that hurt a person go first among the ones still up


def inbox(con, v: Viewer, *, forum: bool = True, campus_map: bool = True) -> dict:
    """The waiting items, those already hidden first (a person waits for the verdict), then harm, then the oldest;
    each {kind, key, at, hidden, data} with data in the shape the old lists had. And the Done list."""
    _mod(v)
    admin = v.role == "admin"
    items = []
    for r in report_queue(con, v, forum=forum):
        harm = any(k in HARM for k in r["reasons"]) or r.get("rule") in ("abuse", "pdata")
        items.append(_item("report", f"{r['target']}:{r['id']}", r["at"], bool(r.get("removed")), r, harm))
    if forum:
        m = fchannel.mod_queue(con, v)
        for p in m["held"]:
            items.append(_item("fpost", p["id"], p["at"], True, p))
        for p in m["noted"]:  # up, with the AI's doubt: hide it or dismiss the note
            items.append(_item("fpost", p["id"], p["at"], False, p))
        for p in m["edits"]:  # an edit of a live post: the post's card with its new words, the live ones beside them
            items.append(_item("fpost", f"e{p['edit']['id']}", p["at"], False, p))
        for r in m["replies"]["held"]:
            items.append(_item("freply", r["id"], r["at"], True, r))
        for r in m["replies"]["live"]:
            if r["reports"] or r["note"]:
                items.append(_item("freply", r["id"], r["at"], False, r))
    for c in pending_chats(con):
        items.append(_item("chat", c["id"], c["at"], False, c))
    if admin:
        for a in club_applications(con, v):
            if a["status"] == "pending":
                items.append(_item("capp", a["id"], a["createdAt"], False, a))
        for r in official_requests(con, v):
            items.append(_item("opath", r["id"], r["createdAt"], False, r))
        for r in roster_requests(con, v):
            items.append(_item("claim", r["id"], 0, False, r))
        for e in autoev.queue(con):  # an event found in a club's channel: open its draft, or dismiss it (the event delete, its Undo)
            items.append(_item("autoev", e["id"], e["at"], False, e))
        for e in groupfind.queue(con):  # one found in a group, no org recognised: the admin names it, or dismisses it
            items.append(_item("autoev", f"g{e['id']}", e["at"], False, e))
    items.sort(key=lambda x: (not x["hidden"], not x.pop("harm"), x["at"]))
    # the map's open flaws: a count for a quiet row at Admin's bottom, not a card to decide
    flaws = one(con, "SELECT COUNT(*) FROM map_flaws WHERE done_at IS NULL")[0] if admin and campus_map else 0
    return {"items": items, "done": done(con, v, forum=forum), "flaws": flaws, "santa": one(con, "SELECT COUNT(*) " + santa._OPEN_FOR, v.id, v.id)[0],
            "penpal": one(con, "SELECT COUNT(*) " + penpal._OPEN + penpal._NOT_MINE, v.id)[0],
            "voices": helpus.unread(con, v) if admin else 0}  # its own row in Admin, as the flaws


def _item(kind: str, key, at: int, hidden: bool, data: dict, harm: bool = False) -> dict:
    return {"kind": kind, "key": f"{kind}:{key}", "at": at, "hidden": hidden, "harm": harm, "data": data}


def count(con, v: Viewer, *, forum: bool = True) -> int:
    """The shield's number on /api/me: the inbox's length, counted (no report_queue's per-row reads on every /me)."""
    if v.role not in ("admin", "moderator"):
        return 0
    # the report queue's rule in one query: not those about me (moderation._about); a thing gone meanwhile counts till the bot's round closes its reports
    n = one(con, """SELECT COUNT(*) FROM (SELECT DISTINCT target, target_id FROM reports WHERE status = 'open') r
        WHERE (? OR r.target NOT IN ('ask', 'fpost')) AND NOT (
        r.target = 'user' AND r.target_id = :me
        OR r.target = 'comment' AND EXISTS (SELECT 1 FROM comments WHERE id = r.target_id AND user_id = :me)
        OR r.target = 'photo' AND EXISTS (SELECT 1 FROM event_photos WHERE file_id = r.target_id AND added_by = :me)
        OR r.target = 'photo' AND EXISTS (SELECT 1 FROM gallery_photos WHERE file_id = r.target_id AND user_id = :me)
        OR r.target = 'ask' AND EXISTS (SELECT 1 FROM asks WHERE id = r.target_id AND user_id = :me)
        OR r.target = 'fpost' AND EXISTS (SELECT 1 FROM fchan_posts WHERE id = r.target_id AND user_id = :me)
        OR r.target = 'ask' AND ? AND NOT EXISTS (SELECT 1 FROM asks WHERE id = r.target_id AND subject IS NOT NULL)
        OR r.target = 'ask' AND ? AND EXISTS (SELECT 1 FROM asks WHERE id = r.target_id AND subject IS NOT NULL))""".replace(":me", "?"),
            forum, *[v.id] * 6, int(limited := not may_touch_ask(con, None)), int(forum and limited and not subjects.may_read(con, v.id)))[0]
    n += one(con, f"""SELECT COUNT(*) FROM comments WHERE {NOTED} AND user_id != ? AND NOT EXISTS
        (SELECT 1 FROM reports WHERE target = 'comment' AND target_id = comments.id AND status = 'open')""", now() - fchannel.CHECK_OVER, v.id)[0]  # report_queue's rule
    if forum:
        n += one(con, """SELECT COUNT(*) FROM tgc_comments c WHERE (c.status IN ('open', 'queued') OR c.review = 1)
            AND c.author_id IS NOT ? AND NOT EXISTS (SELECT 1 FROM tgc_reports r WHERE r.comment_id = c.id AND r.reporter_id = ?)
            AND EXISTS (SELECT 1 FROM tgc_reports r WHERE r.comment_id = c.id)""", v.id, v.id)[0]  # tgcomments.queue_items' rule
        # Waiting and noted statuses are disjoint. The note index contains only rows needing a look.
        n += one(con, f"""SELECT (SELECT COUNT(*) FROM fchan_posts WHERE {fchannel.WAITING})
            + (SELECT COUNT(*) FROM fchan_posts INDEXED BY fchan_posts_noted WHERE {fchannel.NOTED})""",
                 *[now() - fchannel.CHECK_OVER] * 2)[0]
        n += one(con, """SELECT COUNT(*) FROM fchan_edits e JOIN fchan_posts p ON p.id = e.post_id AND p.status = 'live'
            WHERE e.status IN ('check', 'held') AND (e.status = 'held' OR e.created_at < ?)""", now() - 60)[0]  # fchannel.edit_mod_queue's rule
        # A live reply can have a note and several reports: UNION counts it only once.
        n += one(con, f"""SELECT (SELECT COUNT(*) FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
                WHERE {fchannel_mod.REPLY_WAITING})
            + (SELECT COUNT(*) FROM (
                SELECT r.id FROM fchan_replies r INDEXED BY fchan_replies_noted JOIN fchan_posts p ON p.id = r.post_id
                    WHERE +r.status = 'live' AND +p.status = 'live' AND {fchannel_mod.REPLY_NOTED}
                UNION SELECT r.id FROM fchan_reply_reports x CROSS JOIN fchan_replies r ON r.id = x.reply_id
                    JOIN fchan_posts p ON p.id = r.post_id WHERE +r.status = 'live' AND +p.status = 'live'))""",
                 *[now() - fchannel.CHECK_OVER] * 2)[0]  # fchannel.reply_mod_queue's rule
    n += one(con, "SELECT COUNT(*) FROM chats WHERE status = 'pending'")[0]
    if v.role == "admin":
        from .. import roster  # it imports kbtu.logic itself
        n += one(con, "SELECT COUNT(*) FROM club_applications WHERE status = 'pending'")[0]
        n += one(con, "SELECT COUNT(*) FROM official_requests r JOIN orgs o ON o.id = r.org_id WHERE r.status = 'pending' AND o.official = 0")[0]
        n += len(roster.requests(con, v))  # the map's flaws and channel drafts aren't counted: quiet rows, nobody's decision
    return n


# ---- Done: the decisions of the last DONE_DAYS, newest first; an Undo where the action has one and nothing came after

UNDOABLE = ("subject_lift", "report_remove", "tg_confirm", "post_hide", "fchan_hide", "fchan_reply_hide", "capp_no", "opath_yes", "opath_no", "chat_decline", "chat_remove",
            "event_delete", "tg_report_close")
NO_UNDO_KINDS = ("ask",)  # a forum request a moderator hid has no way back here


def _undoable(action: str, target: str) -> bool:
    kind, _, ref = target.partition(":")
    return action in UNDOABLE and ref.isdigit() and kind not in NO_UNDO_KINDS


def done(con, v: Viewer, *, forum: bool = True) -> list[dict]:
    _mod(v)
    acts = MOD_DONE + (ADMIN_DONE if v.role == "admin" else ())
    found = rows(con, f"""SELECT * FROM audit_log WHERE at > ? AND action IN ({','.join('?' * len(DECISIONS))})
        ORDER BY id DESC LIMIT 400""", now() - DONE_DAYS * 86400, *DECISIONS)
    later: dict[str, str] = {}  # a thing's newest line, read newest first: was a decision undone, or decided again?
    out = []
    for a in found:
        if not forum and a["target"].partition(":")[0] in FORUM_TARGETS:
            continue
        key = same_targets(a["target"])[-1]
        first = key not in later
        later.setdefault(key, a["action"])
        if a["action"] not in acts:
            continue  # an undo's own line, or another role's decision
        if a["target"].startswith("ask:") and not may_touch_ask(con, int(a["target"][4:]) if a["target"][4:].isdigit() else None):
            continue  # a forum request this caller isn't the forum's for (FORUM)
        out.append({"id": a["id"], "action": a["action"], "target": a["target"], "actor": a["actor_id"], "at": a["at"],
                    "data": json.loads(a["data"] or "{}"), "undone": not first and later[key] in UNDOES,
                    "undo": first and _undoable(a["action"], a["target"]) and (a["actor_id"] == v.id or v.role == "admin")})
        if len(out) >= DONE_MAX:
            break
    texts = _texts(con, [x["target"] for x in out])
    back = _back(con, v, [x["target"] for x in out if x["undo"]])
    ids = {x["actor"] for x in out if x["actor"]}
    names = {p["id"]: shown_name(p) for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    return [{"id": x["id"], "action": x["action"], "target": x["target"], "kind": x["target"].partition(":")[0], "text": x["data"].get("title") or texts.get(x["target"]) or "",
             "by": names.get(x["actor"]), "mine": x["actor"] == v.id, "at": x["at"], "undone": x["undone"],
             "undo": x["undo"] and x["target"] in back} for x in out]


_TEXT = {  # target kind -> (the text, read for all rows at once)
    "comment": "SELECT id, body FROM comments WHERE id IN ({})",
    "post": "SELECT id, title FROM posts WHERE id IN ({})",
    "event": "SELECT id, title FROM events WHERE id IN ({})",
    "photo": "SELECT id, 'media/' || path || '.t.webp' FROM files WHERE id IN ({})",
    "user": f"SELECT id, COALESCE(nick, (SELECT first_name || ' ' || last_name FROM students WHERE user_id = users.id), tg_first_name) FROM users WHERE id IN ({{}})",
    "tgc": "SELECT id, body FROM tgc_comments WHERE id IN ({})",
    "fpost": "SELECT id, body FROM fchan_posts WHERE id IN ({})",
    "fchan": "SELECT id, body FROM fchan_posts WHERE id IN ({})",
    "fchanr": "SELECT id, body FROM fchan_replies WHERE id IN ({})",
    "fchane": "SELECT e.id, p.body FROM fchan_edits e JOIN fchan_posts p ON p.id = e.post_id WHERE e.id IN ({})",  # the post an edit was of
    "ask": "SELECT id, title FROM asks WHERE id IN ({})",
    "opath": "SELECT r.id, o.name FROM official_requests r JOIN orgs o ON o.id = r.org_id WHERE r.id IN ({})",
    "roster": "SELECT id, full_name FROM roster_pending WHERE id IN ({})",  # while the row is there (never kept in the log)
    "tgreport": f"SELECT id, COALESCE(nick, (SELECT first_name || ' ' || last_name FROM students WHERE user_id = users.id), tg_first_name) FROM users WHERE id IN ({{}})",
}


def _by_kind(targets: list[str], kinds: dict[str, str]) -> dict[str, set[int]]:
    by: dict[str, set[int]] = {}
    for t in targets:
        k, _, i = t.partition(":")
        if k in kinds and i.isdigit():
            by.setdefault(k, set()).add(int(i))
    return by


def _texts(con, targets: list[str]) -> dict[str, str]:
    return {f"{k}:{i}": x for k, ids in _by_kind(targets, _TEXT).items() for i, x in rows(con, _TEXT[k].format(",".join("?" * len(ids))), *ids)}


_BACK = {  # target kind -> what an Undo can still bring back, each with the people it is refused to (its own author): the undos' own rules
    "comment": "SELECT id, user_id FROM comments WHERE deleted_at IS NOT NULL AND deleted_by IS NOT user_id AND id IN ({})",
    "post": "SELECT id FROM posts WHERE hidden_at IS NOT NULL AND title != '' AND id IN ({})",  # wiped: nothing left
    "event": "SELECT id FROM events WHERE hidden_at IS NOT NULL AND id IN ({})",
    "photo": "SELECT target_id, user_id FROM takedowns WHERE target = 'photo' AND target_id IN ({})",
    "user": "SELECT target_id, target_id FROM takedowns WHERE target = 'user' AND target_id IN ({})",
    "tgc": """SELECT c.id, c.author_id, r.reporter_id FROM tgc_comments c LEFT JOIN tgc_reports r ON r.comment_id = c.id
        WHERE c.status IN ('deleting', 'deleted') AND c.id IN ({})""",
    "fpost": "SELECT id, user_id FROM fchan_posts WHERE status = 'hidden' AND (help_until IS NULL OR help_until > {now}) AND id IN ({})",
    "fchan": "SELECT id, user_id FROM fchan_posts WHERE status = 'hidden' AND (help_until IS NULL OR help_until > {now}) AND id IN ({})",
    "fchanr": """SELECT r.id, p.user_id, s.user_id FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id
        WHERE r.status = 'hidden' AND p.status = 'live' AND r.id IN ({})""",
    "chat": "SELECT CAST(substr(key, 9) AS INTEGER) FROM meta WHERE key LIKE 'chatdel:%' AND CAST(substr(key, 9) AS INTEGER) IN ({})",
    "capp": """SELECT id FROM club_applications a WHERE status = 'rejected' AND id IN ({})
        AND NOT EXISTS (SELECT 1 FROM club_applications n WHERE n.user_id = a.user_id AND n.id > a.id)""",
    "opath": """SELECT id FROM official_requests a WHERE status != 'pending' AND id IN ({})
        AND NOT EXISTS (SELECT 1 FROM official_requests n WHERE n.org_id = a.org_id AND n.id > a.id)""",
    "tgreport": "SELECT user_id FROM tgc_closed WHERE user_id IN ({})",
    "subject_hold": """SELECT CAST(substr(a.target, 14) AS INTEGER) FROM audit_log a WHERE a.action = 'subject_lift'
        AND CAST(substr(a.target, 14) AS INTEGER) IN ({}) AND json_extract(a.data, '$.until') > {now}
        AND EXISTS (SELECT 1 FROM students s WHERE s.user_id = json_extract(a.data, '$.user_id'))
        AND NOT EXISTS (SELECT 1 FROM subject_holds h WHERE h.user_id = json_extract(a.data, '$.user_id')
            AND h.subject = json_extract(a.data, '$.subject'))""",
}


def _back(con, v: Viewer, targets: list[str]) -> set[str]:
    """The targets whose Undo still works for me: past its time, wiped or my own, no button is offered."""
    ok = {t for t in targets if t.partition(":")[0] not in _BACK}
    for k, ids in _by_kind(targets, _BACK).items():
        found = rows(con, _BACK[k].format(",".join("?" * len(ids)), now=now()), *ids)
        mine = set() if k in ("fpost", "fchan", "fchanr") and _owner(con, v) else {r[0] for r in found if v.id in tuple(r)[1:]}  # the founder may there
        ok |= {f"{k}:{r[0]}" for r in found if r[0] not in mine}
    return ok


def undo(con, v: Viewer, aid: int, *, forum: bool = True) -> list[str]:
    """One Done row's Undo, by the action it took back: only the newest decision on its thing, of the last DONE_DAYS,
    by me (an admin: anyone's). Each undo then keeps its own rules (how long, not one's own). Returns files to remove
    from disk (a restore's leftovers)."""
    _mod(v)
    a = one(con, "SELECT * FROM audit_log WHERE id = ? AND at > ?", aid, now() - DONE_DAYS * 86400)
    if not a or not _undoable(a["action"], a["target"]):
        raise ApiError("not_found")
    kind, _, ref = a["target"].partition(":")
    if not forum and kind in FORUM_TARGETS:
        raise ApiError("not_found")
    if a["actor_id"] != v.id and v.role != "admin":
        raise ApiError("forbidden")
    # the check that this is still the newest decision and the undo itself are one write: two Undos at once (two staff, a
    # double tap) or an Undo against a new decision would each pass the check, and the second would take back the wrong thing
    with tx(con):
        ts = same_targets(a["target"])
        last = one(con, f"""SELECT MAX(id) FROM audit_log WHERE target IN ({','.join('?' * len(ts))})
            AND action IN ({','.join('?' * len(DECISIONS))})""", *ts, *DECISIONS)[0]
        if last != aid:
            raise decided(con, a["target"])  # undone already, or decided again since
        tid = int(ref)
        act = a["action"]
        data = json.loads(a["data"] or "{}")
        if act in ("fchan_hide", "fchan_reply_hide") and "was" in data:
            fchannel.unconfirm(con, v, a["target"], data["was"], data.get("st", "hidden"))
        # ponytail: a line from before "was" was kept (Dec 2026), of what the AI had hidden: no Undo publishes it, Bring back
        # does; delete this branch once those lines are past DONE_DAYS
        elif act in ("fchan_hide", "fchan_reply_hide") and (one(con, """SELECT action FROM audit_log WHERE target = ? AND id < ?
                AND action GLOB 'fchan_*' ORDER BY id DESC LIMIT 1""", a["target"], aid) or [""])[0] in ("fchan_ai_hide", "fchan_auto_hide", "fchan_reply_ai_hide"):
            raise ApiError("not_found")
        elif act == "fchan_hide" or act == "report_remove" and kind == "fpost":
            fchannel.mod_restore(con, v, tid)
        elif act == "fchan_reply_hide":
            fchannel.reply_mod_restore(con, v, tid)
        elif act in ("report_remove", "tg_confirm", "post_hide"):
            return restore(con, v, kind, tid)
        elif act == "capp_no":
            undo_club_refusal(con, v, tid)
        elif act in ("opath_yes", "opath_no"):
            undo_official(con, v, tid)
        elif act in ("chat_decline", "chat_remove"):
            undo_chat(con, v, tid)
        elif act == "subject_lift":  # a subject listing's take-down lifted: made again, its deadline as it was
            subjects.unlift(con, v, a["target"], json.loads(a["data"] or "{}"))
        elif act == "event_delete":
            undo_delete_event(con, v, tid)
        elif act == "tg_report_close" and kind == "tgreport":
            tgcomments.reopen(con, v, tid)
        else:
            raise ApiError("not_found")  # an old line's shape (user:<id>)
        return []


# the other domains', imported last: they import this one too
from . import autoev, fchannel, fchannel_mod, groupfind, helpus, penpal, santa, subjects, tgcomments  # noqa: E402
from .account.me_page import roster_requests  # noqa: E402
from .chatlist import pending_chats, undo_chat  # noqa: E402
from .clubs import club_applications, official_requests, undo_club_refusal, undo_official  # noqa: E402
from .core import ADMIN_DONE, DECISIONS, MOD_DONE, UNDOES, decided, same_targets  # noqa: E402
from .forum import may_touch_ask  # noqa: E402
from .moderation import FORUM_TARGETS, NOTED, report_queue, restore  # noqa: E402
from .evgone import undo_delete_event  # noqa: E402
from .oversight import _mod, _owner  # noqa: E402
