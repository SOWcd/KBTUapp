"""A single SMP intake using the club recruitment right, profile and export conventions.
No club membership changes, bot messages or in-game authentication. The server sync
must persist consumed codes and reconcile removals; re-importing a whitelist must not reset them.
"""
from __future__ import annotations

import calendar
import csv
import hashlib
import hmac
import io
import json
import re
import secrets
import sqlite3
import uuid

from ..db import tx
from ..texts.exports import _cell
from . import core
from .core import ApiError, Viewer, can, log_action, need_current_student, need_student, one, rows, short_name, staff_sql

ORG = ""  # MC_SMP_ORG while the area is on (app.create), for signin.leads_guarded: its team reads every applicant
CONSENT = "mc1"
CLOSE = calendar.timegm((2027, 1, 19, 0, 0, 0)) - core.TZ  # the season is January 1-18
ERASE = calendar.timegm((2027, 1, 31, 0, 0, 0)) - core.TZ
NICK = re.compile(r"[A-Za-z0-9_]{3,16}")
GRAD_CAP = 100
GRAD_BURST = 20  # additions per club per ten minutes, including graduates removed since


def org_id(con, cfg) -> int | None:
    o = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", cfg.mc_smp_org)
    return o[0] if o else None


def _on(con, cfg) -> int:
    oid = org_id(con, cfg) if cfg.enable_mc_smp else None
    if not oid:
        raise ApiError("not_found")
    return oid


def new_code() -> str:
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))


def _eligible(con, uid: int) -> bool:
    return bool(one(con, f"""SELECT 1 FROM students s JOIN users u ON u.id = s.user_id
        WHERE s.user_id = ? AND s.manual = 0 AND NOT {staff_sql()}
        AND u.banned_at IS NULL AND u.delete_at IS NULL""", uid))


def view(con, v: Viewer, cfg) -> dict:
    oid = _on(con, cfg)
    a = one(con, "SELECT nickname, discord, join_code FROM mc_applications WHERE user_id = ? AND org_id = ?", v.id, oid) if core.now() < ERASE else None
    return {"open": core.now() < CLOSE, "eligible": v.student and _eligible(con, v.id), "closesAt": CLOSE,
            "mine": {"nickname": a[0], "discord": a[1], "code": a[2]} if a else None}


def save(con, v: Viewer, cfg, body: dict) -> dict:
    need_student(v)
    nick, discord = body.get("nickname"), body.get("discord")
    if not isinstance(nick, str) or not NICK.fullmatch(nick):
        raise ApiError("bad_input", "nickname")
    if not isinstance(discord, str) or not 1 <= len(discord.strip()) <= 80 or any(ord(c) < 32 or ord(c) == 127 for c in discord):
        raise ApiError("bad_input", "discord")
    if body.get("consent") != CONSENT or body.get("rules") is not True:
        raise ApiError("bad_input", "consent")
    with tx(con):
        oid = _on(con, cfg)
        need_current_student(con, v)
        if not _eligible(con, v.id):
            raise ApiError("forbidden")
        t = core.now()
        if t >= CLOSE:
            raise ApiError("closed")
        old = one(con, "SELECT nickname, join_code, org_id FROM mc_applications WHERE user_id = ?", v.id)
        # Only the exact active identity may keep its code. Even a case change changes the offline UUID.
        same = old and old["nickname"] == nick and old["org_id"] == oid
        if not same:
            _reserve_nick(con, nick)
        code = old["join_code"] if same else new_code()
        try:
            con.execute("""INSERT INTO mc_applications (user_id, org_id, nickname, discord, join_code, consent, consent_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET
                org_id = excluded.org_id, nickname = excluded.nickname, discord = excluded.discord,
                join_code = excluded.join_code, consent = excluded.consent, consent_at = excluded.consent_at,
                updated_at = excluded.updated_at""", (v.id, oid, nick, discord.strip(), code, CONSENT, t, t, t))
        except sqlite3.IntegrityError:
            # A nickname collision tells neither whose it is nor any application details.
            raise ApiError("conflict", "nickname") from None
    return view(con, v, cfg)


def _reserve_nick(con, nick: str) -> None:
    # Keep only the nick, with no account or code, until season erasure. Deletion must never free a game identity.
    try:
        con.execute("INSERT INTO mc_used_nicks (nickname) VALUES (?)", (nick,))
    except sqlite3.IntegrityError:
        raise ApiError("conflict", "nickname") from None


def withdraw(con, v: Viewer, cfg) -> dict:
    with tx(con):
        _on(con, cfg)  # withdrawing consent stays possible after edits close, until the erase date
        con.execute("DELETE FROM mc_applications WHERE user_id = ?", (v.id,))
    return view(con, v, cfg)


def _team(con, v: Viewer, cfg) -> int:
    oid = _on(con, cfg)
    # The org's recruitment team only. Global staff use their existing org role, never a blanket staff override.
    # Organizer staff accounts may hold this right; the student-only restriction is for applicants.
    current = one(con, """SELECT 1 FROM students s JOIN users u ON u.id = s.user_id
        WHERE s.user_id = ? AND s.manual = 0 AND u.banned_at IS NULL AND u.delete_at IS NULL""", v.id)
    if not current or not can(con, Viewer(v.id, v.role, v.student), oid, "casting"):
        raise ApiError("forbidden")
    return oid


def _list(con, cfg):
    oid = _on(con, cfg)
    if core.now() >= ERASE:
        return []
    return rows(con, f"""SELECT a.nickname, a.discord, a.join_code, s.first_name, s.last_name, s.course
        FROM mc_applications a JOIN students s ON s.user_id = a.user_id JOIN users u ON u.id = a.user_id
        WHERE a.org_id = ? AND s.manual = 0 AND NOT {staff_sql()} AND u.banned_at IS NULL AND u.delete_at IS NULL
        ORDER BY a.nickname COLLATE NOCASE""", oid)


def _grads(con, cfg):
    """Graduates let in by hand: they have no university account, so the club's team adds them by nick."""
    oid = _on(con, cfg)
    if core.now() >= ERASE:
        return []
    return rows(con, """SELECT g.id, g.nickname, g.join_code, g.added_by, s.first_name, s.last_name, u.tg_first_name
        FROM mc_graduates g LEFT JOIN users u ON u.id = g.added_by LEFT JOIN students s ON s.user_id = g.added_by
        WHERE g.org_id = ? ORDER BY g.nickname COLLATE NOCASE""", oid)


def _grad_view(con, cfg) -> list[dict]:
    # The team hands the code over itself: a graduate has no app to read it in. No adder once that account is deleted.
    return [{"id": g["id"], "nickname": g["nickname"], "code": g["join_code"], "by": short_name(g) if g["added_by"] else None}
            for g in _grads(con, cfg)]


def graduates(con, v: Viewer, cfg) -> list[dict]:
    with tx(con):
        oid = _team(con, v, cfg)
        log_action(con, v.id, "mc_grads", f"org:{oid}")
        return _grad_view(con, cfg)


def graduate_add(con, v: Viewer, cfg, body: dict) -> list[dict]:
    """Not an application, so the students' deadline does not apply: open until the erase date."""
    nick = body.get("nickname")
    if not isinstance(nick, str) or not NICK.fullmatch(nick):
        raise ApiError("bad_input", "nickname")
    with tx(con):
        oid = _team(con, v, cfg)
        if core.now() >= ERASE:
            raise ApiError("closed")
        if one(con, "SELECT COUNT(*) FROM mc_graduates WHERE org_id = ?", oid)[0] >= GRAD_CAP:
            raise ApiError("rate_limited")
        # One budget for the trusted team; removing a row cannot refund an addition.
        core.rate_attempt(con, 0, f"mc_grad_add_org:{oid}", GRAD_BURST)
        _reserve_nick(con, nick)
        gid = con.execute("INSERT INTO mc_graduates (org_id, nickname, join_code, added_by, created_at) VALUES (?, ?, ?, ?, ?)",
                          (oid, nick, new_code(), v.id, core.now())).lastrowid
        log_action(con, v.id, "mc_grad_add", f"org:{oid}", json.dumps({"id": gid}))
        return _grad_view(con, cfg)


def graduate_remove(con, v: Viewer, cfg, gid: int) -> list[dict]:
    with tx(con):
        oid = _team(con, v, cfg)
        if con.execute("DELETE FROM mc_graduates WHERE id = ? AND org_id = ?", (gid, oid)).rowcount:
            log_action(con, v.id, "mc_grad_remove", f"org:{oid}", json.dumps({"id": gid}))
        return _grad_view(con, cfg)


def _pairs(con, cfg) -> list[tuple[str, str]]:
    """Everyone the game server lets in: students' applications and the graduates, nick and join code."""
    return [(r["nickname"], r["join_code"]) for r in (*_list(con, cfg), *_grads(con, cfg))]


def applications(con, v: Viewer, cfg) -> list[dict]:
    with tx(con):
        oid = _team(con, v, cfg)
        out = [{"nickname": r["nickname"], "discord": r["discord"], "name": f'{r["first_name"]} {r["last_name"]}', "year": r["course"]} for r in _list(con, cfg)]
        log_action(con, v.id, "mc_list", f"org:{oid}")
        return out


def event_applications_count(con, v: Viewer, cfg, oid: int) -> int | None:
    """An event export links the separate intake only for its actual recruitment team."""
    if not cfg.enable_mc_smp or oid != org_id(con, cfg):
        return None
    with tx(con):
        try:
            _team(con, v, cfg)
        except ApiError as e:
            if e.code == "forbidden":
                return None
            raise
        return len(_list(con, cfg))


def _sig(cfg, uid: int, oid: int, expiry: int) -> str:
    return hmac.new(cfg.token_key, f"mc.csv.{uid}.{oid}.{expiry}".encode(), hashlib.sha256).hexdigest()


def csv_link(con, v: Viewer, cfg) -> dict:
    oid = _team(con, v, cfg)
    expiry = core.now() + 60
    return {"url": f"/api/mc/csv?u={v.id}&o={oid}&e={expiry}&k={_sig(cfg, v.id, oid, expiry)}", "name": "kbtu-smp.csv"}


def export(con, cfg, uid: int, oid: int, expiry: int, sig: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{64}", sig) or not core.now() <= expiry <= core.now() + 60 or not hmac.compare_digest(_sig(cfg, uid, oid, expiry), sig):
        raise ApiError("forbidden")
    with tx(con):
        # Recheck the issuing person's current rights, bans and org, including after the link was issued.
        if oid != _team(con, Viewer(uid, "user", True), cfg):
            raise ApiError("forbidden")
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["name", "year", "minecraft", "discord"])
        for r in _list(con, cfg):
            w.writerow(map(_cell, (f'{r["first_name"]} {r["last_name"]}', r["course"], r["nickname"], r["discord"])))
        w.writerows(("", "graduate", _cell(g["nickname"]), "") for g in _grads(con, cfg))
        log_action(con, uid, "mc_export", f"org:{oid}")
        return "\ufeff" + out.getvalue()


def whitelist(con, cfg) -> str:
    with tx(con, write=False):
        # Disabling the area or losing its org yields an empty authoritative whitelist, revoking earlier entries.
        if not cfg.enable_mc_smp or not org_id(con, cfg):
            return ""
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerows(_pairs(con, cfg))
        return out.getvalue()


SYNC_GAP = 20  # seconds between two pulls of one token; the server's cron asks every few minutes


def offline_uuid(nick: str) -> str:
    """An offline-mode server's player id: Java's UUID.nameUUIDFromBytes("OfflinePlayer:" + name), case-sensitive."""
    return str(uuid.UUID(bytes=hashlib.md5(f"OfflinePlayer:{nick}".encode()).digest(), version=3))


def _issuer_ok(con, cfg, r) -> bool:
    """The token's maker still holds the org's recruitment right (like the CSV link): a lost role, ban or deletion stops it."""
    try:
        return r["org_id"] == _team(con, Viewer(r["created_by"], "user", True), cfg)
    except ApiError:
        return False


def _sync_state(con, cfg, oid: int) -> dict:
    r = one(con, "SELECT org_id, created_by, created_at, fetched_at FROM mc_sync_tokens WHERE org_id = ?", oid)
    live = bool(r) and _issuer_ok(con, cfg, r)  # a dead token shows as none, so the team makes a new one
    return {"since": r["created_at"] if live else None, "fetchedAt": r["fetched_at"] if live else None}


def sync_state(con, v: Viewer, cfg) -> dict:
    with tx(con, write=False):
        return _sync_state(con, cfg, _team(con, v, cfg))


def sync_rotate(con, v: Viewer, cfg) -> dict:
    """A new token for the org's game server, shown once; the old one stops working. Only its digest is stored."""
    token = secrets.token_urlsafe(32)
    with tx(con):
        oid = _team(con, v, cfg)
        con.execute("""INSERT INTO mc_sync_tokens (org_id, digest, created_by, created_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(org_id) DO UPDATE SET digest = excluded.digest, created_by = excluded.created_by,
            created_at = excluded.created_at, fetched_at = NULL""", (oid, hashlib.sha256(token.encode()).digest(), v.id, core.now()))
        log_action(con, v.id, "mc_sync_token", f"org:{oid}")
        return {**_sync_state(con, cfg, oid), "token": token}


def sync_revoke(con, v: Viewer, cfg) -> dict:
    with tx(con):
        oid = _team(con, v, cfg)
        con.execute("DELETE FROM mc_sync_tokens WHERE org_id = ?", (oid,))
        log_action(con, v.id, "mc_sync_revoke", f"org:{oid}")
        return _sync_state(con, cfg, oid)


def sync_pull(con, cfg, authorization: str) -> list[dict]:
    """The game server's whitelist: offline uuid, nick and join code per player, nothing else about a person."""
    m = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", authorization or "")
    if not m:
        raise ApiError("unauthorized")
    digest = hashlib.sha256(m[1].encode()).digest()
    if not one(con, "SELECT 1 FROM mc_sync_tokens WHERE digest = ?", digest):  # unknown tokens never take the write lock
        raise ApiError("forbidden")
    with tx(con):
        r = one(con, "SELECT org_id, created_by, fetched_at FROM mc_sync_tokens WHERE digest = ?", digest)
        if not r or not _issuer_ok(con, cfg, r):
            raise ApiError("forbidden")
        t = core.now()
        if r["fetched_at"] is not None and 0 <= t - r["fetched_at"] < SYNC_GAP:
            raise ApiError("rate_limited")
        con.execute("UPDATE mc_sync_tokens SET fetched_at = ? WHERE org_id = ?", (t, r["org_id"]))
        out = [{"uuid": offline_uuid(nick), "name": nick, "code": code} for nick, code in _pairs(con, cfg)]
        log_action(con, r["created_by"], "mc_sync", f"org:{r['org_id']}", json.dumps({"n": len(out)}))
        return out


def forget(con) -> None:
    if core.now() >= ERASE:
        con.execute("DELETE FROM mc_applications")
        con.execute("DELETE FROM mc_graduates")
        con.execute("DELETE FROM mc_used_nicks")
    if core.now() >= ERASE + 7 * 86400:  # a week for older sync clients to pull the empty list
        con.execute("DELETE FROM mc_sync_tokens")
