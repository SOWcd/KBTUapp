"""What the server's tests share: a signed Telegram user (tma), the app on a fresh database (env), a confirmed KBTU
student (login), the rules' clock (set_clock), an account deleted at once (delete_now), the rows most tests start from
(uid_of a Telegram user, it_club and new_club, ev_row an event), and a club, the forum and the check-in screen set up
for a test (_club_runs, _board_on, _paired, _csv). test_core.py re-exports all of it, so
`from test_core import env, login, tma` keeps working."""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import time
import types

from PIL import Image
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kbtu import auth, checkin, chores, config, db, logic, receipt, app as server
from kbtu.logic import ApiError


BOT = "123:" + "test" * 9


def delete_now(c, cfg, h: dict) -> None:
    """"Delete my account", and the week gone by: the bot's round deletes it."""
    assert c.post("/api/me/delete", headers=h).status_code == 200
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET delete_at = 0 WHERE delete_at IS NOT NULL")
    chores.purge(cfg, con)
    con.close()


def tma(uid: int, first: str = "Test") -> dict:
    return {"Authorization": "tma " + auth.sign_init_data({"id": uid, "first_name": first}, BOT)}


@pytest.fixture
def env(tmp_path, monkeypatch, _schema_db):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><html><head><title>app</title></head></html>")
    (dist / "assets" / "a.js").write_text("1")
    (dist / "sw.js").write_text("1")
    (dist / "map" / "u1").mkdir(parents=True)
    (dist / "emoji").mkdir()
    shutil.copy(Path(__file__).parents[2] / "web/public/emoji/party_popper_3d.webp", dist / "emoji")
    (dist / "map" / "u1" / "o.webp").write_bytes(b"RIFF")
    cfg = config.Config(bot_token=BOT, token_key=os.urandom(32), db_path=str(tmp_path / "t.db"), web_dist=str(dist), background=False, seed=False)

    monkeypatch.setattr(logic.clubs, "CLUB_MIN", 1)  # the registry's size bar stays out of the other tests (test_club_solo sets it)

    monkeypatch.setattr(logic.clubs, "CLUB_QUIET", 1 << 40)  # and its activity bar
    monkeypatch.setattr(logic.profiles, "FIRST_N", 0)  # "First 500" stays out of the other tests' outboxes (test_first_fifty turns it on)
    monkeypatch.setattr(receipt, "read", lambda im: None)  # no OCR: tests don't depend on Tesseract (test_receipt_reading fakes it)
    shutil.copy(_schema_db, cfg.db_path)
    DB[:] = [cfg.db_path]
    logic.forms._sent.clear()  # the public forms' per-address count lives in memory: a fresh one per test
    # Keep Starlette's event loop and worker threads for all requests in this test.
    with TestClient(server.create(cfg)) as client:
        yield client, cfg


DB: list[str] = []  # the env's database (login() writes students straight into it)


def set_clock(monkeypatch, fake) -> None:
    """The rules' clock (logic.core.now, which every logic module reads), and logic.now the tests read too."""
    monkeypatch.setattr(logic.core, "now", fake)
    monkeypatch.setattr(logic, "now", fake)


INTAKE = time.gmtime(time.time() + 5 * 3600).tm_year - (time.gmtime(time.time() + 5 * 3600).tm_mon < 9)  # this academic year's first-years entered then (Almaty)


def login(c, uid: int, name: str):
    """A confirmed KBTU student "<name>": student ID 24B<name>, <Name> Testov, year 2, SITE, a Monday Calculus class.
    Written into the database as the KBTU sign-in did (the portal-password one is gone since Oct 19)."""
    me = c.get("/api/me", headers=tma(uid, name.title())).json()
    con = db.connect(DB[0])
    with db.tx(con):
        con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, school, consent_version, consent_at,
                verified_at, synced_at) VALUES (?, ?, ?, 'Testov', 2, 'SITE', '1', ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET student_id = excluded.student_id, first_name = excluded.first_name, manual = 0""",
                    (me["id"], "24B" + name, name.title(), *[logic.now()] * 3))
        logic.save_schedule(con, me["id"], [types.SimpleNamespace(weekday=1, begins="09:00", ends="09:50", subject="Calculus",
                                                                  code="MATH101", kind="lecture", room="305", teacher=None)])
    con.close()
    r = c.get("/api/me", headers=tma(uid))
    assert r.status_code == 200, r.text
    return r.json()


def uid_of(con, tg: int) -> int:
    """The user id of Telegram user tg."""
    return con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]


def it_club(con, pres: int, *members: tuple[int, str], official: int = 0) -> None:
    """Club 1, "IT Club", with its President (a user id) and any (user id, role) members."""
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', ?, 0)",
                (official,))
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, ?, 0)", [(pres, "president"), *members])


def new_club(con, name: str, official: bool, pres: int, *members: tuple[int, str], short: str | None = None) -> int:
    """A club made the way the Admin sheet makes one, its President (a user id) and any (user id, role) set after."""
    oid = logic.create_org(con, None, name, short or name[:2].upper(), "crown_3d", official)
    for who, role in ((pres, "president"), *members):
        logic.set_role(con, None, who, oid, role, "test")
    return oid


def ev_row(con, id: int = 1, org: int = 1, *, start: int | None = None, ends: int | None = None, by: int | None = None, **cols) -> int:
    """An event row written straight in: "Hack" in 305 tomorrow, published, of club org (by: created_by); any other
    column by its name."""
    row = {"id": id, "org_id": org, "status": "published", "title": "Hack", "place": "305", "emoji": "laptop_3d", "color": "#3B6BFF",
           "starts_at": int(time.time()) + 86400 if start is None else start, "ends_at": ends, "created_by": by, "created_at": 0,
           "updated_at": 0, **cols}
    con.execute(f"INSERT INTO events ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return id


def api_code(fn, *args) -> str:
    """The ApiError code fn(*args) raises."""
    with pytest.raises(ApiError) as e:
        fn(*args)
    return e.value.code


def racing(monkeypatch, module, sneak) -> None:
    """Two taps at once: the other request's write (sneak) lands a moment before this one takes module's write lock."""
    real, done = module.tx, []

    @contextlib.contextmanager
    def tx(con, **k):
        if not done:
            done.append(1)
            sneak(con)
        with real(con, **k) as c:
            yield c
    monkeypatch.setattr(module, "tx", tx)


def _board_on(c, cfg) -> None:
    """The student forum's routes open (BOARD=1) for this app; the policy version stays the env's (sign-ins keep working)."""
    import dataclasses
    c.app.state.cfg = dataclasses.replace(cfg, board="all")
    c.app.state.policy = "1"  # the version login() writes: everyone here agreed to the policy in force


def _club_runs(c, con, uid: int, name: str, slug: str = "vol") -> int:
    """A club whose Head (uid) runs its events, so its check-in sessions too."""
    login(c, uid, name)
    oid = con.execute("INSERT INTO orgs (slug, kind, name, short, emoji, created_at) VALUES (?, 'club', ?, 'V', 'trophy_3d', 0)",
                      (slug, slug.title())).lastrowid
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'head', 0)",
                (oid, c.get("/api/me", headers=tma(uid)).json()["id"]))
    return oid


def _paired(c, uid: int, sid: int | None = None) -> dict:
    """A laptop's /show paired by the organizer uid: its header for what to show."""
    scr = c.post("/api/screen/pair").json()
    assert c.post("/api/screens/bind", headers=tma(uid), json={"code": scr["code"], "session": sid}).status_code == 200
    return {"X-Screen": scr["secret"]}


def _csv(c, uid: int, sid: int) -> str:
    return c.get(c.post(f"/api/screens/{sid}/csv", headers=tma(uid)).json()["url"]).text.lstrip("\ufeff")


def _club_event(con, pres_id, status="published", start=None):
    """IT Club (pres_id its President) and its event 1, "Hack" tomorrow unless start says when."""
    it_club(con, pres_id)
    ev_row(con, status=status, start=start, by=pres_id)


def _phone_event(c, con, slug, vis="public", frm=None):
    """A free public event running now, of a club whose Head is tg 9: (event, session, its QR)."""
    oid = _club_runs(c, con, 9, "dana", slug)
    t = int(time.time())
    eid = con.execute("""INSERT INTO events (org_id, title, description, starts_at, ends_at, status, visibility, leaders_from, created_by, created_at, updated_at)
        VALUES (?, 'Meet', '', ?, ?, 'published', ?, ?, (SELECT user_id FROM org_members WHERE org_id = ?), 0, 0)""", (oid, t - 60, t + 3600, vis, frm, oid)).lastrowid
    sid = c.post(f"/api/events/{eid}/screen", headers=tma(9)).json()["session"]
    c.post(f"/api/screens/{sid}/start", headers=tma(9))
    return eid, sid, c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()["param"]


def _scan(c, tg, p):
    """A student's phone scans the big screen's QR p."""
    return c.post("/api/checkin", headers=tma(tg), json={"p": p})


def _signed(cfg, sid, slot):
    """The big screen's QR for session sid's time slot, signed as the server does."""
    return f"ci_{sid}_{slot}_{checkin._sig(cfg.token_key, f'ci.{sid}.{slot}.in')}"


def _paid(c, cfg, seats=1, start_in=3600, length=None):
    """An official club (tg 20 its president), a published paid event; students tg 10, 11 signed in."""
    for uid, name in ((20, "pres"), (10, "ali"), (11, "bob")):
        login(c, uid, name)
    con = db.connect(cfg.db_path)
    it_club(con, uid_of(con, 20), official=1)
    start = logic.core.now() + start_in
    body = {"title": "Gala", "place": "Hall", "startsAt": start, "emoji": "laptop_3d", "color": "#3B6BFF", "seats": seats,
            "price": 2000, "payToName": "Arman A.", "payPhone": "87071234567", **({"endsAt": start + length} if length else {})}
    ev = c.post("/api/orgs/1/events", headers=tma(20), json=body).json()
    assert c.post(f"/api/events/{ev['id']}/publish", headers=tma(20)).json()["status"] == "published"
    return con, ev["id"]


def _shot(shade: int = 240, color: tuple[int, int, int] | None = None) -> bytes:
    """A receipt's screenshot: a 600x1200 PNG of one grey shade (or colour); another shade, other bytes."""
    b = io.BytesIO()
    Image.new("RGB", (600, 1200), color or (shade, shade, shade)).save(b, "PNG")
    return b.getvalue()


def _status(c, eid, uid):
    """tg uid's place on event eid: going, hold, waitlist..."""
    return c.get(f"/api/events/{eid}", headers=tma(uid)).json()["my"]["status"]
