"""HTTP layer: the app's setup, middleware and error handlers, and the dependencies every route shares (who is calling,
the Telegram initData check, the database connection, capped bodies). The routes themselves are in routes/, one module
per area; find one without reading them: python3 tools/routes.py <text>.

Run from server/:  .venv/bin/uvicorn kbtu.app:create --factory --port 8080
Routes cover what the frontend's Api interface calls (web/src/lib/api/index.ts); new ones come
with the screens that need them. Handlers that only touch SQLite are plain functions (FastAPI runs them in its
thread pool); those that wait on the network (Telegram) are async."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import signal
import sqlite3
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Annotated, Any

import anyio
import httpx  # noqa: F401  (tests swap server.httpx.AsyncClient for the routes' Telegram calls)
from fastapi import Depends, FastAPI, Path as PathParam, Request
from fastapi.datastructures import Default, DefaultPlaceholder
from fastapi.dependencies.utils import get_typed_return_annotation
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from starlette.middleware.gzip import GZipMiddleware

from . import ai, auth, bot, config, db, docs, live, logic, media, server_errors, timings, wallet
from .logic import ApiError, Viewer
from .logic import web_auth

log = logging.getLogger("kbtu.app")
# httpx logs every request URL at INFO, and Telegram's URL carries the bot token
logging.getLogger("httpx").setLevel(logging.WARNING)
# pictures queue here for one of two threads, not in the shared pool: a burst of uploads waiting on media's lock
# inside pool threads would hold all 40 and stall every other request
_imgs = anyio.CapacityLimiter(2)


async def _img(fn, *args):
    return await anyio.to_thread.run_sync(fn, *args, limiter=_imgs)


async def _picture(fn, *args):
    """An uploaded picture through fn (media.save, receipt.take) in _img's threads; not a picture: bad_input."""
    try:
        return await _img(fn, *args)
    except media.BadImage:
        raise ApiError("bad_input", "not_an_image") from None


# on every answer (Aldiyar's report): no type sniffing, HTTPS only, and framed only by Telegram Web (the Mini App runs
# in its iframe) or ourselves; a page with its own stricter CSP (forms, calendar) keeps it
_HEADERS = ((b"x-content-type-options", b"nosniff"), (b"strict-transport-security", b"max-age=31536000"),
            (b"content-security-policy", b"frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"))


class _Secure:
    """Plain ASGI (no BaseHTTPMiddleware: it buffers and costs every request); adds what a response doesn't set itself."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def start(m):
            if m["type"] == "http.response.start":
                have = {k.lower() for k, _ in m.get("headers", ())}
                m = {**m, "headers": [*m.get("headers", ()), *(h for h in _HEADERS if h[0] not in have)]}
            await send(m)
        await self.app(scope, receive, start)


class _DisabledAreas:
    """Refuse disabled namespaces before auth, body parsing or the frontend fallback."""
    def __init__(self, app, paths: tuple[str, ...]):
        self.app = app
        self.paths = frozenset(paths)
        self.prefixes = tuple(path + "/" for path in paths)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            root = scope.get("root_path", "")
            if root and (path == root or path.startswith(root + "/")):
                path = path[len(root):]
            if path in self.paths or path.startswith(self.prefixes):
                return await JSONResponse({"error": "not_found", "message": ""}, status_code=404)(scope, receive, send)
        await self.app(scope, receive, send)


THREADS = 16               # see lifespan
BODY_BYTES = 1_000_000      # a Body(...) route's JSON; uploads and json_body routes keep their own caps
GUEST_LIST_BYTES = 2_000_000  # a guest list's JSON body (logic.guests.LIST_ROWS rows); bigger is refused before it is read
SEEN_EVERY = 600            # refresh users.seen_at and Telegram names at most every 10 min
ANDROID_PACKAGE = "kz.sow.kbtu"  # the Play app (android/twa-manifest.json): fixed for good once published
NAME, STUDENT_ID = logic.NAME, logic.STUDENT_ID  # typed in by the student (no KBTU-password sign-in)


async def read_upload(request: Request, most: int = media.MAX_BYTES) -> bytes:
    """An upload's bytes: the file itself is the body (no multipart), at most `most` (media.MAX_BYTES)."""
    if int(request.headers.get("content-length") or 0) > most:
        raise ApiError("bad_input", "too_big")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > most:
            raise ApiError("bad_input", "too_big")
    return bytes(data)


def json_body(most: int):
    """A JSON body as a dependency, capped at `most` bytes before it is parsed (Body(...) reads it whole first); put it
    after Me, so a stranger's body is never read."""
    async def read(request: Request) -> object:
        try:
            return json.loads(await read_upload(request, most))
        except (ValueError, RecursionError):
            raise ApiError("bad_input") from None
    return read


def same_account(request: Request) -> None:
    """A recovery can swap Telegrams after authentication. Never return the recovered account's data or newly issued
    credentials to an in-flight request from its previous Telegram."""
    if (uid := getattr(request.state, "account_uid", None)) is not None:
        with request.app.state.pool.conn() as con:
            if not logic.one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", uid, request.state.tg["id"]):
                raise ApiError("forbidden", "web_login")


class _Route(APIRoute):
    """Answers go out through pydantic's JSON writer (Rust) instead of FastAPI's jsonable_encoder, which walks every value
    in Python: two thirds of the Afisha's time on a big database (load test). Our answers are plain JSON
    already, so `Any` checks nothing and only changes who writes the bytes."""

    def __init__(self, path: str, endpoint, *, response_model=Default(None), status_code: int | None = None, **kw) -> None:
        if isinstance(response_model, DefaultPlaceholder) and get_typed_return_annotation(endpoint) is None and status_code != 204:
            response_model = Any
        super().__init__(path, endpoint, response_model=response_model, status_code=status_code, **kw)

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request: Request) -> Response:
            started = time.perf_counter()
            try:
                if self.body_field is not None:  # FastAPI reads a Body(...) whole before Me runs: capped first
                    request._body = await read_upload(request, BODY_BYTES)
                response = await handle(request)
                if response.status_code not in (204, 304):
                    same_account(request)
                _web_response(request, response)
                return response
            finally:
                request.app.state.timings.record(request.method, self.path, time.perf_counter() - started)

        return route


# ------------------------------------------------------------ who is calling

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
# a club's recruitment routes keyed by a round, an application or a slot: the club they belong to
STUDIO_ROUND_ORG = {"/api/rounds/{rid}": ("rid", "SELECT org_id FROM rounds WHERE id = ?"),
                    "/api/round-apps/{aid}": ("aid", "SELECT r.org_id FROM round_apps a JOIN rounds r ON r.id = a.round_id WHERE a.id = ?"),
                    "/api/round-slots/{sid}": ("sid", "SELECT r.org_id FROM round_slots s JOIN rounds r ON r.id = s.round_id WHERE s.id = ?")}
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
    """Google Play's reviewer (web_auth.DEMO_TG_ID): its reads leave out people and change nothing (after viewer())"""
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
        demo = u["tg_id"] == web_auth.DEMO_TG_ID  # Google Play's reviewer: PLAY_DEMO on, the catalogue's reads alone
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
        v = Viewer(u["id"], "user", False) if demo else _viewer_user(con, u)  # whatever its row says: nobody in particular
    request.state.account_uid = v.id
    if (caller := logic.core.CALLER.get()) is not None:
        caller["account"] = (v.id, request.state.tg["id"])  # db.tx rechecks under its lock, before any account write
        caller["student"] = v.student  # person_ref: the real name beside a nick only for students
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
    else:
        # ADMIN_TG_IDS are always admins; everyone else's role is given in the app
        env = tg["id"] in admins
        role = "admin" if env and not u["banned_at"] else u["role"]  # a ban outranks the env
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


def _visitor_ip(request: Request) -> str:
    """Who is asking. uvicorn takes X-Forwarded-For only from a private peer (the Dockerfile's --forwarded-allow-ips), so
    a public client address is the real one; Cloudflare's header counts only behind our own proxy (a private or no
    address): a request straight to the origin can't pick its address and get past a per-address cap (Aldiyar's report)"""
    peer = request.client.host if request.client else ""
    try:
        if ipaddress.ip_address(peer).is_global:
            return peer
    except ValueError:  # no address (a test client)
        pass
    return request.headers.get("cf-connecting-ip") or peer


def _attachment(name: str) -> str:
    """A download's name in any script (RFC 6266: an ASCII stand-in, then the UTF-8 one)."""
    from urllib.parse import quote
    plain = re.sub(r"[^A-Za-z0-9 ._-]", "_", name) or "file"
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


def _web_cookie(response: Response, token: str) -> None:
    response.set_cookie(web_auth.COOKIE, token, max_age=web_auth.IDLE if token else 0,
                        secure=True, httponly=True, samesite="lax", path="/")


def _signed_in(token: str | None) -> Response:
    """A sign-in's or sign-out's 204: the session cookie set (an empty token clears it; None leaves it alone)."""
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    if token is not None:
        _web_cookie(response, token)
    return response


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


# an answer no cache keeps, the phone's or one on the way (people's names, contacts, money)
NoStore = Annotated[None, Depends(_no_store)]


def _web_response(request: Request, response: Response) -> None:
    if token := getattr(request.state, "web_token", ""):
        response.headers["Cache-Control"] = "private, no-store"
        if request.state.renew_web_cookie:
            _web_cookie(response, token)


def _mini_app_only(request: Request) -> None:
    if getattr(request.state, "web_token", ""):
        raise ApiError("forbidden", "telegram")


def forum_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """The forum (logic/forum.py) while it's tried out: FORUM=1 the app's staff, FORUM=founder the Creator alone
    (no new policy version then: nobody else is asked anything)."""
    cfg = request.app.state.cfg
    if not (cfg.forum or cfg.forum_founder):
        raise ApiError("not_found")
    if cfg.forum and v.role in ("admin", "moderator"):
        return v
    if cfg.forum_founder and logic.one(con, "SELECT 1 FROM users WHERE id = ? AND is_founder = 1", v.id):
        return v
    raise ApiError("forbidden")


Forum = Annotated[Viewer, Depends(forum_viewer)]


def ask_mod_viewer(request: Request, v: Me, con: Con) -> tuple[Viewer, bool]:
    """The find-people requests' moderation (Admin): the forum's people get all of it; the staff with the subjects'
    cards on (SUBJECTS_FILE) and not the forum's get a subject's listings alone (True: only those)."""
    try:
        return forum_viewer(request, v, con), False
    except ApiError:
        if v.role in ("admin", "moderator") and logic.subjects.on(request.app.state.cfg.subjects_file):
            return subj_reader(request, v, con), True  # the listings are find-people data: a student on the policy in force, as to read them
        raise


AskMod = Annotated[tuple[Viewer, bool], Depends(ask_mod_viewer)]


def subj_reader(request: Request, v: Me, con: Con) -> Viewer:
    """Who is listed on a subject is find-people data (the policy's section 3): read on the policy in force; an earlier
    one gets the in-place gate (forbidden/consent). Check that the feature is on first."""
    logic.subjects.catalogue(request.app.state.cfg.subjects_file)
    logic.need_student(v)
    if not logic.account.accepted(con, v.id, request.app.state.policy):
        raise ApiError("forbidden", "consent")
    return v


def subj_writer(request: Request, v: Me, con: Con) -> Viewer:
    """Listing myself, offering: and a student Microsoft confirmed (others see the name)."""
    subj_reader(request, v, con)
    if logic.one(con, "SELECT manual FROM students WHERE user_id = ?", v.id)["manual"]:
        raise ApiError("need_student")
    return v


SubjRead = Annotated[Viewer, Depends(subj_reader)]
SubjWrite = Annotated[Viewer, Depends(subj_writer)]


def board_on(cfg, v: Viewer) -> bool:
    """The policy's section 12 is in force for this person (BOARD=1 everyone, BOARD=staff the admins and moderators):
    the assistant, an event's sign-up questions, the map's flaws."""
    return cfg.board == "all" or cfg.board == "staff" and v.role in ("admin", "moderator")


def board_viewer(request: Request, v: Me) -> Viewer:
    if not board_on(request.app.state.cfg, v):
        raise ApiError("not_found")
    return v


Board = Annotated[Viewer, Depends(board_viewer)]


def _eu_only() -> None:
    """Keep earlier-policy requests on the EU host until the person accepts the current policy."""
    (logic.core.CALLER.get() or {})["eu"] = True


def _ai_only(usual: tuple[str, ...]) -> tuple[str, ...]:
    return ai.EU_ONLY if (logic.core.CALLER.get() or {}).get("eu") else usual


def _ai_eu() -> dict:
    """For the forum's checks: nothing to add on the usual day."""
    return {"only": ai.EU_ONLY} if (logic.core.CALLER.get() or {}).get("eu") else {}


def board_writer(request: Request, v: Board, con: Con) -> Viewer:
    """Writing on the forum, asking the assistant: someone on an earlier policy is not refused (_eu_only). BOARD=staff
    too: with the forum channel on, the assistant's providers are the policy's in force, so a staff
    member on an earlier version stays on the EU host as a student would."""
    if not logic.account.accepted(con, v.id, request.app.state.policy):
        _eu_only()
    return v


BoardWrite = Annotated[Viewer, Depends(board_writer)]


def fchan_viewer(request: Request, v: Me) -> Viewer:
    """The forum channel (FORUM_CHANNEL): off, none of it is here."""
    if not request.app.state.cfg.forum_channel:
        raise ApiError("not_found")
    return v


FChan = Annotated[Viewer, Depends(fchan_viewer)]


def fchan_writer(request: Request, v: FChan, con: Con) -> Viewer:
    """Posting to the channel: a student Microsoft confirmed (a typed-in ID could be anyone's), on the policy in force
    (public posts, the AI's cross-border look)."""
    logic.need_student(v)
    s = logic.one(con, "SELECT manual FROM students WHERE user_id = ?", v.id)
    if not s or s["manual"]:
        raise ApiError("need_student")
    if not logic.account.accepted(con, v.id, request.app.state.policy):
        _eu_only()
    return v


FChanWrite = Annotated[Viewer, Depends(fchan_writer)]


def vol_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """People the ledger concerns need the current policy or the previous ledger consent during rollout."""
    if logic.vol.concerned(con, v) and not logic.account.accepted(con, v.id, request.app.state.policy):
        s = logic.one(con, "SELECT consent_version FROM students WHERE user_id = ?", v.id)
        if not s or s[0] != logic.account.LEGACY_VOL_POLICY:
            raise ApiError("forbidden", "consent")
    return v


VolMe = Annotated[Viewer, Depends(vol_viewer)]


def appeals_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """Appeals to SG (logic/appeals.py): APPEALS=1 everyone, staff the admins, moderators and SG's people; off: not here."""
    if not logic.appeals.on(con, request.app.state.cfg.appeals, v):
        raise ApiError("not_found")
    return v


Appeals = Annotated[Viewer, Depends(appeals_viewer)]


def ask_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """The help desk (KRI's "Ask a person", logic/appeals.py): ASK=1 everyone, staff the admins, moderators and its people; off: not here."""
    if not logic.appeals.ask_on(con, request.app.state.cfg.ask, v):
        raise ApiError("not_found")
    return v


Asker = Annotated[Viewer, Depends(ask_viewer)]


def reports_viewer(request: Request, v: Me) -> Viewer:
    """Clubs' event reports (logic/evreports.py): REPORTS=1; off, not here (their policy clause comes first)."""
    if not request.app.state.cfg.reports:
        raise ApiError("not_found")
    return v


Reports = Annotated[Viewer, Depends(reports_viewer)]


def library_viewer(request: Request, v: Me) -> Viewer:
    """Library seats (logic/library.py): LIBRARY=1 everyone, staff the app's admins and moderators; off: not here."""
    if not logic.library.on(request.app.state.cfg.library, v):
        raise ApiError("not_found")
    return v


Library = Annotated[Viewer, Depends(library_viewer)]


def library_admin(v: Library) -> Viewer:
    """The admin's library routes whose body is big (the sticker pages): refused before a byte of it is read."""
    logic.core._admin(v)
    return v


LibraryAdmin = Annotated[Viewer, Depends(library_admin)]


def create(cfg: config.Config | None = None) -> FastAPI:
    cfg = cfg or config.load()
    logic.core._SHARED.clear(); logic.profiles._RARITY[0] = 0  # per-worker caches belong to one database (tests make many)
    logic.vol.ORG = cfg.volunteers  # the volunteers ledger's club (VOLUNTEERS); empty: off
    logic.vol.KEY = logic.vol.key(cfg)  # deleted people's import keys, hashed
    # before db.init: its replay drains a deleted account's files left by a crash, and those leave the CDN's cache too
    media.PURGE = (Path(cfg.db_path).resolve().parent / "media", f"https://{cfg.domain}/media/", cfg.cf_zone_id, cfg.cf_purge_token) \
        if cfg.cf_zone_id and cfg.cf_purge_token else None
    def after(con) -> None:
        if not cfg.play_demo:
            web_auth.revoke_demo(con)  # PLAY_DEMO off ends the reviewer's sessions for good, not until it's back on
        logic.replay_deletions(con)
        logic.account.seed_certificate_revocations(con)
        logic.sync_levels(con)  # a new achievement or level counts what students already did
        logic.fill_abbrs(con)
        logic.oversight.drop_stale_admins(con, cfg.admins)
        if cfg.seed:
            logic.seed_schools(con, Path(cfg.db_path).resolve().parent / "media")  # KBTU's schools, once
    db.init(cfg.db_path, after=after)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        # the sync routes' thread pool: anyio's default 40 threads fight over the one GIL (SQLite lets it go on every
        # call): under load a request costs 24 ms of CPU, 10 with 16 threads, twice the requests a second
        # ponytail: one number for every route; a route that blocks long belongs on its own limiter (_imgs) instead
        anyio.to_thread.current_default_thread_limiter().total_tokens = THREADS

        async def report_timings():
            while True:
                await asyncio.sleep(timings.EVERY)
                app.state.timings.flush()

        # the phones waiting for changes are let go on the stop signal itself: uvicorn waits for open requests before
        # this function's end runs. (uvicorn has set its own handler by now; not in the main thread, in tests: no signals)
        loop = asyncio.get_running_loop()
        with contextlib.suppress(ValueError):
            for sig in (signal.SIGTERM, signal.SIGINT):
                def stopping(s, frame, before=signal.getsignal(sig)):
                    loop.call_soon_threadsafe(app.state.live.close)
                    if callable(before):
                        before(s, frame)
                signal.signal(sig, stopping)

        reporter = asyncio.create_task(report_timings())
        task = asyncio.create_task(bot.run(cfg)) if cfg.background else None
        try:
            yield
        finally:
            app.state.live.close()
            reporter.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reporter
            app.state.timings.flush()
        if task:  # the update and the message under way finish (bot.DRAIN), all done before the lock file is let go
            bot.stop()
            try:
                await asyncio.wait_for(asyncio.shield(task), bot.DRAIN + 2)
            except TimeoutError:  # stuck past its own deadline: cancelled, as before stop() existed
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        if http := getattr(app.state, "http", None):
            await http.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.timings = timings.Timings()
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)  # JSON lists; pictures and video are excluded
    disabled = tuple(path for enabled, paths in (
        (cfg.enable_timetable, ("/api/me/schedule",)),
        (cfg.enable_campus_map, ("/api/map",)),
        (cfg.enable_kri, ("/api/assistant",)),
        (cfg.enable_forum, ("/api/forum", "/api/forum-posts", "/api/forum-edits", "/api/forum-replies", "/api/subjects",
                            "/api/me/tg-comment")),
        (cfg.enable_kbtu_signin, ("/api/kbtu/manual", "/api/ms", "/ms/go", "/ms.html")),
        (cfg.enable_mc_smp, ("/api/mc",)),
        (cfg.enable_penpal, ("/api/penpal",)),  # off unless ENABLE_PENPAL=1 (its staff reports stay readable)
        (cfg.enable_chess_tournaments, ("/api/chess/tournaments",)),  # off unless ENABLE_CHESS_TOURNAMENTS=1
    ) if not enabled for path in paths)
    if disabled:
        app.add_middleware(_DisabledAreas, paths=disabled)
    app.add_middleware(_Secure)
    app.router.route_class = _Route
    dist = Path(cfg.web_dist).resolve()
    photos = Path(cfg.db_path).resolve().parent / "media"   # next to the database: one volume to back up
    receipts = Path(cfg.db_path).resolve().parent / "receipts"   # private: never under /media, only through the API
    # the "To calendar" link is signed by one worker and may be opened on another: one key for all, from the env
    logic.seats.ICS_KEY = hmac.new(cfg.token_key, b"kbtu-ics", hashlib.sha256).digest()
    logic.seats.REF_KEY = hmac.new(cfg.token_key, b"kbtu-event-ref", hashlib.sha256).digest()  # "My link"'s code
    logic.ako.KEY = hmac.new(cfg.token_key, b"kbtu-ako", hashlib.sha256).digest()  # an applicant's one-tap invite and bot link
    logic.ako.BOT = cfg.bot_username if cfg.ako_remind else ""  # AKO_REMIND off: no reminders anywhere
    logic.appeals.ASK = cfg.ask  # the bot's help-desk answer message goes only where the desk opens (ASK)
    logic.library.MODE = cfg.library  # LIBRARY: the bot's seat messages go only while it is on
    logic.fchannel_hot.GROW = cfg.forum_grow  # FORUM_GROW: off, the hot notices as before
    logic.pymk.NAMES = cfg.enable_mutual_names  # ENABLE_MUTUAL_NAMES: off, suggestions carry the count alone
    logic.gallery.MODE = cfg.gallery  # GALLERY: who posts to the Gallery ("all", "staff"); empty: the albums alone
    logic.chatsync.POLICY = logic.CONSENT if cfg.chat_sync else ""  # clubs mirrored from their chats (CHAT_SYNC); empty: off
    logic.guests.KEY = hmac.digest(cfg.token_key, b"kbtu-guest-name", "sha256")
    logic.core.MS_AGE_CUTOFF = cfg.ms_age_cutoff or None  # free 1st-year seats by account age: off unless set
    logic.assistant_votes.KEY = hmac.new(cfg.token_key, b"kbtu-assist", hashlib.sha256).digest()  # an answer's topic, signed for its vote
    logic.assistant.DOCS = docs.Index(cfg.docs_db) if cfg.enable_kri and cfg.docs else None
    if logic.assistant.DOCS is not None and not logic.assistant.DOCS.ready():
        log.warning("DOCS is on but %s doesn't open: the assistant answers without the documents", cfg.docs_db)
    logic.profiles.QR_KEY = hmac.new(cfg.token_key, b"kbtu-badge-qr", hashlib.sha256).digest()  # Admin → Awards → Show QR
    passes = wallet.signer(cfg)  # Apple Wallet's badge pass (WALLET_PASS_*); None: off

    # ------------------------------------------------------------ errors

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        response = JSONResponse({**exc.extra, "error": exc.code, "message": exc.message}, status_code=exc.status)
        _web_response(request, response)
        if exc.message in ("web_login", "web_session"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, __: RequestValidationError) -> JSONResponse:
        # FastAPI's default answer echoes the input back, and the input may hold a KBTU password
        return JSONResponse({"error": "bad_input", "message": ""}, status_code=400)

    @app.exception_handler(OverflowError)
    async def too_big(_: Request, __: OverflowError) -> JSONResponse:
        # an id past SQLite's 64-bit integers (only a hand-made request sends one): a bad request, not a crash
        return JSONResponse({"error": "bad_input", "message": ""}, status_code=400)

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> PlainTextResponse:
        route = request.scope.get("route")
        template = route.path if isinstance(route, APIRoute) else "(unmatched)"
        try:
            await anyio.to_thread.run_sync(server_errors.record, pool, template, exc)
        except Exception:
            log.warning("Could not save a server error record")
        return PlainTextResponse("Internal Server Error", status_code=500)

    pool = db.Pool(cfg.db_path)
    app.state.pool, app.state.cfg = pool, cfg  # conn() and viewer() find them there
    app.state.live = live.Live(pool)

    # ------------------------------------------------------------ the routes (routes/)

    policy = logic.CONSENT  # the version in force (logic/account/consents.py)
    ai_on = logic.ai_on(cfg)
    # off (BOARD=staff, FORUM=founder): the visible policy names the EU host alone, so staff-only AI stays on it
    assist_only = ai.ASSIST_PROVIDERS if ai_on else ai.EU_ONLY
    screen_only = ai.PUBLIC_PROVIDERS if ai_on else ai.EU_ONLY
    if cfg.forum_channel and not cfg.tgc_chat:  # a deleted post's copy in its discussion group would stay with the words
        log.warning("FORUM_CHANNEL is set without FORUM_GROUP: deleted posts' copies in its discussion group stay")
    app.state.policy = policy
    from . import routes  # here, not on top: the areas import their shared dependencies from this module
    s = routes.Setup(app, cfg, pool, dist, photos, receipts, passes, policy, ai_on, assist_only, screen_only)
    for area in routes.AREAS:
        area.add(app.router, s)

    return app
