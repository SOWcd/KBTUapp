"""What was taken out but kept for an Undo is nobody's to see (logic/held.py): /media refuses it at once, under every
spelling, the CDN is asked to forget it, an Undo brings it back, and only those who may still see it get a signed address."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import threading
from pathlib import Path

from kbtu import chores, db, logic, media
from helpers import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_replies import gate, note, world
from test_fchannel import tick
from test_fchannel_photos import TG, mods, setup, upload
from test_gallery import ADMIN, AL, BO, CY, HEAD
from test_gallery_post import _app, _jpeg, _path, _post

EXTS = (".webp", ".t.webp", ".jpg")


def _codes(c, path):
    return {c.get(f"/media/{path}{x}").status_code for x in EXTS}


def _queued(con):
    return {r[0].split(":", 1)[1] for r in con.execute("SELECT key FROM meta WHERE key LIKE 'cdnpurge:%'")}


def test_a_taken_down_photo_is_refused_until_its_undo(env, monkeypatch):
    c, con, _ = _app(env)
    fid = _post(c, BO, 1).json()["id"]
    path = _path(con, fid)
    assert _codes(c, path) == {200} and not _queued(con)
    rep = lambda who: c.post("/api/reports", headers=tma(who), json={"target": "photo", "id": fid, "reason": "rules"})  # noqa: E731
    rep(AL), rep(CY)
    assert _codes(c, path) == {200}
    rep(HEAD)                                                                          # three people: out for everyone
    assert _codes(c, path) == {404} and _queued(con) == {path}
    seen = next(i["data"] for i in c.get("/api/admin/inbox", headers=tma(ADMIN)).json()["items"] if i["kind"] == "report")["text"]
    shown = c.get(f"/{seen}")                                                          # the moderator still judges the picture
    assert shown.status_code == 200 and shown.headers["cache-control"] == "private, no-store"
    assert c.get(f"/media/{path}.webp?{seen.split('?')[1]}").status_code == 200        # the viewer's bigger copy, the same signature
    assert c.get(f"/media/{path}.webp?k={'0' * 32}").status_code == 404
    assert c.post(f"/api/admin/reports/photo/{fid}", headers=tma(ADMIN), json={"remove": True}).status_code == 204
    gone = c.get(f"/media/{path}.webp")
    assert gone.status_code == 404 and gone.headers["cache-control"] == "no-store"     # the CDN never keeps the refusal
    # the purge: every address of it, asked again until Cloudflare takes it
    asked, answers = [], [False, True]
    monkeypatch.setattr(media, "purge", lambda paths: asked.append(paths) or answers.pop(0))
    monkeypatch.setattr(chores, "_purge_at", 0.0)
    asyncio.run(chores.purge_cdn(con))
    asyncio.run(chores.purge_cdn(con))                                                 # refused a moment ago: not at once
    assert asked == [[path]] and _queued(con) == {path}
    monkeypatch.setattr(chores, "_purge_at", 0.0)
    asyncio.run(chores.purge_cdn(con))
    assert len(asked) == 2 and not _queued(con)
    assert c.post(f"/api/admin/taken-down/photo/{fid}/restore", headers=tma(ADMIN)).status_code == 204
    assert _codes(c, path) == {200}


def test_one_address_per_file(env):
    """What the CDN would keep apart is refused or never kept: a purge by the plain address leaves no copy."""
    c, con, _ = _app(env)
    path = _path(con, _post(c, BO, 1).json()["id"])
    assert "immutable" in c.get(f"/media/{path}.webp").headers["cache-control"]
    assert c.get(f"/media/{path}.webp?x=1").headers["cache-control"] == "private, no-store"
    assert c.get(f"/media/{path}.webp", headers={"Origin": "https://x.test"}).headers["cache-control"] == "private, no-store"
    a, b = path.split("/")
    for odd in (f"{a}//{b}", f"{a}/%{ord(b[0]):02x}{b[1:]}"):
        assert c.get(f"/media/{odd}.webp").status_code == 404, odd


def test_an_uploads_address_says_nothing_of_its_bytes(env):
    c, con, _ = _app(env)
    path = _path(con, _post(c, BO, 1).json()["id"])
    plain = hashlib.sha256(_jpeg(1)).hexdigest()
    assert plain not in path and c.get(f"/media/{plain[:2]}/{plain}.webp").status_code == 404


def test_a_hidden_event_shows_its_pictures_to_its_team_alone(env):
    c, con, oid = _app(env)
    pic = c.post("/api/photos", headers=tma(HEAD), content=_jpeg(3)).json()
    ev = c.post(f"/api/orgs/{oid}/events", headers=tma(HEAD), json={"seats": None, "title": "Party", "place": "305", "startsAt": logic.now() + 86400,
                                                                 "emoji": "laptop_3d", "color": "#3B6BFF", "coverId": pic["id"]}).json()
    assert c.post(f"/api/events/{ev['id']}/publish", headers=tma(HEAD)).status_code == 200
    con.execute("INSERT INTO event_docs (event_id, title, pages, created_at) VALUES (?, NULL, ?, 0)", (ev["id"], json.dumps([{"path": "doc/ab/x", "w": 1, "h": 1, "color": "#000"}])))
    con.execute("INSERT INTO videos (id, status, size, path, created_at) VALUES (5, 'ready', 1, 'vi/v', 0)")
    con.execute("UPDATE events SET video_id = 5 WHERE id = ?", (ev["id"],))
    for f in ("doc/ab/x.webp", "vi/v.mp4"):
        (c.media / f).parent.mkdir(parents=True, exist_ok=True)
        (c.media / f).write_bytes(b"x")
    plain = [pic["url"], "media/doc/ab/x.webp", "media/vi/v.mp4"]
    assert {c.get(f"/{u}").status_code for u in plain} == {200}
    con.execute("UPDATE events SET hidden_at = ? WHERE id = ?", (logic.now(), ev["id"]))  # a moderator's take-down
    assert {c.get(f"/{u}").status_code for u in plain} == {404}
    assert _queued(con) == {pic["url"][6:-5], "doc/ab/x", "vi/v"}
    team = c.get(f"/api/events/{ev['id']}", headers=tma(HEAD)).json()
    for u in (team["cover"]["url"], team["cover"]["thumb"], team["doc"]["pages"][0]["url"], team["video"]["url"]):
        assert "?k=" in u and (c.get(f"/{u}").status_code == 200 or "t.webp" in u), u
    con.execute("UPDATE events SET hidden_at = NULL WHERE id = ?", (ev["id"],))
    assert {c.get(f"/{u}").status_code for u in plain} == {200}


def test_the_same_picture_still_up_elsewhere_stays(env):
    c, con, oid = _app(env)
    pic = c.post("/api/photos", headers=tma(HEAD), content=_jpeg(3)).json()
    ids = [c.post(f"/api/orgs/{oid}/posts", headers=tma(HEAD), json={"title": t, "photoId": pic["id"]}).json()["id"] for t in ("First one", "Second one")]
    con.execute("UPDATE posts SET hidden_at = 5 WHERE id = ?", (ids[0],))
    assert c.get(f"/{pic['url']}").status_code == 200
    con.execute("UPDATE posts SET hidden_at = 5 WHERE id = ?", (ids[1],))
    assert c.get(f"/{pic['url']}").status_code == 404


def test_a_replaced_picture_leaves_with_the_next_round(env):
    c, con, oid = _app(env)
    a, b = (c.post("/api/photos", headers=tma(HEAD), content=_jpeg(n)).json() for n in (3, 4))
    pid = c.post(f"/api/orgs/{oid}/posts", headers=tma(HEAD), json={"title": "First one", "photoId": a["id"]}).json()["id"]
    assert c.patch(f"/api/posts/{pid}", headers=tma(HEAD), json={"photoId": b["id"]}).status_code == 200
    logic.drain_deleted_files(con)
    assert c.get(f"/{a['url']}").status_code == 404 and c.get(f"/{b['url']}").status_code == 200
    assert c.patch(f"/api/posts/{pid}", headers=tma(HEAD), json={"title": "Its photo stays"}).status_code == 200
    logic.drain_deleted_files(con)
    assert c.get(f"/{b['url']}").status_code == 200


def test_a_forum_post_taken_down_keeps_its_photos_for_its_author_and_the_moderators(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    mods(c, con)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Our team photos from today", "photos": [upload(c, 1)["id"]]}).json()
    tick(cfg, TG(), con)
    path = con.execute("SELECT path FROM fchan_photos").fetchone()[0]
    assert _codes(c, path) == {200}
    assert c.post(f"/api/forum-posts/{p['id']}/mod", headers=tma(4), json={"ok": False}).status_code == 204
    assert _codes(c, path) == {404} and _queued(con) == {path}
    removed = c.get("/api/forum-posts/mod", headers=tma(4)).json()["removed"][0]["photos"][0]
    assert c.get(f"/{removed['url']}").status_code == c.get(f"/{removed['thumb']}").status_code == 200
    assert c.post(f"/api/forum-posts/{p['id']}/restore", headers=tma(4)).status_code == 204
    assert _codes(c, path) == {200}


def test_a_telegram_comments_photo_goes_with_its_removal_and_from_who_blocked_its_author(env, monkeypatch):
    w = world(env, monkeypatch)
    login(w.c, 3, "moderator")
    w.con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 3")
    gate(w.cfg, w.tg, w.con, note(61, 2))
    key = "ab" + "0" * 62
    w.con.execute("INSERT INTO fchan_comment_photos (path, comment_id, width, height, created_at) VALUES (?, 61, 8, 8, 0)", (f"ab/{key}",))
    f = Path(w.cfg.db_path).resolve().parent / "media" / "forum-comments" / "ab" / f"{key}.webp"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x")
    see = lambda who: w.c.get(f"/api/forum-comment-photos/{key}", headers=tma(who)).status_code  # noqa: E731
    assert see(1) == 200
    ann, bob = (w.con.execute("SELECT id FROM users WHERE tg_id = ?", (t,)).fetchone()[0] for t in (1, 2))
    w.con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (ann, bob))
    assert see(1) == 404 and see(2) == 200
    w.con.execute("DELETE FROM blocks")
    w.con.execute("INSERT INTO tgc_comments (id, chat_id, msg_id, author_id, author_tg, body, created_at) VALUES (1, ?, 61, ?, 2, 'x', 0)", (w.cfg.tgc_chat, bob))
    assert see(1) == 200                                                               # reported, still up
    for state in ("deleting", "deleted", "restored"):
        w.con.execute("UPDATE tgc_comments SET status = ?", (state,))
        assert see(1) == see(2) == 404 and see(3) == 200, state


def test_a_hidden_clubs_pictures_go_with_it(env):
    c, con, oid = _app(env)
    pic, news = (c.post("/api/photos", headers=tma(HEAD), content=_jpeg(n)).json() for n in (3, 4))
    con.execute("""INSERT INTO events (org_id, status, title, place, starts_at, created_at, updated_at, cover_file_id)
        VALUES (?, 'published', 'Party', 'Hall', 1, 0, 0, ?)""", (oid, pic["id"]))
    c.post(f"/api/orgs/{oid}/posts", headers=tma(HEAD), json={"title": "First one", "photoId": news["id"]})
    urls = [pic["url"], news["url"]]
    assert {c.get(f"/{u}").status_code for u in urls} == {200}
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = ?", (oid,))
    assert {c.get(f"/{u}").status_code for u in urls} == {404} and _queued(con) == {u[6:-5] for u in urls}
    con.execute("UPDATE orgs SET status = 'active' WHERE id = ?", (oid,))
    assert {c.get(f"/{u}").status_code for u in urls} == {200}


def test_a_deletion_the_cdn_refused_is_asked_again(tmp_path, monkeypatch, env):
    con = db.connect(env[1].db_path)
    root = tmp_path / "media"
    (root / "ab").mkdir(parents=True)
    (root / "ab/abc.webp").write_bytes(b"x")
    monkeypatch.setattr(media, "PURGE", (root.resolve(), "https://app.test/media/", "z", "t"))
    asked, tried, answers = [], threading.Event(), [False, True]

    def purge(rels):
        asked.append(rels)
        tried.set()
        return answers.pop(0)
    monkeypatch.setattr(media, "_purge", purge)
    media.drop(root, ["ab/abc"])
    assert tried.wait(5)
    left = next((tmp_path / "purge").iterdir())
    os.utime(left, (0, 0))
    monkeypatch.setattr(chores, "_purge_at", 0.0)
    asyncio.run(chores.purge_cdn(con))
    assert asked == [["ab/abc.webp"]] * 2 and not left.exists()
