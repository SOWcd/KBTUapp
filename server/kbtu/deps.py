"""Who is calling: the database connection every route takes (Con), the Telegram initData or web-session check and
the user it stands for (Me), and the Admin's "act as" headers (X-Staff-Org, X-Staff-Event). app.py re-exports them."""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import AsyncIterator, Iterator
from typing import Annotated

from fastapi import Depends, Path as PathParam, Request

from . import auth, db, logic
from .logic import ApiError, Viewer
from .logic import web_auth

SEEN_EVERY = 600            # refresh users.seen_at and Telegram names at most every 10 min


async def conn(request: Request) -> AsyncIterator[sqlite3.Connection]:
    # async: taking a kept connection and giving it back are a queue's get and put, so they run on the loop; as a plain
    # generator FastAPI sends each into the thread pool, two of a request's four thread hops (-9% server CPU
    # per request under load)
    logic.core.CALLER.set({})  # on the loop, so the route's threads share it (viewer fills it in)
    with request.app.state.pool.conn() as con:
        yield con


# every route's connection and caller (create() keeps the pool and the config in app.state)
Con = Annotated[sqlite3.Connection, Depends(conn)]

# the creator's whole Studio of a club (app.viewer, X-Staff-Org): what it never lends (the club's end, its hand-over,
# his own joining, following, tickets and receipts: those are his as himself), and the reads its log leaves out
STUDIO_NOT_LENT = frozenset({("DELETE", "/api/orgs/{oid}"), ("POST", "/api/orgs/{oid}/transfer"),
                             ("POST", "/api/orgs/{oid}/join-requests"), ("DELETE", "/api/orgs/{oid}/join-requests/mine"),
                             ("PUT", "/api/orgs/{oid}/subscription"), ("DELETE", "/api/orgs/{oid}/subscription"),
                             ("POST", "/api/events/{eid}/seats")})
PERSONAL_EVENT_ROUTES = frozenset({("POST", "/api/events/{eid}/receipt"), ("POST", "/api/events/{eid}/registration"), ("DELETE", "/api/events/{eid}/registration"),
                                   ("PUT", "/api/events/{eid}/saved"), ("DELETE", "/api/events/{eid}/saved"),
                                   ("POST", "/api/events/{eid}/team"), ("DELETE", "/api/events/{eid}/team"), ("PATCH", "/api/events/{eid}/team"),
                                   ("POST", "/api/events/{eid}/team/join"), ("POST", "/api/events/{eid}/team/link"), ("DELETE", "/api/events/{eid}/team/members/{uid}"),
                                   ("POST", "/api/events/{eid}/volunteer"), ("DELETE", "/api/events/{eid}/volunteer"),
                                   ("POST", "/api/events/{eid}/team-ask"), ("DELETE", "/api/events/{eid}/team-ask"),
                                   ("POST", "/api/events/{eid}/decline"), ("PUT", "/api/events/{eid}/rating"), ("PUT", "/api/events/{eid}/rating/dismiss"),
                                   ("PUT", "/api/events/{eid}/santa/wish"), ("GET", "/api/events/{eid}/santa/chat"),
                                   ("POST", "/api/events/{eid}/santa/chat"), ("POST", "/api/events/{eid}/santa/chat/report"),
                                   ("GET", "/api/events/{eid}/invites"), ("POST", "/api/events/{eid}/invites"),
                                   # his own application to a round and his own interview booking
                                   ("POST", "/api/rounds/{rid}/apply"), ("DELETE", "/api/rounds/{rid}/apply"), ("POST", "/api/rounds/{rid}/book")})
# a club's routes keyed by a round, an application, a slot, a join request or a removal: the club they belong to
STUDIO_ROUND_ORG = {"/api/rounds/{rid}": ("rid", "SELECT org_id FROM rounds WHERE id = ?"),
                    "/api/round-apps/{aid}": ("aid", "SELECT r.org_id FROM round_apps a JOIN rounds r ON r.id = a.round_id WHERE a.id = ?"),
                    "/api/round-slots/{sid}": ("sid", "SELECT r.org_id FROM round_slots s JOIN rounds r ON r.id = s.round_id WHERE s.id = ?"),
                    "/api/join-requests/{rid}": ("rid", "SELECT org_id FROM join_requests WHERE id = ?"),
                    "/api/removals/{rid}": ("rid", "SELECT org_id FROM removal_requests WHERE id = ?")}
STUDIO_QUIET = frozenset({("GET", "/api/orgs/{oid}"), ("GET", "/api/events/{eid}"), ("GET", "/api/orgs/{oid}/events"), ("GET", "/api/orgs/{oid}/lent")})
MATCH_SCORE_ROUTE = "/api/matches/{mid}"


def _staff_event_id(con, request: Request, route: tuple[str, str]) -> str:
    if route == ("PUT", MATCH_SCORE_ROUTE):
        mid = request.path_params["mid"]
        if mid.isascii() and mid.isdigit() and len(mid) <= 19 and (eid := logic.tournament.match_event(con, int(mid))):
            return str(eid)
        return ""
    return str(request.path_params.get("eid", ""))


def _studio_route(con, request: Request, route: tuple[str, str], org: int, eid: str) -> bool:
    """A route of this club's Studio: the club's own or one of its events'."""
    if route[1].startswith("/api/orgs/{oid}"):
        return str(request.path_params.get("oid")) == str(org)
    for prefix, (key, sql) in STUDIO_ROUND_ORG.items():
        if route[1] == prefix or route[1].startswith(prefix + "/"):
            x = str(request.path_params.get(key, ""))
            return x.isascii() and x.isdigit() and len(x) < 12 and (r := logic.one(con, sql, int(x))) is not None and r[0] == org
    if route == ("POST", "/api/events/{eid}/cohost/answer"):  # another club's event, this one invited to it
        return eid.isascii() and eid.isdigit() and len(eid) < 12 \
            and logic.one(con, "SELECT 1 FROM event_cohosts WHERE event_id = ? AND org_id = ?", int(eid), org) is not None
    return (route[1].startswith("/api/events/{eid}") or route == ("PUT", MATCH_SCORE_ROUTE)) and eid.isascii() and eid.isdigit() and len(eid) < 12 \
        and logic.one(con, "SELECT 1 FROM events WHERE id = ? AND org_id = ?", int(eid), org) is not None


def _lent_role(con, request: Request, org: int) -> dict:
    """The creator's "view as" in a club's Studio (X-Staff-Role): a level, or one of that club's own roles ("r<id>"),
    whose rights he then acts with (core.can, role_in) instead of the President's; none: its President."""
    r = request.headers.get("x-staff-role") or "president"
    if r in ("president", "vice", "head", "member"):
        return {"lent_role": r}
    t = logic.one(con, "SELECT level, rights FROM org_roles WHERE id = ? AND org_id = ?", int(r[1:]), org) \
        if r[:1] == "r" and r[1:].isascii() and r[1:].isdigit() and len(r) < 12 else None
    if not t:
        raise ApiError("forbidden", "staff")
    return {"lent_role": t["level"], "lent_rights": t["rights"]}


def is_demo(request: Request) -> bool:
    """Google Play's reviewer (web_auth.DEMO_TG_ID): its /api/me names no real person and counts nowhere (after viewer())"""
    return request.state.tg["id"] == web_auth.DEMO_TG_ID


def viewer(request: Request, con: Con) -> Iterator[Viewer]:
    cfg = request.app.state.cfg
    head = request.headers.get("authorization")
    if head is not None:
        tg = auth.check_init_data(head[4:], cfg.bot_token) if head.startswith("tma ") else None
        if not tg:
            raise ApiError("forbidden", "init_data")
        request.state.tg = tg
        v = _upsert(con, tg, cfg.admins)
    else:
        token = request.cookies.get(web_auth.COOKIE, "")
        if not token and request.headers.get("x-kbtu") != "1":
            raise ApiError("forbidden", "init_data")
        _web_csrf(request, cfg.domain)
        u = web_auth.lookup(con, token, cfg.admins)
        demo = u["tg_id"] == web_auth.DEMO_TG_ID  # Google Play's reviewer: PLAY_DEMO on, DEMO_READS alone
        if demo and not cfg.play_demo:
            raise ApiError("unauthorized", "web_session")
        if demo and (request.method not in ("GET", "HEAD") or request.scope["route"].path not in web_auth.DEMO_READS):
            raise ApiError("forbidden", "demo")
        request.state.tg = {"id": u["tg_id"], "username": u["tg_username"]}
        request.state.web_token = token
        # an open app's live line comes back twice in 25 s, all at once after a change: a write each would queue them all
        idle = request.scope["route"].path == "/api/live" and logic.now() - u["last_used_at"] < SEEN_EVERY
        request.state.renew_web_cookie = not idle and web_auth.touch(con, token, u, cfg.admins, SEEN_EVERY)
        if u["tg_id"] in cfg.admins and u["role"] != "admin":
            u = web_auth.lookup(con, token, cfg.admins)
        if logic.account.signin.outgrown(con, u["id"], cfg.admins):
            raise ApiError("unauthorized", "web_session")
        v = Viewer(u["id"], "user", False) if demo else _viewer_user(con, u)  # whatever its row says: nobody in particular
    request.state.account_uid = v.id
    if (caller := logic.core.CALLER.get()) is not None:
        caller["account"] = (v.id, request.state.tg["id"])  # db.tx rechecks under its lock, before any account write
        if head is None:
            caller["web_session"] = u["session_digest"]
        caller["student"] = v.student  # person_ref: the real name beside a nick only for students
        caller["ios"] = "KBTUApp/" in request.headers.get("user-agent", "")  # the iPhone app's web view (WebController.swift)
        caller["uid"] = v.id  # forum.may_touch_ask reads whether I may see a subject's listings (subjects.may_read)
        if not cfg.enable_forum:
            caller["forum_enabled"] = False
        if not cfg.enable_kbtu_signin:
            caller["kbtu_signin_enabled"] = False
        # the find-people forum's own requests surface for its people alone (FORUM, forum_viewer's rule): forum.may_touch_ask
        caller["asks_all"] = cfg.forum and v.role in ("admin", "moderator") or cfg.forum_founder and bool(
            logic.one(con, "SELECT 1 FROM users WHERE id = ? AND is_founder = 1", v.id))
    oid = request.headers.get("x-staff-org")
    staff_eid = request.headers.get("x-staff-event")
    if oid is None and staff_eid is None:
        yield v
        return
    route = (request.method, request.scope["route"].path)
    if route in PERSONAL_EVENT_ROUTES or oid is not None and route in STUDIO_NOT_LENT:
        raise ApiError("forbidden", "staff")
    eid = _staff_event_id(con, request, route) if v.role == "admin" else ""
    if oid is not None:
        # Admin → "an event for a club": the app's admin (never a moderator) makes a club's draft and uploads its cover
        # without a role in it, and may fill it from the club's announcement (the AI, nothing stored). Only these routes; the draft is then run through X-Staff-Event like any other
        o = logic.one(con, "SELECT id FROM orgs WHERE id = ? AND status = 'active'", int(oid)) if oid.isascii() and oid.isdigit() and len(oid) < 12 else None
        # the creator alone acts as the club's President there (core.can, lent_full), so his video uploads too
        full = v.role == "admin" and bool(logic.one(con, "SELECT is_founder FROM users WHERE id = ?", v.id)[0])
        draft = route == ("POST", "/api/photos") or full and route == ("POST", "/api/videos") \
            or route in (("POST", "/api/orgs/{oid}/events"), ("POST", "/api/orgs/{oid}/events/fill")) and str(request.path_params.get("oid")) == oid
        # ...and the creator opens that club's whole Studio from Admin: every route of the club and of its
        # events, as its President; never the club's end or hand-over, nor his own joining or tickets (STUDIO_NOT_LENT)
        studio = full and bool(o) and not draft and _studio_route(con, request, route, o["id"], eid)
        if v.role != "admin" or not o or staff_eid is not None or not (draft or studio):
            raise ApiError("forbidden", "staff")
        v = Viewer(v.id, v.role, v.student, staff_org=o["id"], lent_full=full, **(_lent_role(con, request, o["id"]) if full else {}))
        yield v
        if route[1] in ("/api/photos", "/api/videos"):  # reached only when the upload was kept; the draft itself: logic.staff_create_event
            logic.log_action(con, v.id, "staff_photo" if route[1] == "/api/photos" else "staff_video", f"org:{oid}")
        elif studio and route not in STUDIO_QUIET:  # every write and every read but the club's and its events' cards
            logic.log_action(con, v.id, "staff_studio", f"org:{oid}", json.dumps({"do": f"{route[0]} {route[1]}", **({"event": int(eid)} if eid else {}),
                                                                                  **({"as": request.headers["x-staff-role"]} if v.lent_role != "president" else {})}))
        return
    # Admin → an event: the app's admin acts as its organizers (logic.can, STAFF_RIGHTS), only on that event's own
    # routes and only for this request; anyone else sending it, or on another route, is refused
    e = logic.one(con, "SELECT org_id, created_by FROM events WHERE id = ?", int(eid)) if eid == staff_eid and eid.isascii() and eid.isdigit() and len(eid) < 12 else None
    if not e:
        raise ApiError("forbidden", "staff")
    # the creator runs any event from Admin as its club's President would (core.can, core.role_in), to test it before
    # it goes live; every other admin keeps STAFF_RIGHTS. The one place this is decided
    full = bool(logic.one(con, "SELECT is_founder FROM users WHERE id = ?", v.id)[0])
    v = Viewer(v.id, v.role, v.student, staff_org=e["org_id"], lent_full=full, **(_lent_role(con, request, e["org_id"]) if full else {}))
    yield v
    # reached only when the route answered: every write and every list of people (attendees, a meeting's answers, the
    # volunteers) the owner's log names; the event's own card alone isn't
    # (the creator's: every one, whatever decided it, can() or role_in; as the Studio's X-Staff-Org)
    if (v.used or v.lent_full) and (request.method != "GET" or request.scope["route"].path != "/api/events/{eid}"):
        logic.log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": f"{request.method} {request.scope['route'].path}", **({"full": True, "org": v.staff_org} if v.lent_full else {})}))

def _upsert(con, tg: dict, admins: frozenset[int]) -> Viewer:
    """The Telegram user as our user: created on the first call, names and photo kept fresh."""
    t = logic.now()
    if tg["id"] >= logic.apple.SYNTH:  # never a Telegram ID (52 bits): the Apple-made accounts' range (logic/apple.py)
        raise ApiError("forbidden", "init_data")
    photo = tg.get("photo_url") if str(tg.get("photo_url") or "").startswith("https://t.me/") else None
    fresh = (tg.get("username"), tg.get("first_name") or "", tg.get("last_name") or "", photo)
    dm = int(bool(tg.get("allows_write_to_pm")))
    u = logic.one(con, "SELECT * FROM users WHERE tg_id = ?", tg["id"])
    if u is None:
        lang = str(tg.get("language_code") or "")[:2]
        con.execute("""INSERT OR IGNORE INTO users (tg_id, tg_username, tg_first_name, tg_last_name, tg_photo_url, lang, role, can_dm, created_at, seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (tg["id"], *fresh, lang if lang in ("ru", "kk", "en") else "ru",
                                                     "admin" if tg["id"] in admins else "user", dm, t, t))
        u = logic.one(con, "SELECT * FROM users WHERE tg_id = ?", tg["id"])
        logic.visit(con, u["id"], t)
    elif not u["banned_at"]:  # turned away below: nothing of theirs is written (a deleted account's row stays empty)
        # ADMIN_TG_IDS are always admins (a ban outranks the env); everyone else's role is given in the app
        env = tg["id"] in admins
        role = "admin" if env else u["role"]
        dm = max(dm, u["can_dm"])  # only the bot turns it off (when Telegram says it's blocked)
        if (u["tg_username"], u["tg_first_name"], u["tg_last_name"], u["tg_photo_url"]) != fresh or (role, dm) != (u["role"], u["can_dm"]) \
                or t - u["seen_at"] > SEEN_EVERY or logic.day_of(t) != logic.day_of(u["seen_at"]):
            def fresh_seen() -> None:  # one short transaction, skipped while a burst holds the lock: every GET comes here
                # role and can_dm from the row as it is now, never from the read above: a demotion or ban (or the bot's
                # "blocked") landing in between must not be written back.
                # Only while seen_at is still the one read above: the app's start sends six requests at once, all of
                # them read the old row before any commits, and each would write the same row and visit (6 writes per open);
                # so the first writes, the others find seen_at moved on and write nothing (1 write per open)
                # A recovery can also swap this row's Telegram while we wait: that Telegram's profile stays its own.
                if con.execute("""UPDATE users SET tg_username = ?, tg_first_name = ?, tg_last_name = ?, tg_photo_url = ?,
                    role = CASE WHEN ? AND banned_at IS NULL THEN 'admin' ELSE role END, can_dm = MAX(can_dm, ?), seen_at = ?
                    WHERE id = ? AND seen_at = ? AND tg_id = ?""", (*fresh, int(env), int(bool(tg.get("allows_write_to_pm"))), t, u["id"], u["seen_at"], tg["id"])).rowcount:
                    logic.visit(con, u["id"], t)
            db.maybe(con, fresh_seen)
            u = logic.one(con, "SELECT * FROM users WHERE tg_id = ?", tg["id"])
            if u is None:  # the account was deleted between the two reads: they are someone new
                return _upsert(con, tg, admins)
    return _viewer_user(con, u)


def _viewer_user(con, u) -> Viewer:
    if u["banned_at"]:
        raise ApiError("forbidden", "banned", logic.ban_info(con, u["id"]))
    # a typed-in row (manual, no Microsoft yet) acts as nobody until Microsoft confirms it (Microsoft only)
    s = logic.one(con, "SELECT verified_at FROM students WHERE user_id = ? AND manual = 0", u["id"])
    return Viewer(u["id"], u["role"], s is not None, student_since=s[0] if s else None)


Me = Annotated[Viewer, Depends(viewer)]
ChessId = Annotated[int, PathParam(ge=1, le=2**63 - 1)]


def _web_csrf(request: Request, domain: str) -> None:
    if request.headers.get("x-kbtu") != "1":
        raise ApiError("forbidden", "csrf")
    # Some reads update state too. The custom header excludes cross-site navigations and subresources.
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origin = request.headers.get("origin")
    # Loopback HTTP is accepted only when explicitly configured for local QA.
    local = re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::[0-9]+)?", domain)
    if origin != f"https://{domain}" and not (local and origin == f"http://{domain}"):
        raise ApiError("forbidden", "csrf")
