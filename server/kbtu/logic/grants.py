"""Manual awards: given by an admin from the app, by a scanned card, by a link, taken back and undone; Admin -> Awards'
rows and a person's chips (profiles.py is the map; the shown QR stays there)."""
from __future__ import annotations

import json
import re
import secrets

from ..db import tx

from .core import ApiError, PERSON, PERSON_COLS, PROFILE_QR, Viewer, _admin, day_start, log_action, need_student, one, person_ref, rows
from .medals import (ADDS_UP, BADGE_OF, BADGES, CATALOG_HIDDEN, CREATOR_ONLY, DMP_ON, GRANTABLE, ONE_BY_ONE, PRIVATE, _celebrate,
    _levels)


BATCH = re.compile(r"[A-Za-z0-9_-]{1,40}")
LINK_DAYS = (1, 3, 7, 14)
CARD_WAIT = 45  # a manual award's bot card waits this long, so an Undo stops it before it goes


def _giver(con, v: Viewer, code: object, bulk: bool = False) -> str:
    """Who may give `code`: an admin; CREATOR_ONLY only the creator. `bulk`: a scan, a link, a shown QR (not ONE_BY_ONE)."""
    _admin(v)
    if type(code) is not str or code not in GRANTABLE:
        raise ApiError("bad_input")
    if code in CREATOR_ONLY and not _owner(con, v):
        raise ApiError("forbidden")
    if bulk and code in ONE_BY_ONE:
        raise ApiError("bad_input")
    return code


def _item(con, gid: int) -> dict:
    g = one(con, f"""SELECT g.id AS gid, g.code, g.created_at, {PERSON_COLS} FROM achievement_grants g JOIN users u ON u.id = g.user_id
        LEFT JOIN students s ON s.user_id = u.id WHERE g.id = ?""", gid)
    return {"id": g["gid"], "code": g["code"], "at": g["created_at"], "person": person_ref(g)}


def grant(con, v: Viewer, uid: object, code: object, org: object = None, reason: object = None) -> dict:
    """The admin gives a manual award to a person picked in the app: "Bug hunter" one more time, the rest once.
    `reason`: Honor's inscription, or Bug hunter's note (which bug; kept on the grant, shown nowhere).
    Celebrated like any new level (the bot's card with a button, the unlock moment); audited. Undo: ungrant(id).
    Club founder names its club (`org`): an official one or one at the Ascent's top; the award stays whatever the club
    does later (a new President, hidden). ponytail: one per person; a founder of two clubs needs a grant per club."""
    with tx(con):
        code = _giver(con, v, code)
        # A contributor can have an app account before linking (or after unlinking) a student profile.
        target = "SELECT 1 FROM users WHERE id = ? AND tg_id > 0" if code == "honor" else "SELECT 1 FROM students WHERE user_id = ?"
        if type(uid) is not int or not one(con, target, uid):
            raise ApiError("bad_input")
        note = None
        if reason is not None:
            if code not in ("honor", "bugs") or not isinstance(reason, str) or len(reason) > 140 or any(not ch.isprintable() for ch in reason):
                raise ApiError("bad_input", "reason")
            note = reason.strip() or None
        if code == "club_founder":
            if type(org) is not int or not one(con, "SELECT 1 FROM orgs WHERE id = ? AND kind = 'club' AND (official = 1 OR top_at IS NOT NULL)", org):
                raise ApiError("bad_input", "club")
            note = f"org:{org}"
        gid = _grant(con, v.id, uid, code, note=note)
        return _item(con, gid)


def _grant(con, by: int | None, uid: int, code: str, batch: str | None = None, log: bool = True, note: str | None = None) -> int:
    # a meeting counts once: a second QR opened for it, a card scanned twice. Almaty's day (no meetings table to name it)
    since = day_start(core.now()) if code == "dmp" else 0
    if code != "bugs" and one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = ? AND created_at >= ?", uid, code, since):
        raise ApiError("conflict")
    before = _levels(con, uid)
    gid = con.execute("INSERT INTO achievement_grants (user_id, code, granted_by, created_at, batch, note) VALUES (?, ?, ?, ?, ?, ?)",
                      (uid, code, by, core.now(), batch, note)).lastrowid
    if log:  # a link's use is logged as that (use_grant_link), not as the maker's own grant
        log_action(con, by, "grant", f"user:{uid}", json.dumps({"code": code, **({"batch": batch} if batch else {})}))
    _celebrate(con, uid, before, core.now() + CARD_WAIT)
    return gid


def grant_scan(con, v: Viewer, raw: object, code: object, run: object = None) -> dict:
    """Admin → Awards' scanner: a person's own card QR is one grant of `code`; the app keeps the camera open for the
    next one. `run`: the app's id for this opening of the camera, so "Undo all from this run" is one call. Not Bug
    hunter: it adds up, so a QR seen twice would give it twice."""
    code = _giver(con, v, code, bulk=True)
    b = PROFILE_QR.search(str(raw or ""))
    if code == "bugs" or (run is not None and not (type(run) is str and BATCH.fullmatch(run))):
        raise ApiError("bad_input")
    if not b or not one(con, "SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = ? AND u.qr_code = ?", int(b[1]), b[2]):
        raise ApiError("not_found")
    with tx(con):
        gid = _grant(con, v.id, int(b[1]), code, f"s_{run}" if run else None)
    return _item(con, gid)


def grant_link(con, v: Viewer, code: object, uses: object = 1, days: object = 7) -> str:
    """An award link for people the admin can't pick in the app (a bug report in a chat, a crowd on stage): up to
    `uses` people (None: no cap), each once, for `days`. Made when the share card is sent (app.py /api/share)."""
    code = _giver(con, v, code, bulk=True)
    if code == "dmp":  # you have to be in the hall: a link can be forwarded and kept for another day
        raise ApiError("bad_input")
    if type(days) is not int or days not in LINK_DAYS or uses is not None and (type(uses) is not int or not 1 <= uses <= 1000):
        raise ApiError("bad_input")
    token = secrets.token_hex(12)
    con.execute("INSERT INTO grant_links (token, code, created_by, created_at, expires_at, multi, max_uses) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (token, code, v.id, core.now(), core.now() + days * 86400, uses))
    log_action(con, v.id, "grant_link", f"link:{token[:8]}", json.dumps({"code": code, "uses": uses, "days": days}))  # its uses: "grant_link_used"
    return token


def use_grant_link(con, v: Viewer, token: str, qr: bool = False) -> dict:
    """A student opened an award link: theirs, celebrated like any new level. Each person once per link; opened again
    by one who got it here: fine, nothing more (a chat's link gets tapped twice). Held already some other way:
    'conflict', and the use stays for whom it was meant. Expired, revoked or full: 'closed'."""
    need_student(v)
    with tx(con):
        # Check the issuer's current role so a demoted or banned admin's links cannot grant awards.
        # Require the founder for creator-only awards. Use used_at so account deletion cannot reopen a one-time link.
        r = one(con, """SELECT g.*, u.is_founder, (SELECT COUNT(*) FROM grant_link_uses x WHERE x.token = g.token) AS used
            FROM grant_links g JOIN users u ON u.id = g.created_by AND u.role = 'admin' AND u.banned_at IS NULL
            WHERE g.token = ? AND (g.multi = 1 OR g.used_at IS NULL) AND g.expires_at > ? AND g.qr = ? AND (g.qr = 0 OR g.lease_until > ?)""",
                token, core.now(), int(qr), core.now())
        if not r or (r["code"] in CREATOR_ONLY and not r["is_founder"]) or r["code"] in ONE_BY_ONE:
            raise ApiError("closed")  # a shown QR's bare token (from a photo of it) is no link: closed too
        if one(con, "SELECT 1 FROM grant_link_uses WHERE token = ? AND user_id = ?", token, v.id):
            if qr:  # the QR's scanner wants to hear it: "you have it already"
                raise ApiError("conflict")
            return {"code": r["code"]}  # mine already: nothing more, even if it was taken back since
        cap = r["max_uses"] if r["multi"] else 1
        if cap is None and not qr and r["code"] not in ADDS_UP and one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = ?", v.id, r["code"]):
            return {"code": r["code"]}  # a link with no cap held some other way (an older one, tapped again): quietly nothing
        if cap is not None and r["used"] >= cap:
            raise ApiError("closed")
        _grant(con, r["created_by"], v.id, r["code"], f"l_{token}", log=False)
        con.execute("INSERT INTO grant_link_uses (token, user_id, at) VALUES (?, ?, ?)", (token, v.id, core.now()))
        if not r["multi"]:
            con.execute("UPDATE grant_links SET used_by = ?, used_at = ? WHERE token = ?", (v.id, core.now(), token))
        log_action(con, v.id, "grant_link_used", f"link:{token[:8]}", json.dumps({"code": r["code"], "by": r["created_by"]}))
    return {"code": r["code"]}


def claim_link(con, code: str, until: int) -> str:
    """admin claim new (the CLI): a link many students open for `code` (not Bug hunter), given by the owner, until
    `until`, no cap. The app's links are grant_link's."""
    owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin'")
    if not owner or code not in GRANTABLE or code in ADDS_UP or code in ONE_BY_ONE or until <= core.now():
        raise ApiError("bad_input")
    token = secrets.token_hex(12)
    con.execute("INSERT INTO grant_links (token, code, created_by, created_at, expires_at, multi) VALUES (?, ?, ?, ?, ?, 1)",
                (token, code, owner[0], core.now(), until))
    return token


def my_links(con, v: Viewer) -> list[dict]:
    """Admin → Awards' links: mine from the last 30 days (the owner's: everyone's), live first, with who used each."""
    _admin(v)
    mine = _owner(con, v)
    links = rows(con, """SELECT * FROM grant_links WHERE multi = 1 AND created_at > ? AND (? OR created_by = ?)
        ORDER BY expires_at > ? DESC, created_at DESC, rowid DESC LIMIT 40""", core.now() - 30 * 86400, mine, v.id, core.now())
    people: dict[str, list] = {}
    for g in rows(con, f"""SELECT g.id AS gid, g.code, g.created_at, g.batch, {PERSON_COLS} FROM achievement_grants g JOIN users u ON u.id = g.user_id
            LEFT JOIN students s ON s.user_id = u.id WHERE g.batch IN ({','.join('?' * len(links)) or "''"}) ORDER BY g.id DESC""",
                  *(f"l_{x['token']}" for x in links)):
        people.setdefault(g["batch"], []).append({"id": g["gid"], "code": g["code"], "at": g["created_at"], "person": person_ref(g)})
    return [{"token": x["token"], "code": x["code"], "at": x["created_at"], "until": x["expires_at"], "max": x["max_uses"],
             "people": people.get(f"l_{x['token']}", [])} for x in links]


def revoke_link(con, v: Viewer, token: str) -> None:
    """A link stops now (its people keep what they got: take that back on its card)."""
    _admin(v)
    if not con.execute("UPDATE grant_links SET expires_at = ? WHERE token = ? AND expires_at > ? AND (? OR created_by = ?)",
                       (core.now(), token, core.now(), _owner(con, v), v.id)).rowcount:
        raise ApiError("not_found")
    log_action(con, v.id, "grant_link_revoked", f"link:{token[:8]}")


def ungrant(con, v: Viewer, gid: int) -> None:
    """Undo one grant: the giver's own (a scan, a tap, a link's use), at any time; the owner any. The level goes back,
    its unsent bot card goes."""
    with tx(con):  # a concurrent deletion can make this grant id available again
        _admin(v)
        owner = _owner(con, v)
        g = one(con, "SELECT * FROM achievement_grants WHERE id = ? AND code IN ({}) AND (granted_by = ? OR ?)".format(','.join('?' * len(GRANTABLE))),
                gid, *GRANTABLE, v.id, owner)
        if not g or (g["code"] in CREATOR_ONLY and not owner):
            raise ApiError("not_found")
        _drop_grant(con, v, g)


def undo_batch(con, v: Viewer, batch: object) -> int:
    """Undo many at once: a scanner run ('s_…'), a link's people ('l_…'), a check-in session's ('q…'). Mine only
    (the owner: anyone's). How many went back."""
    _admin(v)
    if type(batch) is not str or not 0 < len(batch) <= 64:
        raise ApiError("bad_input")
    owner = _owner(con, v)
    with tx(con):  # read and dropped under one write lock
        gs = [g for g in rows(con, "SELECT * FROM achievement_grants WHERE batch = ? AND (granted_by = ? OR ?)", batch, v.id, owner)
              if owner or g["code"] not in CREATOR_ONLY]
        for g in gs:
            _drop_grant(con, v, g)
    return len(gs)


def take_back(con, v: Viewer, uid: object, code: object) -> dict:
    """The admin takes back a manual award from a person at any time (Bug hunter given to a friend by mistake while
    testing, ten times over): every grant of it, by a person or a link; never the sign-in's "First 500", and one the owner
    gave only the owner takes back."""
    with tx(con):
        code = _giver(con, v, code)
        if not isinstance(uid, int) or isinstance(uid, bool):
            raise ApiError("bad_input")
        gs = rows(con, "SELECT * FROM achievement_grants WHERE user_id = ? AND code = ? ORDER BY id DESC", uid, code)
        if not gs:
            raise ApiError("not_found")
        if not _owner(con, v) and one(con, f"SELECT 1 FROM users WHERE is_founder = 1 AND id IN ({','.join('?' * len(gs))})", *(g["granted_by"] for g in gs)):
            raise ApiError("forbidden", "owner")
        for g in gs:
            _drop_grant(con, v, g)
        result = awards_of(con, v, uid)
        if code == "honor":
            result["reason"] = gs[0]["note"]  # Undo restores the inscription too
        return result


def _drop_grant(con, v: Viewer, g) -> None:
    with tx(con):
        con.execute("DELETE FROM achievement_grants WHERE id = ?", (g["id"],))
        level = _levels(con, g["user_id"])[g["code"]]
        con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'achievement' AND ref LIKE ? AND sent_at IS NULL AND CAST(substr(ref, ?) AS INTEGER) > ?",
                    (g["user_id"], f"ach:{g['code']}:%", len(f"ach:{g['code']}:") + 1, level))
        if level:
            con.execute("UPDATE achievement_levels SET level = ? WHERE user_id = ? AND code = ? AND level > ?", (level, g["user_id"], g["code"], level))
        else:
            con.execute("DELETE FROM achievement_levels WHERE user_id = ? AND code = ?", (g["user_id"], g["code"]))
        log_action(con, v.id, "ungrant", f"user:{g['user_id']}", json.dumps({"code": g["code"]}))


# ---------------------------------------------------------------- Admin → Awards: a person's manual awards

SHOWN = (*CREATOR_ONLY, "bugs", "dmp", *BADGES["init26"], "club_founder")  # as the chips go; a badge's highest variant first


def _badge_row(con, p, owner: bool) -> dict:
    has = sorted((r[0] for r in rows(con, f"SELECT DISTINCT code FROM achievement_grants WHERE user_id = ? AND code IN ({','.join('?' * len(GRANTABLE))})", p["id"], *GRANTABLE)
                  if owner or r[0] not in PRIVATE), key=SHOWN.index)
    return {"person": person_ref(p), "username": p["tg_username"], "has": has}


def _codes(award: object) -> tuple[str, ...]:
    """An award's grant codes: a badge's variants, else itself."""
    if award in BADGES:
        return BADGES[award]
    if award in GRANTABLE and award not in BADGE_OF:
        return (award,)
    raise ApiError("bad_input")


def award_counts(con, v: Viewer) -> dict:
    """Admin → Awards' rows: how many people hold each manual award (a badge once, whatever its variants)."""
    _admin(v)
    have = dict(rows(con, f"""SELECT COALESCE(CASE {' '.join(f"WHEN code IN ({','.join(repr(c) for c in vs)}) THEN '{b}'" for b, vs in BADGES.items())} END, code),
        COUNT(DISTINCT user_id) FROM achievement_grants WHERE code IN ({','.join('?' * len(GRANTABLE))}) GROUP BY 1""", *GRANTABLE))
    return {a: have.get(a, 0) for a in (*CREATOR_ONLY, "bugs", *(("dmp",) if DMP_ON else ()), *BADGES, "club_founder")
            if a not in CATALOG_HIDDEN and (a not in PRIVATE or _owner(con, v))}


def award_people(con, v: Viewer, award: object) -> list[dict]:
    """Who has an award, newest first: each person's latest grant of it (a badge: their variant), to take back."""
    _admin(v)
    codes = _codes(award)
    if award in PRIVATE and not _owner(con, v):
        raise ApiError("forbidden")
    return [{"id": g["gid"], "code": g["code"], "at": g["created_at"], "person": person_ref(g)}
            for g in rows(con, f"""SELECT g.id AS gid, g.code, g.created_at, {PERSON_COLS} FROM achievement_grants g JOIN users u ON u.id = g.user_id
                LEFT JOIN students s ON s.user_id = u.id WHERE g.id IN (SELECT MAX(id) FROM achievement_grants WHERE code IN ({','.join('?' * len(codes))}) GROUP BY user_id, code)
                ORDER BY g.created_at DESC, g.id DESC LIMIT 500""", *codes)]


def awards_of(con, v: Viewer, uid: object) -> dict:
    """One person's manual awards for the admin's chips (Admin → People, Awards)."""
    _admin(v)
    owner = _owner(con, v)
    p = one(con, PERSON.replace("SELECT ", "SELECT u.tg_username, ", 1) +
            " WHERE u.id = ? AND (s.user_id IS NOT NULL OR (? AND u.tg_id > 0))", uid, owner) if type(uid) is int else None
    if not p:
        raise ApiError("not_found")
    return _badge_row(con, p, owner)


def badge_sessions(con, v: Viewer) -> list[dict]:
    """The owner's batch grant: check-in sessions, newest first, with how many were counted."""
    if not _owner(con, v):
        raise ApiError("forbidden")
    return [{"id": r["id"], "title": r["title"], "at": r["started_at"] or r["created_at"], "done": r["done"]} for r in rows(con, """
        SELECT q.*, (SELECT COUNT(*) FROM qr_marks m WHERE m.session_id = q.id AND m.done_at IS NOT NULL) AS done
        FROM qr_sessions q ORDER BY q.id DESC LIMIT 20""")]


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core  # noqa: E402
from .oversight import _owner  # noqa: E402
