"""The video replies in a group (TIKTOK=1, tiktok.py): a TikTok, YouTube Shorts or Instagram link answered with the
video itself, or the post's photos and videos as one album, no caption, a slideshow's music
right after its photos; started beside the ears (bot_ears._start_videos)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time

import httpx

from . import db, download, logic, tgc, tiktok
from .bot import FRESH, _video_seen
from .bot_swear import _swear_hit
from .config import Config

log = logging.getLogger("kbtu.bot")

_video_uploads = asyncio.Semaphore(2)  # only full transfers hold a slot; cached and URL replies can always start
_video_log = logging.getLogger("uvicorn.error")  # the runtime's INFO handler


def _video_updates(cfg: Config, http: httpx.AsyncClient, updates: list[dict]) -> None:
    if not cfg.tiktok:
        return
    for upd in updates:
        msg = upd.get("message") or {}
        chat = msg.get("chat") or {}
        try:
            if chat.get("type") not in ("group", "supergroup") or tgc.ours(cfg, upd) or upd["update_id"] in _video_seen:
                continue
            if time.time() - int(msg.get("date") or 0) > FRESH or not (url := tiktok.link(msg)):
                continue
            _video_seen.add(upd["update_id"])
            tgc.spawn(_group_video(cfg, http, msg, url, time.monotonic()), chain=None)
        except Exception as exc:  # one bad update must not delay the others
            log.warning("group video: %s", type(exc).__name__)


async def _group_video(cfg: Config, http: httpx.AsyncClient, msg: dict, url: str, started: float) -> None:
    # The poller's connection may be in use by a receipt or already closed when this task starts.
    try:
        con = db.connect(cfg.db_path)
        try:
            if _swear_hit(con, msg) or logic.chatlist.banned(con, int((msg.get("from") or {}).get("id") or 0)):
                return
        finally:
            con.close()
        if tiktok.room(msg["chat"]["id"], user=int((msg.get("from") or {}).get("id") or 0), video=tiktok.key(url)):
            await _tiktok(cfg, http, msg, url, started)
    except Exception as exc:
        log.warning("group video: %s", type(exc).__name__)


async def _tiktok(cfg: Config, http: httpx.AsyncClient, msg: dict, url: str, started: float | None = None) -> None:
    started = time.monotonic() if started is None else started
    # whose link it is: the Instagram session's own caps per chat and per person (tiktok._session_take)
    asker = tiktok.asker.set((msg["chat"]["id"], int((msg.get("from") or {}).get("id") or 0)))
    chat = {"chat_id": msg["chat"]["id"]}
    if msg.get("is_topic_message") and msg.get("message_thread_id"):
        chat["message_thread_id"] = msg["message_thread_id"]
    api = f"https://api.telegram.org/bot{cfg.bot_token}/"

    async def action():
        try:
            await http.post(api + "sendChatAction", json={**chat, "action": "upload_video"}, timeout=4)
        except httpx.HTTPError:
            pass

    async def reply():
        try:
            async with asyncio.timeout(tiktok.REPLY_SECONDS):
                route = await _video_reply(http, api, chat, msg["message_id"], url)
        except Exception as exc:  # the network or the source failed, or took too long: leave the link alone
            route = type(exc).__name__
        _video_log.info("group video %s %.3fs", route, time.monotonic() - started)

    try:
        await asyncio.gather(action(), reply())  # its tasks copy the context: they see the asker
    finally:
        tiktok.asker.reset(asker)


async def _video_reply(http: httpx.AsyncClient, api: str, chat: dict, mid: int, url: str) -> str:
    reply = {"message_id": mid, "allow_sending_without_reply": True}
    body = {**chat, "reply_parameters": reply, "supports_streaming": True}
    form = {**chat, "reply_parameters": json.dumps(reply)}
    alias = tiktok.key(url)
    short_host = bool(tiktok.LINK.match(url)["short_host"])

    async def reuse(k: str) -> str | None:
        entry = tiktok.cached(k)
        if not entry:
            return None
        file_id, duration = entry
        if isinstance(file_id, tuple):  # an album's items: a slideshow's photos, a post's photos and videos
            shots = [m for m in file_id if m["type"] != "audio"]
            if len(shots) == 1:
                (one,) = shots
                kind, media = one["type"], one["media"]
                extra = {k: v for k, v in one.items() if k not in ("type", "media")}
                r = await http.post(api + ("sendPhoto" if kind == "photo" else "sendVideo"),
                                    json={**chat, "reply_parameters": reply, **extra, kind: media}, timeout=60)
            else:
                r = await http.post(api + "sendMediaGroup",
                                    json={**chat, "reply_parameters": reply, "media": [dict(m) for m in shots]}, timeout=60)
        elif short_host and duration >= 180:
            return "unavailable"  # youtu.be has a stricter duration limit than /shorts/
        else:
            r = await http.post(api + "sendVideo", json={**body, "video": file_id}, timeout=60)
        answer = r.json()
        if answer.get("error_code", r.status_code) == 400:
            if tiktok.cached(k) == entry:
                tiktok.forget(k)
            return None
        if not answer.get("ok"):
            return "refused"
        if isinstance(file_id, tuple) and file_id[-1]["type"] == "audio":
            await _music_send(http, api, {**form, "audio": file_id[-1]["media"]})
        tiktok.remember(alias, file_id, duration)
        return "cache"

    if route := await reuse(alias):
        return route
    # The same video asked for at once (several chats, or twice in one) is fetched once: the others wait for the first
    # and send its file id. A youtu.be link flies apart from /shorts/ ones: its source answer can differ (shorter cap).
    lane = alias + ":be" if short_host else alias
    async with tiktok.flight(lane) as shared:
        if shared.runs:
            if route := await reuse(alias):
                return route
            if shared.gone:
                return "unavailable"
        got = await tiktok.fetch(http, url)
        if not got:
            shared.gone = True
            return "unavailable"
        if isinstance(got, (list, tiktok.Album)):  # an Album's key is its link's (ig:<code>): this flight's
            async with _video_uploads:
                route = await _video_album(http, api, form, got, alias)
            shared.gone = route == "unavailable"
            return route
        if got.key == lane:
            route = await _video_send(http, api, body, form, alias, got)
            shared.gone = route == "unavailable"
            return route
        async with tiktok.flight(got.key) as same:  # another link to this same video may be on its way
            if same.gone:
                return "unavailable"
            if route := await reuse(got.key):
                return route
            route = await _video_send(http, api, body, form, alias, got)
            shared.gone = same.gone = route == "unavailable"  # the source had nothing sendable
            return route


async def _video_send(http: httpx.AsyncClient, api: str, body: dict, form: dict, alias: str, got: tiktok.Clip) -> str:
    for version in await tiktok.versions(http, got):
        f = version.video
        duration = got.duration or f.get("duration") or 0
        meta = {k: int(v) for k, v in (("duration", duration), ("width", f.get("width")), ("height", f.get("height"))) if v}
        route = "url"
        answer = {}
        if version.direct:
            # Telegram accepts a remote cover by URL. Custom thumbnails accompany multipart uploads.
            cover = {"cover": got.cover} if got.cover.startswith("https://") else {}
            r = await http.post(api + "sendVideo", json={**body, **meta, **cover, "video": f["url"]}, timeout=60)
            answer = r.json()
            if not answer.get("ok") and answer.get("error_code", r.status_code) not in (400, 413):
                return "refused"
        if not answer.get("ok"):
            async with _video_uploads:
                try:
                    upload = await tiktok.prepare_upload(http, got, version)
                except tiktok.Paused:  # the source rests: a later version may still go by URL
                    upload = None
                if not upload:
                    continue  # e.g. the real size exceeds the estimate: try the next resolution
                meta, files = _video_files(tiktok.Part(*upload), "video", "thumbnail")
                r = await http.post(api + "sendVideo", data={**form, **meta, "supports_streaming": "true"}, files=files, timeout=120)
                answer = r.json()
                route = "upload"
        if not answer.get("ok"):
            return "refused"
        if file_id := (answer.get("result", {}).get("video") or {}).get("file_id"):
            for k in (got.key, alias):
                tiktok.remember(k, file_id, duration)
        return route
    return "unavailable"


def _video_files(part: tiktok.Part, name: str, thumb: str) -> tuple[dict, dict]:
    """A video upload's InputMedia fields (its real duration and size, the thumbnail as an attachment) and its files."""
    meta = {k: int(part.tracks[k]) for k in ("duration", "width", "height") if part.tracks.get(k)}
    files = {name: (f"{name}.mp4", part.data, "video/mp4")}
    if part.thumb:
        files[thumb] = (f"{thumb}.jpg", part.thumb, "image/jpeg")
        meta["thumbnail"] = f"attach://{thumb}"
    return meta, files


async def _video_album(http: httpx.AsyncClient, api: str, form: dict, got: list[str] | tiktok.Album, alias: str) -> str:
    """A slideshow's photos, or an Instagram post's photos and videos: one alone as itself, more as one album, no
    caption. The items that failed are left out; none left: nothing at all."""
    if isinstance(got, tiktok.Album):
        parts = await tiktok.gather(http, got)
    else:
        parts = [tiktok.Part(p) for p in await tiktok.photos(http, got)]
    answer: dict = {}
    for attempt in range(2):
        if not parts:
            return "unavailable"
        answer = await _album_send(http, api, form, parts)
        if answer.get("ok") or attempt:
            break
        # Telegram refuses an album whole for one item it can't take, naming it ("message #3"): once, the rest go
        bad = re.search(r"message #(\d+) ", str(answer.get("description") or ""))
        if answer.get("error_code") != 400 or not bad or len(parts) < 2 or not 1 <= int(bad[1]) <= len(parts):
            break
        del parts[int(bad[1]) - 1]
    if not answer.get("ok"):
        return "refused"
    sent = answer.get("result")
    sent = sent if isinstance(sent, list) else [sent]
    # each item's file id (a photo's largest size): another chat gets them by id, without a second download
    media = tuple(_sent_media(m, p) for m, p in zip(sent, parts))
    whole = len(sent) == len(parts) and all(media)
    if music := getattr(got, "music", None):  # Telegram takes no audio into an album of photos: a message of its own
        track = await _music(http, api, form, music)
        media, whole = (*media, track), whole and bool(track)  # it failed: the next chat's link tries again
    if whole:
        tiktok.remember(alias, media, 0)
    return "photos" if all(p.tracks is None for p in parts) else "album"


async def _music(http: httpx.AsyncClient, api: str, form: dict, music: dict) -> dict | None:
    """A slideshow's music as an audio reply to the same link; the InputMedia that sends it again, or None: it failed,
    and the photos, already sent, stand without it."""
    data = await download.fetch(http, music["url"], download.TIKTOK_FILES, tiktok.MUSIC_BYTES, types=tiktok.MUSIC_TYPES,
                                seconds=tiktok.TIMEOUT)
    if not data:
        return None
    ext, kind = ("m4a", "audio/mp4") if data[4:8] == b"ftyp" else ("mp3", "audio/mpeg")
    names = {k: music[k] for k in ("title", "performer", "duration") if k in music}
    answer = await _music_send(http, api, {**form, **names}, {"audio": (f"music.{ext}", data, kind)})
    file_id = ((answer.get("result") or {}).get("audio") or {}).get("file_id")
    return {"type": "audio", "media": file_id} if isinstance(file_id, str) else None


async def _music_send(http: httpx.AsyncClient, api: str, data: dict, files: dict | None = None) -> dict:
    """Without a sound of its own: the photos just rang. {} if it can't go (a group may forbid music)."""
    try:
        r = await http.post(api + "sendAudio", data={**data, "disable_notification": "true"}, files=files, timeout=60)
        answer = r.json()
    except (httpx.HTTPError, ValueError):
        return {}
    return answer if answer.get("ok") else {}


async def _album_send(http: httpx.AsyncClient, api: str, form: dict, parts: list[tiktok.Part]) -> dict:
    if len(parts) == 1 and parts[0].tracks is None:
        method, data, files = "sendPhoto", form, {"photo": ("tiktok.jpg", parts[0].data, "image/jpeg")}
    elif len(parts) == 1:
        meta, files = _video_files(parts[0], "video", "thumbnail")
        method, data = "sendVideo", {**form, **meta, "supports_streaming": "true"}
    else:
        files, media = {}, []
        for i, p in enumerate(parts):  # each file its own part; a video's thumbnail beside it
            if p.tracks is None:
                files[f"p{i}"] = (f"{i}.jpg", p.data, "image/jpeg")
                media.append({"type": "photo", "media": f"attach://p{i}"})
            else:
                meta, more = _video_files(p, f"v{i}", f"t{i}")
                files.update(more)
                media.append({"type": "video", "media": f"attach://v{i}", **meta, "supports_streaming": True})
        method, data = "sendMediaGroup", {**form, "media": json.dumps(media)}
    r = await http.post(api + method, data=data, files=files, timeout=120)
    answer = r.json()
    return answer if answer.get("ok") else {**answer, "error_code": answer.get("error_code", r.status_code)}


def _sent_media(m, part: tiktok.Part) -> dict | None:
    """The InputMedia that sends this item again by its file id."""
    if not isinstance(m, dict):
        return None
    if part.tracks is None:
        file_id = ((m.get("photo") or [{}])[-1] or {}).get("file_id")
        return {"type": "photo", "media": file_id} if isinstance(file_id, str) else None
    file_id = (m.get("video") or {}).get("file_id")
    meta = {k: int(part.tracks[k]) for k in ("duration", "width", "height") if part.tracks.get(k)}
    return {"type": "video", "media": file_id, **meta, "supports_streaming": True} if isinstance(file_id, str) else None
