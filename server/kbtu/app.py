"""HTTP layer: the app's setup, middleware and error handlers, and the dependencies every route shares (capped bodies;
who is calling and the database connection in deps.py, each area's gate in guards.py, both re-exported here). The
routes themselves are in routes/, one module per area; find one without reading them: python3 tools/routes.py <text>.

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
import time
from pathlib import Path
from typing import Annotated, Any

import anyio
import httpx  # noqa: F401  (tests swap server.httpx.AsyncClient for the routes' Telegram calls)
from fastapi import Depends, FastAPI, Request
from fastapi.datastructures import Default, DefaultPlaceholder
from fastapi.dependencies.utils import get_typed_return_annotation
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from starlette.middleware.gzip import GZipMiddleware

from . import ai, bot, config, db, docs, live, logic, media, restore, server_errors, timings, wallet
from .logic import ApiError
from .logic import web_auth
# routes/ and tests import every dependency from here
from .deps import (MATCH_SCORE_ROUTE, PERSONAL_EVENT_ROUTES, SEEN_EVERY, STUDIO_NOT_LENT, STUDIO_QUIET, STUDIO_ROUND_ORG,  # noqa: F401
                   ChessId, Con, Me, _lent_role, _staff_event_id, _studio_route, _upsert, _viewer_user, _web_csrf, conn,
                   is_demo, viewer)
from .guards import (AskMod, Asker, Board, BoardWrite, FChan, FChanWrite, Forum, Library, LibraryAdmin,  # noqa: F401
                     Reports, SubjRead, SubjWrite, VolMe, _ai_eu, _ai_only, _eu_only, ask_mod_viewer,
                     ask_viewer, board_on, board_viewer, board_writer, fchan_viewer, fchan_writer, forum_viewer,
                     library_admin, library_viewer, reports_viewer, subj_reader, subj_writer, vol_viewer)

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
    """Refuse disabled namespaces before auth, body parsing or the frontend fallback; "POST /api/x" refuses that method alone."""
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
            if path in self.paths or f"{scope['method']} {path}" in self.paths or path.startswith(self.prefixes):
                return await JSONResponse({"error": "not_found", "message": ""}, status_code=404)(scope, receive, send)
        await self.app(scope, receive, send)


THREADS = 16               # see lifespan
LINGER = 3                 # seconds a stopping worker still answers, its /healthz already 503: time for a proxy that looks to leave it
BODY_BYTES = 1_000_000      # a Body(...) route's JSON; uploads and json_body routes keep their own caps
GUEST_LIST_BYTES = 2_000_000  # a guest list's JSON body (logic.guests.LIST_ROWS rows); bigger is refused before it is read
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


def _app_or_mini(request: Request) -> bool:
    """Confirming KBTU: in Telegram, or in the iPhone app with no Telegram (True). The browser and Android go to Telegram."""
    if not getattr(request.state, "web_token", ""):
        return False
    if not (request.app.state.cfg.ios_bundle and logic.core.in_ios()):
        raise ApiError("forbidden", "telegram")
    return True



def create(cfg: config.Config | None = None) -> FastAPI:
    cfg = cfg or config.load()
    logic.core._SHARED.clear(); logic.profiles._RARITY[0] = 0; logic.recap._COUNTED.clear()  # per-worker caches belong to one database (tests make many)
    logic.vol.ORG = cfg.volunteers  # the volunteers ledger's club (VOLUNTEERS); empty: off
    logic.mc_smp.ORG = cfg.mc_smp_org if cfg.enable_mc_smp else ""
    logic.vol.KEY = logic.vol.key(cfg)  # deleted people's import keys, hashed
    # before db.init: its replay drains a deleted account's files left by a crash, and those leave the CDN's cache too
    media.PURGE = media.cdn(cfg)
    def after(con) -> None:
        if not cfg.play_demo:
            web_auth.revoke_demo(con)  # PLAY_DEMO off ends the reviewer's sessions for good, not until it's back on
        logic.replay_deletions(con)
        from .logic import spring
        spring.sweep(con)  # expired builder data is erased before serving, including restored copies and switch-off
        logic.timetable_photo.forget(con)
        if restore.copied(con):
            restore.settle(cfg, con)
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

        async def hand_over():  # the update and the message under way finish (bot.DRAIN), all done before the lock file is let go
            if task and not task.done():
                bot.stop()
                try:
                    await asyncio.wait_for(asyncio.shield(task), bot.DRAIN + 2)
                except TimeoutError:  # stuck past its own deadline: cancelled, as before stop() existed
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task

        # A deploy's SIGTERM comes while the proxy still sends requests here, and it does so until this container is gone:
        # uvicorn's own handler stops answering at once, and with the bot winding down after it that was seconds of 502
        # (several workers: the parent's socket still takes connections, and nobody answers them). So the bot hands over
        # first, its worker answering meanwhile (LINGER at least), and uvicorn hears the signal last. The phones waiting
        # for changes are let go right before it: it waits for open requests, then runs this function's end.
        # (uvicorn has set its own handler by now; not in the main thread, in tests: no signals)
        loop, leaving = asyncio.get_running_loop(), []

        async def leave(close):
            app.state.stopping = True
            await asyncio.gather(asyncio.sleep(LINGER), hand_over(), return_exceptions=True)
            app.state.live.close()
            close()

        with contextlib.suppress(ValueError):
            for sig in (signal.SIGTERM, signal.SIGINT):
                def stopping(s, frame, before=signal.getsignal(sig)):
                    def close():
                        if callable(before):
                            before(s, None)
                    if s == signal.SIGTERM and not leaving:
                        loop.call_soon_threadsafe(lambda: leaving.append(loop.create_task(leave(close))))
                    else:  # Ctrl+C, or a second signal: now
                        loop.call_soon_threadsafe(app.state.live.close)
                        close()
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
        await hand_over()  # (done already after a SIGTERM)
        if http := getattr(app.state, "http", None):
            await http.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.timings, app.state.stopping = timings.Timings(), False
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)  # JSON lists; pictures and video are excluded
    gq_key = logic.gpaquest_notices.public_key(cfg.gpaquest_event_key) if cfg.enable_gpaquest_notices and cfg.enable_gpaquest \
        and cfg.enable_gpaquest_signin and cfg.gpaquest_testers else None
    if cfg.enable_gpaquest_notices and cfg.gpaquest_event_key and gq_key is None:
        log.warning("GPAQUEST_EVENT_KEY is not a P-256 public JWK: GPA Quest's notices stay off")
    logic.gpaquest_notices.TESTERS = cfg.gpaquest_testers if gq_key else frozenset()  # off: queued ones go nowhere
    logic.gpaquest_notices.KEY = gq_key
    disabled = tuple(path for enabled, paths in (
        (cfg.enable_timetable, ("/api/me/schedule", "/api/spring/plan", "/api/spring/apply")),
        (cfg.enable_spring_builder, ("/api/spring",)),
        (cfg.enable_campus_map, ("/api/map",)),
        (cfg.enable_kri, ("/api/assistant",)),
        (cfg.enable_forum, ("/api/forum", "/api/forum-posts", "/api/forum-edits", "/api/forum-replies", "/api/subjects",
                            "/api/me/tg-comment")),
        (cfg.enable_kbtu_signin, ("/api/kbtu/manual", "/api/ms", "/ms/go", "/ms.html")),
        (cfg.enable_mc_smp, ("/api/mc",)),
        (cfg.enable_penpal, ("/api/penpal",)),  # off unless ENABLE_PENPAL=1 (its staff reports stay readable)
        (cfg.enable_chess_tournaments, ("/api/chess/tournaments",)),  # off unless ENABLE_CHESS_TOURNAMENTS=1
        # GPA Quest's sign-in (logic/gpaquest.on); taking the yes back (DELETE /api/gpaquest/consent) works whatever is off
        (cfg.enable_gpaquest and cfg.enable_gpaquest_signin and cfg.gpaquest_testers, ("POST /api/gpaquest/consent", "/api/gpaquest/pass",
                                                                                       "/api/gpaquest/browser", "/api/gpaquest/token")),
        # Sign in with KBTU App (logic/oidc.py): ENABLE_SIGNIN and a good key; taking a yes back works whatever is off
        (logic.oidc.setup(cfg), ("/oauth", "/.well-known/openid-configuration", "/api/signin/app", "/api/signin/account", "/api/signin/approve")),
        # its notices (logic/gpaquest_notices.py): on top of the sign-in, with the game's public key
        (gq_key is not None, ("/api/gpaquest/event",)),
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
    media.KEY = hmac.digest(cfg.token_key, b"kbtu-media", "sha256")
    logic.ako.KEY = hmac.new(cfg.token_key, b"kbtu-ako", hashlib.sha256).digest()  # an applicant's one-tap invite and bot link
    logic.ako.BOT = cfg.bot_username if cfg.ako_remind else ""  # AKO_REMIND off: no reminders anywhere
    logic.appeals.ASK = cfg.ask  # the bot's answer messages go only where the desk opens
    logic.library.MODE = cfg.library  # LIBRARY: the bot's seat messages go only while it is on
    logic.pymk.NAMES = cfg.enable_mutual_names  # ENABLE_MUTUAL_NAMES: off, suggestions carry the count alone
    logic.timetable_photo.ON = logic.timetable_photo.on(cfg)  # TIMETABLE_PHOTO: the assistant names pictures as the way to add a timetable
    logic.newsfeed.IMPORTANT = cfg.important_news  # IMPORTANT_NEWS: off, the tag messages the members alone, as before
    logic.credits.THANKS = cfg.enable_credit_thanks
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
            if template != "/api/slots":  # the line's time would be someone's visit to the psychologist (as timings.py)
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
