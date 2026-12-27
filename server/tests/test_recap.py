"""The semester recap: my own facts alone, campus counts over a crowd alone, off by default; its picture's short public life."""
from __future__ import annotations

import io
import os
import time
from pathlib import Path

import pytest
from PIL import Image

from kbtu import admin, logic
from kbtu.logic import core, recap
from helpers import env, ev_row, it_club, login, tma  # noqa: F401  (env: the fixture)


@pytest.fixture
def switch(env, monkeypatch):
    monkeypatch.setattr(admin.config, "load", lambda: env[1])
    return lambda to: admin.main(["recap", to])


def jpeg(size=recap.SIZE, **save) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "navy").save(out, "JPEG", **save)
    return out.getvalue()


def test_the_switch(env, con, switch):
    c, _ = env
    login(c, 70, "stu")
    ada = login(c, 71, "ada")["id"]
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (ada,))
    seen = lambda tg: (c.get("/api/recap", headers=tma(tg)).status_code, "recap" in c.get("/api/me", headers=tma(tg)).json())  # noqa: E731
    share = lambda: c.post("/api/share", headers=tma(70), json={"kind": "recap", "link": True})  # noqa: E731
    assert seen(70) == seen(71) == (404, False)
    assert c.post("/api/recap/picture", headers=tma(70), content=jpeg()).status_code == share().status_code == 404
    switch("staff")
    assert seen(70) == (404, False) and seen(71) == (200, True)
    switch("on")
    assert seen(70) == seen(71) == (200, True)
    assert share().json()["link"].endswith("?startapp=recap")
    assert c.get("/api/recap").status_code == 403  # nobody's: there is no address for someone else's
    held = c.post("/api/share", headers=tma(70), json={"kind": "recap", "handoff": True}).json()["open"].split("start=sh_")[1]
    assert logic.share_card(con, 70, held)
    con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (core.now() + 7 * 86400, ada))
    assert seen(71) == (404, False)  # asked to be deleted: no new picture, so none outlives the account
    con.execute("UPDATE users SET delete_at = NULL WHERE id = ?", (ada,))
    switch("off")
    assert seen(70) == seen(71) == (404, False)
    assert logic.share_card(con, 70, held) is None  # a card made before it went off


def test_my_own_facts(env, con, switch):
    c, _ = env
    switch("on")
    a, b = login(c, 70, "stu")["id"], login(c, 71, "two")["id"]
    it_club(con, b, (a, "member"))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, status, created_at) VALUES (2, 'old', 'club', 'Old', 'O', 'x', 'archived', 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'member', 0)", (a,))
    for eid, came in ((1, 5), (2, None)):  # went to one, only signed up for the other
        ev_row(con, eid)
        con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at, checked_in_at)
            VALUES (?, ?, 'going', ?, 0, 0, ?)""", (eid, a, f"t{eid}", came))
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 0)", (min(a, b), max(a, b)))
    con.executemany("INSERT INTO chess_players (user_id, consent, joined_at) VALUES (?, 'x', 0)", [(a,), (b,)])
    for white, black, result in ((a, b, "w"), (b, a, "w"), (b, a, "b"), (a, b, "draw"), (a, b, "aborted"), (a, b, None)):
        con.execute("""INSERT INTO chess_games (white_id, black_id, ranked, fen, white_ms, black_ms, deadline, result, started_at, white_rating, black_rating)
            VALUES (?, ?, 0, '', 0, 0, 0, ?, 0, 0, 0)""", (white, black, result))
    for anon, status, msg in ((0, "live", 1), (1, "live", 2), (0, "hidden", 3), (0, "live", None)):
        con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at) VALUES (?, 'words', ?, ?, ?, 0)", (a, anon, status, msg))
    today = core.day_of(core.now())
    con.executemany("INSERT OR IGNORE INTO visits (day, user_id) VALUES (?, ?)", [(d, a) for d in (today, today - 29, today - 30)])
    no = con.execute("SELECT card_no FROM users WHERE id = ?", (a,)).fetchone()[0]
    r = c.get("/api/recap", headers=tma(70))
    assert r.headers["cache-control"] == "private, no-store"
    want = {"clubs": 1, "events": 1, "friends": 1, "days": 2, "chess": 4, "chessWins": 2, "posts": 1}
    assert r.json() == {"mine": want | ({"no": no} if no else {}), "campus": {}}  # two people are no crowd
    assert not any(k in ("events", "posts") for k in c.get("/api/recap", headers=tma(71)).json()["mine"])  # no zeros
    guest = c.get("/api/recap", headers=tma(99))
    assert guest.status_code == 200 and guest.json()["mine"] == {}
    assert c.post("/api/recap/picture", headers=tma(99), content=jpeg()).status_code == 401


def test_a_campus_count_needs_a_crowd(env, con, switch, monkeypatch):
    c, _ = env
    a, b, d = (login(c, 70 + i, n)["id"] for i, n in enumerate(("ann", "bob", "dan")))
    it_club(con, a, (b, "member"))
    ev_row(con)
    ev_row(con, 2, visibility="members")
    for eid, uid in ((1, a), (1, b), (1, d), (2, a)):
        con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at, checked_in_at)
            VALUES (?, ?, 'going', ?, 0, 0, 5)""", (eid, uid, f"{eid}-{uid}"))
    con.execute("UPDATE students SET manual = 1 WHERE user_id = ?", (login(c, 73, "typed")["id"],))  # not confirmed: nobody's student
    con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, topic, created_at) VALUES (?, 'question', 0, 'live', 1, 'team', 0)", (a,))
    monkeypatch.setattr(recap, "CROWD", 1)
    assert "posts" not in recap.campus(con, True)  # the app's own daily question is no student's post
    recap._COUNTED.clear()
    monkeypatch.setattr(recap, "CROWD", 3)
    got = recap.campus(con, True)
    assert (got["students"], got["events"], got["checkins"]) == (3, 1, 3)
    assert "memberships" not in got  # two people behind it
    con.execute("DELETE FROM registrations")
    assert recap.campus(con, True) == got  # counted once in five minutes, not at every opening


def test_the_picture_for_a_story(env, con, switch, monkeypatch):
    c, cfg = env
    switch("on")
    uid = login(c, 70, "stu")["id"]
    root = Path(cfg.db_path).parent / "recap"
    send = lambda data: c.post("/api/recap/picture", headers=tma(70), content=data)  # noqa: E731
    assert send(jpeg()).status_code == 403  # the policy in force first
    con.execute("UPDATE users SET policy_version = ? WHERE id = ?", (logic.account.CONSENT, uid))
    assert send(b"not a picture").status_code == send(jpeg((1080, 1080))).status_code == 400
    noise = io.BytesIO()
    Image.effect_noise(recap.SIZE, 100).save(noise, "JPEG", quality=95)
    with pytest.raises(recap.media.BadImage):  # far heavier than a recap ever is
        recap.keep_picture(noise.getvalue(), root)
    r = send(jpeg(comment=b"24B031234"))
    assert r.status_code == 200, r.text
    path = r.json()["url"].removeprefix(f"https://{cfg.domain}")
    got = c.get(path)  # Telegram fetches it with no session
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg" and got.headers["cache-control"] == "no-store"
    assert Image.open(io.BytesIO(got.content)).size == recap.SIZE and b"24B031234" not in got.content
    assert c.get("/recap/" + "A" * 32 + ".jpg").status_code == c.get("/recap/t.db.jpg").status_code == 404
    (kept,) = root.glob("*")
    assert kept.stem == path[len("/recap/"):-4] and len(kept.stem) == 32
    monkeypatch.setattr(recap, "FULL", 1)
    assert send(jpeg()).status_code == 503  # everyone's room is taken: the disk never fills
    switch("off")
    assert c.get(path).status_code == 404  # off is off, for a picture already out too
    switch("on")
    assert c.get(path).status_code == 200
    recap.sweep(root)
    assert kept.exists()
    os.utime(kept, (time.time() - recap.KEEP - 1,) * 2)
    assert c.get(path).status_code == 404  # its time is up, swept yet or not
    recap.sweep(root)
    assert not kept.exists()
