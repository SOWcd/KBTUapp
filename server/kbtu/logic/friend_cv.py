"""A CV snapshot shared with one recipient while their friend request is pending."""
from __future__ import annotations

import json

from ..db import tx
from . import core
from .core import ApiError, Viewer, need_student, one

CONSENT = "friend_cv1"
LIFE = 30 * 86400
SECTIONS = ("education", "experience", "skills", "languages")


def prepare(value: object, consent: object) -> str:
    if consent != CONSENT or not isinstance(value, dict):
        raise ApiError("bad_input", "friend_cv")

    def line(record: dict, key: str, limit: int) -> str:
        text = record.get(key)
        if not isinstance(text, str) or len(text) > limit:
            raise ApiError("bad_input", "friend_cv")
        return text.strip()

    name, headline, contacts = line(value, "name", 160), line(value, "headline", 160), line(value, "contacts", 340)
    groups = value.get("sections")
    if not name or not isinstance(groups, list) or len(groups) > len(SECTIONS):
        raise ApiError("bad_input", "friend_cv")
    sections, used = [], set()
    for group in groups:
        if not isinstance(group, dict) or group.get("key") not in SECTIONS:
            raise ApiError("bad_input", "friend_cv")
        key, items = group["key"], group.get("items")
        if key in used or not isinstance(items, list) or not 1 <= len(items) <= 48:
            raise ApiError("bad_input", "friend_cv")
        used.add(key)
        clean = []
        for item in items:
            if not isinstance(item, dict):
                raise ApiError("bad_input", "friend_cv")
            title = line(item, "title", 200)
            if not title:
                raise ApiError("bad_input", "friend_cv")
            clean.append({"title": title, "sub": line(item, "sub", 500), "description": line(item, "description", 800)})
        sections.append({"key": key, "items": clean})
    document = json.dumps({"name": name, "headline": headline, "contacts": contacts, "sections": sections}, ensure_ascii=False)
    try:
        size = len(document.encode("utf-8"))
    except UnicodeEncodeError:
        raise ApiError("bad_input", "friend_cv") from None
    if size > 32768:
        raise ApiError("bad_input", "friend_cv")
    return document


_VISIBLE = """ FROM friend_request_cvs cv
        JOIN friend_requests r ON r.from_id = cv.from_id AND r.to_id = cv.to_id
        JOIN users s ON s.id = cv.from_id JOIN users me ON me.id = cv.to_id
        JOIN students ss ON ss.user_id = s.id
        WHERE cv.from_id = ? AND cv.to_id = ? AND cv.expires_at > ? AND cv.consent = ? AND r.status = 'pending' AND ss.manual = 0
        AND s.banned_at IS NULL AND s.delete_at IS NULL AND me.banned_at IS NULL AND me.delete_at IS NULL
        AND NOT EXISTS (SELECT 1 FROM blocks b WHERE (b.user_id = s.id AND b.blocked_id = me.id)
                           OR (b.user_id = me.id AND b.blocked_id = s.id))"""


def available(con, v: Viewer, sender: int) -> bool:
    return bool(one(con, "SELECT 1" + _VISIBLE, sender, v.id, core.now(), CONSENT))


def show(con, v: Viewer, sender: int) -> dict:
    need_student(v)
    if not 0 < sender < 2 ** 53:
        raise ApiError("not_found")
    row = one(con, "SELECT cv.document" + _VISIBLE, sender, v.id, core.now(), CONSENT)
    if not row:
        raise ApiError("not_found")
    return json.loads(row["document"])


def hide(con, v: Viewer, recipient: int) -> None:
    """Return the same answer when there is no attachment, including after a quiet decline."""
    need_student(v)
    if not 0 < recipient < 2 ** 53:
        return
    with tx(con):
        con.execute("DELETE FROM friend_request_cvs WHERE from_id = ? AND to_id = ?", (v.id, recipient))
        con.execute("UPDATE friend_requests SET cv_shared = 0 WHERE from_id = ? AND to_id = ?", (v.id, recipient))


def sweep(con) -> None:
    at = core.now()
    if core._once(con, "friend_cv_day", str(core.day_of(at))):
        with tx(con):
            con.execute("DELETE FROM friend_request_cvs WHERE expires_at <= ?", (at,))
            con.execute("UPDATE friend_requests SET cv_shared = 0 WHERE cv_shared = 1 AND created_at <= ?", (at - LIFE,))
