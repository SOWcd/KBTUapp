"""Shared admin CLI input limits, decoding, confirmation and terminal output."""
from __future__ import annotations

import json
import re
import sys

from .logic import ApiError, find_user

# names and notes are users' words: no control or bidi characters reach the admin's terminal (escape codes, a title,
# text that reads backwards)
_UNSAFE, _print = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]"), print


def print(*a, **k) -> None:  # noqa: A001
    _print(*(_UNSAFE.sub("?", str(x)) for x in a), **k)


EVENT_STDIN = 8 << 20  # event JSON with a base64 picture
CLI_ID = re.compile(r"[0-9]{1,18}")  # ASCII digits that fit in a SQLite INTEGER


def _confirm(action: str, confirmed: bool) -> None:
    try:
        if not confirmed and input(f"{action}? [y/N] ").strip().lower() != "y":
            sys.exit("cancelled")
    except (EOFError, OSError):
        sys.exit("confirmation required (use --yes)")


def _unpack_gz(encoded: str, label: str) -> bytes:
    """At most EVENT_STDIN + 1 bytes come out (a caller sees "too big"): a small bomb never inflates in memory whole."""
    import base64
    import zlib
    try:
        d = zlib.decompressobj(wbits=31)  # gzip framing
        out = d.decompress(base64.b64decode(encoded, validate=True), EVENT_STDIN + 1)
        if len(out) <= EVENT_STDIN and (not d.eof or d.unused_data):  # cut short, or a second member: refused, never half
            raise EOFError
        return out
    except (ValueError, OSError, EOFError, zlib.error):
        sys.exit(f"{label}: base64 of gzip expected")


def _gz_arg(args: list[str]) -> bytes | None:
    """`--gz <base64 gzip>` at the end instead of stdin: the prod gate passes arguments, not stdin (ssh claude-kbtu)."""
    if len(args) >= 2 and args[-2] == "--gz":
        return _unpack_gz(args[-1], "--gz")
    return None


def _event_input(given: bytes | None = None) -> dict:
    raw = given if given is not None else getattr(sys.stdin, "buffer", sys.stdin).read(EVENT_STDIN + 1)
    try:
        body = json.loads(raw) if len(raw) <= EVENT_STDIN else None
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        sys.exit(f"stdin: one JSON object, {EVENT_STDIN >> 20} MB at most")
    return body


def _event_time(value: object, field: str) -> int:
    from datetime import datetime
    try:
        at = datetime.fromisoformat(value)
        if at.utcoffset() is not None:
            return int(at.timestamp())
    except (TypeError, ValueError, OverflowError):
        pass
    sys.exit(f"{field}: expected ISO date and time with an offset")


def _user(con, who: str):
    try:
        u = find_user(con, who)
    except ApiError as exc:
        sys.exit(exc.message or exc.code)
    if not u:
        sys.exit(f"{who}: not found — they must open the app once")
    return u
