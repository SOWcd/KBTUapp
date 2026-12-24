"""Forum attachment ownership, moderation, Telegram mirroring, and metadata removal."""
from __future__ import annotations

import asyncio
import io
import json

import httpx
from PIL import Image

from kbtu import tgc_photos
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
    go = lambda: asyncio.run(mtbot.comment_photos(None, {1: (1, 1)}, None, 10))  # noqa: E731
    assert go() is None and go() is None
    assert len(tries) == 1 and mtbot._down_until == 0.0 and mtbot._photos_until > 0
    mtbot._photos_until = 0.0
    assert go() is None and mtbot._photos_failed == 2
