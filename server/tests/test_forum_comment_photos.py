"""Forum attachment ownership, moderation, Telegram mirroring, and metadata removal."""
from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import subprocess

import httpx
import pytest
from PIL import Image

from kbtu import mtbot, outbox, texts, tgc_photos
from test_core import env, login, tma  # noqa: F401
from test_fchan_replies import clock, gate, note, world
from test_fchannel import tick
from test_fchannel_photos import TG, jpeg_with_gps


def upload(w, student: int) -> str:
    response = w.c.post("/api/forum-comment-photos", headers=tma(student), content=jpeg_with_gps())
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_masked_photo_only_reply(env, monkeypatch):
    w = world(env, monkeypatch)
    now = clock(monkeypatch)
    login(w.c, 3, "moderator")
    w.con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 3")
    key = upload(w, 2)
    url = f"/api/forum-comment-photos/{key}"
    assert w.c.get(url, headers=tma(2)).status_code == 404
    assert w.c.get(f"/media/forum-comments/{key[:2]}/{key}.webp").status_code == 404
    path = f"/api/forum-posts/{w.pid}/thread"
    assert w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"photos": [key]}).status_code == 400
    sent = w.c.post(path, headers=tma(2), json={"anon": True, "photos": [key], "to": {"id": 60, "tg": True}})
    assert sent.status_code == 200, sent.text
    comment = sent.json()
    assert comment["body"] == "" and comment["state"] == "soon"                       # nobody's yes asked for the photo
    assert w.c.post(path, headers=tma(2), json={"anon": True, "photos": [key]}).json()["message"] == "duplicate"
    assert w.c.get(url, headers=tma(1)).status_code == 404                              # others: once the bot's round sends it
    image = w.c.get(url, headers=tma(3))
    assert image.status_code == 200 and "no-store" in image.headers["cache-control"]
    assert "last-modified" not in image.headers
    assert not Image.open(io.BytesIO(image.content)).getexif()
    now[0] += 120
    telegram = TG()
    tick(w.cfg, telegram, w.con)
    sent = [b for b in telegram.of("sendPhoto") if b["chat_id"] == str(w.cfg.tgc_chat)]
    assert len(sent) == 1 and json.loads(sent[0]["reply_parameters"]) == {"message_id": 60}
    assert not Image.open(io.BytesIO(sent[0]["_files"]["photo"])).getexif()
    thread = w.c.get(path, headers=tma(1)).json()
    visible = next(c for c in thread if not c["tg"])
    assert visible["at"] == now[0] and visible["person"] is None and visible["name"] is None
    assert visible["photos"][0]["url"] == url
    report = f"/api/forum-replies/{comment['id']}/report"
    login(w.c, 4, "reporter")
    assert w.c.post(report, headers=tma(1)).status_code == 204
    assert w.c.get(url, headers=tma(1)).status_code == 200
    assert w.c.post(report, headers=tma(4)).status_code == 204
    assert w.c.get(url, headers=tma(1)).status_code == 404
    assert w.c.get(url, headers=tma(3)).status_code == 200
    notice = w.con.execute("SELECT *, 'ru' AS lang FROM bot_outbox WHERE kind = 'fch_reply_queue'").fetchone()
    assert outbox._render(w.con, notice) == (*texts.bot_message("ru", "fch_reply_queue", n=1), "capps")
    assert w.c.post(f"/api/forum-replies/{comment['id']}/restore", headers=tma(3)).status_code == 204
    assert w.c.get(url, headers=tma(1)).status_code == 200
    assert w.c.delete(f"/api/forum-replies/{comment['id']}", headers=tma(2)).status_code == 204
    assert w.c.get(url, headers=tma(1)).status_code == 404


def test_telegram_photo_downloads_once_and_replays_safely(env, monkeypatch):
    w = world(env, monkeypatch)
    update = note(61, 2)
    del update["message"]["text"]
    update["message"]["photo"] = [{"file_id": "abc123", "file_size": 1234}]
    gate(w.cfg, w.tg, w.con, update, update)
    requests = []

    def telegram(request):
        requests.append(request)
        if request.url.path.endswith("/getFile"):
            assert request.url.params["file_id"] == "abc123"
            return httpx.Response(200, json={"result": {"file_path": "photos/file_1.jpg"}})
        return httpx.Response(200, content=jpeg_with_gps())

    async def download_twice():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await tgc_photos.run(w.cfg, http)
            await tgc_photos.run(w.cfg, http)

    asyncio.run(download_twice())
    assert len(requests) == 2
    gate(w.cfg, w.tg, w.con, update)
    thread = w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json()
    photo_comment = next(c for c in thread if c["tg"] and c["id"] == 61)
    assert photo_comment["body"] == "" and len(photo_comment["photos"]) == 1
    url = photo_comment["photos"][0]["url"]
    assert "abc123" not in url
    picture = w.c.get(url, headers=tma(1))
    assert picture.status_code == 200 and not Image.open(io.BytesIO(picture.content)).getexif()
    assert w.c.get(url, headers=tma(9)).status_code in (401, 403, 404)
    changed = update["message"] | {"caption": "Replacement", "photo": [{"file_id": "replacement"}]}
    gate(w.cfg, w.tg, w.con, {"edited_message": changed})
    assert w.c.get(url, headers=tma(1)).status_code == 404
    assert w.con.execute("SELECT photo_file FROM fchan_comments WHERE msg_id = 61").fetchone()[0] == "replacement"
    assert w.c.delete(f"/api/forum-posts/{w.pid}/tg/61", headers=tma(2)).status_code == 204
    assert w.c.get(url, headers=tma(1)).status_code == 404


def test_takedown_waits_long_only_when_telegram_refuses(monkeypatch):
    """A flood wait or no answer: the very next round (None), never the ten-minute wait of a refusal (False)."""
    from kbtu import tgc
    answers = []

    async def call(*_, **__):
        return answers.pop(0)

    monkeypatch.setattr(tgc, "_call", call)
    cfg = type("C", (), {"tgc_chat": -1})()
    refused = {"ok": False, "error_code": 400, "description": "message can't be deleted"}
    for given, want in (([{"ok": True}], True), ([{"ok": False, "error_code": 429}], None), ([{"ok": False}], None),
                        ([refused, {"ok": True}], True), ([refused, {"ok": False, "error_code": 429}], None),
                        ([refused, {"ok": False, "error_code": 400, "description": "message can't be edited"}], False)):
        answers[:] = given
        assert asyncio.run(tgc._remove_reply(cfg, None, 5, "author", False)) is want, given


def test_old_photo_import_failure_leaves_all_alone(monkeypatch):
    """A failed import waits by itself and longer each time; /all's own wait is untouched."""
    from kbtu import mtbot
    for k, v in (("_client", None), ("_loop", None), ("_down_until", 0.0), ("_photos_until", 0.0), ("_photos_failed", 0)):
        monkeypatch.setattr(mtbot, k, v)
    tries = []

    async def broken(_):
        tries.append(1)
        raise TimeoutError

    async def nothing():
        return None

    monkeypatch.setattr(mtbot, "_connected", broken)
    monkeypatch.setattr(mtbot, "_hang_up", nothing)
    go = lambda: asyncio.run(mtbot.comment_media(None, {1: (1, 1)}, None, 10))  # noqa: E731
    assert go() is None and go() is None
    assert len(tries) == 1 and mtbot._down_until == 0.0 and mtbot._photos_until > 0
    mtbot._photos_until = 0.0
    assert go() is None and mtbot._photos_failed == 2


def png(color=(20, 180, 60, 255)) -> bytes:
    """A see-through picture with a square in it, as a sticker is."""
    im = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    im.paste(color, (156, 156, 356, 356))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def webm() -> bytes:
    """A video sticker: a second of VP9 with alpha, its square changing colour."""
    frames = b"".join(png((20 * i, 180, 60, 255)) for i in range(10))
    return subprocess.run(["ffmpeg", "-v", "error", "-f", "image2pipe", "-c:v", "png", "-framerate", "10", "-i", "pipe:0", "-c:v", "libvpx-vp9",
                           "-pix_fmt", "yuva420p", "-f", "webm", "pipe:1"], input=frames, capture_output=True, check=True).stdout


def comment(mid: int, **held) -> dict:
    update = note(mid, 2)
    del update["message"]["text"]
    update["message"] |= held
    return update


def fetch(w, files: dict[str, bytes]) -> None:
    """The bot's round of downloads, Telegram holding these files."""
    def telegram(request):
        if request.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"result": {"file_path": f"files/{request.url.params['file_id']}.bin"}})
        return httpx.Response(200, content=files[request.url.path.rsplit("/", 1)[1].removesuffix(".bin")])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await tgc_photos.run(w.cfg, http)
    asyncio.run(go())


def shown(w, mid: int) -> dict:
    return next(c for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json() if c["tg"] and c["id"] == mid)


def picture(w, url: str) -> Image.Image:
    got = w.c.get(url, headers=tma(1))
    assert got.status_code == 200, got.text
    return Image.open(io.BytesIO(got.content))


STILL = {"file_id": "still"}


@pytest.mark.parametrize(("held", "moves"), [
    ({"file_id": "whole"}, False),                                                              # a static one, whole
    ({"file_id": "whole", "is_animated": True, "thumbnail": STILL}, False),                      # TGS: its still, never the file
    ({"file_id": "video", "is_video": True, "thumbnail": STILL}, True),                          # WEBM: it moves
    ({"file_id": "broken", "is_video": True, "thumbnail": STILL}, False)])                       # one that won't convert: its still
def test_sticker_is_shown_and_goes_with_its_comment(env, monkeypatch, held, moves):
    w = world(env, monkeypatch)
    gate(w.cfg, w.tg, w.con, comment(61, sticker=held))
    fetch(w, {"still": png(), "video": webm() if moves else b"", "broken": b"\x1aE\xdf\xa3 no", "whole": b"tgs" if held.get("is_animated") else png()})
    c = shown(w, 61)
    assert (c["kind"], c["body"], len(c["photos"])) == ("sticker", "", 1)
    big, still = picture(w, c["photos"][0]["url"]), picture(w, c["photos"][0]["thumb"])
    assert (getattr(big, "n_frames", 1) > 1) is moves and getattr(still, "n_frames", 1) == 1
    for im in (big, still):
        assert im.size == (360, 360) and im.convert("RGBA").getpixel((5, 5))[3] == 0 and im.convert("RGBA").getpixel((180, 180))[3] == 255
    assert w.c.delete(f"/api/forum-posts/{w.pid}/tg/61", headers=tma(2)).status_code == 204
    assert w.c.get(c["photos"][0]["url"], headers=tma(1)).status_code == 404


@pytest.mark.parametrize(("field", "kind", "still"), [
    ("animation", "gif", True), ("video_note", "round", True), ("video", "video", True), ("voice", "voice", False), ("audio", "audio", False), ("document", "file", True)])
def test_other_kinds_are_named_with_their_still(env, monkeypatch, field, kind, still):
    w = world(env, monkeypatch)
    held = {"file_id": "whole"} | ({"thumbnail": STILL} if still else {})
    gate(w.cfg, w.tg, w.con, comment(61, **{field: held}, **({"document": held} if field == "animation" else {})))
    fetch(w, {"still": jpeg_with_gps()})
    c = shown(w, 61)
    assert (c["kind"], c["body"], len(c["photos"])) == (kind, "", int(still))


def test_the_app_names_a_wordless_comment_not_the_server(env, monkeypatch):
    """Whatever language the server has for the reader, no ready words come; an old row that holds them reads as wordless."""
    w = world(env, monkeypatch)
    gate(w.cfg, w.tg, w.con, comment(61, voice={"file_id": "v"}), comment(62, dice={"emoji": "x", "value": 1}))
    for lang, ready in zip(("ru", "kk", "en"), texts.WORDLESS, strict=True):
        w.con.execute("UPDATE users SET lang = ?", (lang,))
        w.con.execute("UPDATE fchan_comments SET body = ? WHERE msg_id = 62", (ready,))
        assert [(shown(w, m)["body"], shown(w, m)["kind"]) for m in (61, 62)] == [("", "voice"), ("", None)]


def test_a_sticker_from_before_is_asked_of_telegram_once(env, monkeypatch):
    w = world(env, monkeypatch)
    gate(w.cfg, w.tg, w.con, comment(61, sticker={"file_id": "x", "is_animated": True}), comment(62, voice={"file_id": "v"}))
    w.con.execute("UPDATE fchan_comments SET media = NULL, photo_retry = -2 WHERE msg_id IN (61, 62)")  # as migration 356 leaves them
    w.cfg = dataclasses.replace(w.cfg, tg_api_id="1", tg_api_hash="x")
    asked = []

    async def session(_cfg, ids, *_):
        asked.append(sorted(ids))
        return {61: ("sticker", png()), 62: ("voice", None)}
    monkeypatch.setattr(mtbot, "comment_media", session)
    fetch(w, {})
    fetch(w, {})
    assert asked == [[61, 62]]
    assert shown(w, 61)["kind"] == "sticker" and len(shown(w, 61)["photos"]) == 1 and shown(w, 62)["kind"] == "voice"
