import asyncio
import io
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from PIL import Image

from kbtu import bot_dm, db, download, logic, receipt, texts
from kbtu.logic import Viewer
from test_core import env, login, tma  # noqa: F401


def test_download_checks_each_hop_and_pins_the_connection(monkeypatch):
    addresses = ["93.184.216.34"]
    async def resolve(host):
        return addresses
    monkeypatch.setattr(download, "_addresses", resolve)
    seen = []
    async def fetch(location, body=b"ok", cap=8):
        def handle(request):
            assert request.url.host == addresses[0]
            assert request.extensions["sni_hostname"] == request.headers["Host"]
            seen.append(request.headers["Host"])
            if request.url.path == "/start":
                return httpx.Response(302, headers={"Location": location})
            async def chunks():
                for i in range(0, len(body), 2):
                    yield body[i:i + 2]
            return httpx.Response(200, content=chunks())
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle), follow_redirects=True) as client:
            return await download.fetch(client, "https://t.me/start", download.TELEGRAM_PAGE + download.TELEGRAM_FILES, cap)

    assert asyncio.run(fetch("https://cdn4.telesco.pe/file/1")) == b"ok"
    assert seen == ["t.me", "cdn4.telesco.pe"]
    seen.clear()
    assert asyncio.run(fetch("https://outside.example/file")) is None and seen == ["t.me"]
    assert asyncio.run(fetch("/end", b"over budget", 2)) is None
    seen.clear()
    addresses.append("127.0.0.1")
    assert asyncio.run(fetch("/end")) is None and seen == []


@pytest.fixture
def organizer(env):
    c, cfg = env
    uid = login(c, 20, "pres")["id"]
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1,'it','club','IT','IT','laptop_3d',1,0)")
    con.execute("INSERT INTO org_members (org_id,user_id,role,joined_at) VALUES (1,?,'president',0)", (uid,))
    try:
        yield c, cfg, con, logic.Viewer(uid, "user", True)
    finally:
        con.close()


def test_receipt_rejections_share_one_budget_across_app_and_bot(organizer, monkeypatch):
    c, cfg, con, _ = organizer
    login(c, 10, "ali")
    event = c.post("/api/orgs/1/events", headers=tma(20), json={"seats": None, "title": "Gala", "place": "Hall", "startsAt": logic.now() + 3600,
        "emoji": "laptop_3d", "color": "#3B6BFF", "price": 2000, "payToName": "Test A.", "payPhone": "87071234567"}).json()
    eid = event["id"]
    c.post(f"/api/events/{eid}/publish", headers=tma(20))
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    decoded = []
    def reject(data, root):
        decoded.append(data)
        raise receipt.NotReceipt()
    monkeypatch.setattr(receipt, "take", reject)
    monkeypatch.setitem(logic.core.UPLOAD_LIMIT, "receipt", 2)
    def send_app():
        return c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=b"app")
    msg = {"message_id": 1, "chat": {"id": 10, "type": "private"}, "document": {"file_id": "F", "file_size": 3, "mime_type": "image/jpeg"}}
    async def send_bot():
        def handle(req):
            return httpx.Response(200, json={"result": {"file_path": "p.jpg"}}) if req.url.path.endswith("getFile") else httpx.Response(200, content=b"bot")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await bot_dm._receipt(cfg, client, con, msg)
    assert send_app().json()["message"] == "not_receipt"
    assert asyncio.run(send_bot())["text"] == texts.bot_message("ru", "receipt_not")[0]
    assert send_app().status_code == 429
    assert asyncio.run(send_bot())["text"] == texts.bot_message("ru", "receipt_wait")[0]
    assert decoded == [b"app", b"bot"]


def test_avatar_attempts_include_bad_images_and_expire(organizer, monkeypatch):
    c, _, _, _ = organizer
    t = logic.now()
    monkeypatch.setattr(logic.core, "now", lambda: t)
    monkeypatch.setitem(logic.core.UPLOAD_LIMIT, "avatar", 1)
    def upload():
        return c.post("/api/me/photo", headers=tma(20), content=b"bad image")
    assert upload().status_code == 400
    assert upload().status_code == 429
    t += logic.core.UPLOAD_WINDOW
    assert upload().status_code == 400


def test_unused_covers_bounded_without_removing_a_club_logo(organizer, monkeypatch):
    c, cfg, con, _ = organizer
    monkeypatch.setattr(logic.account.settings, "UNUSED_COVERS", 1)
    def cover(color):
        raw = io.BytesIO()
        Image.new("RGB", (3, 3), color).save(raw, "PNG")
        return c.post("/api/photos", headers=tma(20), content=raw.getvalue()).json()
    logo = cover("red")
    con.execute("UPDATE orgs SET logo_file_id = ? WHERE id = 1", (logo["id"],))
    old, keep = cover("green"), cover("blue")
    assert [r[0] for r in con.execute("SELECT id FROM files ORDER BY id")] == [logo["id"], keep["id"]]
    home = Path(cfg.db_path).parent
    assert (home / logo["url"]).is_file() and (home / keep["url"]).is_file()
    assert not (home / old["url"]).exists()


def test_concurrent_video_reservations_respect_owner_quota(organizer):
    _, cfg, con, v = organizer
    logic.new_video(con, v, 4)
    checking = threading.Event()
    def start():
        other = db.connect(cfg.db_path)
        try:
            other.set_trace_callback(lambda q: checking.set() if q.startswith(("BEGIN IMMEDIATE", "INSERT INTO videos")) else None)
            return logic.new_video(other, v, 4)
        finally:
            other.close()
    with ThreadPoolExecutor(1) as workers:
        with db.tx(con):
            logic.new_video(con, v, 4)
            result = workers.submit(start)
            assert checking.wait(5)
        with pytest.raises(logic.ApiError, match="rate_limited"):
            result.result()
    assert con.execute("SELECT count(*) FROM videos").fetchone()[0] == 2


def test_simultaneous_video_piece_retries_are_idempotent(organizer):
    c, cfg, _, _ = organizer
    headers = tma(20)
    vid = c.post("/api/videos", headers=headers, json={"size": 4}).json()["id"]
    async def send_both():
        ready = asyncio.Barrier(2)
        async def piece():
            await ready.wait()
            yield b"abcd"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=c.app), base_url="http://test") as client:
            return await asyncio.gather(*(client.put(f"/api/videos/{vid}?at=0", headers=headers, content=piece()) for _ in range(2)))
    assert [r.json() for r in asyncio.run(send_both())] == [{"at": 4}, {"at": 4}]
    assert (Path(cfg.db_path).parent / "uploads" / str(vid)).read_bytes() == b"abcd"
    assert c.post(f"/api/videos/{vid}/done", headers=headers).json()["status"] == "queued"
    assert c.put(f"/api/videos/{vid}?at=4", headers=headers, content=b"x").status_code == 409


@pytest.mark.parametrize("revoke_sql", [
    "DELETE FROM org_members WHERE org_id = 1 AND user_id = ?",
    "UPDATE students SET manual = 1 WHERE user_id = ?",
], ids=["club-membership", "student-status"])
def test_video_upload_requires_current_permission(organizer, revoke_sql):
    c, cfg, con, v = organizer
    headers = tma(20)
    partial, complete = [c.post("/api/videos", headers=headers, json={"size": 4}).json()["id"] for _ in range(2)]
    assert c.put(f"/api/videos/{partial}?at=0", headers=headers, content=b"ab").json() == {"at": 2}
    assert c.put(f"/api/videos/{complete}?at=0", headers=headers, content=b"abcd").json() == {"at": 4}

    async def send_piece():
        async def piece():
            con.execute(revoke_sql, (v.id,))
            yield b"cd"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=c.app), base_url="http://test") as client:
            return await client.put(f"/api/videos/{partial}?at=2", headers=headers, content=piece())

    assert asyncio.run(send_piece()).status_code == 403
    assert c.put(f"/api/videos/{partial}?at=0", headers=headers, content=b"ab").status_code == 403
    assert (Path(cfg.db_path).parent / "uploads" / str(partial)).read_bytes() == b"ab"
    assert c.post(f"/api/videos/{complete}/done", headers=headers).status_code == 403
    assert c.get(f"/api/videos/{complete}", headers=headers).json()["status"] == "uploading"


def test_new_photo_while_a_takedown_holds_the_old_one(env, con):
    """The old avatar is held by a take-down's undo: replacing or dropping it was a FOREIGN KEY 500."""
    c, cfg = env
    ali = login(c, 21, "ali")
    v = Viewer(ali["id"], "user", True)

    def avatar(sha: str) -> int:
        return con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
            VALUES (?, 'avatar', 'image/webp', 1, ?, ?, 0)""", (sha, f"ab/{sha}", ali["id"])).lastrowid
    a = avatar("a")
    con.execute("UPDATE users SET avatar_file_id = ?, avatar_tg = 0 WHERE id = ?", (a, ali["id"]))
    con.execute("INSERT INTO takedowns (target, target_id, user_id, data, file_id, at) VALUES ('user', ?, ?, '{}', ?, ?)",
                (ali["id"], ali["id"], a, logic.now()))
    assert logic.set_photo(con, v, {"sha256": "b", "bytes": 1, "width": 1, "height": 1, "path": "ab/b", "color": "#000000"}) == []
    assert con.execute("SELECT 1 FROM files WHERE id = ?", (a,)).fetchone()   # kept for the undo
    con.execute("UPDATE users SET avatar_file_id = ? WHERE id = ?", (a, ali["id"]))
    assert logic.drop_my_photo(con, v) == []
    assert con.execute("SELECT avatar_file_id FROM users WHERE id = ?", (ali["id"],)).fetchone()[0] is None


def test_dropping_my_photo_keeps_a_userpic_with_the_same_bytes(env, con):
    """Files are named by their content: an avatar uploaded from someone's Telegram userpic must not delete that file."""
    c, cfg = env
    ali, bo = login(c, 22, "ali"), login(c, 23, "bo")
    v = Viewer(ali["id"], "user", True)
    fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
        VALUES ('s', 'avatar', 'image/webp', 1, 'ab/s.webp', ?, 0)""", (ali["id"],)).lastrowid
    con.execute("UPDATE users SET avatar_file_id = ?, avatar_tg = 0 WHERE id = ?", (fid, ali["id"]))
    con.execute("UPDATE users SET tg_photo_path = 'ab/s.webp' WHERE id = ?", (bo["id"],))
    assert logic.drop_my_photo(con, v) == []
    con.execute("UPDATE users SET tg_photo_path = NULL WHERE id = ?", (bo["id"],))
    fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
        VALUES ('s', 'avatar', 'image/webp', 1, 'ab/s.webp', ?, 0)""", (ali["id"],)).lastrowid
    con.execute("UPDATE users SET avatar_file_id = ? WHERE id = ?", (fid, ali["id"]))
    assert logic.drop_my_photo(con, v) == ["ab/s.webp"]


def test_a_swept_newest_video_id_is_never_reused(organizer):
    """The raw upload is uploads/<id>: a new upload must not inherit a deleted newest row's id (and its leftover file)."""
    _, cfg, con, v = organizer
    first = logic.new_video(con, v, 4)["id"]
    con.execute("DELETE FROM videos WHERE id = ?", (first,))
    assert logic.new_video(con, v, 4)["id"] > first


def test_uploads_given_up_free_the_video_cap(organizer, tmp_path):
    """Two uploads dropped on a bad network (no piece for VIDEO_IDLE) no longer block the next one until the daily sweep:
    they fail and their pieces leave the disk; one still receiving pieces keeps counting."""
    _, cfg, con, v = organizer
    a, b = logic.new_video(con, v, 4, uploads=tmp_path)["id"], logic.new_video(con, v, 4, uploads=tmp_path)["id"]
    with pytest.raises(logic.ApiError, match="rate_limited"):
        logic.new_video(con, v, 4, uploads=tmp_path)
    con.execute("UPDATE videos SET created_at = created_at - ? WHERE id IN (?, ?)", (logic.queues.VIDEO_IDLE + 5, a, b))
    (tmp_path / str(a)).write_bytes(b"xx")  # a piece just now: still alive
    (tmp_path / str(b)).write_bytes(b"xx")
    old = logic.core.now() - logic.queues.VIDEO_IDLE - 5
    os.utime(tmp_path / str(b), (old, old))
    c = logic.new_video(con, v, 4, uploads=tmp_path)["id"]
    assert dict(con.execute("SELECT id, status FROM videos").fetchall()) == {a: "uploading", b: "failed", c: "uploading"}
    assert (tmp_path / str(a)).is_file() and not (tmp_path / str(b)).exists()
