"""The upload routes' own guards: who may upload is asked before the body is read, an album photo is counted and taken
one at a time, and a picture refused after it was processed (or an avatar replaced while another upload lands) leaves
no file on /media without a row that shows it."""
from __future__ import annotations

import io
import time
from pathlib import Path

from PIL import Image

from kbtu import db, logic, media
from kbtu.logic import ApiError, Viewer
from kbtu.logic.account import settings
from kbtu.routes import events as event_routes, uploads as upload_routes
from helpers import env, ev_row, it_club, login, racing, tma  # noqa: F401  (env: the fixture)


def _jpeg(n: int) -> bytes:
    raw = io.BytesIO()
    Image.new("RGB", (64, 48), (n * 40 % 256, 90, 160)).save(raw, "JPEG")
    return raw.getvalue()


def _on_disk(cfg) -> set[str]:
    root = Path(cfg.db_path).resolve().parent / "media"
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()} if root.exists() else set()


def _live_event(c, cfg):
    pres, ali = login(c, 20, "pres"), login(c, 21, "ali")
    con = db.connect(cfg.db_path)
    it_club(con, pres["id"])
    t = int(time.time())
    ev_row(con, 1, start=t - 3600, ends=t + 3600)
    return con, ali


def test_album_photo_refused_after_processing_leaves_no_public_file(env, monkeypatch):
    """Two uploads pass the first look at the album's room together; the one that loses at the insert is deleted."""
    c, cfg = env
    con, ali = _live_event(c, cfg)
    monkeypatch.setattr(logic.evextras, "ALBUM_EACH", 1)
    other = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
        VALUES ('x', 'event_photo', 'image/webp', 1, 'xx/x', ?, 0)""", (ali["id"],)).lastrowid
    real = logic.add_album_photo

    def raced(con, v, eid, saved):  # the other tap's photo lands while this one was being decoded
        con.execute("INSERT INTO event_photos (event_id, file_id, sort, added_by) VALUES (1, ?, 1, ?)", (other, ali["id"]))
        return real(con, v, eid, saved)
    monkeypatch.setattr(logic, "add_album_photo", raced)
    before = _on_disk(cfg)
    r = c.post("/api/events/1/photos", headers=tma(21), content=_jpeg(1))
    assert r.status_code == 403
    assert _on_disk(cfg) == before  # nothing kept that no row shows (it would be served at /media for good)
    assert con.execute("SELECT COUNT(*) FROM files WHERE kind = 'event_photo'").fetchone()[0] == 1


def test_album_photos_are_counted_before_their_bytes(env, monkeypatch):
    c, cfg = env
    _live_event(c, cfg)
    monkeypatch.setitem(logic.core.UPLOAD_LIMIT, "album", 2)
    assert c.post("/api/events/1/photos", headers=tma(21), content=_jpeg(1)).status_code == 200
    assert c.post("/api/events/1/photos", headers=tma(21), content=_jpeg(2)).status_code == 200
    r = c.post("/api/events/1/photos", headers=tma(21), content=_jpeg(3))
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"


def test_a_strangers_upload_body_is_never_read(env, monkeypatch):
    """Not an organizer, not a student, no seat to pay for: refused before up to 15 MB of body is taken into memory."""
    c, cfg = env
    _live_event(c, cfg)
    read = []

    async def never(request, most=media.MAX_BYTES):
        read.append(request.url.path)
        raise ApiError("bad_input", "read")
    for module in (upload_routes, event_routes):
        monkeypatch.setattr(module, "read_upload", never)
    body = b"\0" * 1024
    assert c.post("/api/photos", headers=tma(21), content=body).status_code == 403         # a student, not an organizer
    assert c.post("/api/me/photo", headers=tma(99), content=body).json()["error"] == "need_student"  # not a student
    assert c.post("/api/events/1/receipt", headers=tma(21), content=body).status_code in (403, 404, 409)  # no seat on it
    assert c.post("/api/events/2/photos", headers=tma(21), content=body).status_code in (403, 404)  # no such event
    assert read == []


def test_avatar_replaced_while_another_upload_lands_leaves_no_orphan(env, monkeypatch):
    """The other upload's photo, set a moment before, is the one this one replaces: its row and files go."""
    c, cfg = env
    ali = login(c, 21, "ali")
    con = db.connect(cfg.db_path)

    def other_upload(con):
        b = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
            VALUES ('b', 'avatar', 'image/webp', 1, 'bb/b', ?, 0)""", (ali["id"],)).lastrowid
        con.execute("UPDATE users SET avatar_file_id = ?, avatar_tg = 0 WHERE id = ?", (b, ali["id"]))
    racing(monkeypatch, settings, other_upload)
    v = Viewer(ali["id"], "user", True)
    gone = logic.set_photo(con, v, {"sha256": "a", "bytes": 1, "width": 1, "height": 1, "path": "aa/a", "color": "#000000"})
    assert gone == ["bb/b"]
    assert [r[0] for r in con.execute("SELECT path FROM files WHERE kind = 'avatar'")] == ["aa/a"]


def test_avatar_refused_after_processing_leaves_no_file(env, monkeypatch):
    c, cfg = env
    login(c, 21, "ali")

    def refused(con, v, saved):
        raise ApiError("conflict")
    monkeypatch.setattr(logic, "set_photo", refused)
    before = _on_disk(cfg)
    assert c.post("/api/me/photo", headers=tma(21), content=_jpeg(4)).status_code == 409
    assert _on_disk(cfg) == before
