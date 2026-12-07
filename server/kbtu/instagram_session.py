"""Public club posts through INSTAGRAM_COOKIES.
The existing read-only cookie loader, host guard, deadline and shared session allowance apply.
Private accounts are refused even if the spare account follows them; only captions and covers are kept."""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

from . import instagram as ig, tiktok
from .logic import now

CALLS = 15  # at most 30 profiles/hour, sharing the group replies' session allowance
_gate = asyncio.Semaphore(1)
_HOST = "www.instagram.com"
_PROFILE = re.compile(r'"xig_user_by_username"\s*:\s*(?=\{)')
_CODE = re.compile(r"[A-Za-z0-9_-]{5,40}")


def parse_media(items, account: str) -> list[dict]:
    out = []
    for p in items:
        if not isinstance(p, dict) or not isinstance(p.get("user"), dict):
            continue
        if str(p["user"].get("pk")) != account or p["user"].get("is_private") is True or p.get("is_close_friends"):
            continue
        mid, code, at = str(p.get("pk", "")), p.get("code"), p.get("taken_at")
        if not ig._MEDIA_ID.fullmatch(mid) or not isinstance(code, str) or not _CODE.fullmatch(code) \
                or type(at) is not int or not 0 < at <= now():
            continue
        caption = p.get("caption")
        caption = caption.get("text") if isinstance(caption, dict) else ""
        image = p.get("image_versions2")
        pics = image.get("candidates") if isinstance(image, dict) else []
        pic = next((v["url"] for v in pics if isinstance(v, dict) and isinstance(v.get("url"), str)
                    and ig.download.allowed(v["url"], ig.CDN)), None) if isinstance(pics, list) else None
        out.append({"id": mid, "caption": caption if isinstance(caption, str) else "", "at": at,
                    "link": f"https://www.instagram.com/p/{code}/", "picture": pic})
    return sorted(out, key=lambda p: -p["at"])


def _page(dl, path: str, headers: dict[str, str]) -> str:
    from yt_dlp.networking import Request

    tiktok._left()
    with dl.urlopen(Request(f"https://{_HOST}/{path}", headers=headers)) as response:
        raw = response.read(ig.JSON_BYTES + 1)
    if len(raw) > ig.JSON_BYTES:
        raise ValueError("oversized response")
    return raw.decode("utf-8")


def _profile(handle: str) -> tuple[str | None, list[dict]] | None:
    from yt_dlp.networking.exceptions import HTTPError

    cookies = tiktok._cookies()  # re-read at each account: rotating or revoking the file needs no restart
    if not cookies:
        return None
    with tiktok._signed_in(cookies) as dl:
        try:
            page = _page(dl, f"{handle}/", {"Accept": "text/html", "Sec-Fetch-Dest": "document",
                                          "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "none"})
        except HTTPError as exc:
            if exc.status == 404:
                return None, []
            raise
        # ponytail: the site's embedded profile and first feed page; replace this reader if Instagram changes them.
        decoder = json.JSONDecoder()
        for match in _PROFILE.finditer(page):
            user, _ = decoder.raw_decode(page, match.end())
            if str(user.get("username", "")).lower() == handle and isinstance(user.get("is_private"), bool):
                break
        else:
            raise ValueError("unavailable profile")
        account = str(user.get("pk", ""))
        if user["is_private"] or not ig._MEDIA_ID.fullmatch(account):
            return None, []
        timeline = _page(dl, f"api/v1/feed/user/{account}/?count={ig.ASK}", {
            "Accept": "application/json", "X-IG-App-ID": "936619743392459", "X-IG-WWW-Claim": "0",
            "Referer": f"https://{_HOST}/{handle}/",
        })
        body = json.loads(timeline)
        if not isinstance(body, dict) or body.get("status") != "ok" or not isinstance(body.get("items"), list):
            raise ValueError("unavailable timeline")
        return account, parse_media(body["items"], account)


async def sweep(cfg, http, con) -> int:
    root = Path(cfg.db_path).resolve().parent / "media"
    await asyncio.to_thread(ig.feed.forget, con, root)
    if await asyncio.to_thread(ig.paused, con, now()):
        return 0
    ws = await asyncio.to_thread(ig.due, con, now())
    made, end = 0, time.monotonic() + ig.BUDGET
    for w in ws[:CALLS]:
        left = end - time.monotonic()
        if left <= 0:
            break
        at = tiktok._clock()
        taken = tiktok._session_take(at)
        if taken is None:
            break
        try:
            async with asyncio.timeout(left):
                got = await tiktok._threaded(_gate, min(ig.TIMEOUT, left), _profile, w["handle"], hosts=(_HOST,))
        except Exception as exc:  # noqa: BLE001  never log a response, cookie, path or exception message
            await asyncio.to_thread(ig.feed.read, con, w["org"], w["handle"], w["account"])
            ig.log.warning("instagram session: %s, rounds pause", type(exc).__name__)
            await asyncio.to_thread(ig.pause, con)
            return made
        if got is None:
            tiktok._session_refund(taken, at)
            break
        account, items = got
        await asyncio.to_thread(ig.feed.read, con, w["org"], w["handle"], account)
        if account:
            made += await ig.feed.post(con, http, root, w, items, end)
    if ws:
        await asyncio.to_thread(ig.calm, con)
    return made
