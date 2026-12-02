"""HTTP layer: FastAPI routes over logic.py, the Telegram initData check, sign-in with KBTU, share
cards, and the built frontend with an SPA fallback.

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
import mimetypes
import re
import secrets
import sqlite3
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Any, Literal

import anyio
import httpx
from fastapi import BackgroundTasks, Body, Depends, FastAPI, Header, Path as PathParam, Query, Request
from fastapi.datastructures import Default, DefaultPlaceholder
from fastapi.dependencies.utils import get_typed_return_annotation
from fastapi.routing import APIRoute
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.middleware.gzip import GZipMiddleware

from . import ai, auth, bot, bot_dm, bot_groups, calpage, casting, checkin as qr, config, db, docs, llm, logic, media, mirror, msauth, receipt, roster, texts, video, wallet, webpush
from .logic import ApiError, Viewer, donations
from .logic import chess, web_auth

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
            if self.body_field is not None:  # FastAPI reads a Body(...) whole before Me runs: capped first
                request._body = await read_upload(request, BODY_BYTES)
            response = await handle(request)
            _web_response(request, response)
            return response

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
        request.state.renew_web_cookie = web_auth.touch(con, token, u, cfg.admins, SEEN_EVERY)
        if u["tg_id"] in cfg.admins and u["role"] != "admin":
            u = web_auth.lookup(con, token, cfg.admins)
        v = Viewer(u["id"], "user", False) if demo else _viewer_user(con, u)  # whatever its row says: nobody in particular
    if (caller := logic.core.CALLER.get()) is not None:
        caller["student"] = v.student  # person_ref: the real name beside a nick only for students
        caller["uid"] = v.id  # forum.may_touch_ask reads whether I may see a subject's listings (subjects.may_read)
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
                if con.execute("""UPDATE users SET tg_username = ?, tg_first_name = ?, tg_last_name = ?, tg_photo_url = ?,
                    role = CASE WHEN ? AND banned_at IS NULL THEN 'admin' ELSE role END, can_dm = MAX(can_dm, ?), seen_at = ?
                    WHERE id = ? AND seen_at = ?""", (*fresh, int(env), int(bool(tg.get("allows_write_to_pm"))), t, u["id"], u["seen_at"])).rowcount:
                    logic.visit(con, u["id"], t)
            db.maybe(con, fresh_seen)
            u = logic.one(con, "SELECT * FROM users WHERE id = ?", u["id"])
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
    if v.role != "admin":
        raise ApiError("forbidden")
    return v


LibraryAdmin = Annotated[Viewer, Depends(library_admin)]


def create(cfg: config.Config | None = None) -> FastAPI:
    cfg = cfg or config.load()
    logic.core._SHARED.clear(); logic.profiles._RARITY[0] = 0  # per-worker caches belong to one database (tests make many)
    logic.vol.ORG = cfg.volunteers  # the volunteers ledger's club (VOLUNTEERS); empty: off
    logic.vol.KEY = logic.vol.key(cfg)  # deleted people's import keys, hashed
    def after(con) -> None:
        if not cfg.play_demo:
            web_auth.revoke_demo(con)  # PLAY_DEMO off ends the reviewer's sessions for good, not until it's back on
        logic.replay_deletions(con)
        logic.account.seed_certificate_revocations(con)
        logic.sync_levels(con)  # a new achievement or level counts what students already did
        logic.name_slugs(con)
        logic.fill_abbrs(con)
        logic.oversight.drop_stale_admins(con, cfg.admins)
        logic.refill(con)  # Fill waitlist places made available by startup migrations.
        if cfg.seed:
            logic.seed_schools(con, Path(cfg.db_path).resolve().parent / "media")  # KBTU's schools, once
    db.init(cfg.db_path, after=after)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        # the sync routes' thread pool: anyio's default 40 threads fight over the one GIL (SQLite lets it go on every
        # call): under load a request costs 24 ms of CPU, 10 with 16 threads, twice the requests a second
        # ponytail: one number for every route; a route that blocks long belongs on its own limiter (_imgs) instead
        anyio.to_thread.current_default_thread_limiter().total_tokens = THREADS
        task = asyncio.create_task(bot.run(cfg)) if cfg.background else None
        yield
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
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)  # JSON lists; pictures and video are excluded
    app.add_middleware(_Secure)

    def ai_http() -> httpx.AsyncClient:
        """One client for the AI calls (keep-alive: a new one per request pays DNS and TLS each time)."""
        if getattr(app.state, "http", None) is None:
            app.state.http = httpx.AsyncClient()
        return app.state.http
    app.router.route_class = _Route
    dist = Path(cfg.web_dist).resolve()
    photos = Path(cfg.db_path).resolve().parent / "media"   # next to the database: one volume to back up
    receipts = Path(cfg.db_path).resolve().parent / "receipts"   # private: never under /media, only through the API
    media.PURGE = (photos, f"https://{cfg.domain}/media/", cfg.cf_zone_id, cfg.cf_purge_token) if cfg.cf_zone_id and cfg.cf_purge_token else None
    # the "To calendar" link is signed by one worker and may be opened on another: one key for all, from the env
    logic.seats.ICS_KEY = hmac.new(cfg.token_key, b"kbtu-ics", hashlib.sha256).digest()
    logic.seats.REF_KEY = hmac.new(cfg.token_key, b"kbtu-event-ref", hashlib.sha256).digest()  # "My link"'s code
    logic.ako.KEY = hmac.new(cfg.token_key, b"kbtu-ako", hashlib.sha256).digest()  # an applicant's one-tap invite and bot link
    logic.ako.BOT = cfg.bot_username if cfg.ako_remind else ""  # AKO_REMIND off: no reminders anywhere
    logic.appeals.ASK = cfg.ask  # the bot's help-desk answer message goes only where the desk opens (ASK)
    logic.library.MODE = cfg.library  # LIBRARY: the bot's seat messages go only while it is on
    logic.gallery.MODE = cfg.gallery  # GALLERY: who posts to the Gallery ("all", "staff"); empty: the albums alone
    logic.chatsync.POLICY = logic.CONSENT if cfg.chat_sync else ""  # clubs mirrored from their chats (CHAT_SYNC); empty: off
    logic.guests.KEY = hmac.digest(cfg.token_key, b"kbtu-guest-name", "sha256")
    logic.core.MS_AGE_CUTOFF = cfg.ms_age_cutoff or None  # free 1st-year seats by account age: off unless set
    logic.assistant.KEY = hmac.new(cfg.token_key, b"kbtu-assist", hashlib.sha256).digest()  # an answer's topic, signed for its vote
    logic.assistant.DOCS = docs.Index(cfg.docs_db) if cfg.docs else None  # the university's documents (DOCS; kbtu/docs.py)
    if cfg.docs and not logic.assistant.DOCS.ready():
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

    pool = db.Pool(cfg.db_path)
    app.state.pool, app.state.cfg = pool, cfg  # conn() and viewer() find them there

    # ------------------------------------------------------------ me and sign-in

    policy = logic.CONSENT  # the version in force (logic/account.py)
    ai_on = logic.ai_on(cfg)
    # off (BOARD=staff, FORUM=founder): the visible policy names the EU host alone, so staff-only AI stays on it
    assist_only = ai.ASSIST_PROVIDERS if ai_on else ai.EU_ONLY
    screen_only = ai.PUBLIC_PROVIDERS if ai_on else ai.EU_ONLY
    if cfg.forum_channel and not cfg.tgc_chat:  # a deleted post's copy in its discussion group would stay with the words
        log.warning("FORUM_CHANNEL is set without FORUM_GROUP: deleted posts' copies in its discussion group stay")
    app.state.policy = policy

    def telegram_session(request: Request, con, tg: dict, t: int) -> str:
        v = _upsert(con, tg, cfg.admins)
        logic.guests.claim_username(con, v.id)  # only while Telegram's proof of this username is fresh
        con.execute("UPDATE web_bot_logins SET browser = NULL, tg_id = NULL, profile = NULL WHERE browser = ?",
                    (web_auth._digest(request.cookies.get(web_auth.BOT_COOKIE, "")),))
        return web_auth.issue(con, v.id, request.cookies.get(web_auth.COOKIE, ""), t)

    @app.post("/api/web/login", status_code=204)
    def web_login(request: Request, con: Con, body: dict = Body(...)):
        _web_csrf(request, cfg.domain)
        t = logic.now()
        tg = auth.check_widget(body, cfg.bot_token, t)
        if tg is None:
            raise ApiError("forbidden", "web_login")
        with db.tx(con):
            web_auth.consume(con, tg, t)
            token = telegram_session(request, con, tg, t)
        return _signed_in(token)

    @app.post("/api/web/bot/start")
    def web_bot_start(request: Request, con: Con):
        _web_csrf(request, cfg.domain)
        nonce, cookie = web_auth.bot_start(con, _visitor_ip(request), cfg.token_key, logic.now())
        response = JSONResponse({"nonce": nonce, "url": f"https://t.me/{cfg.bot_username}?start=login_{nonce}"},
                                headers={"Cache-Control": "no-store"})
        response.set_cookie(web_auth.BOT_COOKIE, cookie, max_age=web_auth.BOT_AGE, secure=True, httponly=True, samesite="lax", path="/")
        return response

    @app.post("/api/web/bot/status")
    def web_bot_status(request: Request, con: Con, body: dict = Body(...)):
        _web_csrf(request, cfg.domain)
        t = logic.now()
        with db.tx(con):
            tg = web_auth.bot_consume(con, body.get("nonce"), request.cookies.get(web_auth.BOT_COOKIE, ""), t)
            if tg is None:
                return JSONResponse({"pending": True}, headers={"Cache-Control": "no-store"})
            token = telegram_session(request, con, tg, t)
        response = _signed_in(token)
        response.delete_cookie(web_auth.BOT_COOKIE, secure=True, httponly=True, samesite="lax", path="/")
        return response

    @app.post("/api/web/logout", status_code=204)
    def web_logout(request: Request, con: Con):
        _web_csrf(request, cfg.domain)
        web_auth.revoke(con, request.cookies.get(web_auth.COOKIE, ""))
        return _signed_in("")

    @app.post("/api/web/logout-all", status_code=204)
    def web_logout_all(request: Request, con: Con, v: Me):
        _web_csrf(request, cfg.domain)
        web_auth.revoke_all(con, v.id)
        if getattr(request.state, "web_token", ""):
            request.state.renew_web_cookie = False
            return _signed_in("")
        return _signed_in(None)

    # ------------------------------------------------------------ the iPhone app (logic/apple.py, ios/)

    def apple_subject(body: dict) -> str:
        if not cfg.ios_bundle:
            raise ApiError("not_found")
        sub = logic.apple.subject(body.get("token"), body.get("nonce"), cfg.ios_bundle, logic.now())
        if sub is None:
            raise ApiError("forbidden", "web_login")
        return sub

    def web_only(request: Request) -> str:
        """The session these routes act on; a Mini App is Telegram already and has no session of ours"""
        if not (token := getattr(request.state, "web_token", "")):
            raise ApiError("forbidden", "telegram")
        return token

    @app.post("/api/web/apple", status_code=204)
    def web_apple(request: Request, con: Con, body: dict = Body(...)):
        """Sign in with Apple: the account its Apple ID reaches, made now when it has none (its consent at the button)"""
        _web_csrf(request, cfg.domain)
        sub, t = apple_subject(body), logic.now()
        with db.tx(con):
            uid = logic.apple.sign_in(con, body, sub, str(body.get("lang") or ""), t)
            _viewer_user(con, logic.one(con, "SELECT * FROM users WHERE id = ?", uid))  # banned: refused, with why
            web_auth.forget(con, t)
            token = web_auth.issue(con, uid, request.cookies.get(web_auth.COOKIE, ""), t)
        return _signed_in(token)

    @app.post("/api/me/logins/apple", status_code=204)
    def link_apple(con: Con, v: Me, body: dict = Body(...)):
        sub = apple_subject(body)
        with db.tx(con):
            logic.apple.link_apple(con, v.id, body, sub, logic.now())

    @app.delete("/api/me/logins/apple", status_code=204)
    def unlink_apple(request: Request, con: Con, v: Me):
        token = getattr(request.state, "web_token", "")
        with db.tx(con):
            logic.apple.unlink_apple(con, v.id, web_auth._digest(token) if token else None)

    @app.get("/api/me/logins/telegram")
    def telegram_start(request: Request, v: Me, state: str = "", ios: int = 0):
        web_only(request)
        return {"url": logic.apple.telegram_start(cfg.bot_token, cfg.domain, state, bool(ios))}

    @app.get("/api/web/telegram")
    def telegram_sign_in_start(state: str = ""):
        """The iPhone app's entrance: Telegram's sign-in page in the system's sign-in sheet (a popup in the web view loses
        window.opener on iOS 17.5+), back through /tg-back; the proof then signs in at /api/web/login like the widget's"""
        return {"url": logic.apple.telegram_start(cfg.bot_token, cfg.domain, state, True)}

    @app.get("/tg-back")
    def telegram_back():
        """Telegram's return into the iPhone app's sign-in sheet (logic/apple.py APP_SCHEME); the proof stays in the
        fragment, so no Referer or log carries it"""
        return Response(logic.apple.TG_BACK_HTML, media_type="text/html; charset=utf-8", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Security-Policy": logic.apple.TG_BACK_CSP})

    @app.post("/api/me/logins/telegram", status_code=204)
    def link_telegram(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """Telegram's proof (its sign-in page's #tgAuthResult) put on my Apple-made account: the bot can write to me then"""
        old, t = web_only(request), logic.now()
        tg = auth.check_widget(body, cfg.bot_token, t)
        if tg is None:
            raise ApiError("forbidden", "web_login")
        with db.tx(con):
            web_auth.consume(con, tg, t)
            push = logic.rows(con, "SELECT token, provider, consent FROM push_devices WHERE session = ?", web_auth._digest(old))
            logic.apple.link_telegram(con, v.id, tg, t)  # every session of mine ends here (the tg_id trigger)
            token = web_auth.issue(con, v.id, old, t)
            logic.apple.keep_devices(con, v.id, push, web_auth._digest(token), t)
        request.state.renew_web_cookie = False
        return _signed_in(token)

    @app.post("/api/me/devices", status_code=204)
    def add_device(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """This iPhone's push token for my session here (it ends with the session)"""
        if not cfg.ios_bundle:
            raise ApiError("not_found")
        token = web_only(request)
        with db.tx(con):
            logic.apple.add_device(con, v.id, web_auth._digest(token), body, logic.now())

    @app.get("/api/me/webpush")
    def webpush_state(request: Request, con: Con, v: Me):
        """The Android app's push (webpush.py): the key to subscribe with, and whether this session has a subscription"""
        if not webpush.on(cfg):
            raise ApiError("not_found")
        on = logic.one(con, "SELECT 1 FROM push_devices WHERE session = ? AND provider = 'webpush' AND dead_at IS NULL",
                       web_auth._digest(web_only(request)))
        return {"key": webpush.public_key(cfg), "on": bool(on)}

    @app.post("/api/me/webpush", status_code=204)
    def add_webpush(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """This browser's push subscription for my session here (it ends with the session), its consent with it"""
        if not webpush.on(cfg):
            raise ApiError("not_found")
        if body.get("consent") != webpush.CONSENT:
            raise ApiError("forbidden", "push_consent")  # not "consent": the web's main policy gate answers that one
        token, sub = web_only(request), webpush.sub_token(body)
        with db.tx(con):
            logic.apple.save_device(con, v.id, web_auth._digest(token), sub, "webpush", webpush.CONSENT, logic.now())

    @app.delete("/api/me/devices", status_code=204)
    def drop_device(request: Request, con: Con, v: Me):
        """Notifications off (iOS Settings, the Android app's switch): this session's push token or subscription goes
        (with its provider off too: a way out)"""
        token = web_only(request)
        with db.tx(con):
            logic.apple.drop_device(con, v.id, web_auth._digest(token))

    def kri_google(con, v: Viewer) -> bool:
        """Google may answer this student's assistant first, once they say yes: its key, ASSIST_LEAD unset or google
        (off: the operator's kill switch), the assistant open to them, the policy that names Google in force (ai_on) and
        agreed to by them (an earlier version stays on the EU host, board_writer). eu_ai checks the host list again."""
        return bool(cfg.gemini_key) and cfg.assist_lead in ("", "google") and ai_on and bool(v.student) \
            and board_on(app.state.cfg, v) and logic.account.accepted(con, v.id, app.state.policy)

    def me_payload(request: Request, con: Con, v: Me, *, report_log: bool = False):
        demo = is_demo(request)  # the reviewer sees no real person: no support contacts, no donation number
        web = bool(getattr(request.state, "web_token", ""))
        lg = logic.apple.logins(con, v.id)
        if not web:
            logic.guests.claim_username(con, v.id)  # a guest list's ticket by Telegram username, at once
        reports = {}
        if cfg.reports:
            with db.tx(con, write=False):
                summary = logic.evreports.summary(con, v)
                reports = {"reports": summary}
                if report_log:
                    reports["reportLog"] = logic.evreports.own_log(con, v) if summary["consent"] else []
        return logic.me(con, v) | {"consentNow": policy, "board": board_on(app.state.cfg, v), "support": [] if demo else logic.account.support(con),
                                   **({"consentAccepted": True} if demo else {}),
                                   # outside Telegram: which sign-ins reach this account (Settings links the other one)
                                   **({"logins": lg} if web or lg["apple"] else {}),  # the Mini App too once Apple is linked: a link from a borrowed session is seen and undone there
                                   **({"forumChannel": True} if app.state.cfg.forum_channel else {}),
                                   # my badge as an Apple Wallet pass: a link to it (no link: no button)
                                   **({"wallet": x} if passes and not demo and (x := wallet.link(cfg, con, v.id)) else {}),
                                   **({"subjects": True} if v.student and logic.subjects.on(cfg.subjects_file) else {}),  # the subjects' cards
                                   **reports,
                                   "teams": logic.evteams.summary(con, v),  # team events' own consent (evteams.CONSENT)
                                   # Google may answer my assistant first: absent, it can't; else my own yes (assistant.GOOGLE_YES)
                                   **({"kriGoogle": logic.assistant.google_yes(con, v.id)} if kri_google(con, v) else {}),
                                   # the voluntary support page's number: shown, never recorded (no env: no key, no row)
                                   **({"donate": app.state.cfg.donate_phone} if app.state.cfg.donate_phone and not demo else {}),
                                   **({"tgComment": True} if cfg.tgc_chat and logic.tgcomments.saved(con, v) else {}),
                                   **({"vol": x} if (x := logic.vol.summary(con, v)) else {}),
                                   **({"appeals": logic.appeals.summary(con, v)} if logic.appeals.on(con, cfg.appeals, v) else {}),
                                   **({"ask": logic.appeals.ask_summary(con, v)} if logic.appeals.ask_on(con, cfg.ask, v) else {}),
                                   **({"library": logic.library.summary(con, v)} if logic.library.on(app.state.cfg.library, v) else {})}

    async def app_chats(uid: int, tg: int) -> None:
        """After /api/me's answer: am I in the app's channel and group (logic/appchats.py, once a day at most)."""
        got = await logic.appchats.look(lambda m, p: bot._call(cfg, ai_http(), m, p, 0), tg)
        if got:
            with app.state.pool.conn() as con:
                await run_in_threadpool(logic.appchats.save, con, uid, got)

    @app.get("/api/me")
    def get_me(request: Request, con: Con, v: Me, response: Response, later: BackgroundTasks,
               report_log: Annotated[bool, Query(alias="reportLog")] = True, platform: str | None = None, app: str | None = None):
        logic.account.seen_platform(con, v.id, platform, app)  # no extra request: the app's own /api/me says it
        if cfg.background and cfg.bot_token and (tg := db.maybe(con, logic.appchats.due, con, v.id)):
            later.add_task(app_chats, v.id, tg)
        if cfg.reports:
            response.headers["Cache-Control"] = "private, no-store"
        if not hasattr(request.state, "web_token"):  # Telegram's signed data, never a browser session's stored username
            logic.account.dmp_bind(con, request.state.tg)
        return me_payload(request, con, v, report_log=report_log)

    @app.patch("/api/me")
    def patch_me(con: Con, v: Me, body: dict = Body(...)):
        return logic.update_me(con, v, body)

    @app.get("/api/me/delete")
    def delete_info(con: Con, v: Me):
        return logic.delete_info(con, v)

    @app.post("/api/me/delete")
    def ask_delete(con: Con, v: Me, body: dict | None = Body(None)):
        """Deleting my account: in a week, with the way back meanwhile (logic.ask_delete); the bot's round runs it (outbox.send_due)."""
        return logic.ask_delete(con, v, (body or {}).get("photos") is True)

    @app.post("/api/me/consent")
    def consent(request: Request, con: Con, v: Me, body: dict = Body(...)):
        logic.consent(con, v, body.get("version"), policy)
        return me_payload(request, con, v)  # the app replaces its Me, while the personal report log lives separately

    @app.post("/api/me/dm")
    def dm_on(request: Request, con: Con, v: Me, body: dict | None = Body(None)):
        _mini_app_only(request)
        return logic.dm_on(con, v, (body or {}).get("event"))

    @app.post("/api/donate/stars")
    async def donate_stars(request: Request, con: Con, v: Me, body: dict = Body(...)):
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0]
        return {"url": await logic.stars.invoice(cfg, ai_http(), request.state.tg["id"], lang, body.get("amount"))}

    @app.get("/api/donate")
    def donate_mine(con: Con, v: Me, _: NoStore):
        return donations.mine(con, v)

    @app.get("/api/sponsors")
    def sponsors(con: Con, v: Me, _: NoStore):
        return donations.listing(con)

    @app.put("/api/donate/consent")
    def sponsor_consent(request: Request, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return donations.answer(con, v, request.state.tg["id"], body)

    @app.put("/api/donate/amount")
    def sponsor_amount(request: Request, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return donations.answer(con, v, request.state.tg["id"], body, "amount")

    @app.post("/api/donate/receipt")
    async def donate_receipt(request: Request, con: Con, v: Me, _: NoStore, consent: str = ""):
        payer = request.state.tg["id"]
        await run_in_threadpool(donations.receipt_open, con, v, payer, cfg, consent)
        data = await read_upload(request)
        saved, read = await _picture(receipt.take, data, receipts, secrets.token_bytes(32))

        def keep():
            try:
                return donations.add_receipt(con, v, payer, cfg, saved, read, consent)
            except Exception:
                media.drop(receipts, [] if logic.one(con, "SELECT 1 FROM files WHERE path = ? AND kind = 'receipt'", saved["path"]) else [saved["path"]])
                raise
        return await run_in_threadpool(keep)

    @app.get("/api/donate/receipts/{did}/image")
    def donation_image(did: int, con: Con, v: Me):
        return FileResponse(receipts / f"{donations.image_path(con, v, did)}.webp", media_type="image/webp",
                            headers={"Cache-Control": "private, no-store"})

    @app.get("/api/admin/donations")
    def donation_queue(con: Con, v: Me, _: NoStore):
        return donations.queue(con, v)

    @app.post("/api/admin/donations/{did}/review", status_code=204)
    def donation_review(did: int, con: Con, v: Me, body: dict = Body(...)):
        donations.review(con, v, did, body)

    @app.post("/api/me/dmp-hi", status_code=204)  # DMP's one-time hello left for Microsoft (me.dmpHi)
    def dmp_hi(con: Con, v: Me):
        logic.account.dmp_greeted(con, v)

    @app.post("/api/me/keep")
    def keep_me(con: Con, v: Me):
        return logic.keep_me(con, v)

    # ------------------------------------------------------------ admin: clubs and their teams

    @app.get("/api/admin/orgs")
    def admin_orgs(con: Con, v: Me):
        return logic.admin_orgs(con, v)

    @app.get("/api/admin/orgs/{oid}/events")
    def admin_org_events(oid: int, con: Con, v: Me):
        return logic.admin_org_events(con, v, oid)

    @app.post("/api/admin/orgs")
    def admin_create_org(con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_create_org(con, v, body)

    @app.post("/api/admin/orgs/{oid}/president-link")
    def admin_president_link(oid: int, con: Con, v: Me):
        return logic.president_link(con, v, oid)  # the QR the admin shows a President face to face

    @app.put("/api/admin/orgs/{oid}/hidden")
    def admin_hide_org(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_hide_org(con, v, oid, bool(body.get("hidden")))

    @app.put("/api/admin/orgs/{oid}/award")
    def admin_set_award(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_set_award(con, v, oid, body)  # KBTU Awards: {year, title, on}

    @app.put("/api/admin/orgs/{oid}/role")
    def admin_set_role(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_set_role(con, v, oid, body)

    @app.post("/api/kbtu/manual")
    def kbtu_manual(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """After Microsoft, someone new types the student ID and year (Microsoft knows neither: KBTU leaves employeeId
        empty), so the ID is the student's word, tied to a real @kbtu.kz account. Microsoft only
        no pending Microsoft sign-in, no account. An ID held by a typed-in row with no Microsoft goes
        to the Microsoft one; held by a Microsoft-confirmed one, it's refused and sorted without admins (id_clash)."""
        _mini_app_only(request)
        consent = str(body.get("consentVersion") or "")
        sid = str(body.get("studentId") or "").strip().upper()
        course = logic.course_of(sid)  # the ID says the year (else a typed "1" takes free first-year seats); None: a year ahead
        ms = logic.ms_pending(con, v.id)
        # the account's names when Microsoft has them (ms_link writes them anyway); typed only where it has none
        names = [(" ".join(str((ms or {}).get(m) or "").split())[:40], " ".join(str(body.get(k) or "").split()))
                 for m, k in (("first", "firstName"), ("last", "lastName"))]
        first, last = (mine or typed for mine, typed in names)
        if consent != policy:
            raise ApiError("bad_input", "consent")  # an app opened before the policy changed: it says to reopen
        if ms and logic.account.staff_ok(con, v.id, ms):  # the creator's staff (kbtu.admin staff-ok): no student ID, the policy accepted
            if not all(mine or NAME.fullmatch(typed) for mine, typed in names):
                raise ApiError("bad_input")
            with db.tx(con):
                if logic.one(con, "SELECT 1 FROM students WHERE user_id = ?", v.id):
                    raise ApiError("conflict", "verified")
                ms = logic.ms_pending(con, v.id)
                if not ms or not logic.account.staff_ok(con, v.id, ms):
                    raise ApiError("forbidden", "ms_first")
                if logic.one(con, "SELECT 1 FROM students WHERE ms_oid = ?", ms["oid"]):
                    raise ApiError("conflict", "linked")
                logic.account.staff_row(con, v.id, first, last, consent=consent)
                logic.ms_link(con, v.id, ms)
                logic.log_action(con, v.id, "staff_sign_in", f"user:{v.id}")
            return logic.me(con, Viewer(v.id, v.role, True))
        if not (all(mine or NAME.fullmatch(typed) for mine, typed in names) and STUDENT_ID.fullmatch(sid)
                and isinstance(course, int) and not isinstance(course, bool) and 1 <= course <= 6):
            raise ApiError("bad_input")
        if not ms:
            raise ApiError("forbidden", "ms_first")
        now = logic.now()
        with db.tx(con):
            if logic.one(con, "SELECT 1 FROM students WHERE user_id = ?", v.id):
                raise ApiError("conflict", "verified")  # a row already: Microsoft confirms it, nothing to type
            ms = logic.ms_pending(con, v.id)
            if not ms:
                raise ApiError("forbidden", "ms_first")
            if logic.one(con, "SELECT 1 FROM students WHERE ms_oid = ?", ms["oid"]):
                raise ApiError("conflict", "linked")  # that Microsoft account got linked to another Telegram meanwhile
            taken = logic.one(con, "SELECT user_id, manual, ms_oid FROM students WHERE student_id = ?", sid)
            held = taken and not (taken["manual"] and taken["ms_oid"] is None)
            if held:
                logic.id_clash(con, sid, v.id, taken["user_id"])  # the holder asked to check theirs; I hear once it's freed
            if taken and not held:
                for t in ("students", "schedule_classes"):  # typed in, never confirmed: gives way (as admin.py unlink)
                    con.execute(f"DELETE FROM {t} WHERE user_id = ?", (taken["user_id"],))
            if not held:
                con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at, verified_at,
                        synced_at, manual) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""", (v.id, sid, first, last, course, consent, now, now, now))
                logic.ms_link(con, v.id, ms)
                qr.became_student(con, v.id)  # a QR scan waiting for the sign-up counts now
        if held:  # after the commit: the admins' message stays
            raise ApiError("conflict", "sid_taken")  # someone with a real account holds it: the admin sorts it out
        return logic.me(con, Viewer(v.id, v.role, True))

    # ------------------------------------------------------------ check-in by a QR on a big screen (checkin.py)

    # the laptop (no Telegram): a pairing code, then what to show; its secret in a header, never in a URL
    @app.post("/api/screen/pair")
    def screen_pair(request: Request, con: Con):
        return {**qr.pair(con, cfg.token_key, _visitor_ip(request)), "bot": f"https://t.me/{cfg.bot_username}?startapp="}

    @app.get("/api/screen")
    def screen_show(con: Con, x_screen: str = Header("")):
        return {**qr.screen(con, cfg.token_key, x_screen), "bot": f"https://t.me/{cfg.bot_username}?startapp="}

    # the organizer's phone: pair a screen, run the session, the list
    @app.get("/api/screens")
    def screen_sessions(con: Con, v: Me):
        return qr.sessions(con, cfg.token_key, v)

    @app.post("/api/screens/bind")
    def screen_bind(con: Con, v: Me, body: dict = Body(...)):
        sid = body.get("session")
        return qr.bind(con, cfg.token_key, v, str(body.get("code") or ""), int(sid) if isinstance(sid, int) else None)

    @app.post("/api/orgs/{oid}/screens")
    def club_screen(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.club_new(con, cfg.token_key, v, oid, body.get("title"), body.get("who", "club"))

    @app.post("/api/events/{eid}/screen")
    def event_screen(eid: int, con: Con, v: Me):
        return qr.for_event(con, cfg.token_key, v, eid)

    # an event's team marked (checkin.crew): the one there is (GET), made with who is expected (POST)
    @app.get("/api/events/{eid}/crew-screen")
    def crew_screen(eid: int, con: Con, v: Me):
        return qr.crew(con, cfg.token_key, v, eid)

    @app.post("/api/events/{eid}/crew-screen")
    def crew_screen_new(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.crew(con, cfg.token_key, v, eid, body.get("who", "club"), body.get("title"))

    # the Mark screen: the team's list by department, marked by hand (checkin.team); whom the event's door records
    @app.get("/api/events/{eid}/door-team")
    def team_list(eid: int, con: Con, v: Me):
        return qr.team(con, v, eid)

    @app.post("/api/events/{eid}/door-team")
    def team_mark(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.team_mark(con, v, eid, body.get("key"), body.get("on") is not False)

    @app.put("/api/events/{eid}/audience")
    def door_audience(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.set_audience(con, v, eid, body.get("audience"))

    @app.post("/api/screens/{sid}/grant")
    def screen_grant(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.grant_all(con, v, sid, body.get("code"))

    @app.post("/api/screens/{sid}/badge")
    def screen_badge(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.badge(con, v, sid, body.get("qr"))

    @app.get("/api/screens/{sid}/people")
    def screen_people(sid: int, con: Con, v: Me):
        return qr.people(con, v, sid)

    @app.get("/api/screens/{sid}")
    def meetup_session(sid: int, con: Con, v: Me):
        return qr.meetup_session(con, cfg.token_key, v, sid)

    @app.get("/api/screens/{sid}/scans")
    def meetup_scans(sid: int, con: Con, v: Me, before: int | None = None):
        return qr.meetup_scans(con, v, sid, before)

    @app.post("/api/screens/{sid}/scans/{uid}")
    def meetup_decide(sid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.meetup_decide(con, v, sid, uid, body.get("add"))

    @app.post("/api/screens/{sid}/csv")
    def screen_csv_link(sid: int, con: Con, v: Me):
        return qr.csv_link(con, cfg.token_key, v, sid)

    # helpers, let in by a QR (checkin.py)
    @app.post("/api/screens/helper")
    def screen_helper(con: Con, v: Me, body: dict = Body(...)):
        return qr.helper(con, cfg.token_key, v, str(body.get("p") or ""), body.get("join") is True)

    @app.post("/api/screens/{sid}/helpers")
    def screen_hand(sid: int, con: Con, v: Me):
        return qr.hand(con, cfg.token_key, v, sid)

    @app.delete("/api/screens/{sid}/helpers")
    def screen_hands_off(sid: int, con: Con, v: Me):
        return qr.hands_off(con, cfg.token_key, v, sid)

    @app.post("/api/screens/{sid}/{act}")
    def screen_act(sid: int, act: str, con: Con, v: Me):
        return qr.control(con, cfg.token_key, v, sid, act)

    @app.get("/api/screen/{sid}/csv")
    def screen_csv(sid: int, e: int, k: str, con: Con):
        return Response(qr.export(con, cfg.token_key, sid, e, k), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="checkin-{sid}.csv"', "Cache-Control": "no-store"})

    @app.post("/api/checkin")
    def checkin_scan(con: Con, v: Me, body: dict = Body(...)):
        return qr.mark(con, cfg.token_key, v, str(body.get("p") or ""))

    @app.post("/api/ms/start")
    def ms_start(request: Request, v: Me):
        """The Microsoft sign-in link for me (msauth.py); the Mini App opens it outside Telegram"""
        _mini_app_only(request)
        return {"url": msauth.start(cfg.token_key, v.id, cfg.domain)}

    @app.get("/ms/go")
    def ms_go(state: str = ""):
        """The app's sign-in link opens here: a random PKCE verifier into this browser's cookie, then on to Microsoft"""
        if not msauth.state_uid(cfg.token_key, state):
            return RedirectResponse("/ms.html", status_code=302)  # not ours or stale: ms.html says it didn't work
        verifier = secrets.token_urlsafe(48)
        r = RedirectResponse(msauth.link(state, verifier, cfg.domain), status_code=302, headers={"Cache-Control": "no-store"})
        r.set_cookie(msauth.COOKIE, verifier, max_age=msauth.TTL, secure=True, httponly=True, samesite="lax", path="/")
        return r

    @app.get("/api/ms/verifier")
    def ms_verifier(request: Request, state: str, con: Con):
        """The PKCE verifier (this browser's, from /ms/go) and whose Telegram the link is for: ms.html asks "link to
        <name>?" first, so a sign-in link forwarded to someone else can't tie their KBTU account to the sender's Telegram unseen"""
        uid = msauth.state_uid(cfg.token_key, state)
        u = logic.one(con, "SELECT tg_first_name, tg_last_name, tg_username FROM users WHERE id = ?", uid) if uid else None
        verifier = request.cookies.get(msauth.COOKIE, "")
        if not u or not verifier:
            raise ApiError("not_found")  # a stale link, or a code brought to another browser: ms.html says "expired"
        name = f"{u['tg_first_name']} {u['tg_last_name']}".strip()
        if u["tg_username"]:
            name = f"{name} (@{u['tg_username']})".strip()
        return {"verifier": verifier, "name": name}

    @app.post("/api/ms/finish")
    async def ms_finish(body: dict = Body(...)):
        """/ms.html's last step: the state says who asked, the token who signed in. A student already in the app is
        confirmed; someone new is remembered until they type their student ID and year (kbtu_manual)."""
        state = str(body.get("state") or "")
        uid = msauth.state_uid(cfg.token_key, state)
        who = await msauth.identity(str(body.get("token") or "")) if uid else None
        if not who or who.get("refused") == "app":
            raise ApiError("forbidden", "ms")
        if who.get("refused"):
            raise ApiError("forbidden", "not_kbtu")  # a guest in KBTU's directory, or no @kbtu.kz login
        return await run_in_threadpool(_ms_finish, uid, who, state)

    def _ms_finish(uid: int, who: dict, state: str) -> dict:
        with pool.conn() as con, db.tx(con):
            if not con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (f"ms_used:{state[-16:]}", str(logic.now()))).rowcount:
                raise ApiError("forbidden", "ms")  # each link once
            # not applied here: the Mini App of the Telegram that started it takes it (/api/ms/claim)
            return {"claim": logic.ms_hold(con, uid, who)}

    @app.post("/api/ms/release", status_code=204)
    def ms_release(con: Con, body: dict = Body(...)):
        """/ms.html's "Doesn't open?" then "Link": the browser holds the one-time secret, so only who signed in can say it"""
        logic.ms_release(con, str(body.get("claim") or ""))

    @app.post("/api/ms/claim")
    def ms_claim(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """The app's ms_<secret> start link from /ms.html: the sign-in lands only on the Telegram that asked for it. With
        no secret (the app, back in sight): mine that the browser released"""
        _mini_app_only(request)
        logic.ms_claim(con, v, str(body.get("claim") or ""))
        return {"ok": True}

    # ------------------------------------------------------------ the clubs' rosters (roster.py)

    @app.post("/api/roster/seen", status_code=204)
    def roster_seen(con: Con, v: Me):
        roster.seen(con, v.id)

    @app.post("/api/roster/{rid}/claim", status_code=204)
    def roster_claim(rid: int, con: Con, v: Me):
        logic.need_student(v)
        roster.claim(con, v.id, rid)

    @app.get("/api/roster/requests")
    def roster_requests(con: Con, v: Me, org: int | None = None):
        return logic.roster_requests(con, v, org)

    @app.post("/api/roster/requests/{rid}", status_code=204)
    def roster_decide(rid: int, con: Con, v: Me, body: dict = Body(...)):
        if not isinstance(body.get("ok"), bool):
            raise ApiError("bad_input")
        roster.decide(con, v, rid, body["ok"])

    @app.get("/api/me/schedule")
    def my_schedule(con: Con, v: Me):
        return logic.schedule(con, v)

    @app.delete("/api/me/schedule", status_code=204)
    def drop_my_schedule(con: Con, v: Me):
        logic.drop_my_schedule(con, v)

    # ------------------------------------------------------------ events

    @app.get("/api/events")
    def list_events(request: Request, con: Con, v: Me, frm: int | None = Query(None, alias="from"), to: int | None = None,
            org: int | None = None):
        return logic.events(con, v, frm, to, org, sweep=not is_demo(request))

    @app.get("/api/events/past")
    def list_past(con: Con, v: Me, org: int | None = None, mine: bool = False, attended: bool = False):
        return logic.past_events(con, v, org, mine, attended)

    @app.get("/api/gallery")
    def gallery(con: Con, v: Me, before: int | None = Query(None, ge=0, lt=1 << 62), limit: int = Query(logic.gallery.PAGE, ge=1, le=logic.gallery.PAGE),
            topic: str | None = Query(None, max_length=16)):
        return logic.gallery.feed(con, v, before, limit, topic)

    posting: set[int] = set()  # people with a Gallery or document upload under way

    @contextlib.contextmanager
    def one_upload(uid: int) -> Iterator[None]:
        """One upload at a time per person (the picture workers are shared with receipts and avatars), counted before the work.
        ponytail: per worker process; a meta row as the lock if one person's parallel uploads over workers ever matter"""
        if uid in posting:
            raise ApiError("rate_limited", "busy")
        posting.add(uid)
        try:
            yield
        finally:
            posting.discard(uid)

    @app.post("/api/gallery")
    async def post_gallery_photo(request: Request, con: Con, v: Me, event: int | None = Query(None, ge=1, lt=1 << 62),
            topic: str | None = Query(None, max_length=16), place: str | None = Query(None, max_length=8),
            consent: str | None = Query(None, max_length=12)):
        """A photo into the Gallery (GALLERY), the file is the body as in /api/photos; `event`: into its album too;
        `topic` (gallery.TOPICS): an old bundle's theme; `place` (gallery.PLACES): where the phone says it was taken."""
        with one_upload(v.id):
            await run_in_threadpool(logic.gallery.check, con, v, event, topic, place, consent)  # a plain no costs no upload
            data = await read_upload(request)
            await run_in_threadpool(logic.gallery.attempt, con, v, event, topic, place, consent)
            saved = await _picture(media.save_gallery, data, photos)
            try:
                return await run_in_threadpool(logic.gallery.post, con, v, saved, event, topic, place, consent)
            except ApiError:  # refused on the second look (the flag, the album filled): no file left behind without a row
                if logic.photo_free(con, saved["path"]):
                    media.drop(photos, [saved["path"]])
                raise

    @app.delete("/api/gallery/{fid}", status_code=204)
    def drop_gallery_photo(fid: int, con: Con, v: Me):
        media.drop(photos, logic.gallery.delete_mine(con, v, fid))

    @app.post("/api/me/unlocked")
    def seen_unlock(con: Con, v: Me, body: dict = Body(...)):
        logic.seen_unlock(con, v, body.get("code"), body.get("level"))
        return {"unlocked": logic.unlocked(con, v)}

    @app.post("/api/me/anthem")  # heard start to finish without skipping (the anthem sheet): the award, once
    def anthem_heard(con: Con, v: Me):
        return {"unlocked": logic.anthem_heard(con, v)}

    @app.post("/api/referral", status_code=204)
    def refer(con: Con, v: Me, body: dict = Body(...)):
        logic.refer(con, v, body.get("code"))

    @app.post("/api/me/calendar")
    def my_calendar(con: Con, v: Me):
        """My calendar feed: the page that subscribes any phone (calpage.py) and the feed itself ("add by URL")."""
        t = logic.cal_token(con, v)
        return {"page": f"https://{cfg.domain}/cal/{t}", "feed": f"webcal://{cfg.domain}/cal/{t}.ics"}

    @app.delete("/api/me/calendar", status_code=204)
    def reset_my_calendar(con: Con, v: Me):
        logic.reset_cal_token(con, v)

    @app.get("/wallet/{uid:int}-{sig}.pkpass")
    def wallet_pass(uid: int, sig: str, con: Con):
        # no session: Telegram hands the link to Safari, which hands the file to Wallet; the link is the key (wallet.link)
        body = passes and wallet.build(cfg, passes, con, uid, sig)
        if not body:
            raise ApiError("not_found")
        return Response(body, media_type="application/vnd.apple.pkpass",
                        headers={"Content-Disposition": 'attachment; filename="kbtu-badge.pkpass"', "Cache-Control": "no-store"})

    @app.get("/cal/{token}.ics")
    def calendar_feed(token: str, con: Con):
        body = logic.cal_feed(con, token, lambda eid: f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")
        return Response(body, media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "no-store"})

    @app.get("/cal/{token}")
    def calendar_page(token: str, request: Request, con: Con):
        """Opened from the app in the phone's browser: Apple's calendar subscribes at once, the rest through Google (calpage.py)."""
        logic.calendar_owner(con, token)
        lang = next((x for x in ("ru", "kk", "en") if x in request.headers.get("accept-language", "")[:5].lower()), "ru")
        page = calpage.render(cfg.domain, token, lang, request.headers.get("user-agent", ""))
        # the token is in the address: no Referer carries it on
        return Response(page, media_type="text/html; charset=utf-8",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Security-Policy": calpage.CSP})

    @app.get("/api/events/{eid}/ics")
    def event_ics(eid: int, con: Con, k: str = ""):
        # no session: Telegram hands the link to the phone's browser, which gives the file to the calendar
        if not hmac.compare_digest(k.encode(), logic.ics_sig(eid).encode()):
            raise ApiError("not_found")
        return Response(logic.event_ics(con, eid, f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}"), media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": f'inline; filename="kbtu-event-{eid}.ics"', "Cache-Control": "no-store"})

    @app.get("/api/events/{eid}")
    def get_event(request: Request, eid: int, con: Con, v: Me):
        return logic.event(con, v, eid, sweep=not is_demo(request))

    @app.post("/api/events/{eid}/registration")
    def register(eid: int, con: Con, v: Me, body: dict = Body(default={})):
        if body.get("team") is not None or body.get("teamConsent") is not None:  # a team event's sign-up: a team made or joined, the consent line seen (evteams.py)
            return logic.evteams.signup(con, v, eid, body.get("team"), body.get("ref"), body.get("phone"), body.get("answers"), body.get("wish"), body.get("teamConsent"))
        return logic.register(con, v, eid, body.get("ref"), body.get("phone"), body.get("answers"), body.get("wish"))

    # team events (logic/evteams.py): my team (create, join by link, leave; the captain's rename, "find us teammates",
    # a new link, remove), an invite link's team, and the organizer's list, "Form teams" and moves
    @app.post("/api/events/{eid}/team")
    def team_create(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.create(con, v, eid, body.get("name"))

    @app.post("/api/events/{eid}/team/join")
    def team_join(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.join(con, v, eid, body.get("token"))

    @app.delete("/api/events/{eid}/team")
    def team_leave(eid: int, con: Con, v: Me):
        return logic.evteams.leave(con, v, eid)

    @app.patch("/api/events/{eid}/team")
    def team_edit(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.edit(con, v, eid, body)

    @app.post("/api/teams/consent")
    def team_agree(con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.agree(con, v, body)

    @app.delete("/api/teams/consent")
    def team_withdraw(con: Con, v: Me):
        return logic.evteams.withdraw(con, v)

    # who is named changes with a person's own answer: never kept by a cache, the phone's or one on the way
    @app.get("/api/credits")
    def credits_list(con: Con, v: Me, _: NoStore):
        return logic.credits.listing(con, v)

    @app.put("/api/credits/consent")
    def credits_answer(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return logic.credits.answer(con, v, body)

    @app.post("/api/events/{eid}/team/link")
    def team_new_link(eid: int, con: Con, v: Me):
        return logic.evteams.new_link(con, v, eid)

    @app.delete("/api/events/{eid}/team/members/{uid}")
    def team_remove(eid: int, uid: int, con: Con, v: Me):
        return logic.evteams.remove(con, v, eid, uid)

    @app.get("/api/team-invites/{token}")
    def team_invite(token: str, con: Con, v: Me):
        return logic.evteams.invite(con, v, token)

    @app.get("/api/events/{eid}/teams")
    def teams_list(eid: int, con: Con, v: Me):
        return logic.evteams.teams_list(con, v, eid)

    @app.post("/api/events/{eid}/teams/form")
    def teams_form(eid: int, con: Con, v: Me, body: dict = Body(default={})):
        return logic.evteams.form(con, v, eid, body.get("all", False))  # all: every short team, open or not

    @app.put("/api/events/{eid}/teams/people/{uid}")
    def teams_move(eid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.move(con, v, eid, uid, body.get("team"))

    @app.post("/api/events/{eid}/teams/people/{uid}/remind")
    def teams_remind(eid: int, uid: int, con: Con, v: Me):
        return logic.evteams.remind(con, v, eid, uid)

    @app.get("/api/events/{eid}/groups")
    def event_groups(eid: int, con: Con, v: Me):
        return logic.tournament.groups_board(con, v, eid)

    @app.post("/api/events/{eid}/groups")
    def draw_groups(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.tournament.groups_draw(con, v, eid, body)

    @app.put("/api/events/{eid}/groups/{gid}/teams")
    def move_group_teams(eid: int, gid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.tournament.groups_move(con, v, eid, gid, body)

    @app.put(MATCH_SCORE_ROUTE)
    async def score_match(mid: int, request: Request, con: Con, v: Me, body: dict | None = Body(None)):
        if body is None and not await request.body():
            raise ApiError("bad_input")
        return await run_in_threadpool(logic.tournament.score, con, v, mid, body)

    @app.delete("/api/events/{eid}/groups", status_code=204)
    def remove_groups(eid: int, con: Con, v: Me):
        logic.tournament.groups_remove(con, v, eid)

    @app.get("/api/events/{eid}/bracket")
    def event_bracket(eid: int, con: Con, v: Me):
        return logic.tournament.bracket_board(con, v, eid)

    @app.post("/api/events/{eid}/bracket")
    def draw_bracket(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.tournament.bracket_draw(con, v, eid, body)

    @app.get("/api/events/{eid}/people/{uid}/contact")
    def attendee_contact(eid: int, uid: int, con: Con, v: Me, _: NoStore):  # a handle never kept after the right to it is gone
        return logic.attendee_contact(con, v, eid, uid)  # one person's @username at a time, audited, capped

    @app.post("/api/events/{eid}/people/{uid}/ask")
    def attendee_ask(eid: int, uid: int, request: Request, con: Con, v: Me):
        # The bot's button needs the organizer's username from their signed Mini App data.
        nick = None if getattr(request.state, "web_token", "") else request.state.tg.get("username")
        return logic.attendee_ask(con, v, eid, uid, nick)

    @app.delete("/api/events/{eid}/people/{uid}", status_code=204)
    def remove_person(eid: int, uid: int, con: Con, v: Me):
        logic.remove_seats(con, v, eid, uid=uid)

    @app.delete("/api/events/{eid}/teams/{tid}", status_code=204)
    def remove_team(eid: int, tid: int, con: Con, v: Me, body: dict = Body(default={})):
        logic.remove_seats(con, v, eid, team=tid, people=body.get("people"))  # the roster the confirm showed

    @app.delete("/api/events/{eid}/registration")
    def unregister(eid: int, con: Con, v: Me):
        return logic.unregister(con, v, eid)

    @app.put("/api/events/{eid}/saved", status_code=204)
    def save(eid: int, con: Con, v: Me):
        logic.set_saved(con, v, eid, True)

    @app.delete("/api/events/{eid}/saved", status_code=204)
    def unsave(eid: int, con: Con, v: Me):
        logic.set_saved(con, v, eid, False)

    # ------------------------------------------------------------ orgs and news

    @app.get("/api/orgs")
    def list_orgs(con: Con, v: Me):
        return logic.orgs(con, v)

    @app.get("/api/orgs/{oid}")
    def get_org(request: Request, oid: int, con: Con, v: Me):
        return logic.org(con, v, oid, demo=is_demo(request))

    @app.get("/api/orgs/{oid}/lent")  # the creator's Studio of a club he isn't in (X-Staff-Org): its President's membership
    def lent_studio(oid: int, con: Con, v: Me):
        return logic.lent_studio(con, v, oid)

    # ------------------------------------------------------------ an org's own chats

    async def chat_peek(url: str) -> dict:
        """A chat's card on t.me, its avatar saved as "photo" when it is a picture."""
        async with httpx.AsyncClient(timeout=10) as http:
            peek = await media.chat_peek(http, url)
        if peek["image"]:
            with contextlib.suppress(media.BadImage):
                peek["photo"] = (await _img(media.save, peek["image"], photos))["path"]
        return peek

    @app.get("/api/orgs/{oid}/chats")
    def org_chats(oid: int, con: Con, v: Me):
        """Studio's list: the invite links too, and whether our bot keeps each card."""
        logic.may_chats(con, v, oid)
        return logic.org_chats(con, oid, True)

    @app.post("/api/orgs/{oid}/chats")
    async def add_org_chat(oid: int, con: Con, v: Me, body: dict = Body(...)):
        """A chat for the org's page: @name, a t.me link or an invite link, looked up on t.me. Errors: bad_input (notchat:
        a person, a bot, no such chat), conflict taken (another org's) / limit, unavailable (Telegram didn't answer)."""
        logic.may_chats(con, v, oid)  # before going to Telegram
        url = logic.chat_link(str(body.get("link") or "")[:200])
        if not url:
            raise logic.ApiError("bad_input")
        peek = await chat_peek(url)

        def save() -> dict:
            try:
                out, gone = logic.add_org_chat(con, v, oid, url, peek)
            except logic.ApiError:
                media.drop(photos, [peek["photo"]] if peek.get("photo") and logic.photo_free(con, peek["photo"]) else [])
                raise
            media.drop(photos, gone)
            return out
        return await run_in_threadpool(save)

    @app.post("/api/orgs/{oid}/chats/pick")
    def pick_org_chat(oid: int, con: Con, v: Me, body: dict = Body(...)):
        """Telegram's own picker for the org's group or channel: our bot added there as an admin (inviting, so its link;
        a group's also what the guard bot needs) links it (logic.pick_claim)."""
        kind = body.get("kind")
        if kind not in ("group", "channel"):
            raise logic.ApiError("bad_input")
        with logic.tx(con):
            logic.chat_pick(con, v, oid)
        bot_url = f"https://t.me/{cfg.bot_username}"
        return {"url": f"{bot_url}?startchannel&admin=invite_users+post_messages+edit_messages+delete_messages" if kind == "channel"
                else f"{bot_url}?startgroup=pick&admin=invite_users+delete_messages+restrict_members+pin_messages"}

    @app.get("/api/orgs/{oid}/chats/waiting")
    def org_chat_waits(oid: int, con: Con, v: Me):
        """Chats I made our bot an admin in, no club's yet (logic.bot_admin): mine to link here, ten minutes."""
        return logic.my_waits(con, v, oid)

    @app.post("/api/orgs/{oid}/chats/waiting/{wid}")
    async def org_chat_wait_claim(oid: int, wid: int, con: Con, v: Me):
        """«Link» on one of them: Telegram says now that our bot and I are still its admins, then logic.claim_wait."""
        chat, me = await run_in_threadpool(logic.wait_target, con, v, oid, wid)
        async with httpx.AsyncClient(timeout=10) as http:
            ours = await bot._call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": int(cfg.bot_token.split(":")[0])}, 0)
            mine = await bot._call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": me}, 0)
        if not ours or not mine:
            raise logic.ApiError("unavailable")
        if (ours.get("result") or {}).get("status") != "administrator" or (mine.get("result") or {}).get("status") not in ("creator", "administrator"):
            raise logic.ApiError("conflict", "rights")
        return await run_in_threadpool(logic.claim_wait, con, v, oid, wid)

    @app.put("/api/orgs/{oid}/chats/{cid}/main")
    def main_org_chat(oid: int, cid: int, con: Con, v: Me):
        return logic.main_org_chat(con, v, oid, cid)

    @app.put("/api/orgs/{oid}/chats/{cid}/mirror")
    def mirror_org_chat(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.mirror_org_chat(con, v, oid, cid, body.get("on"))

    @app.put("/api/orgs/{oid}/chats/{cid}/news")
    def news_org_chat(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.news_org_chat(con, v, oid, cid, body.get("topic"))


    @app.put("/api/orgs/{oid}/chats/{cid}/swear")
    async def swear_org_chat(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        """The group's swear filter (logic/chatmod.py), its President's or Vice's. On only where our bot may delete and
        restrict (conflict rights, `missing`: "delete", "ban"); a change, and the bot tells the chat in one template line."""
        on = body.get("on")
        if not isinstance(on, bool):
            raise ApiError("bad_input")
        tg = await run_in_threadpool(logic.chatmod.target, con, v, oid, cid)
        async with httpx.AsyncClient(timeout=10) as http:
            if on:
                miss = await bot_groups.swear_rights(cfg, http, tg)
                if miss is None:
                    raise ApiError("unavailable", "telegram")
                if miss:
                    raise ApiError("conflict", "rights", {"missing": miss})
            if await run_in_threadpool(logic.chatmod.switch, con, v, oid, cid, on):
                u = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)
                r = (await bot._send(cfg, http, {"chat_id": tg, "text": texts.swear(u["lang"] if u else "ru", "on" if on else "off"), "parse_mode": "HTML"})).json()
                if not r.get("ok"):
                    log.warning("swear switch: %s", str(r.get("description"))[:120])
        return logic.org_chats(con, oid, True)

    @app.get("/api/orgs/{oid}/chats/tree")
    def chat_tree(oid: int, con: Con, v: Me):
        """Studio -> Chats: the club's groups as a tree (logic/chattree.py); counts only."""
        return logic.chattree.club(con, v, oid)

    @app.put("/api/orgs/{oid}/chats/{cid}/place")
    def chat_place(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        """Where a group goes in the club's tree: a label only, never the sync (no member added or removed)."""
        return logic.chattree.place(con, v, oid, cid, body.get("place"), body.get("tag"))

    @app.get("/api/orgs/{oid}/chats/swear")
    def swear_report(oid: int, con: Con, v: Me):
        """The club's groups' swear warnings, 30 days: its President, Vice and Heads."""
        return logic.chatmod.report(con, v, oid)

    @app.get("/api/orgs/{oid}/chats/{cid}/roles")
    async def chat_roles(oid: int, cid: int, con: Con, v: Me):
        """Studio → Chats → Roles and admins (logic/chatroles.py): the group's admins and the club's roles side by side,
        asked of Telegram now (paced, capped, kept a few minutes a worker); read-only, no Telegram id leaves."""
        tg = await run_in_threadpool(logic.chatroles.target, con, v, oid, cid)
        people = [p["tg_id"] for p in await run_in_threadpool(logic.chatroles.leaders, con, oid)]
        async with httpx.AsyncClient(timeout=10) as http:
            got = await logic.chatroles.ask(lambda m, p: bot._call(cfg, http, m, p), int(cfg.bot_token.split(":")[0]), tg, people)
        return await run_in_threadpool(logic.chatroles.hint, con, oid, got)

    @app.delete("/api/orgs/{oid}/chats/{cid}")
    def drop_org_chat(oid: int, cid: int, con: Con, v: Me):
        out, gone = logic.drop_org_chat(con, v, oid, cid)
        media.drop(photos, gone)
        return out

    @app.put("/api/orgs/{oid}/subscription")
    def subscribe(oid: int, con: Con, v: Me):
        return logic.subscribe(con, v, oid, True)

    @app.delete("/api/orgs/{oid}/subscription")
    def unsubscribe(oid: int, con: Con, v: Me):
        return logic.subscribe(con, v, oid, False)

    @app.delete("/api/orgs/{oid}")
    def delete_org(oid: int, con: Con, v: Me):
        """The President's own empty club, made by mistake (logic.delete_org)."""
        logic.delete_org(con, v, oid)
        return {"ok": True}

    @app.post("/api/orgs/{oid}/join-requests")
    def apply(oid: int, con: Con, v: Me, body: dict | None = Body(None)):
        return logic.apply(con, v, oid, body)

    @app.delete("/api/orgs/{oid}/join-requests/mine")
    def withdraw(oid: int, con: Con, v: Me):
        return logic.withdraw(con, v, oid)

    @app.get("/api/posts")
    def list_posts(con: Con, v: Me, scope: str = "all"):
        if scope.startswith("org:") and not (scope[4:].isascii() and scope[4:].isdigit()):  # a superscript two is a digit to isdigit, not to int()
            raise ApiError("bad_input")
        return logic.posts(con, v, scope)

    @app.get("/api/castings")
    def list_castings(con: Con, v: Me):
        return logic.castings(con, v)

    @app.post("/api/posts/{pid}/casting/cancel")
    def cancel_casting(pid: int, con: Con, v: Me):
        return logic.cancel_casting(con, v, pid)

    @app.get("/api/posts/{pid}/video")
    async def post_video(pid: int, con: Con, v: Me):
        """A mirrored channel post's video file for the app's own player (mirror.video); not_found: the app frames
        Telegram's widget instead."""
        async with httpx.AsyncClient(timeout=6) as http:
            return await mirror.video(con, v.id, pid, http)

    @app.post("/api/orgs/{oid}/posts")
    def create_post(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.create_post(con, v, oid, body)

    @app.patch("/api/posts/{pid}")
    def update_post(pid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_post(con, v, pid, body)

    @app.delete("/api/posts/{pid}", status_code=204)
    def hide_post(pid: int, con: Con, v: Me):
        media.drop(photos, [p for p in logic.hide_post(con, v, pid) if logic.photo_free(con, p)])

    @app.post("/api/posts/read", status_code=204)
    def read_posts(con: Con, v: Me, body: dict = Body(...)):
        logic.read_posts(con, v, body.get("ids") if isinstance(body.get("ids"), list) else [])

    @app.put("/api/posts/{pid}/reactions/{kind}")
    def react(pid: int, kind: str, con: Con, v: Me):
        return logic.react(con, v, pid, kind, True)

    @app.delete("/api/posts/{pid}/reactions/{kind}")
    def unreact(pid: int, kind: str, con: Con, v: Me):
        return logic.react(con, v, pid, kind, False)

    @app.get("/api/users/{uid}")
    def person(uid: int, con: Con, v: Me, _: NoStore):
        out = logic.person(con, v, uid)
        if cfg.forum and v.role in ("admin", "moderator") and (profile := logic.forum.public_profile(con, v, uid)):
            out["forum"] = profile
        return out

    # ------------------------------------------------------------ Studio

    # ---- friends ----
    @app.get("/api/friends")
    def friends(con: Con, v: Me):
        return logic.friends(con, v)

    @app.get("/api/me/career-people")
    def career_people(con: Con, v: Me, _: NoStore):
        return logic.career_people.browse(con, v)

    @app.put("/api/me/career-people")
    def career_people_change(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return logic.career_people.change(con, v, body)

    @app.get("/api/streaks/board")  # the app-wide streak board: the first 50 and my place
    def streak_board(con: Con, v: Me):
        return logic.profiles.board(con, v)

    @app.get("/api/friends/find")
    def find_friend(con: Con, v: Me, username: str = ""):
        return logic.find_student(con, v, username)

    @app.post("/api/friends/requests")
    def ask_friend(con: Con, v: Me, body: dict = Body(...)):
        uid = body.get("userId")
        if not isinstance(uid, int) or isinstance(uid, bool) or not 0 < uid < 2 ** 53:
            raise ApiError("bad_input")
        return logic.ask_friend(con, v, uid, body.get("cv"), body.get("cvConsent"))

    @app.get("/api/friends/requests/{uid}/cv")
    def request_cv(uid: int, con: Con, v: Me, _: NoStore):
        return logic.friend_cv.show(con, v, uid)

    @app.delete("/api/friends/requests/{uid}/cv", status_code=204)
    def hide_request_cv(uid: int, con: Con, v: Me, _: NoStore):
        logic.friend_cv.hide(con, v, uid)

    @app.post("/api/friends/requests/{uid}/{answer}")
    def answer_friend(uid: int, answer: str, con: Con, v: Me):
        if answer not in ("accept", "decline"):
            raise ApiError("not_found")
        return logic.answer_friend(con, v, uid, answer == "accept")

    @app.delete("/api/friends/requests/{uid}", status_code=204)
    def take_back_request(uid: int, con: Con, v: Me):
        logic.take_back_request(con, v, uid)

    @app.delete("/api/friends/{uid}", status_code=204)
    def unfriend(uid: int, con: Con, v: Me):
        logic.unfriend(con, v, uid)

    @app.post("/api/pymk/dismiss", status_code=204)  # People you may know: the card's x (logic/pymk.py)
    def pymk_dismiss(con: Con, v: Me, body: dict = Body(...)):
        logic.pymk.dismiss(con, v, body.get("id"))

    @app.get("/api/friends/joined")  # my invite QR on screen: who has just become my friend
    def friend_joined(con: Con, v: Me, since: int = 0):
        return logic.friend_joined(con, v, since)

    @app.get("/api/invite/{code}")  # my one invite link r_<link code> opened: whose it is (adds nobody)
    def link_card(code: str, con: Con, v: Me):
        return logic.link_card(con, v, code)

    @app.post("/api/invite/{code}")  # its "Add as a friend": friends at once
    def add_by_link(code: str, con: Con, v: Me):
        return logic.add_by_link(con, v, code)


    # ------------------------------------------------------------ casting: a club's recruitment round (casting.py)

    @app.get("/api/orgs/{oid}/round")
    def round_view(oid: int, con: Con, v: Me):
        return casting.view(con, v, oid)

    @app.post("/api/orgs/{oid}/round")
    def round_open(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.open_round(con, v, oid, body)

    @app.patch("/api/rounds/{rid}")
    def round_update(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.update_round(con, v, rid, body)

    @app.post("/api/rounds/{rid}/apply")
    def round_apply(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.apply(con, v, rid, body)

    @app.delete("/api/rounds/{rid}/apply")
    def round_withdraw(rid: int, con: Con, v: Me):
        return casting.withdraw(con, v, rid)

    @app.get("/api/rounds/{rid}/apps")
    def round_apps(rid: int, con: Con, v: Me):
        return casting.apps(con, v, rid)

    @app.post("/api/round-apps/{aid}/vote")
    def round_vote(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.vote(con, v, aid, body)

    @app.post("/api/round-apps/{aid}/decide")
    def round_decide(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.decide(con, v, aid, body)

    @app.get("/api/rounds/{rid}/slots")
    def round_slots(rid: int, con: Con, v: Me):
        return casting.slots(con, v, rid)

    @app.post("/api/rounds/{rid}/slots")
    def round_add_slots(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.add_slots(con, v, rid, body)

    @app.delete("/api/round-slots/{sid}")
    def round_drop_slot(sid: int, con: Con, v: Me):
        return casting.drop_slot(con, v, sid)

    @app.patch("/api/round-slots/{sid}")
    def round_slot_place(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.set_place(con, v, sid, body)

    @app.post("/api/round-slots/{sid}/call")
    def round_slot_call(sid: int, con: Con, v: Me):
        return casting.call_slot(con, v, sid)

    @app.post("/api/rounds/{rid}/invite")
    def round_invite(rid: int, con: Con, v: Me):
        return casting.invite(con, v, rid)

    @app.post("/api/rounds/{rid}/book")
    def round_book(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.book(con, v, rid, body)

    @app.post("/api/round-apps/{aid}/came")
    def round_came(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.showed(con, v, aid, body)

    @app.post("/api/rounds/{rid}/send")
    def round_send(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.send(con, v, rid, body.get("final", True) is not False)

    @app.get("/api/orgs/{oid}/memo")
    def org_memo(oid: int, con: Con, v: Me, later: bool = False):
        return logic.memo(con, v, oid, later)

    @app.get("/api/map/graph")
    def map_graph(v: Me):
        return logic.map_graph()

    @app.get("/api/map/rooms")
    def map_rooms(request: Request, v: Me):
        return logic.map_rooms(request.app.state.cfg.rooms_file)

    @app.post("/api/orgs/{oid}/memo/item")
    def memo_item(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return {"text": logic.memo_item(con, v, oid, body)}

    @app.post("/api/orgs/{oid}/memo/opened", status_code=204)
    def memo_opened(oid: int, con: Con, v: Me):
        logic.memo_opened(con, v, oid)

    @app.post("/api/orgs/{oid}/memo/sent", status_code=204)
    def memo_sent(oid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.memo_sent(con, v, oid, body.get("ids"))

    @app.post("/api/orgs/{oid}/memo/again/{eid}", status_code=204)
    def memo_again(oid: int, eid: int, con: Con, v: Me):
        logic.memo_again(con, v, oid, eid)

    @app.put("/api/orgs/{oid}/memo/sign")
    def memo_sign(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.memo_sign(con, v, oid, body)

    @app.post("/api/events/{eid}/place")
    def change_place(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.change_place(con, v, eid, body.get("place"))

    @app.get("/api/orgs/{oid}/events")
    def org_events(oid: int, con: Con, v: Me):
        return logic.org_events(con, v, oid)

    @app.post("/api/orgs/{oid}/events")
    def create_event(oid: int, con: Con, v: Me, body: dict = Body(...)):
        body = body if board_on(app.state.cfg, v) else {k: x for k, x in body.items() if k != "form"}  # questions: BOARD's policy
        return (logic.staff_create_event if v.staff_org else logic.create_event)(con, v, oid, body)

    @app.patch("/api/events/{eid}")
    def update_event(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_event(con, v, eid, body if board_on(app.state.cfg, v) else {k: x for k, x in body.items() if k != "form"})

    @app.post("/api/events/{eid}/volunteer")
    def volunteer_apply(eid: int, con: Con, v: Me, body: dict = Body(default={})):
        return logic.volunteer_apply(con, v, eid, body.get("note"))

    @app.delete("/api/events/{eid}/volunteer")
    def volunteer_leave(eid: int, con: Con, v: Me):
        return logic.volunteer_leave(con, v, eid)

    @app.get("/api/events/{eid}/volunteers")
    def volunteers(eid: int, con: Con, v: Me):
        return logic.volunteers_list(con, v, eid)

    @app.put("/api/events/{eid}/volunteers/{uid}")
    def volunteer_decide(eid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.volunteer_decide(con, v, eid, uid, body.get("yes"))

    # a host club's member asks to come as a guest; its President or a Vice answers (seats.team_ask)
    @app.post("/api/events/{eid}/team-ask")
    def team_ask(eid: int, con: Con, v: Me):
        return logic.team_ask(con, v, eid)

    @app.delete("/api/events/{eid}/team-ask")
    def team_unask(eid: int, con: Con, v: Me):
        return logic.team_unask(con, v, eid)

    @app.get("/api/events/{eid}/team-asks")
    def team_asks(eid: int, con: Con, v: Me):
        return logic.team_asks(con, v, eid)

    @app.put("/api/events/{eid}/team-asks/{uid}", status_code=204)
    def team_decide(eid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.team_decide(con, v, eid, uid, body.get("yes"))

    @app.post("/api/events/{eid}/chat")
    def chat_start(eid: int, con: Con, v: Me):
        token = logic.chat_start(con, v, eid)  # the bot comes in as an admin that may add people, pin and delete
        return {"url": f"https://t.me/{cfg.bot_username}?startgroup=ec_{token}&admin=invite_users+pin_messages+delete_messages+restrict_members"}

    @app.put("/api/events/{eid}/chat")
    def chat_set(eid: int, con: Con, v: Me, body: dict = Body(...)):
        """The organizers' own group by its link (any t.me or invite link); null removes it. Errors: bad_input, closed."""
        return {"chat": logic.chat_set(con, v, eid, str(body["link"]) if body.get("link") else None)}

    @app.post("/api/events/{eid}/publish")
    def publish(eid: int, con: Con, v: Me):
        return logic.publish_event(con, v, eid)

    # a member's own draft to the club's President and Vices, and their answer (organizing.submit_event)
    @app.post("/api/events/{eid}/submit")
    def submit_event(eid: int, con: Con, v: Me):
        return logic.submit_event(con, v, eid)

    @app.post("/api/events/{eid}/review")
    def review_event(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.review_event(con, v, eid, body.get("ok"), body.get("reason"))

    @app.post("/api/events/{eid}/cancel")
    def cancel(eid: int, con: Con, v: Me):
        return logic.cancel_event(con, v, eid)

    @app.delete("/api/events/{eid}", status_code=204)
    def delete_event(eid: int, con: Con, v: Me):
        if v.role == "admin":  # the app's admin: hidden now, gone in a day, audited, with its Undo (Admin → Done)
            return logic.admin_delete_event(con, v, eid)
        gone, photo = logic.delete_event(con, v, eid)
        media.drop(receipts, gone)
        media.drop(photos, photo)

    # the event's one document (its rules): the PDF is the body, as in /api/photos; only its pages' pictures are kept
    @app.put("/api/events/{eid}/doc")
    async def put_event_doc(eid: int, request: Request, con: Con, v: Me, title: str | None = Query(None, max_length=200)):
        with one_upload(v.id):  # 30 pages hold a picture thread a while
            await run_in_threadpool(logic.doc_check, con, v, eid)  # a plain no costs no upload
            data = await read_upload(request, logic.DOC_BYTES)
            try:
                pages = await _img(logic.render_doc, data, photos)  # the pages render in a child process (pdfpages.py)
            except media.BadImage as exc:
                raise ApiError("bad_input", str(exc)) from None
            try:
                out, gone = await run_in_threadpool(logic.put_doc, con, v, eid, title, pages)
            except BaseException:  # the event went meanwhile, or anything else: no files left behind without a row
                media.drop(photos, [p["path"] for p in pages])
                raise
            media.drop(photos, gone)
            return out

    @app.delete("/api/events/{eid}/doc", status_code=204)
    def drop_event_doc(eid: int, con: Con, v: Me):
        media.drop(photos, logic.drop_doc(con, v, eid))

    # a co-host club (logic/cohosts.py): the host invites one, its Vice+ answers in Studio, either side ends it
    @app.put("/api/events/{eid}/cohost")
    def cohost_invite(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.cohosts.invite(con, v, eid, body.get("orgId"))

    @app.delete("/api/events/{eid}/cohost", status_code=204)
    def cohost_end(eid: int, con: Con, v: Me):
        logic.cohosts.end(con, v, eid)

    @app.put("/api/events/{eid}/cohost/place")
    def cohost_place(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.cohosts.place(con, v, eid, body)

    @app.post("/api/events/{eid}/cohost/answer")
    def cohost_answer(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.cohosts.answer(con, v, eid, body.get("yes"), body.get("mute", False))

    @app.delete("/api/orgs/{oid}/mutes/{muted}", status_code=204)
    def cohost_unmute(oid: int, muted: int, con: Con, v: Me):
        logic.cohosts.unmute(con, v, oid, muted)

    # an event's temporary door helpers (logic/crew.py): a running club's President or Vice gives and takes back
    @app.put("/api/events/{eid}/crew")
    def crew_put(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.crew.put(con, v, eid, body.get("userId"), body.get("kind"))

    @app.delete("/api/events/{eid}/crew/{uid}")
    def crew_drop(eid: int, uid: int, con: Con, v: Me):
        return logic.crew.drop(con, v, eid, uid)

    # a club's report after its event (logic/evreports.py, REPORTS=1): the club's people with the "reports" right
    @app.get("/api/events/{eid}/report")
    def report_get(eid: int, con: Con, v: Reports, _: NoStore, org: int | None = None):  # org: whose report (the co-host's; the host's by default)
        return logic.evreports.get(con, v, eid, org)

    @app.patch("/api/events/{eid}/report")
    def report_save(eid: int, con: Con, v: Reports, _: NoStore, body: dict = Body(...), org: int | None = None):
        return logic.evreports.save(con, v, eid, body, org)

    @app.post("/api/reports/consent")
    def report_agree(con: Con, v: Reports, _: NoStore, body: dict = Body(...)):
        return logic.evreports.agree(con, v, body)

    @app.delete("/api/reports/consent")
    def report_withdraw(con: Con, v: Reports):
        return logic.evreports.withdraw(con, v)

    @app.put("/api/events/{eid}/report/marks/{uid}")
    def report_mark(eid: int, uid: int, con: Con, v: Reports, _: NoStore, body: dict = Body(...), org: int | None = None):
        return logic.evreports.mark(con, v, eid, uid, body, org)

    @app.post("/api/orgs/{oid}/reports/export", status_code=204)
    async def export_team_log(oid: int, con: Con, v: Reports, request: Request):
        tg_id = request.state.tg["id"]
        lang, org, people = await run_in_threadpool(logic.evreports.export, con, v, oid, tg_id)
        await send_file(tg_id, *texts.team_log_csv(lang, org, people))

    @app.get("/api/orgs/{oid}/cohosts")
    def cohost_invites(oid: int, con: Con, v: Me):
        return logic.cohosts.invites(con, v, oid)

    @app.get("/api/events/{eid}/attendees")
    def attendees(eid: int, con: Con, v: Me):
        return logic.attendees(con, v, eid)

    @app.post("/api/events/{eid}/checkin")
    def checkin(eid: int, con: Con, v: Me, body: dict = Body(...)):
        """A scanned or typed code, or {userId}: by name from the door list (no QR)."""
        uid, code = body.get("userId"), body.get("code")
        if isinstance(uid, int) and not isinstance(uid, bool):
            return logic.checkin_by_name(con, v, eid, uid, body.get("admit") is True)
        if not isinstance(code, str) or len(code) > 64:
            raise ApiError("bad_input")
        return logic.checkin(con, v, eid, code, body.get("admit") is True)

    @app.get("/api/events/{eid}/door-pending")
    def door_pending(eid: int, con: Con, v: Me):
        return logic.organizing.pending_count(con, v, eid)

    @app.post("/api/events/{eid}/door-pending/tick")
    def door_tick(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.organizing.tick_pending(con, v, eid, body.get("key"), body.get("adult"), body.get("came", True))

    @app.post("/api/events/{eid}/door-pending/walk-in")
    def door_walk_in(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.organizing.add_walk_in(con, v, eid, body.get("name"), body.get("team"), body.get("adult"))

    # the organizers' own guest list from Studio: {rows: [[name, student ID, 18+, username, team]], save}; a preview without save
    @app.post("/api/events/{eid}/guest-list")
    def guest_list(eid: int, con: Con, v: Me, body: object = Depends(json_body(GUEST_LIST_BYTES))):
        if not isinstance(body, dict):
            raise ApiError("bad_input")
        return logic.organizing.guest_list(con, v, eid, body.get("rows"), body.get("save"))

    @app.post("/api/events/{eid}/guest-list/export", status_code=204)
    async def export_guest_list(eid: int, con: Con, v: Me):
        """Like the attendees' CSV: the bot sends it to the asker's own chat."""
        e, people = await run_in_threadpool(logic.organizing.guest_list_export, con, v, eid)
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.guest_list_csv(u["lang"], e["title"], people))

    @app.post("/api/events/{eid}/age")
    def mark_age(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.organizing.mark_age(con, v, eid, body.get("user_id"), body.get("adult"))

    @app.post("/api/events/{eid}/age/notify")
    def notify_minors(eid: int, con: Con, v: Me):
        return logic.organizing.notify_minors(con, v, eid)

    @app.put("/api/events/{eid}/rating")
    def rate_event(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.rate_event(con, v, eid, body.get("score"), body.get("comment"))

    @app.put("/api/events/{eid}/rating/dismiss", status_code=204)
    def dismiss_event_rating(eid: int, con: Con, v: Me):
        logic.organizing.dismiss_rating(con, v, eid)

    @app.post("/api/events/{eid}/updates")
    def post_update(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.post_update(con, v, eid, body.get("body") if isinstance(body.get("body"), str) else "")

    @app.delete("/api/events/{eid}/updates/{uid}", status_code=204)
    def delete_update(eid: int, uid: int, con: Con, v: Me):
        logic.delete_update(con, v, eid, uid)

    @app.delete("/api/events/{eid}/checkin/{uid}", status_code=204)
    def undo_checkin(eid: int, uid: int, con: Con, v: Me):
        logic.undo_checkin(con, v, eid, uid)

    @app.get("/api/events/{eid}/door")
    def door(eid: int, con: Con, v: Me):
        return logic.door(con, v, eid)

    @app.post("/api/orgs/{oid}/invites")
    def invite(oid: int, con: Con, v: Me, body: dict | None = Body(None)):
        return logic.invite(con, v, oid, body.get("dept") if isinstance(body, dict) else None)

    @app.post("/api/orgs/{oid}/team-link")  # the member link for the whole team, 7 days: the live one, else a new one
    def team_link(oid: int, con: Con, v: Me):
        return logic.team_link(con, v, oid)

    @app.delete("/api/orgs/{oid}/team-link", status_code=204)
    def team_link_off(oid: int, con: Con, v: Me):
        logic.team_link_off(con, v, oid)

    @app.post("/api/orgs/{oid}/team-link/back")  # Undo of turning it off: the same link again, moments later
    def team_link_back(oid: int, con: Con, v: Me):
        return logic.team_link_back(con, v, oid)

    @app.post("/api/invites/{token}")
    def accept_invite(token: str, con: Con, v: Me):
        return logic.accept_invite(con, v, token)

    @app.get("/api/orgs/{oid}/members")
    def team(oid: int, con: Con, v: Me):
        return logic.team(con, v, oid)

    @app.post("/api/orgs/{oid}/members/export", status_code=204)
    async def export_members(oid: int, con: Con, v: Me):
        """The roster as a CSV into the asker's chat with the bot, like the attendees' (send_file)."""
        o, people = await run_in_threadpool(logic.members_export, con, v, oid)
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.members_csv(u["lang"], o["name"], people))

    @app.post("/api/guard")
    async def guard(con: Con, v: Me, body: dict = Body(...)):
        """A stranger's join request held by our guard bot (bot._join): signed up now, they're let in. Only the person
        the request is theirs, and only as a student."""
        chat, who, qid = logic.guard_read(bot.guard_key(cfg), str(body.get("t") or ""))
        u = logic.one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)
        if not v.student or not u or u["tg_id"] != who or logic.guard_join(con, chat, who) != "approve":
            raise ApiError("forbidden")  # the same rule as at the door, again now (an event's group since, unlinked, banned)
        async with httpx.AsyncClient(timeout=15) as http:
            r = (await bot._tg(cfg, http, "answerChatJoinRequestQuery", {"chat_join_request_query_id": qid, "result": "approve"})).json()
            if not r.get("ok"):  # the query ran out: the request itself may still wait
                r = (await bot._tg(cfg, http, "approveChatJoinRequest", {"chat_id": chat, "user_id": who})).json()
        if not r.get("ok"):
            log.warning("guard: %s", str(r.get("description"))[:200])
            raise ApiError("conflict", "expired")
        return {"ok": True}

    @app.get("/api/orgs/{oid}/people")
    def people(oid: int, con: Con, v: Me):
        return logic.people(con, v, oid)

    @app.patch("/api/orgs/{oid}/members/{uid}")
    def update_member(oid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_member(con, v, oid, uid, body)

    # Team 2.0: the club's roles and tags, probation, removal by request, bans
    @app.get("/api/orgs/{oid}/team")
    def team_setup(oid: int, con: Con, v: Me):
        return logic.team_setup(con, v, oid)

    @app.post("/api/orgs/{oid}/roles")
    def add_role(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_role(con, v, oid, body)

    @app.patch("/api/orgs/{oid}/roles/{rid}")
    def edit_role(oid: int, rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_role(con, v, oid, body, rid)

    @app.put("/api/orgs/{oid}/roles/{rid}/people")
    def assign_role(oid: int, rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.assign_role(con, v, oid, rid, body)

    @app.delete("/api/orgs/{oid}/roles/{rid}")
    def delete_role(oid: int, rid: int, con: Con, v: Me):
        return logic.delete_role(con, v, oid, rid)

    @app.post("/api/orgs/{oid}/tags")
    def add_tag(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_tag(con, v, oid, body)

    @app.patch("/api/orgs/{oid}/tags/{tid}")
    def edit_tag(oid: int, tid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_tag(con, v, oid, body, tid)

    @app.delete("/api/orgs/{oid}/tags/{tid}")
    def delete_tag(oid: int, tid: int, con: Con, v: Me):
        return logic.delete_tag(con, v, oid, tid)

    @app.post("/api/orgs/{oid}/members/{uid}/remove")
    def remove(oid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.remove(con, v, oid, uid, body)

    @app.post("/api/removals/{rid}", status_code=204)
    def decide_removal(rid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.decide_removal(con, v, rid, body.get("approve"))

    @app.delete("/api/orgs/{oid}/bans/{uid}", status_code=204)
    def unban(oid: int, uid: int, con: Con, v: Me):
        logic.unban(con, v, oid, uid)

    @app.delete("/api/orgs/{oid}/members/{uid}", status_code=204)
    def remove_member(oid: int, uid: int, con: Con, v: Me):
        logic.remove_member(con, v, oid, uid)

    @app.post("/api/orgs/{oid}/transfer")
    def transfer(oid: int, con: Con, v: Me, body: dict = Body(...)):
        try:
            uid = int(body.get("userId"))
        except (TypeError, ValueError):
            raise ApiError("bad_input") from None
        return logic.transfer(con, v, oid, uid)

    @app.get("/api/orgs/{oid}/join-requests")
    def join_requests(oid: int, con: Con, v: Me):
        return logic.join_requests(con, v, oid)

    @app.post("/api/join-requests/{rid}/accept", status_code=204)
    def accept(rid: int, con: Con, v: Me):
        logic.decide_join(con, v, rid, True)

    @app.post("/api/join-requests/{rid}/reject", status_code=204)
    def reject(rid: int, con: Con, v: Me):
        logic.decide_join(con, v, rid, False)

    @app.patch("/api/orgs/{oid}")
    def update_org(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_org(con, v, oid, body)

    @app.get("/api/orgs/{oid}/links")
    def org_links(oid: int, con: Con, v: Me):
        return logic.org_links(con, v, oid)

    @app.post("/api/orgs/{oid}/links")
    def add_link(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.add_link(con, v, oid, body)

    @app.delete("/api/links/{slug}", status_code=204)
    def drop_link(slug: str, con: Con, v: Me):
        logic.drop_link(con, v, slug)  # the club's Vice+, or the admin revoking it

    # ------------------------------------------------------------ photos

    @app.post("/api/photos")
    async def upload_photo(request: Request, con: Con, v: Me, logo: bool = False):
        """The file itself is the body (no multipart). Decoding and re-encoding run off the event loop. logo: a club's
        logo, its baked-in dark frame cut off (media.trim_frame)."""
        data = await read_upload(request)
        if not logic.organizes(con, v):  # before the work, not only after it
            raise ApiError("forbidden")
        await run_in_threadpool(logic.core.upload_attempt, con, v, "cover")
        with TemporaryDirectory(dir=photos.parent) as staged:
            saved = await _picture(lambda d: media.save(d, Path(staged), logo=logo), data)

            def keep() -> dict:
                with db.tx(con):
                    cover = logic.add_photo(con, v, saved)
                    gone = logic.account.trim_covers(con, v.id, cover["id"])
                    src, dst = Path(staged) / saved["path"], photos / saved["path"]
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    for variant in src.parent.glob(f"{src.name}.*"):
                        variant.replace(dst.parent / variant.name)
                if gone:
                    with db.tx(con):
                        media.drop(photos, [path for path in gone if logic.photo_free(con, path)])
                return cover
            return await run_in_threadpool(keep)

    # an event's video (video.py): the size first, then the file in pieces at their offsets, then "done"; a piece sent
    # again after a lost answer is told where the file stands instead of being added twice
    uploads = Path(cfg.db_path).resolve().parent / "uploads"   # originals: never under /media, deleted once compressed

    @app.post("/api/videos")
    def new_video(body: dict, con: Con, v: Me):
        return logic.new_video(con, v, body.get("size"), body.get("wide", False))

    @app.put("/api/videos/{vid}")
    async def video_piece(vid: int, at: int, request: Request, con: Con, v: Me):
        x = logic.my_video(con, v, vid)
        if x["status"] != "uploading":
            raise ApiError("conflict")
        path = uploads / str(vid)
        data = await read_upload(request, min(2 * video.PIECE, x["size"]))
        return await run_in_threadpool(logic.queues.video_part, con, v, vid, path, at, data)

    @app.post("/api/videos/{vid}/done")
    def video_done(vid: int, con: Con, v: Me):
        return logic.video_uploaded(con, v, vid, uploads / str(vid))

    @app.get("/api/videos/{vid}")
    def video_state(vid: int, con: Con, v: Me):
        return logic.video_shape(logic.my_video(con, v, vid))

    @app.delete("/api/me/photo")
    def drop_my_photo(con: Con, v: Me):
        media.drop(photos, logic.drop_my_photo(con, v))
        return logic.me(con, v)

    # my own photo instead of Telegram's: the body as in /api/photos; the one it replaces leaves the disk
    @app.post("/api/me/photo")
    async def upload_my_photo(request: Request, con: Con, v: Me):
        data = await read_upload(request)
        logic.need_student(v)
        await run_in_threadpool(logic.core.upload_attempt, con, v, "avatar")
        saved = await _picture(media.save, data, photos)

        def done() -> dict:
            media.drop(photos, logic.set_photo(con, v, saved))
            return logic.me(con, v)
        return await run_in_threadpool(done)

    # paid events: the receipt is the body, like /api/photos; its image only through the API, to whom may see it
    @app.post("/api/events/{eid}/receipt")
    async def upload_receipt(eid: int, request: Request, con: Con, v: Me):
        data = await read_upload(request)
        await run_in_threadpool(logic.receipt_open, con, v, eid)  # before the work, not only after it
        try:  # Kaspi's PDF or a screenshot; read by OCR (~0.5 s) right here, no queue
            saved, read = await _picture(receipt.take, data, receipts)
        except receipt.NotReceipt:
            raise ApiError("bad_input", "not_receipt") from None

        def keep() -> dict:
            try:
                c, gone = logic.add_receipt(con, v, eid, saved, read)
            except ApiError:  # the hold ran out meanwhile: the new picture leaves the disk too, unless a row has the same one
                media.drop(receipts, [] if logic.one(con, "SELECT 1 FROM files WHERE path = ?", saved["path"]) else [saved["path"]])
                raise
            media.drop(receipts, gone)  # the one it replaced
            return c
        return await run_in_threadpool(keep)

    @app.get("/api/receipts/{rid}/image")
    def receipt_image(rid: int, con: Con, v: Me):
        return FileResponse(receipts / f"{logic.receipt_path(con, v, rid)}.webp", media_type="image/webp", headers={"Cache-Control": "private, no-store"})

    @app.post("/api/receipts/{rid}/review", status_code=204)
    def review_receipt(rid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.review_receipt(con, v, rid, body.get("reject"), body.get("why"))

    # comments under posts and events, reports
    @app.get("/api/{kind}s/{tid}/comments")
    def get_comments(kind: str, tid: int, con: Con, v: Me):
        return logic.comments(con, v, kind, tid)

    @app.post("/api/{kind}s/{tid}/comments")
    def add_comment(kind: str, tid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.add_comment(con, v, kind, tid, body.get("body"), body.get("asOrg"), body.get("replyTo"))

    @app.patch("/api/{kind}s/{tid}/comments")
    def switch_comments(kind: str, tid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_comments_on(con, v, kind, tid, body.get("on"))

    @app.delete("/api/comments/{cid}", status_code=204)
    def delete_comment(cid: int, con: Con, v: Me):
        logic.delete_comment(con, v, cid)

    @app.post("/api/reports", status_code=204)
    async def report(con: Con, v: Me, body: dict = Body(...)):
        def file_it():
            target, tid = body.get("target"), body.get("id")
            ask = target == "ask" and type(tid) is int
            with db.tx(con):
                enough = ask and logic.reported_enough(con, tid)
                logic.report(con, v, target, tid, body.get("reason"), body.get("note"))
                # Only crossing the threshold starts an AI look. The rest is for a moderator.
                if ask and not enough and logic.reported_enough(con, tid):
                    return logic.one(con, "SELECT title, body, user_id, created_at FROM asks WHERE id = ? AND expires_at > ?", tid, logic.now())
        a = await run_in_threadpool(file_it)
        if a and await screen(con, a["user_id"], f"{a['title']}\n{a['body']}") is False:  # the very row the AI read, or nothing
            await run_in_threadpool(lambda: logic.hide_ask(con, body["id"], "reports", made=(a["user_id"], a["created_at"])))

    async def eu_ai(con, msgs: list[dict], whole: float = 30, lead: str | None = None, **kw) -> str:
        """The assistant's model call: the providers the policy's section 5 names for it (ai.ASSIST_PROVIDERS); none answered: 503.
        lead (llm.chat's): asked first, only where the policy in force applies (never on the EU host alone)."""
        only = _ai_only(assist_only)
        lead = lead if only == ai.ASSIST_PROVIDERS and cfg.assist_lead in ("", "google") else None
        # a bad answer is asked once more (with one provider down, another's one malformed reply would be "busy")
        try:
            async with asyncio.timeout(whole):  # the whole chain: a link's own timeout is 25 s, and two may be slow
                for last in (False, True):
                    try:
                        # the lead on the first round alone: the chain's bad answer never sends the question to it again
                        return (await llm.chat(cfg, ai_http(), msgs, con=con, only=only, chain=ai.chain(cfg), lead=None if last else lead, **kw))[0]
                    except llm.BadAnswers:
                        if last:
                            raise
        except (llm.BadAnswers, llm.Busy, TimeoutError):
            raise ApiError("unavailable", "assistant") from None

    # appeals to the Student Government (logic/appeals.py): mine (with the Solved feed), a new one, delete mine; AI help on a draft; SG's queue
    @app.get("/api/appeals")
    def my_appeals(con: Con, v: Appeals):
        return logic.appeals.mine(con, v)

    @app.post("/api/appeals")
    def new_appeal(con: Con, v: Appeals, body: dict = Body(...)):
        return logic.appeals.send(con, v, body)

    @app.delete("/api/appeals/{aid}", status_code=204)
    def drop_appeal(con: Con, v: Appeals, aid: int):
        logic.appeals.delete(con, v, aid)

    @app.post("/api/appeals/help")
    async def appeal_help(con: Con, v: Appeals, request: Request, body: dict = Body(...)):
        """2-3 tips on what's missing, never a rewrite; the AI down: 503 and sending still works (the app says so).
        Signs of self-harm: the helplines, with or without the model."""
        lang = body.get("lang") if body.get("lang") in ("ru", "kk", "en") else "ru"
        if logic.assistant.distress(body.get("text")):  # first, past every limit and the consent: the helplines (nothing kept)
            return {"tips": [], **await run_in_threadpool(logic.assistant.care, con, lang)}
        text = await run_in_threadpool(logic.appeals.help_ok, con, v, body)
        try:
            answer = await eu_ai(con, logic.appeals.help_prompt(text, lang), whole=40, max_tokens=400, temperature=0.2,
                                 check=logic.appeals.tips_usable, timeout=20, race=True, effort="none")
        except ApiError:
            if logic.assistant.distress(text):
                return {"tips": [], **await run_in_threadpool(logic.assistant.care, con, lang)}
            raise
        return await run_in_threadpool(logic.appeals.help_reply, con, answer, text, lang)

    @app.get("/api/sg/appeals")
    def sg_queue(con: Con, v: Appeals):
        return logic.appeals.queue(con, v)

    @app.get("/api/sg/appeals/{aid}")
    def sg_appeal(con: Con, v: Appeals, aid: int):
        return logic.appeals.detail(con, v, aid)

    @app.post("/api/sg/appeals/{aid}")
    def sg_act(con: Con, v: Appeals, aid: int, body: dict = Body(...)):
        return logic.appeals.act(con, v, aid, body)

    # "Solved by your appeals": SG's people add and delete (undo: restore); everyone reads it with /api/appeals
    @app.post("/api/sg/solved")
    def sg_solved_add(con: Con, v: Appeals, body: dict = Body(...)):
        return logic.appeals.solved_add(con, v, body)

    @app.delete("/api/sg/solved/{sid}", status_code=204)
    def sg_solved_drop(con: Con, v: Appeals, sid: int):
        logic.appeals.solved_delete(con, v, sid)

    @app.post("/api/sg/solved/{sid}/restore")
    def sg_solved_restore(con: Con, v: Appeals, sid: int):
        return logic.appeals.solved_restore(con, v, sid)

    # the help desk (logic/appeals.py, desk "help"): KRI's question handed to a person; mine, a new one, delete mine; its queue
    @app.get("/api/ask")
    def my_asks(con: Con, v: Asker):
        return logic.appeals.mine(con, v, "help")

    @app.post("/api/ask")
    def new_ask(con: Con, v: Asker, body: dict = Body(...)):
        return logic.appeals.send(con, v, body, "help")

    @app.delete("/api/ask/{aid}", status_code=204)
    def drop_ask(con: Con, v: Asker, aid: int):
        logic.appeals.delete(con, v, aid, "help")

    @app.get("/api/help/appeals")
    def help_queue(con: Con, v: Asker):
        return logic.appeals.queue(con, v, "help")

    @app.get("/api/help/appeals/{aid}")
    def help_appeal(con: Con, v: Asker, aid: int):
        return logic.appeals.detail(con, v, aid, "help")

    @app.post("/api/help/appeals/{aid}")
    def help_act(con: Con, v: Asker, aid: int, body: dict = Body(...)):
        return logic.appeals.act(con, v, aid, body, "help")

    async def question_vec(body: dict):
        """DOCS=hybrid: the question's embedding for the documents' search, from Cloudflare, only where the policy names
        Cloudflare for the assistant's questions (ai_on) and the docs file has vectors to compare it with; 3 s at most in
        all, else None: the words' search alone."""
        ix = logic.assistant.DOCS
        if cfg.docs != "hybrid" or "cf" not in _ai_only(assist_only) or not (cfg.cf_account_id and cfg.cf_ai_token) \
                or not ix or not await run_in_threadpool(ix.ready) or not ix.vectors:
            return None
        try:
            async with asyncio.timeout(3):
                r = await ai_http().post(**docs.request([logic.assistant.docs_query(body)], cfg.cf_account_id, cfg.cf_ai_token))
            return docs.vectors(r)[0]
        except (TimeoutError, httpx.HTTPError, KeyError, TypeError, ValueError, IndexError) as exc:
            log.warning("docs: no question embedding (%s)", type(exc).__name__)
            return None

    # the students' assistant (logic/assistant.py): with the forum's switch and policy section; the EU host only
    @app.post("/api/assistant")
    async def assistant(con: Con, v: BoardWrite, request: Request, body: dict = Body(...)):
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0] or "ru"
        try:
            now_cfg = request.app.state.cfg  # the forum's and the subjects' switches: their buttons only where they're on
            msgs, ok = await run_in_threadpool(logic.assistant.prompt, con, v, body, lang, cfg.ask, bool(now_cfg.forum_channel),
                                               logic.subjects.on(now_cfg.subjects_file))
            if logic.assistant.DOCS:
                year = logic.assistant.intake(logic.one(con, "SELECT course FROM students WHERE user_id = ?", v.id))
                msgs = await run_in_threadpool(logic.assistant.with_docs, msgs, logic.assistant.docs_query(body),
                                               await question_vec(body), year, ok=ok)
            # Disable reasoning so the token budget goes to the cited answer.
            # Hedge slow responses with a second key after llm.HEDGE seconds.
            # Google first, for this answer alone (policy section 5), only with this student's own yes
            # (assistant.GOOGLE_YES) where kri_google allows it; no yes, or its failure: the usual chain
            yes = await run_in_threadpool(lambda: kri_google(con, v) and logic.assistant.google_yes(con, v.id))
            text = await eu_ai(con, logic.assistant.with_lang(msgs), max_tokens=700, temperature=0.3, check=logic.assistant.usable, timeout=25,
                               race=True, effort="none", lead=llm.GOOGLE if yes else None,
                               lead_ok=lambda: logic.assistant.google_yes_now(cfg.db_path, v.id))  # withdrawn meanwhile: not sent
        except ApiError as e:  # no model answer (down, or the day's 30 used): the helplines still come to one in distress
            if e.code in ("unavailable", "rate_limited") and logic.assistant.distress(body.get("q")):
                return {"text": "", "actions": [], **await run_in_threadpool(logic.assistant.care, con, lang)}
            raise
        return await run_in_threadpool(logic.assistant.reply, con, text, ok, lang, msgs[-1]["content"])

    # its feedback (logic/assistant.py): a 👍/👎 on an answer's signed topic; on 👎, the one question and answer if sent
    # Google's own yes (assistant.GOOGLE_YES): given only where kri_google allows it; withdrawn always
    @app.post("/api/assistant/google")
    def assistant_google_yes(con: Con, v: Me, body: dict = Body(...)):
        if not kri_google(con, v):
            raise ApiError("not_found")
        p = app.state.policy
        return logic.assistant.google_agree(con, v, body, (p, p + logic.account.CONSENT_VOL), lambda: kri_google(con, v))

    @app.delete("/api/assistant/google")
    def assistant_google_no(con: Con, v: Me):
        return logic.assistant.google_withdraw(con, v)

    @app.post("/api/assistant/vote", status_code=204)
    def assistant_vote(con: Con, v: BoardWrite, body: dict = Body(...)):
        logic.assistant.vote(con, v, body)

    @app.post("/api/assistant/send", status_code=204)
    def assistant_send(con: Con, v: BoardWrite, body: dict = Body(...)):
        logic.assistant.send(con, v, body)

    # a new event filled from its announcement (logic/assistant.py, below the assistant): the same switch, host and allowance
    @app.post("/api/orgs/{oid}/events/fill")
    async def event_fill(oid: int, con: Con, v: BoardWrite, body: dict = Body(...)):
        msgs, source, local = logic.assistant.fill_prompt(con, v, oid, body.get("text"), body.get("have"), body.get("question"))
        if not msgs:
            return local
        chat = body.get("question") is not None
        # a long announcement's form is long (1500 tokens cut it, then no time is left to ask again): room for both
        text = await eu_ai(con, msgs, whole=70, max_tokens=3500, temperature=0.1, check=lambda answer: logic.assistant.fill_answered(answer, chat, source), timeout=30, race=True, effort="none")  # a person waits: a slow first host races another
        patch = logic.assistant.filled(text, source, chat=chat)
        return {**local, **patch}

    # the volunteers ledger of one club (logic/vol.py, VOLUNTEERS): its President and whom she grants; each volunteer their own
    @app.get("/api/vol")
    def vol_ledger(con: Con, v: VolMe):
        return logic.vol.ledger(con, v)

    @app.get("/api/vol/mine")
    def vol_mine(con: Con, v: VolMe):
        return logic.vol.person(con, v, None)

    @app.get("/api/vol/people/{vid}")
    def vol_person(con: Con, v: VolMe, vid: int):
        return logic.vol.person(con, v, vid)

    @app.post("/api/vol/people/{vid}/link")
    def vol_link(con: Con, v: VolMe, vid: int, body: dict = Body(...)):
        return logic.vol.link(con, v, vid, body)

    # hours come from scans alone: no route enters a shift, its times or a balance; this one takes a shift out or back
    @app.patch("/api/vol/shifts/{hid}")
    def vol_edit_shift(con: Con, v: VolMe, hid: int, body: dict = Body(...)):
        return logic.vol.edit_shift(con, v, hid, body)

    @app.post("/api/vol/people/{vid}/misses")
    def vol_add_miss(con: Con, v: VolMe, vid: int, body: dict = Body(...)):
        return logic.vol.add_miss(con, v, vid, body)

    @app.post("/api/vol/misses/{mid}/drop")
    def vol_drop_miss(con: Con, v: VolMe, mid: int, body: dict = Body(...)):
        return logic.vol.drop_miss(con, v, mid, body)

    @app.post("/api/vol/meets/{sid}")
    def vol_team(con: Con, v: VolMe, sid: int, body: dict = Body(...)):
        return logic.vol.set_team(con, v, sid, body)

    # a session's door: who left without checking out (answered after Finish), and the one-time link that hands the door over
    @app.get("/api/vol/meets/{sid}/door")
    def vol_door(con: Con, v: VolMe, sid: int):
        return logic.vol.door(con, v, sid)

    @app.post("/api/vol/shifts/{hid}/resolve")
    def vol_resolve(con: Con, v: VolMe, hid: int, body: dict = Body(...)):
        return logic.vol.resolve(con, v, hid, body)

    @app.post("/api/vol/meets/{sid}/hand")
    def vol_hand(con: Con, v: VolMe, sid: int):
        return logic.vol.hand(con, v, sid)

    @app.delete("/api/vol/meets/{sid}/hand")
    def vol_unhand(con: Con, v: VolMe, sid: int):
        return logic.vol.unhand(con, v, sid)

    @app.post("/api/vol/hand")  # the link opened; the token in the body, never in a URL (the access log)
    def vol_take(con: Con, v: VolMe, body: dict = Body(...)):
        return qr.handed(con, cfg.token_key, v, body.get("token"))

    @app.post("/api/vol/access")
    def vol_access(con: Con, v: VolMe, body: dict = Body(...)):
        return logic.vol.set_access(con, v, body)

    # the map's flaws (logic/mapflaws.py): a long press on the plan reports one, the admin's list fixes them
    @app.post("/api/map/flaws", status_code=204)
    def map_flaw(con: Con, v: Me, request: Request, body: dict = Body(...)):
        student = v.role not in ("admin", "moderator")
        if student and v.student:  # students with the forum's switch and its policy section (agreed to), like a forum post (a guest: 401 below)
            board_writer(request, board_viewer(request, v), con)
        logic.mapflaws.report(con, v, body, student)

    # library seats (logic/library.py, LIBRARY): the sheet, a scanned table, a seat, "nobody here" and its answers;
    # the room's big screen by its key (seat states only); the admin's rooms, tables and sticker sheet
    @app.get("/api/library")
    def library_state(con: Con, v: Library, _: NoStore):
        return logic.library.state(con, v)

    @app.post("/api/library/table")
    def library_table(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.table(con, v, body)

    @app.post("/api/library/sit")
    def library_sit(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.sit(con, v, body)

    @app.post("/api/library/report")
    def library_report(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.report(con, v, body)

    @app.post("/api/library/still")
    def library_still(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.still(con, v, body)

    @app.post("/api/library/here")
    def library_here(con: Con, v: Library):
        return logic.library.here(con, v)

    @app.post("/api/library/leave")
    def library_leave(con: Con, v: Library):
        return logic.library.leave(con, v)

    @app.delete("/api/library/consent", status_code=204)
    def library_withdraw(con: Con, v: Library):
        logic.library.withdraw(con, v)

    @app.get("/api/library/screen/{key}")
    def library_screen(key: str, con: Con, request: Request, response: Response):
        if not request.app.state.cfg.library:
            raise ApiError("not_found")
        response.headers["Cache-Control"] = "no-store"
        return logic.library.screen(con, key)

    @app.get("/api/admin/library")
    def library_rooms(con: Con, v: Library, _: NoStore):
        return logic.library.admin_list(con, v)

    @app.post("/api/admin/library/rooms")
    def library_add_room(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.add_room(con, v, body)

    @app.patch("/api/admin/library/rooms/{rid}")
    def library_edit_room(rid: int, con: Con, v: Library, body: dict = Body(...)):
        return logic.library.edit_room(con, v, rid, body)

    @app.post("/api/admin/library/rooms/{rid}/tables")
    def library_add_tables(rid: int, con: Con, v: Library, body: dict = Body(...)):
        return logic.library.add_tables(con, v, rid, body)

    @app.patch("/api/admin/library/tables/{tid}")
    def library_edit_table(tid: int, con: Con, v: Library, body: dict = Body(...)):
        return logic.library.edit_table(con, v, tid, body)

    @app.post("/api/admin/library/rooms/{rid}/stickers", status_code=204)
    async def library_stickers(rid: int, con: Con, v: LibraryAdmin, request: Request,
                               body: object = Depends(json_body(logic.library.PAGES * logic.library.PAGE_BYTES * 4 // 3 + 4096))):
        """The sticker sheet the app drew, as a PDF into the admin's chat with the bot (it prints from any phone)."""
        room, pdf = await run_in_threadpool(logic.library.stickers, con, v, rid, body)
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)["lang"]
        await send_file(request.state.tg["id"], "stickers.pdf", pdf, texts.pick(texts.BOT, lang)["lib_stickers"][0].format(room=room), "application/pdf")  # a plain caption: no HTML escaping

    # Native research: verified students answer once; proposals are reviewed only in Admin.
    research_body = Depends(json_body(logic.research.BODY_MOST))

    @app.get("/api/research")
    def research_surveys(con: Con, v: Me, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return logic.research.surveys(con, v)

    @app.post("/api/research/requests", status_code=204)
    def research_propose(con: Con, v: Me, body: object = research_body):
        logic.research.propose(con, v, body)

    @app.post("/api/research/{slug}/answers", status_code=204)
    def research_answer(slug: str, con: Con, v: Me, body: object = Depends(json_body(logic.forms.MOST))):
        logic.research.answer(con, v, slug, body)

    @app.get("/api/admin/research")
    def research_requests(con: Con, v: Me, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return logic.research.requests(con, v)

    @app.post("/api/admin/research/{rid}", status_code=204)
    def research_approve(rid: int, con: Con, v: Me, body: object = research_body):
        logic.research.approve(con, v, rid, body)

    # to the creator (logic/helpus.py): an anonymous line (no author kept), a signed offer to help; the admin's list
    helpus_body = Depends(json_body(logic.helpus.BODY_MOST))

    @app.post("/api/helpus/anon", status_code=204)
    def helpus_anon(con: Con, v: Me, body: object = helpus_body):
        logic.helpus.send_anon(con, v, body)

    @app.post("/api/helpus/offer", status_code=204)
    def helpus_offer(con: Con, v: Me, body: object = helpus_body):
        logic.helpus.offer(con, v, body)

    @app.get("/api/helpus")
    def helpus_list(con: Con, v: Me, _: NoStore):  # contacts and notes never kept on the device
        return logic.helpus.listing(con, v)

    @app.post("/api/helpus/seen", status_code=204)
    def helpus_seen(con: Con, v: Me, body: object = helpus_body):
        logic.helpus.seen(con, v, body)

    @app.get("/api/map/flaws")
    def map_flaws(con: Con, v: Me):
        return logic.mapflaws.listing(con, v)

    @app.get("/api/map/flaws/mine")
    def map_flaws_mine(con: Con, v: Me):
        return logic.mapflaws.mine(con, v)

    @app.post("/api/map/flaws/{fid}/done", status_code=204)
    def map_flaw_done(fid: int, con: Con, v: Me, body: dict = Body(default={})):
        logic.mapflaws.done(con, v, fid, body.get("done", True))

    @app.post("/api/admin/taken-down/{target}/{tid}/restore", status_code=204)
    def restore(target: str, tid: int, con: Con, v: Me):
        media.drop(photos, logic.restore(con, v, target, tid))  # a kept photo nothing shows after the undo

    @app.post("/api/admin/reports/{target}/{tid}", status_code=204)
    def resolve_report(target: str, tid: int, con: Con, v: Me, body: dict = Body(...)):
        if target == "tgc":  # a comment in the channel's Telegram group: remove, keep, or keep and call the reports abuse
            logic.tgcomments.resolve(con, v, tid, "remove" if body.get("remove") else "abuse" if body.get("abuse") else "keep", body.get("rule"))
            return
        media.drop(photos, logic.resolve_report(con, v, target, tid, bool(body.get("remove"))))

    @app.post("/api/me/tg-comment")
    def tg_comment(con: Con, v: Me):
        """My own comment the bot deleted in the channel's group, under an hour old: shown to the Telegram account that
        wrote it (the signed initData), never by a link; null for anyone else, the same as for nothing."""
        return logic.tgcomments.take_saved(con, v)

    @app.post("/api/events/{eid}/seats")
    def add_seats(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.add_seats(con, v, eid, body.get("add"))

    @app.post("/api/events/{eid}/decline")
    def decline(eid: int, con: Con, v: Me, body: dict | None = Body(None)):
        return logic.decline(con, v, eid, (body or {}).get("note"))

    @app.get("/api/events/{eid}/meeting")
    def meeting_answers(eid: int, con: Con, v: Me):
        return logic.meeting_answers(con, v, eid)

    @app.get("/api/events/{eid}/leaders")
    def leaders_answers(eid: int, con: Con, v: Me):
        return logic.leaders_answers(con, v, eid)

    @app.get("/api/events/{eid}/invites")
    def event_invites(eid: int, con: Con, v: Me):
        return logic.event_invites(con, v, eid)

    @app.post("/api/events/{eid}/invites")
    def invite_friend(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.invite_friend(con, v, eid, body.get("userId"))

    @app.post("/api/events/{eid}/photos")
    async def add_album_photo(eid: int, request: Request, con: Con, v: Me):
        """A photo for the guests' album: the file is the body, like /api/photos."""
        data = await read_upload(request)
        if not logic.can_add_album_photo(con, v, eid):  # before the work, not only after it
            raise ApiError("forbidden")
        saved = await _picture(lambda d: media.save(d, photos, trim=True), data)
        return await run_in_threadpool(logic.add_album_photo, con, v, eid, saved)

    @app.delete("/api/events/{eid}/photos/{fid}")
    def remove_album_photo(eid: int, fid: int, con: Con, v: Me):
        ev, gone = logic.remove_album_photo(con, v, eid, fid)
        media.drop(photos, gone)
        return ev

    # ------------------------------------------------------------ attendee list as a file

    @app.post("/api/events/{eid}/attendees/export", status_code=204)
    async def export_attendees(eid: int, con: Con, v: Me):
        """The bot sends the CSV to the organizer's own chat: it opens on any phone and can be forwarded (a download
        link would need the app's sign-in, which Telegram's downloader doesn't carry)."""
        e, people = await run_in_threadpool(logic.attendees_export, con, v, eid)
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.attendees_csv(u["lang"], e["title"], people))

    async def send_file(tg_id: int, name: str, data: bytes, caption: str, mime: str = "text/csv") -> None:
        """A file (a CSV, the library's stickers) into the person's own chat with the bot (asked for by them): it opens
        on any phone and can be forwarded."""
        try:
            async with httpx.AsyncClient(timeout=60) as http:
                r = await bot._tg(cfg, http, "sendDocument", {"chat_id": str(tg_id), "caption": caption}, files={"document": (name, data, mime)})
            answer = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("file: %s", type(exc).__name__)
            raise ApiError("unavailable", "telegram") from None
        if r.status_code == 403:  # never started the bot, or blocked it
            raise ApiError("forbidden", "no_dm")
        if not answer.get("ok"):
            log.warning("file: %s", answer.get("description"))
            raise ApiError("unavailable", "telegram")

    # ------------------------------------------------------------ starting a club

    @app.get("/api/club-applications/mine")
    def my_club_application(con: Con, v: Me):
        return {"application": logic.my_club_application(con, v)}

    @app.post("/api/club-applications")
    def apply_club(con: Con, v: Me, body: dict = Body(...)):
        return logic.apply_club(con, v, body)

    @app.post("/api/admin/club-applications/{aid}")
    def decide_club_application(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.decide_club_application(con, v, aid, bool(body.get("approve")), body.get("reason"))

    # ------------------------------------------------------------ the path to the official ✓ (logic/clubs.py)

    @app.get("/api/orgs/{oid}/official-path")
    def official_path(oid: int, con: Con, v: Me):
        return {"path": logic.official_path(con, v, oid)}

    @app.post("/api/orgs/{oid}/official-path")
    def ask_official(oid: int, con: Con, v: Me):
        return {"path": logic.ask_official(con, v, oid)}

    @app.post("/api/admin/official-requests/{rid}")
    def decide_official(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.decide_official(con, v, rid, bool(body.get("approve")), body.get("reason"))

    # ------------------------------------------------------------ the chats directory

    @app.get("/api/chats")
    def list_chats(con: Con, v: Me):
        return logic.chats(con, v)

    @app.post("/api/chats/suggest")
    async def suggest_chat(con: Con, v: Me, body: dict = Body(...)):
        """A chat suggested from the app's own sheet (not through the bot's chat): @name, a t.me link or an
        invite link. {status: sent | waiting | exists | limit | later | slow | notchat | bad, title}."""
        if not v.student:
            raise logic.ApiError("forbidden")
        url = logic.chat_link(str(body.get("link") or "")[:200])
        if not url:
            return {"status": "bad", "title": ""}
        async with httpx.AsyncClient(timeout=10) as http:
            status, title, _ = await bot_dm.suggest(cfg, http, con, v.id, url)
        return {"status": status, "title": title}

    @app.post("/api/chats/{cid}/opened", status_code=204)
    def chat_opened(cid: int, con: Con, v: Me):
        logic.chat_opened(con, v, cid)

    @app.post("/api/admin/grants")
    def grant(con: Con, v: Me, body: dict = Body(...)):
        return logic.grant(con, v, body.get("userId"), body.get("code"), body.get("orgId"), body.get("reason"))

    @app.get("/api/admin/staff")
    def staff(con: Con, v: Me):
        return logic.staff(con, v)

    @app.post("/api/admin/staff")
    def staff_set(con: Con, v: Me, body: dict = Body(...)):
        return logic.set_staff(con, v, body.get("userId"), body.get("role"))

    @app.post("/api/admin/ban")
    def ban(con: Con, v: Me, body: dict = Body(...)):
        return logic.set_ban(con, v, body.get("userId"), body.get("on"), body.get("reason"))

    @app.get("/api/admin/audit")
    def audit(con: Con, v: Me):
        return logic.audit(con, v)

    @app.post("/api/stats", status_code=204)
    def usage_stats(con: Con, v: Me, body: dict = Body(...)):
        logic.stats.add(con, v.id, body)

    @app.post("/api/stats/andr", status_code=204)
    def android_page_stats(request: Request, con: Con, k: str = ""):
        """kbtu.sow.kz/android.html's steps (a sendBeacon, signed out): the Android tester funnel's counts, no person
        (the address only throttles, in memory, this minute)"""
        logic.stats.page_hit(con, k, _visitor_ip(request))

    @app.get("/api/admin/ai-limits")  # the creator's alone: his AI accounts' limits as his machine pushed them (admin ai-limits)
    def ai_limits(con: Con, v: Me):
        return logic.ailimits.get(con, v)

    @app.get("/api/admin/stats")
    def admin_stats(con: Con, v: Me):
        return logic.admin_stats(con, v)

    @app.post("/api/admin/grants/scan")
    def grant_scan(con: Con, v: Me, body: dict = Body(...)):
        return logic.grant_scan(con, v, body.get("qr"), body.get("code"), body.get("run"))

    @app.post("/api/grant-links/{token}")
    def use_grant_link(token: str, con: Con, v: Me):
        return logic.use_grant_link(con, v, token)

    @app.post("/api/admin/grants/take-back")
    def take_back(con: Con, v: Me, body: dict = Body(...)):
        return logic.take_back(con, v, body.get("userId"), body.get("code"))

    @app.delete("/api/admin/grants/{gid}", status_code=204)
    def ungrant(gid: int, con: Con, v: Me):
        logic.ungrant(con, v, gid)

    @app.post("/api/admin/grants/undo")
    def undo_batch(con: Con, v: Me, body: dict = Body(...)):
        return {"undone": logic.undo_batch(con, v, body.get("batch"))}

    @app.get("/api/admin/grants/of/{uid}")
    def awards_of(uid: int, con: Con, v: Me):
        return logic.awards_of(con, v, uid)

    @app.get("/api/admin/awards")
    def award_counts(con: Con, v: Me):
        return logic.award_counts(con, v)

    @app.get("/api/admin/awards/{award}/people")
    def award_people(award: str, con: Con, v: Me):
        return logic.award_people(con, v, award)

    @app.get("/api/admin/grant-links")
    def my_links(con: Con, v: Me):
        return logic.my_links(con, v)

    @app.delete("/api/admin/grant-links/{token}", status_code=204)
    def revoke_link(token: str, con: Con, v: Me):
        logic.revoke_link(con, v, token)

    # Admin → Awards → Show QR: open one (its first code), then the current code every slot; closing it: revoke above
    @app.post("/api/admin/badge-qr")
    def open_qr(con: Con, v: Me, body: dict = Body(...)):
        return logic.open_qr(con, v, body.get("code"))

    @app.get("/api/admin/badge-qr/{token}")
    def qr_code(token: str, con: Con, v: Me):
        return logic.qr_code(con, v, token)

    @app.post("/api/badge-qr")
    def claim_qr(con: Con, v: Me, body: dict = Body(...)):
        return logic.claim_qr(con, v, body.get("p"))

    # Admin → Awards: find a student with their awards; everyone counted in a check-in session (the owner)
    @app.get("/api/admin/badges/sessions")
    def badge_sessions(con: Con, v: Me):
        return logic.badge_sessions(con, v)

    @app.get("/api/admin/stats/{day}")
    def admin_day(day: int, con: Con, v: Me):
        return logic.admin_day(con, v, day)

    @app.get("/api/admin/ai")
    async def admin_ai(con: Con, v: Me):
        out = logic.admin_ai(con, v, [x.name for x in llm.links(cfg, llm.GOOGLE) + llm.links(cfg)])  # Google's lead first
        async with httpx.AsyncClient() as http:
            out["accounts"] = await llm.munito_account(cfg, http)  # Munito's usage and limits per key
        return out

    @app.post("/api/admin/ai/retry", status_code=204)
    def admin_ai_retry(con: Con, v: Me):
        logic.ai_retry(con, v)

    @app.post("/api/admin/chats")
    async def add_chat(con: Con, v: Me, body: dict = Body(...)):
        peek = await chat_peek(logic.chat_input(v, body))  # checked before going to Telegram

        def save() -> dict:
            try:
                return logic.add_chat(con, v, body, peek)
            finally:  # a club's row joined the catalog with its own avatar, or the add was refused
                if peek.get("photo") and logic.photo_free(con, peek["photo"]):
                    media.drop(photos, [peek["photo"]])
        return await run_in_threadpool(save)

    @app.put("/api/admin/chats/{cid}/org")
    def chat_org(cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_chat_org(con, v, cid, body.get("orgId"))

    @app.put("/api/admin/chats/{cid}/section")
    def chat_section(cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_chat_section(con, v, cid, body.get("section"))

    @app.post("/api/admin/chats/{cid}/approve")
    def approve_chat(cid: int, con: Con, v: Me):
        return logic.approve_chat(con, v, cid)

    @app.delete("/api/admin/chats/{cid}", status_code=204)
    def delete_chat(cid: int, con: Con, v: Me):
        logic.delete_chat(con, v, cid)  # with an Undo: its avatar goes in the bot's round a week later (chats_gone)

    # ------------------------------------------------------------ Admin → Inbox, Done, People (logic/inbox.py)

    @app.get("/api/admin/inbox")
    def admin_inbox(con: Con, v: Me):
        return logic.inbox.inbox(con, v)

    @app.post("/api/admin/done/{aid}/undo", status_code=204)
    def admin_undo(aid: int, con: Con, v: Me):
        media.drop(photos, logic.inbox.undo(con, v, aid))

    @app.get("/api/admin/notifications")
    def admin_notifications(con: Con, v: Me):
        return logic.staff_mutes(con, v)

    @app.put("/api/admin/notifications/{kind}")
    def admin_set_notification(kind: str, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_staff_mute(con, v, kind, body.get("on"))

    @app.get("/api/admin/people")
    def admin_people(con: Con, v: Me, q: str = ""):
        return logic.find_people(con, v, q)

    # the one search (logic/search.py): events and clubs by any of their names, what the searcher may see (Admin: all)
    @app.get("/api/search")
    def find_all(con: Con, v: Me, q: str = ""):
        return {"events": logic.search.events(con, v, q[:80]), "clubs": logic.search.clubs(con, v, q[:80])}

    # the app's global search, what it doesn't hold: findable people and the forum channel's posts (logic/search.more)
    @app.get("/api/search/more")
    def find_more(request: Request, con: Con, v: Me, q: str = ""):
        try:
            forum = bool(forum_viewer(request, v, con))
        except ApiError:
            forum = False
        return logic.search.more(con, v, q[:80], forum=forum, channel=request.app.state.cfg.forum_channel)

    @app.put("/api/events/{eid}/reg-until")
    def set_reg_until(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_reg_until(con, v, eid, body.get("until"))

    # game rooms (logic/rooms.py; the games: logic/spy.py): any signed-in person, students or not (a friend's link)
    @app.post("/api/rooms")
    def room_create(con: Con, v: Me, body: dict = Body(...)):
        return logic.rooms.create(con, v, body)

    @app.post("/api/rooms/join")  # by the 4-digit code: typed, or the QR / link startapp=g_<code>
    def room_join(con: Con, v: Me, body: dict = Body(...)):
        return logic.rooms.join(con, v, body.get("code"))

    @app.get("/api/rooms/{rid}")  # ?v=<the version the phone has>: 204 while it is still that one
    def room_get(rid: int, con: Con, v: Me, have: int | None = Query(None, alias="v")):
        r = logic.rooms.get(con, v, rid, have)
        return Response(status_code=204) if r is None else r

    @app.post("/api/rooms/{rid}")  # one move: {id, v, type, ...}
    def room_act(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.rooms.act(con, v, rid, body)

    # Verified KBTU chess (logic/chess.py).
    @app.get("/api/chess")
    def chess_lobby(con: Con, v: Me, _: NoStore):
        return chess.lobby(con, v)

    @app.get("/api/chess/challenges")
    def chess_challenges(con: Con, v: Me, _: NoStore):
        return chess.challenges(con, v)

    @app.get("/api/chess/standings")
    def chess_standings(con: Con, v: Me, _: NoStore, offset: int = Query(0, ge=0, le=100_000),
                        mode: chess.RatingMode = "blitz"):
        return chess.standings(con, v, offset, mode)

    @app.put("/api/chess/player", status_code=204)
    def chess_enroll(con: Con, v: Me, consent: str = Body(embed=True, max_length=32)):
        chess.enroll(con, v, consent)

    @app.put("/api/chess/player/theme")
    def chess_theme(con: Con, v: Me, theme: Literal["sage", "slate", "larpers"] = Body(embed=True)):
        return chess.set_theme(con, v, theme)

    @app.delete("/api/chess/player", status_code=204)
    def chess_withdraw(con: Con, v: Me):
        chess.withdraw(con, v)

    @app.put("/api/chess/queue")
    def chess_queue(con: Con, v: Me, search: bool = Body(embed=True),
                    control: str = Body(chess.DEFAULT_CONTROL, max_length=6)):
        return chess.queue(con, v, search, control)

    @app.post("/api/chess/invites/{uid}")
    def chess_invite(uid: ChessId, con: Con, v: Me, control: str = Body(chess.DEFAULT_CONTROL, embed=True, max_length=6),
                     ranked: bool = Body(False)):
        return chess.invite(con, v, uid, control, ranked)

    @app.put("/api/chess/invites/{uid}/mute")
    def chess_mute(uid: ChessId, con: Con, v: Me, muted: bool = Body(embed=True)):
        return chess.set_invite_mute(con, v, uid, muted)

    @app.post("/api/chess/invites/{iid}/{action}")
    def chess_answer(iid: ChessId, action: Literal["accept", "decline", "cancel"], con: Con, v: Me):
        return chess.answer(con, v, iid, action)

    @app.get("/api/chess/games/{gid}")
    def chess_game(gid: ChessId, con: Con, v: Me, _: NoStore, version: int | None = Query(None, alias="v")):
        game = chess.game(con, v, gid, version)
        return Response(status_code=204, headers={"Cache-Control": "no-store"}) if game is None else game

    @app.post("/api/chess/games/{gid}/{action}")
    def chess_play(gid: ChessId, action: Literal["move", "resign", "draw", "decline"], con: Con, v: Me,
                   version: int = Body(embed=True, ge=1), ply: int = Body(embed=True, ge=0),
                   move: str | None = Body(None, max_length=5)):
        return chess.play(con, v, gid, action, version, ply, move)

    # Secret Santa (logic/santa.py): the one draw. No route reads pairs: each giver's own is on the event's page
    @app.post("/api/orgs/{oid}/santa")  # Studio's one button: the club's game, made and published (or the running one)
    def santa_start(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.start(con, v, oid, body)

    @app.post("/api/events/{eid}/santa/draw")
    def santa_draw(eid: int, con: Con, v: Me):
        return logic.santa.draw(con, v, eid)

    @app.put("/api/events/{eid}/santa")  # the game's budget and deadline, until the draw
    def santa_settings(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.settings(con, v, eid, body)

    @app.put("/api/events/{eid}/santa/wish")  # my own wishlist, changed while I'm in (before and after the draw)
    def santa_wish(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.rewish(con, v, eid, body.get("wish"))

    @app.get("/api/events/{eid}/santa/chat")  # my two threads (with my person, with my Santa): the pair's own people alone
    def santa_chat(eid: int, con: Con, v: Me):
        return logic.santa.chat(con, v, eid)

    @app.post("/api/events/{eid}/santa/chat")
    def santa_write(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.write(con, v, eid, body)

    @app.post("/api/events/{eid}/santa/chat/report", status_code=204)
    def santa_report(eid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.santa.report(con, v, eid, body)

    @app.get("/api/admin/santa-reports")  # the app's staff: the reported threads, whole, with both their people
    def santa_reports(con: Con, v: Me):
        return logic.santa.reports(con, v)

    @app.post("/api/admin/santa-reports/{rid}/done", status_code=204)
    def santa_report_done(rid: int, con: Con, v: Me):
        logic.santa.report_done(con, v, rid)

    @app.post("/api/events/{eid}/santa/remind")  # "Remind those not in yet", once a day
    def santa_remind(eid: int, con: Con, v: Me):
        return logic.santa.remind(con, v, eid)

    @app.post("/api/events/{eid}/door-open")
    def open_door(eid: int, con: Con, v: Me):
        return logic.open_door(con, v, eid)

    @app.delete("/api/admin/events/{eid}", status_code=204)
    def admin_delete_event(eid: int, con: Con, v: Me):
        logic.admin_delete_event(con, v, eid)  # hidden now, gone a day later (the Undo's day)

    # ------------------------------------------------------------ the clubs registry for DMP

    @app.get("/api/registry/orgs")
    def registry(con: Con, v: Me, back: int = 0):
        return logic.registry(con, v, back)

    @app.get("/api/registry/chats")
    def registry_chats(con: Con, v: Me):
        """DMP's tree of every organisation's groups (DMP Head+ and the admin)."""
        return logic.chattree.all_clubs(con, v)

    @app.get("/api/registry/memos")
    def registry_memos(con: Con, v: Me):
        return logic.registry_memos(con, v)

    @app.get("/api/registry/orgs/{oid}/members")
    def registry_roster(oid: int, con: Con, v: Me):
        return logic.registry_roster(con, v, oid)

    @app.get("/api/registry/search")
    def registry_search(con: Con, v: Me, q: str = ""):
        return logic.registry_search(con, v, q)

    @app.post("/api/registry/orgs/{oid}/official")
    def set_official(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_official(con, v, oid, body.get("on"))

    @app.post("/api/registry/export", status_code=204)
    async def registry_export(con: Con, v: Me):
        people = await run_in_threadpool(logic.registry_export, con, v)
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.registry_csv(u["lang"], people))

    # ------------------------------------------------------------ share card

    @app.post("/api/share")
    async def share(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """A card for shareMessage (Bot API 8.0), built by the server from its own templates, so nothing the client
        sends ends up in a message from our bot: an event (a photo card), my friend invite, a club's invite, a live forum post or
        one of my achievements (a line of text and our bot's button; no bare links in chats)."""
        kind = body.get("kind")
        try:
            ref = int(body.get("id") or 0)
        except (TypeError, ValueError):
            raise ApiError("bad_input") from None
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0]
        stamp = time.time_ns() // 1_000_000
        # a student's event, post and award cards carry their share code (seats.ev_ref, never the friend link's code nor
        # an id): an open of it is their referral (account.refer), a sign-up by it a club member's "Who brought"
        by = f"_{logic.seats.ev_ref(v.id)}" if v.student else ""
        if kind == "ev":
            e = logic.event(con, v, ref)
            if e["status"] != "published":
                raise ApiError("closed")
            caption, button = texts.share_event(lang, e["title"], e["startsAt"], texts.where(e["place"], e["online"], lang),
                                                  " × ".join([e["org"]["name"], *([e["coHost"]["name"]] if e["coHost"] else [])]), e["price"], e["taken"])
            # the photo, else the video's poster (a photo of the same name)
            cover = logic.one(con, """SELECT COALESCE(f.path, x.path) AS path FROM events e LEFT JOIN files f ON f.id = e.cover_file_id
                LEFT JOIN videos x ON x.id = e.video_id AND x.status = 'ready' WHERE e.id = ? AND COALESCE(f.path, x.path) IS NOT NULL""", ref)
            # no photo: the event's own poster (its colour and emoji, as in the app)
            photo = f"https://{cfg.domain}/media/{cover['path']}.jpg" if cover else \
                f"https://{cfg.domain}/og/poster.jpg?c={(e['color'] or e['tint'] or '#3B6BFF').lstrip('#')}&e={e['emoji'] or 'sparkles_3d'}"
            start = f"ev_{ref}{by}"
            result = {"type": "photo", "id": f"ev-{ref}-{stamp}", "photo_url": photo, "thumbnail_url": photo, "caption": caption, "parse_mode": "HTML",
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp={start}"}]]}}
        elif kind in ("rf", "join", "pres", "rc", "gl"):
            if kind == "gl":  # the admin's award link (logic.grant_link): up to `uses` people (null: no cap) for `days`
                code = body.get("code")
                uses, days = body.get("uses", 1), body.get("days", 7)
                token = logic.grant_link(con, v, code, uses, days)
                start = f"gl_{token}"
                fields = {"award": texts.pick(texts.BADGE_TITLES if code in logic.BADGE_OF else texts.ACH_NAMES, lang)[code],
                          "until": texts.when(logic.one(con, "SELECT expires_at FROM grant_links WHERE token = ?", token)[0], lang).split(",")[0]}
                # a badge's variant: its own card, "Get it"; for many, "pass it on"
                kind = ("gb" if uses == 1 else "gm") if code in logic.BADGE_OF else "gl"
            elif kind == "rc":  # a club's open recruitment round (casting.py): anyone may pass it on
                r = logic.one(con, "SELECT r.closes_at, o.name FROM rounds r JOIN orgs o ON o.id = r.org_id WHERE r.org_id = ? AND o.status = 'active' AND r.status = 'open' AND r.closes_at > ?",
                              ref, logic.now())
                if not r:
                    raise ApiError("closed")
                start, fields = f"rc_{ref}", {"club": r["name"], "until": texts.when(r["closes_at"], lang)}
            elif kind == "rf":  # my one invite link (referral and friends): my link code, never my ID nor my badge's secret
                if not v.student:
                    raise ApiError("need_student")
                start = f"r_{logic._qr_code(con, v.id, 'link_code')}"
                fields = {"name": logic.shown_name(logic.one(con, logic.PERSON + " WHERE u.id = ?", v.id))}
            elif kind == "join":  # a one-time member link, Vice+; each card is a fresh link; many: the team's 7-day link
                link = logic.team_link(con, v, ref) if body.get("many") is True else logic.invite(con, v, ref)
                start = f"join_{ref}_{link['token']}"
                fields = {"club": logic.one(con, "SELECT name FROM orgs WHERE id = ?", ref)["name"]}
                if "expiresAt" in link:
                    kind, fields["until"] = "jm", texts.when(link["expiresAt"], lang).split(",")[0]
            else:  # a new club's one-time President link, the admin; each card is a fresh link
                start = f"pres_{ref}_{logic.president_link(con, v, ref)['token']}"
                fields = {"club": logic.one(con, "SELECT name FROM orgs WHERE id = ?", ref)["name"]}
            title, text, button = texts.share_invite(kind, lang, **fields)
            result = {"type": "article", "id": f"{kind}-{ref}-{stamp}", "title": title,
                      "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp={start}"}]]}}
        elif kind == "aw":  # an achievement of mine: the reader's button opens their own progress toward it
            code = body.get("code")
            a = next((x for x in logic.achievements(con, v.id) if x["code"] == code and x["level"] > 0), None) if v.student and code not in logic.PRIVATE and code != "activist" else None  # Chief activist counts anonymous posts: never shared
            if not a:
                raise ApiError("bad_input")
            title, text, button = texts.share_award(lang, a.get("variant") or code, a["level"], len(a["levels"]), a["levels"][a["level"] - 1]["rarity"])
            result = {"type": "article", "id": f"aw-{code}-{stamp}", "title": title,
                      "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=aw_{code}{by}"}]]}}
        elif kind == "fp":  # a forum post live in the public channel: anyone may pass it on; the link carries its id and the share code
            # (not on my own anonymous post: the one code on all my cards would tie it to me)
            p = cfg.forum_channel and logic.one(con, "SELECT body, anon, user_id FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0", ref)
            if not p:  # one answer for every refusal (held, hidden, gone, unknown, not out yet, the channel off): nothing to tell apart
                raise ApiError("closed")
            title, text, button, words = texts.share_post(lang, p["body"])
            result = {"type": "article", "id": f"fp-{ref}-{stamp}", "title": title, **({"description": words} if words else {}),
                      "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=fp_{ref}{'' if p['anon'] and p['user_id'] == v.id else by}"}]]}}
        else:
            raise ApiError("bad_input")
        url = result["reply_markup"]["inline_keyboard"][0][0]["url"]
        words = texts.plain(result["caption"] if result["type"] == "photo" else result["input_message_content"]["message_text"])
        if body.get("handoff") is True:  # outside Telegram (a browser, the phone apps): the card waits for the bot, which hands it
            # to Telegram's chat picker (bot_dm._share_start); an account with no Telegram gets the words and the button's link
            tg = request.state.tg.get("id")
            return {"open": f"https://t.me/{cfg.bot_username}?start=sh_{logic.share_hold(con, v.id, tg, result)}"} if tg else {"link": url, "text": words}
        if body.get("link") is True:  # no card here (an old Telegram, an older web build): its words, the button's link under them
            return {"link": url, "text": words}
        try:
            async with httpx.AsyncClient(timeout=10) as http:
                r = (await bot._tg(cfg, http, "savePreparedInlineMessage", {
                    "user_id": request.state.tg["id"], "result": result,
                    "allow_user_chats": True, "allow_group_chats": True, "allow_channel_chats": True})).json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("share card: %s", type(exc).__name__)
            raise ApiError("unavailable", "telegram") from None
        if not r.get("ok"):
            log.warning("share card: %s", r.get("description"))
            raise ApiError("unavailable", "telegram")
        return {"id": r["result"]["id"]}

    # ------------------------------------------------------------ the forum: F1 find people (logic/forum.py)

    async def screen(con, author: int, text: str) -> bool | None:
        # Reports can resubmit someone else's words. Only their own agreement covers those words.
        current = logic.account.accepted(con, author, app.state.policy)
        return await ai.screen(cfg, ai_http(), text, only=screen_only if current else ai.EU_ONLY)

    @app.get("/api/forum/me")
    def forum_me(con: Con, v: Forum):
        return logic.my_forum(con, v)

    @app.put("/api/forum/me")
    def forum_set_me(con: Con, v: Forum, body: dict = Body(...)):
        return logic.set_my_forum(con, v, body)

    @app.get("/api/forum/skills")
    def forum_skills(con: Con, v: Forum, q: str = ""):
        return logic.skills(con, v, q[:40])

    @app.post("/api/forum/skills")
    async def forum_new_skill(con: Con, v: Forum, body: dict = Body(...)):
        """A skill by name: the one there is, close ones to pick ({didYouMean}), or a new one if the AI doesn't object
        (no answer: it's made, and stays the maker's own until three people have it or a moderator approves)."""
        found = await run_in_threadpool(logic.forum.reserve_skill, con, v, body.get("name"), body.get("force") is True)
        if "name" not in found:
            return found
        if await screen(con, v.id, found["name"]) is False:
            raise ApiError("bad_input", "ai")
        return {"skill": await run_in_threadpool(logic.add_skill, con, v, found["name"])}

    @app.patch("/api/forum/skills/{sid}")
    def forum_skill_mod(sid: int, con: Con, v: Forum, body: dict = Body(...)):
        return logic.skill_mod(con, v, sid, body)

    @app.get("/api/forum/asks")
    def forum_asks(con: Con, v: Forum, skill: int | None = None):
        return logic.asks(con, v, skill)

    @app.post("/api/forum/asks")
    async def forum_new_ask(con: Con, v: Forum, body: dict = Body(...)):
        a = await run_in_threadpool(logic.create_ask, con, v, body, None, screening=True)
        verdict = await screen(con, v.id, f"{a['title']}\n{a['body']}")  # no answer: held for a moderator
        return await run_in_threadpool(logic.forum.settle_ask, con, v, a["id"], verdict)

    # ------------------------------------------------------------ the forum channel (logic/fchannel.py): posts from the app
    F = logic.fchannel

    @app.get("/api/forum-posts")
    def fchan_mine(con: Con, v: FChan):
        return F.mine(con, v)

    @app.get("/api/forum-posts/revealed")
    def fchan_revealed(con: Con, v: FChan):
        return {"revealed": F.revealed(con), "next": F.next_post(con, v.id)}  # next: when I may post again (the pace), null: now

    @app.get("/api/forum-posts/feed/page")
    def fchan_page(con: Con, v: FChan, _: NoStore, order: Literal["for_you", "new"] = "for_you", cursor: str | None = None):
        return F.feed_page(con, v, order, cursor)

    @app.get("/api/forum-posts/feed/post/{pid}")
    def fchan_post(pid: int, con: Con, v: FChan, _: NoStore):
        return F.feed_post(con, v, pid)

    @app.get("/api/forum-posts/visit")
    def fchan_visit(con: Con, v: FChan):
        return F.visit(con, v)

    @app.put("/api/forum-posts/visit", status_code=204)
    def fchan_seen(con: Con, v: FChan, body: dict = Body(...)):
        F.mark_seen(con, v, body.get("msg"))

    @app.put("/api/forum-posts/{pid}/heart")
    def fchan_heart(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.set_heart(con, v, pid, body.get("hearted"))  # builds before reactions

    @app.put("/api/forum-posts/{pid}/react")
    def fchan_react(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.set_reaction(con, v, pid, body.get("emoji"))  # one of fchannel.REACTIONS, or null: mine taken back

    @app.put("/api/forum-posts/{pid}/vote")
    def fchan_vote(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.vote(con, v, pid, body.get("choice"))  # final; the poll as my card shows it now

    @app.put("/api/forum-posts/{pid}/coming")
    def fchan_coming(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.set_coming(con, v, pid, body.get("coming"))  # an ask for help: "I'm coming", its author sees who

    @app.post("/api/forum-posts")
    async def fchan_new(con: Con, v: FChanWrite, body: dict = Body(...)):
        pid, text = await run_in_threadpool(F.reserve, con, v, body)  # held, inside the day's one, before the AI is asked
        verdict = await ai.screen_post(cfg, ai_http(), text, **_ai_eu())
        p = await run_in_threadpool(F.settle, con, v, pid, verdict)  # live: the bot's round publishes it within seconds
        if p["status"] == "gone":  # the AI saw no message in it, or an ad: said, never silently (the app gives the words back)
            raise ApiError("bad_input", "ad" if verdict == "ad" else "noise", {"post": pid, "appeal": body.get("poll") is None  # a poll: written anew
                                                                                   and await run_in_threadpool(F.appeals_left, con, v.id) > 0})
        return p | {"ai": verdict in ("person", "flag")}  # held by the AI's word: the app asks why (/why)

    @app.post("/api/forum-posts/{pid}/edit")
    async def fchan_edit(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        """My live post's new words (and photos): the same gates and AI look as a new post, the pace counting it; its
        yes changes the post and the bot edits the channel message in place; a doubt waits for a moderator."""
        eid, text = await run_in_threadpool(F.edit_reserve, con, v, pid, body)
        verdict = await ai.screen_post(cfg, ai_http(), text, **_ai_eu())
        e = await run_in_threadpool(F.edit_settle, con, v, eid, verdict)
        if e["state"] == "refused":  # no message in it, or an ad: said, the post as it was (the app gives the words back)
            raise ApiError("bad_input", "ad" if verdict == "ad" else "noise", {"edit": eid})
        return e

    @app.post("/api/forum-edits/{eid}/mod", status_code=204)
    def fchan_edit_mod(eid: int, con: Con, v: FChan, body: dict = Body(...)):
        F.edit_mod_decide(con, v, eid, body.get("ok"))

    @app.post("/api/forum-posts/photos")
    async def fchan_photo(request: Request, con: Con, v: FChanWrite):
        """A photo for my next post (the file itself is the body), re-encoded (no EXIF) under a random name, never the
        content hash: the same picture as an avatar must not tell an anonymous author (fchannel.add_photo)."""
        data = await read_upload(request)
        await run_in_threadpool(F.photo_room, con, v)  # the hour's slot taken before the work
        saved = await _picture(media.save, data, photos, secrets.token_bytes(32))
        try:
            return await run_in_threadpool(F.add_photo, con, v, saved)
        except BaseException:  # refused (its shape), or the write failed: no files without a row (nothing would find them)
            media.drop(photos, [saved["path"]])
            raise

    @app.post("/api/forum-posts/{pid}/appeal")
    def fchan_appeal(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.appeal(con, v, pid, body)  # to a moderator, the words given back (the refusal wiped them)

    # why the AI refused or held my post or reply, in its own words (ai.explain, phase 2): asked by the app once the
    # outcome is on screen, so nobody waits on it; once each; null: the app keeps its template words
    @app.post("/api/forum-posts/{pid}/why")
    async def fchan_why(pid: int, con: Con, v: FChanWrite, body: dict = Body(default={})):
        text, verdict = await run_in_threadpool(F.why_post, con, v, pid, body)
        got = await ai.explain(cfg, ai_http(), text, verdict, **_ai_eu())
        await run_in_threadpool(F.said, con, "fchan_posts", pid, got)  # the moderator's queue reads it too
        return {"explain": got}

    @app.post("/api/forum-replies/{rid}/why")
    async def fchan_reply_why(rid: int, con: Con, v: FChanWrite):
        text, verdict = await run_in_threadpool(F.why_reply, con, v, rid)
        got = await ai.explain(cfg, ai_http(), text, verdict, **_ai_eu())
        await run_in_threadpool(F.said, con, "fchan_replies", rid, got)
        return {"explain": got}

    @app.delete("/api/forum-posts/{pid}", status_code=204)
    def fchan_drop(pid: int, con: Con, v: FChan):
        F.delete(con, v, pid)

    @app.get("/api/forum-posts/mod")
    def fchan_mod(con: Con, v: FChan):
        return F.mod_queue(con, v)

    @app.post("/api/forum-posts/{pid}/mod", status_code=204)
    def fchan_mod_decide(pid: int, con: Con, v: FChan, body: dict = Body(...)):
        F.mod_decide(con, v, pid, body.get("ok"), body.get("again", False))

    @app.post("/api/forum-posts/{pid}/restore", status_code=204)
    def fchan_mod_restore(pid: int, con: Con, v: FChan):
        F.mod_restore(con, v, pid)

    @app.post("/api/forum-posts/{pid}/republish", status_code=204)
    def fchan_mod_republish(pid: int, con: Con, v: FChan):
        F.mod_republish(con, v, pid)

    @app.post("/api/forum-posts/{pid}/reveal")
    def fchan_reveal(pid: int, con: Con, v: FChan):
        return F.reveal(con, v, pid)

    # the anonymous author's replies in the comments (fchannel.reply_*): the author's own view and actions; moderators'
    # in the Admin sheet (mod_queue's "replies")
    @app.get("/api/forum-posts/{pid}/replies")
    def fchan_replies(pid: int, con: Con, v: FChan):
        return F.replies(con, v, pid)

    @app.post("/api/forum-posts/{pid}/replies")
    async def fchan_reply(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        rid, text = await run_in_threadpool(F.reply_reserve, con, v, pid, body)  # held, inside the caps, before the AI is asked
        verdict = await ai.screen_reply(cfg, ai_http(), text, **_ai_eu())
        return await run_in_threadpool(F.reply_settle, con, v, pid, rid, verdict) | {"ai": verdict in ("person", "flag")}  # held by the AI: /why

    # a signed comment written in the app (fchannel.comment_*): the same AI look and moderators as a reply, sent by the bot
    # under the person's short name; the thread shows what was written in the app
    @app.get("/api/forum-posts/{pid}/thread")
    def fchan_thread(pid: int, con: Con, v: FChan):
        return F.thread(con, v, pid)

    @app.post("/api/forum-posts/{pid}/thread")  # not /comments: /api/{kind}s/{tid}/comments takes that path
    async def fchan_comment(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        rid, text = await run_in_threadpool(F.comment_reserve, con, v, pid, body)
        verdict = await ai.screen_reply(cfg, ai_http(), text, **_ai_eu())
        return await run_in_threadpool(F.reply_settle, con, v, pid, rid, verdict) | {"ai": verdict in ("person", "flag")}

    @app.delete("/api/forum-replies/{rid}", status_code=204)
    def fchan_reply_drop(rid: int, con: Con, v: FChan):
        F.reply_delete(con, v, rid)

    @app.post("/api/forum-replies/{rid}/mod", status_code=204)
    def fchan_reply_mod(rid: int, con: Con, v: FChan, body: dict = Body(...)):
        F.reply_mod_decide(con, v, rid, body.get("ok"), body.get("again", False))

    @app.post("/api/forum-replies/{rid}/restore", status_code=204)
    def fchan_reply_restore(rid: int, con: Con, v: FChan):
        F.reply_mod_restore(con, v, rid)

    @app.post("/api/forum/asks/{aid}/close")
    def forum_close_ask(aid: int, con: Con, v: Forum, body: dict = Body(default={})):
        return logic.close_ask(con, v, aid, body.get("found"))

    @app.get("/api/forum/mod")
    def forum_mod(con: Con, m: AskMod):
        return logic.mod_queue(con, m[0], cfg.forum or cfg.forum_founder, m[1])

    @app.post("/api/forum/asks/{aid}/hide", status_code=204)
    def forum_hide_ask(aid: int, con: Con, m: AskMod):
        logic.mod_hide_ask(con, m[0], aid, m[1])

    @app.post("/api/forum/asks/{aid}/release")
    def forum_release_ask(aid: int, con: Con, m: AskMod):
        return logic.release_ask(con, m[0], aid, m[1])

    @app.post("/api/forum/holds/{hid}", status_code=204)
    def subject_hold_lift(hid: int, con: Con, m: AskMod):
        """A subject listing's take-down lifted (Admin, confirmed first; Done's Undo makes it again)."""
        logic.subjects.lift(con, m[0], hid)

    @app.get("/api/forum/asks/{aid}/people")
    def forum_ask_people(aid: int, con: Con, v: Forum):
        return logic.ask_people(con, v, aid)

    @app.get("/api/forum/people")
    def forum_people(con: Con, v: Forum, skill: int | None = None, q: str = ""):
        return logic.search_people(con, v, skill, q[:40])

    @app.get("/api/forum/contacts")
    def forum_contacts(con: Con, v: Forum):
        return logic.contacts(con, v)

    @app.post("/api/forum/contacts")
    def forum_contact(con: Con, v: Forum, body: dict = Body(...)):
        return logic.contact(con, v, body.get("to"), body.get("ask"))

    @app.post("/api/forum/contacts/{cid}")
    def forum_decide_contact(cid: int, con: Con, v: Forum, body: dict = Body(...)):
        tok = body.get("token") if isinstance(body.get("token"), str) else None  # the offer's own (the list carries it)
        if not isinstance(body.get("yes"), bool) or not logic.decide_contact(con, v.id, cid, body["yes"], tok):
            raise ApiError("not_found")
        return logic.contacts(con, v)

    # ------------------------------------------------------------ the subjects' cards (logic/subjects.py; SUBJECTS_FILE)
    @app.get("/api/subjects")
    def subjects_list(con: Con, v: SubjRead):
        return logic.subjects.subjects(con, v, cfg.subjects_file)

    @app.get("/api/subjects/{sid}")
    def subject_card(sid: str, con: Con, v: SubjRead):
        return logic.subjects.card(con, v, cfg.subjects_file, sid)

    @app.put("/api/subjects/{sid}/me")
    async def subject_join(sid: str, con: Con, v: SubjWrite, body: dict = Body(default={})):
        note = logic.subjects.note_of(body)
        s = await run_in_threadpool(logic.subjects.reserve, con, v, cfg.subjects_file, sid)  # a real subject, the hour's count taken
        verdict = await screen(con, v.id, note) if note else True  # only then the AI; no answer: held for a moderator
        return await run_in_threadpool(logic.subjects.join, con, v, cfg.subjects_file, s, note, verdict)

    @app.delete("/api/subjects/{sid}/me", status_code=204)
    def subject_leave(sid: str, con: Con, v: Me):
        logic.subjects.leave(con, v, sid)

    @app.post("/api/subjects/offer")
    def subject_offer(con: Con, v: SubjWrite, body: dict = Body(...)):
        logic.subjects.catalogue(cfg.subjects_file)
        return logic.subjects.offer(con, v, body.get("ask"))

    @app.delete("/api/subjects/offer/{cid}", status_code=204)
    def subject_withdraw_offer(cid: int, con: Con, v: Me):
        logic.subjects.withdraw(con, v, cid)

    @app.post("/api/forum/blocks", status_code=204)
    def forum_block(con: Con, v: Me, body: dict = Body(...)):  # every student: the student forum hides blocked people too
        logic.block(con, v, body.get("user"), body.get("on", True))

    # ------------------------------------------------------------ the frontend

    @app.get("/healthz")
    def health():
        return Response("ok", media_type="text/plain")

    @app.get("/.well-known/assetlinks.json")
    def assetlinks():
        """The Android app (android/) opens this site full screen only while its signing certificates are listed here
        (Digital Asset Links): ANDROID_CERT_SHA256, the upload key's and Play's app signing key's"""
        if not cfg.android_certs:
            raise ApiError("not_found")
        return JSONResponse([{"relation": ["delegate_permission/common.handle_all_urls"],
                              "target": {"namespace": "android_app", "package_name": ANDROID_PACKAGE,
                                         "sha256_cert_fingerprints": list(cfg.android_certs)}}],
                            headers={"Cache-Control": "public, max-age=300"})

    def demo_token(request: Request, con, k: object) -> str | None:
        """The stores' reviewers sign in without Telegram (android/README.md): PLAY_DEMO's code opens the made-up demo
        account (web_auth.demo_user). A new session's token, or None where a real person is signed in already (a
        leaked code mustn't sign them out: a new profile for the reviewer); a wrong or missing code is a plain 404"""
        if not cfg.play_demo or not isinstance(k, str) or not hmac.compare_digest(k.encode(), cfg.play_demo.encode()):
            raise ApiError("not_found")
        old = request.cookies.get(web_auth.COOKIE, "")
        try:
            if web_auth.lookup(con, old, cfg.admins)["tg_id"] != web_auth.DEMO_TG_ID:
                return None
        except ApiError as e:
            if e.code != "unauthorized":
                raise
        t = logic.now()
        with db.tx(con):
            return web_auth.issue(con, web_auth.demo_user(con, t), old, t)

    @app.get("/play-demo")
    def play_demo(request: Request, con: Con, k: str = ""):
        """The reviewer's link (admin play-demo): the code in the address"""
        token = demo_token(request, con, k)
        response = RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        if token:
            _web_cookie(response, token)
        return response

    @app.post("/api/web/demo", status_code=204)
    def web_demo(request: Request, con: Con, body: dict = Body(...)):
        """The sign-in page's visible "Sign in with a code" (App Review 2.5.19: no hidden doors): the same code typed"""
        _web_csrf(request, cfg.domain)
        return _signed_in(demo_token(request, con, body.get("code")) or None)

    @app.get("/exit")
    def exit_link():
        """kbtu.sow.kz/exit: the short "help me get out" link for posters and chats."""
        return RedirectResponse(f"https://t.me/{cfg.bot_username}?startapp=exit")

    @app.get("/ms.html")
    def ms_page():
        """Where Microsoft sends a student back (msauth.py): the code is traded in this browser (a single-page app's must
        be), the token goes to /api/ms/finish, then back to Telegram"""
        return Response(MS_HTML.replace("__T__", json.dumps(texts.MS_PAGE, ensure_ascii=False)).replace("__CLIENT__", msauth.CLIENT)
                        .replace("__TENANT__", msauth.KBTU).replace("__BOT__", cfg.bot_username), media_type="text/html",
                        headers={"cache-control": "no-store", "referrer-policy": "no-referrer"})

    legal = Path(__file__).with_name("i18n") / "legal"
    LEGAL_NAMES = {"privacy": {"ru": "\u041f\u043e\u043b\u0438\u0442\u0438\u043a\u0430", "kk": "\u0421\u0430\u044f\u0441\u0430\u0442", "en": "Privacy"},
                   "terms": {"ru": "\u0421\u043e\u0433\u043b\u0430\u0448\u0435\u043d\u0438\u0435", "kk": "\u041a\u0435\u043b\u0456\u0441\u0456\u043c", "en": "Terms"},
                   "delete": {"ru": "\u0423\u0434\u0430\u043b\u0435\u043d\u0438\u0435 \u0430\u043a\u043a\u0430\u0443\u043d\u0442\u0430",
                              "kk": "\u0410\u043a\u043a\u0430\u0443\u043d\u0442\u0442\u044b \u0436\u043e\u044e", "en": "Delete account"}}

    @app.get("/privacy")
    def privacy_page(lang: str = "ru"):
        return legal_page("privacy", lang)

    @app.get("/terms")
    def terms_page(lang: str = "ru"):
        return legal_page("terms", lang)

    @app.get("/delete")
    def delete_page(lang: str = "ru"):
        """How to delete an account, public: Google Play's and the App Store's account-deletion link (android/README.md)"""
        return legal_page("delete", lang)

    def legal_page(doc: str, lang: str) -> Response:
        """kbtu.sow.kz/privacy, /terms and /delete: plain pages anyone can open, in ru, kk or en; the app links
        them from the sign-in consent and Settings → Privacy."""
        lang = lang if lang in ("ru", "kk", "en") else "ru"
        body = (legal / f"{doc}.{lang}.html").read_text(encoding="utf-8").replace('href="privacy"', f'href="privacy?lang={lang}"')
        langs = " ".join(f'<a href="?lang={x}"{" class=on" if x == lang else ""}>{x.upper()}</a>' for x in ("ru", "kk", "en"))
        other = "terms" if doc == "privacy" else "privacy"  # /delete links the policy too
        html = f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>KBTU App: {LEGAL_NAMES[doc][lang]}</title><style>
:root {{ color-scheme: light dark; --bg: #fff; --text: #14161f; --dim: #5b6170; --accent: #3B6BFF; --line: #e4e7ee; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #0b0d14; --text: #eef0f6; --dim: #9aa1b2; --accent: #7d9bff; --line: #23273a; }} }}
body {{ margin: 0; background: var(--bg); color: var(--text); font: 16px/1.55 -apple-system, system-ui, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width: 720px; margin: 0 auto; padding: 20px 16px 48px; }}
nav {{ display: flex; gap: 12px; align-items: center; justify-content: space-between; padding-bottom: 12px; border-bottom: 1px solid var(--line); }}
nav span {{ display: flex; gap: 8px; }} nav a {{ color: var(--dim); text-decoration: none; font-weight: 600; font-size: 14px; }} nav a.on {{ color: var(--text); }}
h1 {{ font-size: 28px; line-height: 1.2; margin: 24px 0 4px; }} h2 {{ font-size: 19px; margin: 28px 0 8px; }}
.ver {{ color: var(--dim); font-size: 14px; margin-top: 0; }} a {{ color: var(--accent); }} li {{ margin: 6px 0; }} ul {{ padding-left: 22px; }}
</style></head><body><main><nav><a href="{other}?lang={lang}">{LEGAL_NAMES[other][lang]}</a><span>{langs}</span></nav>{body}</main></body></html>"""
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})

    # admissions (logic/ako.py). The applicant has no account: the secret in /ako#<secret> is the credential. A fragment
    # never leaves the browser, so no access log (ours, Cloudflare's) holds it; the page sends it as X-Ako (never in an
    # API path or a query); the page itself never leaks its address (no-referrer) nor is kept or indexed. A GET changes
    # nothing (WhatsApp previews fetch links).
    def ako_token(request: Request) -> str:
        return request.headers.get("x-ako", "")

    @app.get("/ako", include_in_schema=False)
    @app.get("/ako/{rest:path}", include_in_schema=False)
    def ako_page(rest: str = ""):
        # the build's links are relative (./assets/...): from /ako/o/<org> they'd resolve under /ako/, so the page says
        # where it lives
        html = (dist / "index.html").read_text(encoding="utf-8").replace("<head>", '<head><base href="/">', 1)
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                                               "X-Robots-Tag": "noindex"})

    @app.get("/api/ako/o/{slug}")
    def ako_public(slug: str, con: Con):
        return logic.ako.public(con, slug)

    @app.post("/api/ako/o/{slug}")
    def ako_start(slug: str, request: Request, con: Con, body: dict = Depends(json_body(4096))):
        return logic.ako.start(con, slug, body if isinstance(body, dict) else {}, _visitor_ip(request), cfg.token_key)

    @app.get("/api/ako/a")
    def ako_view(request: Request, con: Con):
        return logic.ako.view(con, ako_token(request))

    @app.patch("/api/ako/a", status_code=204)
    def ako_patch(request: Request, con: Con, body: dict = Depends(json_body(4096))):
        logic.ako.patch(con, ako_token(request), body if isinstance(body, dict) else {})

    @app.post("/api/ako/a/files")
    async def ako_file(request: Request, con: Con, doc: str = ""):
        token, who = ako_token(request), logic.ako.who_of(_visitor_ip(request), cfg.token_key)
        # a stranger's body, or one with no room, is never read; a try counts before it is
        tried = await run_in_threadpool(logic.ako.may_add, con, token, doc, who)
        data = await read_upload(request, logic.ako.FILE_BYTES)
        return await run_in_threadpool(logic.ako.add_file, con, token, doc, data, who, tried)

    @app.delete("/api/ako/a/files/{fid}", status_code=204)
    def ako_file_drop(fid: int, request: Request, con: Con):
        logic.ako.drop_file(con, ako_token(request), fid)

    @app.post("/api/ako/a/slot")
    def ako_book(request: Request, con: Con, body: dict = Depends(json_body(1024))):
        return logic.ako.book(con, ako_token(request), body.get("slot") if isinstance(body, dict) else None)

    @app.post("/api/ako/a/submit")
    def ako_submit(request: Request, con: Con):
        return logic.ako.submit(con, ako_token(request))

    @app.get("/api/ako/a/ics")
    def ako_ics(request: Request, con: Con):
        return Response(logic.ako.ics(con, ako_token(request)), media_type="text/calendar; charset=utf-8", headers={
            "Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="interview.ics"'})

    @app.get("/api/ako/ics/{aid}")
    def ako_ics_tap(aid: int, con: Con, s: str = ""):
        # the invite in one tap: a plain link the phone hands to its calendar (no header); the signature opens it alone
        return Response(logic.ako.signed_ics(con, aid, s), media_type="text/calendar; charset=utf-8", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Disposition": 'inline; filename="interview.ics"'})

    # the org's own people (Studio): head and up run it, a member reads (logic/ako.py _team)
    @app.get("/api/orgs/{oid}/ako")
    def ako_desk(oid: int, con: Con, v: Me):
        return logic.ako.desk(con, v, oid)

    @app.post("/api/orgs/{oid}/ako/apps")
    def ako_new(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.ako.new_app(con, v, oid, body)

    @app.get("/api/orgs/{oid}/ako/apps/{aid}")
    def ako_package(oid: int, aid: int, con: Con, v: Me):
        return logic.ako.package(con, v, oid, aid)

    @app.patch("/api/orgs/{oid}/ako/apps/{aid}")
    def ako_update(oid: int, aid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.ako.update_app(con, v, oid, aid, body)

    @app.delete("/api/orgs/{oid}/ako/apps/{aid}", status_code=204)
    def ako_drop(oid: int, aid: int, con: Con, v: Me):
        logic.ako.drop_app(con, v, oid, aid)

    # a document or a whole package for the team: a signed five-minute link (logic.ako.link), opened by Telegram's
    # downloadFile or a browser tab, neither of which sends our headers
    @app.get("/api/orgs/{oid}/ako/files/{fid}/link")
    def ako_file_link(oid: int, fid: int, con: Con, v: Me):
        return logic.ako.link(con, v, oid, "f", fid, cfg.token_key)

    @app.get("/api/orgs/{oid}/ako/apps/{aid}/link")
    def ako_zip_link(oid: int, aid: int, con: Con, v: Me):
        return logic.ako.link(con, v, oid, "z", aid, cfg.token_key)

    @app.get("/api/ako/f/{fid}")
    def ako_file_get(fid: int, con: Con, e: str = "", s: str = ""):
        logic.ako.signed(con, "f", fid, e, s, cfg.token_key)
        path, mime, name = logic.ako.file_for(con, fid)
        if not path.is_file():
            raise ApiError("not_found")
        return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, no-store", "Content-Disposition": _attachment(name),
                                                            "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/ako/z/{aid}")
    def ako_zip(aid: int, con: Con, e: str = "", s: str = ""):
        logic.ako.signed(con, "z", aid, e, s, cfg.token_key)
        path, name = logic.ako.zip_of(con, aid)
        return FileResponse(path, media_type="application/zip", background=BackgroundTask(path.unlink, missing_ok=True),
                            headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer", "Content-Disposition": _attachment(name)})

    @app.post("/api/orgs/{oid}/ako/slots", status_code=204)
    def ako_slots(oid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.ako.add_slots(con, v, oid, body)

    @app.put("/api/orgs/{oid}/ako/days", status_code=204)
    def ako_day(oid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.ako.set_day(con, v, oid, body)

    @app.patch("/api/orgs/{oid}/ako/slots/{sid}", status_code=204)
    def ako_slot(oid: int, sid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.ako.update_slot(con, v, oid, sid, body)

    @app.delete("/api/orgs/{oid}/ako/slots/{sid}")
    def ako_slot_drop(oid: int, sid: int, con: Con, v: Me, force: bool = False, reason: str = ""):
        return {"booked": logic.ako.drop_slot(con, v, oid, sid, force, reason)}

    # certificates an org issues in bulk (logic/certs.py): Studio's templates and runs (head and up), a public verify page
    _private = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}

    @app.get("/api/orgs/{oid}/certs")
    def certs_desk(oid: int, con: Con, v: Me):
        return JSONResponse(logic.certs.desk(con, v, oid), headers=_private)

    @app.post("/api/orgs/{oid}/certs/templates")
    async def cert_template_new(oid: int, request: Request, con: Con, v: Me, name: str = ""):
        await run_in_threadpool(logic.certs.team, con, v, oid)  # before the body is read
        data = await read_upload(request, logic.certs.TEMPLATE_BYTES)
        return await run_in_threadpool(logic.certs.add_template, con, v, oid, name, data)

    @app.patch("/api/orgs/{oid}/certs/templates/{tid}")
    def cert_template_edit(oid: int, tid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.certs.update_template(con, v, oid, tid, body)

    @app.delete("/api/orgs/{oid}/certs/templates/{tid}", status_code=204)
    def cert_template_drop(oid: int, tid: int, con: Con, v: Me):
        logic.certs.drop_template(con, v, oid, tid)

    @app.post("/api/orgs/{oid}/certs/runs")  # the body is the CSV file itself (Excel's cp1251 decodes here, not in a browser)
    async def cert_run(oid: int, request: Request, con: Con, v: Me, template: int = 0, dry: bool = False, consent: str = ""):
        await run_in_threadpool(logic.certs.team, con, v, oid)
        data = await read_upload(request, logic.certs.CSV_BYTES)
        result = await run_in_threadpool(logic.certs.run, con, v, oid, template, data, dry, consent)
        return JSONResponse(result, headers=_private)

    @app.patch("/api/orgs/{oid}/certs/{cid}", status_code=204)
    def cert_edit(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.certs.update_cert(con, v, oid, cid, body)

    @app.delete("/api/orgs/{oid}/certs/{cid}", status_code=204)
    def cert_drop(oid: int, cid: int, con: Con, v: Me, code: str = ""):
        logic.certs.drop_cert(con, v, oid, cid, code)

    @app.get("/api/orgs/{oid}/certs/templates/{tid}/preview")  # the app shows it as a blob: its own headers go along
    def cert_preview(oid: int, tid: int, con: Con, v: Me):
        return Response(logic.certs.preview(con, v, oid, tid, cfg.domain), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})

    # a run's ZIP, one certificate's PDF: signed five-minute links, as the AKO documents above
    @app.get("/api/orgs/{oid}/certs/runs/{rid}/link")
    def cert_zip_link(oid: int, rid: int, con: Con, v: Me):
        return JSONResponse(logic.certs.link(con, v, oid, "z", rid, cfg.token_key), headers=_private)

    @app.get("/api/orgs/{oid}/certs/{cid}/link")
    def cert_pdf_link(oid: int, cid: int, con: Con, v: Me, code: str = ""):
        return JSONResponse(logic.certs.link(con, v, oid, "f", cid, cfg.token_key, code), headers=_private)

    @app.get("/api/certs/f/{cid}")
    def cert_pdf(cid: int, con: Con, e: str = "", s: str = ""):
        data, name = logic.certs.pdf_of(con, cid, cfg.domain, cfg.token_key, e, s)
        return Response(data, media_type="application/pdf", headers={**_private, "Content-Disposition": _attachment(name)})

    @app.get("/api/certs/z/{rid}")
    def cert_zip(rid: int, con: Con, e: str = "", s: str = ""):
        path, name = logic.certs.zip_of(con, rid, cfg.domain, cfg.token_key, e, s)
        return FileResponse(path, media_type="application/zip", background=BackgroundTask(path.unlink, missing_ok=True),
                            headers={**_private, "Content-Disposition": _attachment(name)})

    # A certificate's public page (its QR) always reflects revocation and stays out of search indexes.
    @app.get("/c/{code}", include_in_schema=False)
    def cert_page(code: str, request: Request, con: Con):
        logic.certs.throttle(logic.ako.who_of(_visitor_ip(request), cfg.token_key))
        status, body = logic.certs.page(con, code, logic.certs.lang_of(request.headers.get("accept-language", "")))
        return Response(body, status_code=status, media_type="text/html", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex",
            "Content-Security-Policy": logic.certs.CSP})

    # public forms (logic/forms.py): no account, nothing about the sender kept
    @app.get("/f/{slug}")
    def form_page(con: Con, slug: str):
        status, body = logic.forms.page(con, slug, f"https://t.me/{cfg.bot_username}?startapp=research")
        return Response(body, status_code=status, media_type="text/html", headers={
            "Cache-Control": "no-cache", "Referrer-Policy": "no-referrer", "Content-Security-Policy": logic.forms.CSP})

    @app.post("/api/f/{slug}")  # no account in front: the body is capped before it is parsed
    def form_submit(con: Con, slug: str, request: Request, body: object = Depends(json_body(logic.forms.MOST))):
        logic.forms.submit(con, slug, body, logic.ako.who_of(_visitor_ip(request), cfg.token_key))
        return {"ok": True}

    if cfg.old_dir:
        app.mount("/old", StaticFiles(directory=cfg.old_dir, html=True), name="old")

    def page() -> Response:
        return Response((dist / "index.html").read_text(encoding="utf-8"), media_type="text/html", headers={"Cache-Control": "no-cache"})

    def file(path: str, request: Request) -> Response | None:
        f = (dist / path).resolve()
        if not path or path == "index.html" or not f.is_file() or dist not in f.parents:
            return None
        # Vite puts a content hash into every name under assets/, so those never change; nor do the map's tiles, whose
        # folder names their cut (map/u2/: a new cut gets a new folder). The rest of public/ (emoji, icons, the howto
        # video) changes rarely: a day, then revalidated in the background; a page (.html), the manifest (the home-screen
        # name iOS reads when adding; a stale one kept "KBTU" after the rename) and the service worker (a deploy reaches
        # the next launch, web/src/sw.ts) are always asked again
        cache = ("public, max-age=31536000, immutable" if path.startswith(("assets/", "map/")) else
                 "no-cache" if f.suffix == ".html" or path in ("manifest.json", "sw.js") else "public, max-age=300, stale-while-revalidate=86400")  # art is sometimes replaced in place: 5 min fresh, revalidated after
        if f.suffix in (".mp4", ".webm", ".mov", ".m4a", ".mp3"):
            cache += ", no-transform"  # the CDN gzipped a video and dropped Range: iOS shows it black (owner, Nov 23)
        headers, send = {"Cache-Control": cache}, f
        if path.startswith("assets/"):
            # the build's ready .br / .gz (vite.config.ts precompress()): no gzip of the same bundle on the loop for
            # every new client; a response that already has Content-Encoding passes GZipMiddleware untouched
            headers["Vary"] = "Accept-Encoding"
            took = {e.strip().split(";")[0] for e in request.headers.get("accept-encoding", "").lower().split(",")}
            for enc, ext in (("br", ".br"), ("gzip", ".gz")):
                if enc in took and (z := f.with_name(f.name + ext)).is_file():
                    headers["Content-Encoding"], send = enc, z
                    break
        r = FileResponse(send, stat_result=send.stat(), headers=headers, media_type=mimetypes.guess_type(f.name)[0])
        if StaticFiles.is_not_modified(None, r.headers, request.headers):  # (it uses no self) If-None-Match / -Modified-Since
            return Response(status_code=304, headers={k: r.headers[k] for k in ("etag", "last-modified", "cache-control", "vary") if k in r.headers})
        return r

    @app.get("/og/poster.jpg")
    def og_poster(c: str = "3B6BFF", e: str = "sparkles_3d"):
        """A coverless event's share picture (media.poster_jpg); public, as Telegram fetches it without a session."""
        emoji = dist / "emoji" / f"{e}.webp"
        if not re.fullmatch(r"[0-9a-fA-F]{6}", c) or not re.fullmatch(r"[a-z0-9_]{1,40}", e) or not emoji.is_file():
            raise ApiError("not_found")
        return Response(media.poster_jpg(f"#{c}", emoji), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.get("/media/{path:path}")
    def media_file(path: str):
        f = (photos / path).resolve()
        if not f.is_file() or photos not in f.parents:
            raise ApiError("not_found")
        # an event's document's pages go soon after it is replaced or removed; the rest is named by content hash
        return FileResponse(f, headers={"Cache-Control": "public, max-age=3600" if path.startswith("doc/") else "public, max-age=31536000, immutable"})

    # HEAD too: uptime monitors (UptimeRobot) check with HEAD, and a GET-only route answers them 405
    @app.api_route("/{path:path}", methods=["GET", "HEAD"])
    def frontend(path: str, request: Request):
        if path.startswith("api/"):
            raise ApiError("not_found")
        start = request.query_params.get("tgWebAppStartParam")
        if start == "old" and cfg.old_dir:  # t.me/KBTUappBot?startapp=old
            return RedirectResponse(f"/{start}/?" + request.url.query, status_code=302)
        if path == "demo" or path.startswith("demo/"):  # Send bookmarks to the browser demo to the app in Telegram.
            return RedirectResponse(f"https://t.me/{cfg.bot_username}?startapp", status_code=302)
        if f := file(path, request) or (path.isalpha() and file(f"{path}.html", request)):  # kbtu.sow.kz/pitch: pitch.html
            return f
        if path.startswith("assets/") or path == "sw.js":  # gone with a deploy: a 404, never the page under a .js name
            raise ApiError("not_found")  # (the service worker would keep it as code; a build without sw.js stops its updates)
        to = None
        if logic.SHORT.fullmatch(path.strip("/").lower()):
            with pool.conn() as con:  # only past the files (else every asset takes a connection)
                to = logic.start_by_slug(con, path.strip("/"))
        if to:  # kbtu.sow.kz/<club>: an Instagram bio's link; or a club's own link to itself, an event, its round
            return RedirectResponse(f"https://t.me/{cfg.bot_username}?startapp={to}", status_code=302)
        return page()  # SPA: the app routes itself

    return app


MS_HTML = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#101633"><title>KBTU App</title><style>
*{box-sizing:border-box;margin:0}
html{background:#0b1029;color-scheme:dark}  /* Safari paints its bars with this, not body's (owner, Oct 20: white strips) */
body{background-attachment:fixed;min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:24px 16px;color:#fff;
 font:500 16px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text","Inter",system-ui,sans-serif;-webkit-font-smoothing:antialiased;
 background:radial-gradient(90% 55% at 15% 0%,rgba(124,77,255,.55),transparent 60%),radial-gradient(70% 45% at 100% 100%,rgba(59,200,255,.18),transparent 60%),
 linear-gradient(165deg,#2443B8,#16205a 55%,#0b1029)}
.card{width:100%;max-width:380px;padding:28px 22px 22px;border-radius:30px;text-align:center;background:rgba(255,255,255,.08);
 -webkit-backdrop-filter:blur(24px) saturate(160%);backdrop-filter:blur(24px) saturate(160%);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.25),inset 0 0 0 1px rgba(255,255,255,.1),0 30px 60px -20px rgba(0,0,0,.6)}
.icon{position:relative;width:76px;height:76px;margin:0 auto 18px}
.icon img{width:76px;height:76px;border-radius:21px;box-shadow:0 12px 28px rgba(0,0,0,.45)}
.badge{position:absolute;right:-8px;bottom:-8px;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;
 box-shadow:0 0 0 4px #1b2566;font:800 18px/1 system-ui}
.badge.ok{background:#2FBF71}.badge.bad{background:#E5484D}.badge[hidden]{display:none}
h1{font:750 26px/1.15 -apple-system,BlinkMacSystemFont,"SF Pro Display","Inter",system-ui,sans-serif;letter-spacing:-.02em;margin-bottom:8px}
p{color:rgba(255,255,255,.78);margin-bottom:22px}
p b{color:#fff;font-weight:650}
.btn{display:block;width:100%;height:54px;border:0;border-radius:16px;font:650 17px/54px -apple-system,BlinkMacSystemFont,"Inter",system-ui,sans-serif;
 text-decoration:none;cursor:pointer;-webkit-tap-highlight-color:transparent;transition:transform .15s}
.btn:active{transform:scale(.97)}
.main{color:#fff;background:radial-gradient(120% 90% at 30% 0%,#7f9dff,#3B6BFF 55%,#2448d8);box-shadow:0 10px 24px -8px rgba(59,107,255,.8),inset 0 1px 0 rgba(255,255,255,.5)}
.ghost{margin-top:8px;color:rgba(255,255,255,.75);background:none}
.btn[hidden],small[hidden]{display:none}
small{display:block;margin-top:12px;font-size:13px;color:rgba(255,255,255,.6)}
.spin{width:30px;height:30px;margin:4px auto 6px;border:3px solid rgba(255,255,255,.2);border-top-color:#fff;border-radius:50%;animation:s .9s linear infinite}
.spin[hidden]{display:none}@keyframes s{to{transform:rotate(1turn)}}
</style></head><body><main class="card">
<div class="icon"><img src="/apple-touch-icon.png" alt=""><span class="badge" id="badge" hidden></span></div>
<h1 id="h"></h1><p id="t"></p><div class="spin" id="w"></div>
<button class="btn main" id="yes" hidden></button><a class="btn main" id="open" hidden href="tg://"></a>
<button class="btn ghost" id="stuck" hidden></button></main><script>
const T = __T__, L = T[(navigator.language || "ru").slice(0, 2)] || T.ru, q = new URLSearchParams(location.hash.slice(1));
const $ = (id) => document.getElementById(id);
history.replaceState(null, "", "/ms.html");  // the code leaves the address bar at once
function show([h, t], mark) { $("h").textContent = h; $("t").textContent = t; $("w").hidden = !!mark || mark === "";
  if (mark) { $("badge").textContent = mark === "ok" ? "\u2713" : "!"; $("badge").className = "badge " + mark; $("badge").hidden = false; } }
function end(state, mark) { show(L[state], mark); $("open").textContent = L.open; $("open").hidden = false; }
show(L.wait);
// the sign-in is done and held for the Mini App: the start link (tried at once unless it already went nowhere from this
// browser: a browser may ask or refuse without a tap), its button, and "Doesn't open?" for a browser where t.me opens
// nothing (Telegram's own on Android shows it as a web page): then "Link to <name>?", and the app takes the sign-in
// when it is back in sight
function done(claim, name, auto) {
  const go = "https://t.me/__BOT__?startapp=ms_" + claim;
  end("ok", "ok"); $("open").href = go; $("stuck").textContent = L.stuck; $("stuck").hidden = false;
  $("stuck").onclick = () => { show([L.ask[0].replace("{name}", () => name), L.ask[1]], ""); $("badge").hidden = $("open").hidden = $("stuck").hidden = true;
    $("yes").textContent = L.yes; $("yes").hidden = false; };
  $("yes").onclick = async () => { $("yes").hidden = true; $("w").hidden = false;
    const r = await fetch("/api/ms/release", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ claim }) }).catch(() => null);
    if (r && r.ok) show(L.here, "ok"); else end("fail", "bad"); };
  if (auto) { try { localStorage.setItem("ms_went", Date.now()); } catch {} location.href = go; }
}
const kept = () => { try { const k = JSON.parse(sessionStorage.getItem("ms") || "null"); return k && Date.now() - k.at < 9e5 ? k : null; } catch { return null; } };
(async () => {
  const code = q.get("code"), state = q.get("state");
  // Microsoft's own refusals come back as error=: a cancel, or an account from outside KBTU (AADSTS50020 a personal or
  // another directory's account, 50034 no such user in KBTU's)
  const nope = (e, d) => /AADSTS500(20|34)/.test(d || "") ? "notKbtu" : e === "access_denied" ? "nope" : "fail";
  if (q.get("error")) return end(nope(q.get("error"), q.get("error_description")), "bad");
  // Back from t.me to this page, or through Microsoft again (the same link: used): the finished sign-in, not "didn't work"
  const k = kept();
  if (k && (!state || state === k.state)) return done(k.claim, k.name, false);
  if (!code || !state) return end("fail", "bad");
  const v = await fetch("/api/ms/verifier?state=" + encodeURIComponent(state)).then((r) => r.ok ? r.json() : r.status === 404 ? 404 : null);
  if (v === 404) return end("expired", "bad");  // the link is older than 15 minutes (or not ours)
  if (!v) return end("fail", "bad");
  // no "link to <name>?" tap on the usual way (owner, Nov 13): the claim below lands only on the Telegram that started the
  // sign-in, so a forwarded link ties nothing whoever finishes it here
  const tok = await fetch("https://login.microsoftonline.com/__TENANT__/oauth2/v2.0/token", { method: "POST", body: new URLSearchParams({
    client_id: "__CLIENT__", grant_type: "authorization_code", code, redirect_uri: location.origin + "/ms.html", code_verifier: v.verifier,
    scope: "openid profile email User.Read" }) }).then((r) => r.json()).catch(() => ({}));
  if (!tok.access_token) return end(nope(tok.error, tok.error_description), "bad");
  const r = await fetch("/api/ms/finish", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ state, token: tok.access_token }) });
  const j = await r.json().catch(() => ({}));
  // the app's start link carries a one-time claim that only the Telegram which started the sign-in can take (so a
  // forwarded sign-in link binds nothing). It went nowhere from this browser within the hour: no second try by itself
  if (r.ok) { let went = 0; try { sessionStorage.setItem("ms", JSON.stringify({ state, claim: j.claim, name: v.name, at: Date.now() })); went = +localStorage.getItem("ms_went"); } catch {}
    return done(j.claim, v.name, !(Date.now() - went < 36e5)); }
  end({ linked: "linked", other_ms: "otherMs", not_kbtu: "notKbtu" }[j.message] || "fail", "bad");
})().catch(() => end("fail", "bad"));
</script></body></html>"""
