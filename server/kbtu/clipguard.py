"""Group video replies' safety: each source's circuit breaker, one fetch at a time per video, the work's deadline in
its thread, yt-dlp's connections kept to public addresses and allowed hosts (tiktok.py is the map)."""
from __future__ import annotations

import asyncio
import logging
import math
import os
import socket
import threading
import time
from contextlib import asynccontextmanager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass

from . import download


class Paused(Exception):
    """The source failed FAILURES times in a row and rests: no request goes to it (and nobody is told)."""


class SourceDown(Exception):
    """The source did not answer (a network error, a timeout, a server error, a body that is not its answer)."""


FAILURES = 5   # in a row, then the source rests
REST = 180     # seconds; then one request tries it, and the others wait for that one's answer
_clock = time.monotonic
_health: dict[str, tuple[int, float]] = {}  # source -> (failures in a row, resting until)


def _ready(source: str) -> bool:
    failures, until = _health.get(source, (0, 0.0))
    if failures < FAILURES:
        return True
    if _clock() < until:
        return False
    _health[source] = (failures, _clock() + REST)  # this one tries; if it never reports, another may after REST
    return True


def _report(source: str, ok: bool) -> None:
    failures = 0 if ok else _health.get(source, (0, 0.0))[0] + 1
    if failures == FAILURES:
        log.warning("group video: %s rests %ds", source, REST)
    _health[source] = (failures, _clock() + REST if failures >= FAILURES else 0.0)


@contextmanager
def _source(name: str, count: bool = True):
    """A call to a source through its circuit breaker: an exception (a timeout too) counts as its failure, an answer as
    its success. A cancellation (the reply's own deadline, a shutdown) says nothing about the source: not counted (a
    trial cancelled so leaves the source resting until REST runs out, then another tries). `count` False: neither
    asked nor told (the same clip's next version after a failure already counted)."""
    if not count:
        yield
        return
    if not _ready(name):
        raise Paused(name)
    try:
        yield
    except asyncio.CancelledError:
        raise
    except BaseException:
        _report(name, False)
        raise
    _report(name, True)


def _outage(exc: BaseException) -> bool:
    """The source failed (counts for its breaker) rather than this one video having nothing to send. Failures: transport
    errors, timeouts, HTTP 429 and 5xx, anything unknown. Not: HTTP 4xx (403, 404, 410: gone, forbidden, region) and
    yt-dlp's expected errors (private, deleted, age-gated, geo-blocked, login-only)."""
    from yt_dlp.networking.exceptions import HTTPError, TransportError
    from yt_dlp.utils import ExtractorError
    chain = _chain(exc)
    for e in chain:
        if isinstance(e, HTTPError):
            return e.status == 429 or e.status >= 500
    if any(isinstance(e, (TransportError, TimeoutError, SourceDown)) for e in chain):
        return True
    return not any(isinstance(e, ExtractorError) and e.expected for e in chain)


def _chain(exc: BaseException) -> list[BaseException]:
    """The exception and what it wraps: DownloadError.exc_info, ExtractorError.cause, __cause__, __context__."""
    chain, todo = [], [exc]
    while todo and len(chain) < 12:
        e = todo.pop(0)
        if isinstance(e, BaseException) and all(e is not c for c in chain):
            chain.append(e)
            info = getattr(e, "exc_info", None)
            todo += [info[1] if isinstance(info, tuple) and len(info) > 1 else None,
                     getattr(e, "cause", None), e.__cause__, e.__context__]
    return chain


def _login_wall(exc: BaseException) -> bool:
    """Instagram sent an anonymous reader to its login page (the pinned extractor's raise_login_required for it), and
    nothing else is wrong: never an HTTP error (404: gone), a post it found empty, a private account (the spare account
    follows none) or a "Restricted Video" (age or sensitivity: the adult spare account would see what anonymous readers
    don't). Only then is the session worth a request. Unknown wording: no (fails closed; a test pins the wording)."""
    from yt_dlp.networking.exceptions import HTTPError
    from yt_dlp.utils import ExtractorError
    chain = _chain(exc)
    if any(isinstance(e, HTTPError) for e in chain):
        return False
    said = [str(getattr(e, "orig_msg", "")) for e in chain if isinstance(e, ExtractorError) and e.expected]
    return any("redirected to the login page" in m and "--cookies" in m and "restricted" not in m.lower() for m in said)


class _Flight:
    def __init__(self):
        self.lock, self.users, self.runs, self.gone = asyncio.Lock(), 0, 0, False


_flights: dict[str, _Flight] = {}


@asynccontextmanager
async def flight(k: str):
    """One request at a time per video key: whoever comes while it is being fetched waits, then finds its file id in
    the cache (or `gone`: the source had nothing). `runs` counts who held it before. Kept only while in use."""
    f = _flights.setdefault(k, _Flight())
    f.users += 1
    try:
        async with f.lock:
            try:
                yield f
            finally:
                f.runs += 1
    finally:
        f.users -= 1
        if not f.users and _flights.get(k) is f:
            del _flights[k]


class TooLarge(ValueError):
    pass


class Expired(TimeoutError):
    """The work's deadline passed (raised inside its thread)."""


@dataclass(frozen=True)
class _Bound:
    end: float                    # time.monotonic() deadline
    hosts: tuple[str, ...] = ()   # the hosts its connections may reach; () any (each connection: public addresses only)
    cap: int = 0                  # the most bytes its download may come to; 0: MAX_BYTES


_bound: ContextVar[_Bound | None] = ContextVar("tiktok_bound", default=None)  # set for work run by _threaded


def _left() -> float:
    """Seconds left for this thread's work (inf outside _threaded); Expired once none are."""
    bound = _bound.get()
    if bound is None:
        return math.inf
    left = bound.end - time.monotonic()
    if left <= 0:
        raise Expired("deadline")
    return left


def _cap() -> int:
    bound = _bound.get()
    return bound.cap if bound is not None and bound.cap else MAX_BYTES


async def _threaded(gate: asyncio.Semaphore, seconds: float, fn, *args, hosts: tuple[str, ...] = (),
                    source: str = "", count: bool = True, cap: int = 0):
    """Blocking yt-dlp and ffmpeg work in a thread, done within `seconds` of getting its slot in `gate`. Waiting for the
    slot is our own queue: neither the work's time nor the source's failure (the reply's deadline bounds that wait).
    A thread can't be killed, so the caller stops waiting at the deadline and the thread sees the same deadline: in
    each progress hook, at each new connection (_guard), before each child process, whose own limit is cut to it, and
    in yt-dlp's waits for its children. Each read is bounded by socket_timeout. It keeps its slot until it has really
    ended, so late threads never pile up. With `source`, it goes through that source's breaker (`count`: see _source):
    an outage raises and counts, a video with nothing to send (_outage says no) returns None. `cap`: the most bytes its
    download may come to (0: MAX_BYTES)."""
    await gate.acquire()
    handed = False
    try:
        with _source(source, count) if source else nullcontext():
            token = _bound.set(_Bound(time.monotonic() + seconds, hosts, cap))
            try:  # no await from here to the callback: the slot is given back by the thread's end
                job = asyncio.ensure_future(asyncio.to_thread(fn, *args))  # the task copies the context, the thread too
            finally:
                _bound.reset(token)
            job.add_done_callback(lambda j: (gate.release(), j.cancelled() or j.exception()))
            handed = True
            try:
                return await asyncio.wait_for(asyncio.shield(job), seconds)
            except Exception as exc:
                if source and not _outage(exc):
                    return None
                raise
    finally:
        if not handed:
            gate.release()


def _limit(progress: dict) -> None:
    _left()
    if (progress.get("downloaded_bytes") or 0) > _cap():
        raise TooLarge("video too large")


def _connect(original):
    """yt-dlp's every new connection, inside _threaded: its host on the allowlist (when the work names one), every
    address the name resolves to public (SSRF: a redirect, a manifest's segment, an API's answer pointing inside), and
    the connection made to those vetted addresses, not to a second lookup's."""
    def connect(address, *args, **kwargs):
        bound = _bound.get()
        if bound is None:
            return original(address, *args, **kwargs)
        timeout = args[0] if args else kwargs.pop("timeout", None)
        args = args[1:]
        host, port = address[:2]
        left = _left()
        if bound.hosts and not download.host_allowed(str(host), bound.hosts):
            raise OSError("host not allowed")
        found = [row[4][0] for row in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)]
        if not found or not all(download.public(a) for a in found):
            raise OSError("address not public")
        timeout = min(timeout, left) if isinstance(timeout, (int, float)) else left  # None or a library's "default"
        error = None
        for a in dict.fromkeys(found):
            try:
                return original((a, port), timeout, *args, **kwargs)
            except OSError as exc:
                error = exc
        raise error
    connect.guarded = True
    return connect


_guarding = threading.Lock()


def _guard() -> None:
    """Route yt-dlp's connections through _connect and bound its waits for its own children (the YouTube challenge
    solver) by the deadline. yt-dlp sends through requests/urllib3 or, without them, urllib; both are wrapped.
    ponytail: patches named internals of the pinned yt-dlp and urllib3 (a test fails if they move); outside _threaded
    they change nothing. Upgrade: run yt-dlp in a child process behind an egress proxy and kill it at the deadline."""
    import urllib3.util.connection as urllib3_connection
    from yt_dlp.networking import _requests, _urllib, _websockets
    from yt_dlp.networking.common import _REQUEST_HANDLERS
    from yt_dlp.utils import Popen
    if set(_REQUEST_HANDLERS) - {"Urllib", "Requests", "Websockets"}:  # e.g. curl_cffi: its own sockets, unguarded
        raise RuntimeError("an unguarded yt-dlp request handler is installed")
    with _guarding:  # threads build downloaders
        for module in (urllib3_connection, _urllib, _requests, _websockets):
            if not getattr(module.create_connection, "guarded", False):
                module.create_connection = _connect(module.create_connection)
        if not getattr(Popen.communicate_or_kill, "guarded", False):
            original = Popen.communicate_or_kill

            def communicate_or_kill(self, *args, **kwargs):
                bound = _bound.get()
                if bound is not None and kwargs.get("timeout") is None and len(args) < 2:
                    kwargs["timeout"] = max(bound.end - time.monotonic(), 0.01)  # past it: killed and reaped at once
                return original(self, *args, **kwargs)
            communicate_or_kill.guarded = True
            Popen.communicate_or_kill = communicate_or_kill


def _downloader(**options):
    from yt_dlp import YoutubeDL
    _guard()
    return YoutubeDL({
        "js_runtimes": {"node": {}}, "cachedir": False, "noplaylist": True, "check_formats": False,
        "quiet": True, "noprogress": True,
        "logger": logging.Logger("yt-dlp", logging.CRITICAL + 1),  # extractor messages may contain the link
        "proxy": "",  # never HTTPS_PROXY/ALL_PROXY from the environment: a proxy's socket would bypass _connect
        "socket_timeout": min(TIMEOUT, _left()), "retries": 1, "fragment_retries": 1, "extractor_retries": 1,
        "max_filesize": _cap(), "progress_hooks": [_limit],
        "concurrent_fragment_downloads": 1,  # no threads of its own: _bound (deadline, host checks) is this thread's
        "format_sort": ["res", "vcodec:h264", "acodec:aac"], "format_sort_force": True,
        "hls_prefer_native": True, "skip_unavailable_fragments": False,
        # No ffmpeg of yt-dlp's own (its fallback for unusual HLS): it would fetch past _connect and run unbounded.
        # Our ffmpeg remuxes local files only (upload).
        "ffmpeg_location": os.devnull, **options,
    })


# tiktok.py's settings, imported last: it imports this module too
from .tiktok import MAX_BYTES, TIMEOUT, log  # noqa: E402
