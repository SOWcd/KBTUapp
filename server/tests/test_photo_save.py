"""Saving uses the existing Gallery JPEG and its access checks, with Telegram Web's download headers."""
import io

from PIL import Image

from kbtu import logic
from helpers import env, tma  # noqa: F401
from test_gallery import ADMIN, AL, BO, CY, HEAD
from test_gallery_post import _app, _jpeg, _path, _post
from test_upload_routes import _live_event


def test_gallery_download_is_the_existing_public_jpeg_without_camera_data(env):
    c, con, _ = _app(env)
    path = _path(con, _post(c, BO, 1).json()["id"])
    plain = c.get(f"/media/{path}.jpg")
    saved = c.get(f"/media/{path}.jpg?download=1", headers={"Origin": "https://web.telegram.org"})
    assert plain.status_code == saved.status_code == 200  # neither request has a sign-in
    assert saved.content == plain.content
    assert saved.headers["content-type"] == "image/jpeg"
    assert saved.headers["content-disposition"] == 'attachment; filename="kbtu-photo.jpg"'
    assert saved.headers["access-control-allow-origin"] == "https://web.telegram.org"
    assert saved.headers["cache-control"] == "private, no-store"
    assert "content-disposition" not in plain.headers
    assert "access-control-allow-origin" not in plain.headers
    im = Image.open(io.BytesIO(saved.content))
    assert not im.getexif() and not {"xmp", "icc_profile", "comment"}.intersection(im.info)


def test_download_cannot_bypass_a_hidden_photo_or_extend_its_existing_signature(env, monkeypatch):
    c, con, _ = _app(env)
    fid = _post(c, BO, 1).json()["id"]
    path = _path(con, fid)
    url = f"/media/{path}.jpg?download=1"
    for who in (AL, CY, HEAD):
        assert c.post("/api/reports", headers=tma(who), json={"target": "photo", "id": fid, "reason": "rules"}).status_code == 204
    denied = c.get(url)
    assert denied.status_code == 404 and denied.headers["cache-control"] == "no-store"
    assert c.get(url + "&k=" + "0" * 32).status_code == 404
    seen = next(i["data"] for i in c.get("/api/admin/inbox", headers=tma(ADMIN)).json()["items"] if i["kind"] == "report")["text"]
    signed = url + "&" + seen.split("?", 1)[1]
    assert c.get(signed).status_code == 200  # only the same existing borrowed address can see it
    now = logic.now()
    monkeypatch.setattr(logic.core, "now", lambda: now + 2 * 86400)
    assert c.get(signed).status_code == 404


def test_event_album_download_has_no_source_exif_or_location(env):
    c, cfg = env
    con, _ = _live_event(c, cfg)
    raw = io.BytesIO()
    exif = Image.Exif()
    exif[0x0132] = "2024:06:01 12:00:00"
    exif[0x8825] = {1: "N", 2: (1, 2, 3), 3: "E", 4: (1, 2, 3)}
    Image.new("RGB", (64, 48)).save(raw, "JPEG", exif=exif)
    assert c.post("/api/events/1/photos", headers=tma(21), content=raw.getvalue()).status_code == 200
    path = con.execute("SELECT path FROM files WHERE kind = 'event_photo'").fetchone()[0]
    saved = c.get(f"/media/{path}.jpg?download=1")
    assert saved.status_code == 200
    im = Image.open(io.BytesIO(saved.content))
    assert not im.getexif() and not {"xmp", "icc_profile", "comment"}.intersection(im.info)


def test_download_disappears_with_the_photo_and_cannot_read_other_files(env):
    c, con, _ = _app(env)
    fid = _post(c, BO, 1).json()["id"]
    path = _path(con, fid)
    assert c.get(f"/media/{path}.webp?download=1").status_code == 404
    assert c.get(f"/media/forum-comments/{path}.jpg?download=1").status_code == 404
    avatar = c.post("/api/me/photo", headers=tma(AL), content=_jpeg(5))
    assert avatar.status_code == 200
    avatar_path = con.execute("SELECT path FROM files WHERE kind = 'avatar'").fetchone()[0]
    assert c.get(f"/media/{avatar_path}.jpg").status_code == 200
    assert c.get(f"/media/{avatar_path}.jpg?download=1").status_code == 404
    a, b = path.split("/")
    for odd in (f"{a}//{b}", f"{a}/%{ord(b[0]):02x}{b[1:]}"):
        assert c.get(f"/media/{odd}.jpg?download=1").status_code == 404
    assert c.delete(f"/api/gallery/{fid}", headers=tma(BO)).status_code == 204
    assert c.get(f"/media/{path}.jpg?download=1").status_code == 404
