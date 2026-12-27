"""Clubs: join requests, the admin's club list, the registry and new clubs, a club's profile and names. Its team is in
test_club_team.py, its news and short links in test_club_news.py."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kbtu import auth, db, logic, outbox, app as server, texts
from helpers import api_code, BOT, env, it_club, login, tma  # noqa: F401  (env: the fixture)


def test_join_requests(env, con):
    c, cfg = env
    pres, ali = login(c, 20, "pres"), login(c, 21, "ali")
    it_club(con, pres["id"])
    P, A = tma(20, "Pres"), tma(21, "Ali")
    pings = lambda: con.execute("SELECT COUNT(*) FROM bot_outbox WHERE user_id = ? AND kind = 'join_request'", (pres["id"],)).fetchone()[0]

    assert c.get("/api/orgs/1", headers=A).json()["recruiting"] is True          # open unless the club closes it
    assert c.post("/api/orgs/1/join-requests", headers=tma(22, "Guest")).status_code == 401
    assert c.post("/api/orgs/1/join-requests", headers=A).json()["myRequest"] == "pending"
    assert c.post("/api/orgs/1/join-requests", headers=A).json()["myRequest"] == "pending" and pings() == 1  # twice = once
    assert c.get("/api/orgs/1/join-requests", headers=A).status_code == 403      # the inbox is Vice+
    inbox = c.get("/api/orgs/1/join-requests", headers=P).json()
    assert [(r["fullName"], r["course"]) for r in inbox] == [("Testov Ali", 2)]
    ping = con.execute("SELECT b.*, 'en' AS lang FROM bot_outbox b WHERE kind = 'join_request'").fetchone()
    assert outbox._render(con, ping)[2] == "jr_1"

    # withdrawn: the club's ping goes nowhere; asking again the same day doesn't ping twice
    assert c.delete("/api/orgs/1/join-requests/mine", headers=A).json()["myRequest"] is None
    assert outbox._render(con, ping) is None
    c.post("/api/orgs/1/join-requests", headers=A)
    assert pings() == 1

    # declined: the bot tells, and no new application for 30 days
    first = c.get("/api/orgs/1/join-requests", headers=P).json()[0]["id"]
    assert c.post(f"/api/join-requests/{first}/reject", headers=P).status_code == 204
    assert c.post(f"/api/join-requests/{first}/accept", headers=P).status_code == 409   # already answered
    assert c.get("/api/orgs/1", headers=A).json()["myRequest"] == "rejected"
    assert c.post("/api/orgs/1/join-requests", headers=A).status_code == 429
    con.execute("UPDATE join_requests SET decided_at = decided_at - 31 * 86400")

    # closed: nobody can apply
    assert c.patch("/api/orgs/1", headers=A, json={"recruiting": False}).status_code == 403
    assert c.patch("/api/orgs/1", headers=P, json={"recruiting": False}).json()["recruiting"] is False
    assert c.post("/api/orgs/1/join-requests", headers=A).json()["error"] == "closed"
    c.patch("/api/orgs/1", headers=P, json={"recruiting": True})

    # accepted: a member at once, the bot tells
    c.post("/api/orgs/1/join-requests", headers=A)
    second = c.get("/api/orgs/1/join-requests", headers=P).json()[0]["id"]
    assert c.post(f"/api/join-requests/{second}/accept", headers=P).status_code == 204
    assert [(m["org"]["id"], m["role"]) for m in c.get("/api/me", headers=A).json()["memberships"]] == [(1, "member")]
    assert c.post("/api/orgs/1/join-requests", headers=A).json()["error"] == "conflict"
    told = con.execute("SELECT b.*, 'ru' AS lang FROM bot_outbox b WHERE kind = 'join_decided' ORDER BY id").fetchall()
    assert [r["ref"] for r in told] == [f"jr:{first}:no", f"jr:{second}:yes"]
    assert [outbox._render(con, r)[1:] for r in told] == [(None, "clubs"), (texts.bot_message("ru", "join_yes", org="")[1], "cl_1")]


def test_admin_clubs(env):
    """The pilot's admin panel: the admin creates a club and gives it a president by @username or Telegram ID;
    a new president moves the old one to vice; nobody else can do any of it."""
    import dataclasses
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({20}))))
    who = lambda uid, first, username: {"Authorization": "tma " + auth.sign_init_data({"id": uid, "first_name": first, "username": username}, BOT)}
    A, P = who(20, "Owner", "owner"), who(21, "Pres", "pres_kbtu")
    c.get("/api/me", headers=A)
    login(c, 21, "pres")
    assert c.get("/api/admin/orgs", headers=P).status_code == 403
    assert c.post("/api/admin/orgs", headers=P, json={"name": "Chess", "short": "C", "emoji": "trophy_3d"}).status_code == 403
    assert c.post("/api/admin/orgs", headers=A, json={"name": "X", "short": "X", "emoji": "trophy_3d"}).status_code == 400

    club = c.post("/api/admin/orgs", headers=A, json={"name": "Chess Club", "short": "ch", "emoji": "trophy_3d", "official": True}).json()
    assert (club["short"], club["official"], club["slug"], club["team"], club["members"]) == ("CH", True, "chess", [], 0)
    put = lambda body: c.put(f"/api/admin/orgs/{club['id']}/role", headers=A, json=body)
    assert put({"who": "@nobody", "role": "president"}).json()["message"] == "who"   # never opened the app
    assert put({"who": "@pres_kbtu", "role": "boss"}).status_code == 400
    team = put({"who": "@PRES_kbtu", "role": "president"}).json()["team"]
    assert [(m["username"], m["role"], m["student"]) for m in team] == [("pres_kbtu", "president", True)]
    assert [(m["org"]["id"], m["role"]) for m in c.get("/api/me", headers=P).json()["memberships"]] == [(club["id"], "president")]

    c.get("/api/me", headers=who(22, "Next", "next_one"))                              # a guest so far
    team = put({"who": "22", "role": "president"}).json()["team"]                      # by Telegram ID
    assert [(m["username"], m["role"], m["student"]) for m in team] == [("next_one", "president", False), ("pres_kbtu", "vice", True)]
    assert put({"who": "@pres_kbtu", "role": "none"}).json()["members"] == 1
    # every step was written down by itself (org_history's triggers): President, then Vice, then out; a role held under
    # a day doesn't show, so the test moves the clock back two days
    con = db.connect(cfg.db_path)
    pid = c.get("/api/me", headers=P).json()["id"]
    assert [tuple(r) for r in con.execute("SELECT role, until IS NULL FROM org_history WHERE user_id = ? ORDER BY id", (pid,))] == [("president", 0), ("vice", 0)]
    con.execute("UPDATE org_history SET since = since - 2 * 86400 WHERE user_id = ?", (pid,))
    past = c.get(f"/api/users/{pid}", headers=P).json()["past"]
    assert [(x["org"]["id"], x["role"]) for x in past] == [(club["id"], None), (club["id"], None)]  # the role: to the club's team only
    assert [o["id"] for o in c.get("/api/admin/orgs", headers=A).json()] == [club["id"]]
    # a row of the team acts by the app's user id: the @username it showed may be someone else's by now. Only on
    # someone in this club (the one removed above is nobody's row), and written down like any role change
    nid = team[0]["id"]
    con.execute("UPDATE users SET tg_username = 'next_one' WHERE id = ?", (pid,))
    con.execute("UPDATE users SET tg_username = 'renamed' WHERE id = ?", (nid,))
    team = put({"userId": nid, "role": "head"}).json()["team"]
    assert [(m["id"], m["username"], m["role"]) for m in team] == [(nid, "renamed", "head")]
    assert put({"userId": pid, "role": "head"}).json()["message"] == "who" and put({"userId": True, "role": "head"}).status_code == 404
    assert put({"userId": str(nid), "role": "head"}).status_code == 404 and put({"userId": nid, "role": "boss"}).status_code == 400
    assert json.loads(con.execute("SELECT data FROM audit_log WHERE action = 'role_change' AND target = ? ORDER BY id DESC", (f"user:{nid}",)).fetchone()[0])["role"] == "head"
    assert put({"userId": nid, "role": "president"}).json()["team"][0]["role"] == "president"
    # hide, never delete: gone for everyone but the admin's list, and back with one more tap
    hide = lambda on, h=A: c.put(f"/api/admin/orgs/{club['id']}/hidden", headers=h, json={"hidden": on})
    assert hide(True, P).status_code == 403
    assert hide(True).json()["hidden"] is True
    assert c.get(f"/api/orgs/{club['id']}", headers=P).status_code == 404 and c.get(f"/api/orgs/{club['id']}", headers=A).status_code == 200
    assert club["id"] not in [o["id"] for o in c.get("/api/orgs", headers=P).json()]
    assert hide(False).json()["hidden"] is False and c.get(f"/api/orgs/{club['id']}", headers=P).status_code == 200
    # schools come from KBTU's site (seed_schools), never made by hand; their President by the same link
    for kind in ("office", "school"):
        assert c.post("/api/admin/orgs", headers=A, json={"name": "School of IT", "short": "IT", "emoji": "laptop_3d", "kind": kind}).status_code == 400
    con = db.connect(cfg.db_path)
    logic.seed_schools(con, Path(cfg.db_path).parent / "media")
    school = con.execute("SELECT id, official FROM orgs WHERE slug = 'site'").fetchone()
    boss = logic.Viewer(c.get("/api/me", headers=A).json()["id"], "admin", True)
    assert school["official"] and logic.president_link(con, boss, school["id"])["token"]


def test_admin_row_role_is_one_transaction(env, monkeypatch):
    """A team row's action (userId) checks the membership and changes the role under one write lock: a removal from
    another connection can't land between the two and be undone by the role's upsert."""
    import dataclasses
    import sqlite3
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({20}))))
    who = lambda uid, first, username: {"Authorization": "tma " + auth.sign_init_data({"id": uid, "first_name": first, "username": username}, BOT)}
    A = who(20, "Owner", "owner")
    c.get("/api/me", headers=A)
    mid = c.get("/api/me", headers=who(22, "Next", "next_one")).json()["id"]
    club = c.post("/api/admin/orgs", headers=A, json={"name": "Chess Club", "short": "ch", "emoji": "trophy_3d"}).json()
    put = lambda body: c.put(f"/api/admin/orgs/{club['id']}/role", headers=A, json=body)
    assert put({"who": "22", "role": "vice"}).status_code == 200
    other = db.connect(cfg.db_path)
    other.execute("PRAGMA busy_timeout = 0")
    seen = []
    real = logic.oversight.set_role

    def racing(con, *a, **k):  # the moment between the membership check and the change: another connection tries to remove
        seen.append(con.in_transaction)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("DELETE FROM org_members WHERE org_id = ? AND user_id = ?", (club["id"], mid))
        return real(con, *a, **k)
    monkeypatch.setattr(logic.oversight, "set_role", racing)
    assert put({"userId": mid, "role": "head"}).json()["team"][0]["role"] == "head" and seen == [True]
    # once it is done the removal goes through, and the row's next action finds nobody to act on
    other.execute("DELETE FROM org_members WHERE org_id = ? AND user_id = ?", (club["id"], mid))
    assert put({"userId": mid, "role": "head"}).json()["message"] == "who" and len(seen) == 1
    assert c.get("/api/admin/orgs", headers=A).json()[0]["members"] == 0


def test_members_csv(env, con):
    """The roster file (Nov 5): the club's Vice+ only; only what the team sees (no student ID, email, phone);
    highest role first; every export in the audit log."""
    import codecs
    c, cfg = env
    pres, ali = login(c, 20, "pres"), login(c, 21, "ali")
    it_club(con, pres["id"], (ali["id"], "member"))
    con.execute("UPDATE students SET email = 'a@kbtu.kz', phone = '+77001234567' WHERE user_id = ?", (ali["id"],))
    assert c.post("/api/orgs/1/members/export", headers=tma(21, "Ali")).status_code == 403   # a plain member
    o, people = logic.members_export(con, logic.Viewer(pres["id"], "user", True), 1)
    name, data, caption = texts.members_csv("en", o["name"], people)
    assert name == "members.csv" and data.startswith(codecs.BOM_UTF8) and caption.startswith("Club members: IT Club")
    head, top, row = (r.split(";") for r in data.decode("utf-8-sig").splitlines())
    role = head.index("Role")
    assert "Middle name" not in head and "Department" not in head and "Position" not in head  # none, or empty: no column
    assert top[role] == "President" and row[role] == "Member" and row[head.index("First name (Latin)")] == "Ali*" and "generated automatically" in caption
    assert texts.latin("\u0414\u0430\u0443\u043b\u0435\u0442\u04b1\u043b\u044b") == "Dauletuly"
    assert "24Bali" not in data.decode("utf-8-sig") and "kbtu.kz" not in data.decode("utf-8-sig") and "7700" not in data.decode("utf-8-sig")
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'members_export'").fetchone()[0] == 1


def test_guard_join(env, con):
    """A chat that made our bot its guard: a student in, a banned person out, a stranger gets the app; the app's link
    is signed and only its own person can use it (Bot API 10.1 join request queries)."""
    from kbtu import bot, bot_ears
    c, cfg = env
    ann = login(c, 20, "ann")
    assert logic.guard_join(con, -100, 20) == "queue"                      # a chat the app doesn't know: its admins decide
    con.execute("INSERT INTO chats (title, kind, url, tg_chat_id, status, created_at) VALUES ('G', 'group', 'https://t.me/g', -100, 'org', 0)")
    assert logic.guard_join(con, -100, 20) == "approve"
    assert logic.guard_join(con, -100, 999) == "app"                       # never signed in
    con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (ann["id"],))
    assert logic.guard_join(con, -100, 20) == "decline"
    real, logic.evchats.chat_join = logic.evchats.chat_join, lambda *a: True  # an event's chat with a ticket: a ban still wins
    try:
        assert logic.guard_join(con, -100, 20) == "decline"
    finally:
        logic.evchats.chat_join = real
    con.execute("UPDATE users SET banned_at = NULL WHERE id = ?", (ann["id"],))
    calls = []  # a plain join request (no guard query) in that linked chat: a student approved, a stranger left alone

    class Http:
        async def post(self, url, json):
            calls.append((url.rsplit("/", 1)[1], json["user_id"]))
    asyncio.run(bot_ears._join(cfg, Http(), con, {"chat": {"id": -100}, "from": {"id": 20}}))
    asyncio.run(bot_ears._join(cfg, Http(), con, {"chat": {"id": -100}, "from": {"id": 999}}))
    asyncio.run(bot_ears._join(cfg, Http(), con, {"chat": {"id": -200}, "from": {"id": 20}}))   # a chat the app doesn't know
    assert calls == [("approveChatJoinRequest", 20)]
    key = bot.guard_key(cfg)
    t = logic.guard_token(key, -100, 20, "q:1")
    assert logic.guard_read(key, t) == (-100, 20, "q:1")
    assert c.post("/api/guard", headers=tma(20, "Ann"), json={"t": t[:-1] + ("1" if t[-1] == "0" else "0")}).status_code == 403   # forged
    login(c, 21, "bob")
    assert c.post("/api/guard", headers=tma(21, "Bob"), json={"t": t}).status_code == 403             # someone else's
    con.close()


def test_registry(env, con, monkeypatch):
    """DMP's registry: DMP Head+ only; every club with its numbers and President; rosters with full names and
    IDs, contacts only of Presidents and Vices; search finds club members only; the CSV goes to their chat."""
    import httpx
    c, cfg = env
    dmp, pres, ali, zhan = login(c, 80, "dmp"), login(c, 81, "pres"), login(c, 82, "ali"), login(c, 83, "zhan")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, can_oversee, created_at) VALUES (9, 'dmp', 'office', 'DMP', 'D', 'trophy_3d', 1, 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)", [(9, dmp["id"], "head"), (1, pres["id"], "president"), (1, ali["id"], "member")])
    con.execute("UPDATE users SET tg_username = 'pres_tg' WHERE id = ?", (pres["id"],))
    con.execute("UPDATE users SET tg_username = 'ali_tg' WHERE id = ?", (ali["id"],))
    D, A = tma(80, "Dmp"), tma(82, "Ali")
    assert c.get("/api/registry/orgs", headers=A).status_code == 403
    clubs = c.get("/api/registry/orgs", headers=D).json()
    it = next(x for x in clubs if x["org"]["id"] == 1)
    assert it["members"] == 2 and it["president"]["fullName"] == "Testov Pres" and it["president"]["username"] == "pres_tg"
    assert all(x["org"]["id"] != 9 for x in clubs)                                                       # offices aren't clubs
    assert c.get("/api/registry/orgs", headers=D, params={"back": 3}).status_code == 200 and c.get("/api/registry/orgs", headers=D, params={"back": 13}).status_code == 400
    roster = c.get("/api/registry/orgs/1/members", headers=D).json()
    assert [(x["role"], x["studentId"]) for x in roster] == [("president", "24Bpres"), ("member", "24Bali")]
    assert roster[1]["username"] is None and roster[1]["quiet"] is True                                # a member: no contacts
    assert [x["person"]["id"] for x in c.get("/api/registry/search", headers=D, params={"q": "24Bal"}).json()] == [ali["id"]]
    assert c.get("/api/registry/search", headers=D, params={"q": "Zhan"}).json() == []                 # in no club
    looks = [(r[0], r[1]) for r in con.execute("SELECT actor_id, action FROM audit_log WHERE action LIKE 'registry_%' ORDER BY id")]
    assert looks == [(dmp["id"], "registry_roster"), (dmp["id"], "registry_search"), (dmp["id"], "registry_search")]  # every look at personal data
    assert [json.loads(r[0]) for r in con.execute("SELECT data FROM audit_log WHERE action = 'registry_search' ORDER BY id")] == [{"found": 1}, {"found": 0}]
    sent = []
    real = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(
        lambda r: (sent.append(r.content), httpx.Response(200, json={"ok": True}))[1])))
    assert c.post("/api/registry/export", headers=D).status_code == 204
    assert b"Testov" in sent[0] and b"pres_tg" in sent[0] and b"ali_tg" not in sent[0]
    assert [r[0] for r in con.execute("SELECT actor_id FROM audit_log WHERE action = 'registry_export'")] == [dmp["id"]]  # every export
    # DMP gives the ✓ (and can take it back): the President hears it once; not for offices; never for a plain member
    assert c.post("/api/registry/orgs/1/official", headers=A, json={"on": True}).status_code == 403
    assert c.post("/api/registry/orgs/9/official", headers=D, json={"on": True}).status_code == 404
    assert c.post("/api/registry/orgs/1/official", headers=D, json={"on": "yes"}).status_code == 400
    assert c.post("/api/registry/orgs/1/official", headers=D, json={"on": True}).json()["official"] is True
    c.post("/api/registry/orgs/1/official", headers=D, json={"on": False}); c.post("/api/registry/orgs/1/official", headers=D, json={"on": True})
    told = con.execute("SELECT b.*, 'en' AS lang FROM bot_outbox b WHERE kind = 'club_official'").fetchall()
    assert [t["user_id"] for t in told] == [pres["id"]] and outbox._render(con, told[0])[2] == "cl_1"
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'official'").fetchone()[0] == 3
    # (after the export: a request refreshes the person's Telegram fields from initData)
    team = {x["person"]["id"]: x["quiet"] for x in c.get("/api/orgs/1/members", headers=tma(81, "Pres")).json()}
    assert team[ali["id"]] is True and not any(x["quiet"] for x in c.get("/api/orgs/1/members", headers=A).json())  # Vice+ only


def test_club_applications(env, monkeypatch):
    """Starting a club: one pending application per person, the admins hear about it; yes = the club exists with
    the applicant as President; no = a reason, and a new application only in 30 days."""
    import dataclasses
    c, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({60}))))
    login(c, 60, "boss"); ali = login(c, 61, "ali"); zhan = login(c, 62, "zhan")
    B, A, Z = tma(60, "Boss"), tma(61, "Ali"), tma(62, "Zhan")
    # A4: a name, a description, up to 6 social links
    links = ["https://instagram.com/chess.kbtu", "https://tiktok.com/@chesskbtu"]
    good = {"name": "Chess Club", "short": "CH", "description": "We play chess every week.", "emoji": "trophy_3d", "cover": 2, "links": links}
    assert c.post("/api/club-applications", headers=A, json={**good, "links": ["javascript:alert(1)"]}).status_code == 400
    assert c.post("/api/club-applications", headers=A, json={**good, "links": ["https://tiktok.com/@x"] * 7}).status_code == 400
    assert c.post("/api/club-applications", headers=A, json={**good, "links": "https://tiktok.com/@x"}).status_code == 400
    assert c.post("/api/club-applications", headers=A, json={**good, "links": ["https://tiktok.com/@x"] * 2}).status_code == 400  # keyed in the app
    app = c.post("/api/club-applications", headers=A, json=good).json()
    assert app["links"] == links and app["why"] is None
    assert app["status"] == "pending" and c.post("/api/club-applications", headers=A, json=good).json()["message"] == "pending"
    con = db.connect(cfg.db_path)
    ping = con.execute("SELECT b.*, 'ru' AS lang FROM bot_outbox b WHERE kind = 'club_application'").fetchall()
    assert len(ping) == 1 and outbox._render(con, ping[0])[2] == "capps"                               # the admin hears
    assert c.get("/api/me", headers=B).json()["counters"]["inbox"] == 1
    assert c.get("/api/admin/inbox", headers=A).status_code == 403
    # all or nothing: a failure after the club is made leaves no club without its President, and the application waits
    real = logic.set_role
    monkeypatch.setattr(logic.oversight, "set_role", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        c.post(f"/api/admin/club-applications/{app['id']}", headers=B, json={"approve": True})
    monkeypatch.setattr(logic.oversight, "set_role", real)
    assert not con.execute("SELECT 1 FROM orgs WHERE name = 'Chess Club'").fetchone()
    assert c.get("/api/club-applications/mine", headers=A).json()["application"]["status"] == "pending"
    done = c.post(f"/api/admin/club-applications/{app['id']}", headers=B, json={"approve": True}).json()
    assert done["status"] == "approved" and done["applicant"]["fullName"] == "Testov Ali"
    me = c.get("/api/me", headers=A).json()
    assert [(m["org"]["name"], m["role"]) for m in me["memberships"]] == [("Chess", "president")]
    assert c.get(f"/api/orgs/{done['orgId']}", headers=A).json()["links"] == links           # the club got them all
    told = con.execute("SELECT b.*, 'ru' AS lang FROM bot_outbox b WHERE kind = 'club_application_decided'").fetchone()
    assert outbox._render(con, told)[2] == f"cl_{done['orgId']}"
    go = {**good, "name": "Go Club", "links": ["https://tiktok.com/@go"], "why": "Weekly games"}
    z = c.post("/api/club-applications", headers=Z, json=go).json()
    assert (z["links"], z["why"]) == (go["links"], go["why"])
    assert c.post(f"/api/admin/club-applications/{z['id']}", headers=B, json={"approve": False}).status_code == 400  # a reason
    assert c.post(f"/api/admin/club-applications/{z['id']}", headers=B, json={"approve": False, "reason": "There is a Go club already"}).json()["status"] == "rejected"
    assert c.get("/api/club-applications/mine", headers=Z).json()["application"]["reason"] == "There is a Go club already"
    assert c.post("/api/club-applications", headers=Z, json={**good, "name": "Go Club 2"}).status_code == 429  # 30 days


def test_club_profile(env, con):
    """The club's own profile (Vice+): name, two letters, emoji, cover, about, links, logo — only what is sent changes;
    a member can't; a taken name, a bad link or a stray value are refused and nothing changes."""
    c, cfg = env
    vice, mem = login(c, 20, "vice"), login(c, 21, "mem")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0), "
                "(2, 'go', 'club', 'Go', 'GO', 'trophy_3d', 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'vice', 0), (1, ?, 'member', 0)", (vice["id"], mem["id"]))
    V, M = tma(20, "Vice"), tma(21, "Mem")
    patch = {"name": "IT KBTU", "short": "it", "emoji": "rocket_3d", "cover": 4, "description": "We build things.",
             "links": ["https://instagram.com/itclub", "https://tiktok.com/@itclub"]}
    assert c.patch("/api/orgs/1", headers=M, json=patch).status_code == 403
    o = c.patch("/api/orgs/1", headers=V, json=patch).json()
    assert (o["name"], o["short"], o["emoji"], o["cover"], o["description"], o["links"], o["recruiting"]) == \
        ("IT", "IT", "rocket_3d", 4, "We build things.", patch["links"], True)  # "KBTU" goes
    assert c.patch("/api/orgs/1", headers=V, json={"recruiting": False}).json()["name"] == "IT"   # one field at a time
    assert c.patch("/api/orgs/1", headers=V, json={"name": "go"}).json()["message"] == "taken"
    for bad in ({"links": ["javascript:alert(1)"]}, {"links": ["https://a.kz"] * 7}, {"cover": 9}, {"short": "ABC"}, {"emoji": "../x"},
                {"name": "X"}, {"name": "IT Club"}, {"name": "\u041a\u043b\u0443\u0431 \u0434\u0435\u0431\u0430\u0442\u043e\u0432"}, {"name": "IT \U0001f680"},
                {"description": "x" * 601}, {}, {"description": "ok", "cover": True}):
        assert c.patch("/api/orgs/1", headers=V, json=bad).status_code == 400, bad
    assert c.get("/api/orgs/1", headers=M).json()["description"] == "We build things."                    # nothing half-saved
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'org_edit'").fetchone()[0] == 1

    # the logo: the editor's own upload goes on and shows wherever the club does; a stray id doesn't; null takes it off
    import io
    from PIL import Image
    raw = io.BytesIO()
    Image.new("RGB", (600, 600), (40, 90, 200)).save(raw, "PNG")
    up = c.post("/api/photos", headers=V, content=raw.getvalue()).json()
    assert c.patch("/api/orgs/1", headers=V, json={"logoId": up["id"]}).json()["logo"] == up["thumb"]
    assert c.get("/api/me", headers=M).json()["memberships"][0]["org"]["logo"] == up["thumb"]
    for bad in ({"logoId": up["id"] + 1}, {"logoId": str(up["id"])}, {"logoId": True}):
        assert c.patch("/api/orgs/1", headers=V, json=bad).status_code == 400, bad
    assert c.patch("/api/orgs/1", headers=V, json={"logoId": None}).json()["logo"] is None
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'org_edit'").fetchone()[0] == 3


def test_club_people(env, con):
    """Members are public to students: President and Vice on the club, everyone behind a button; a club may hide
    the list, its leaders with it; a guest Telegram account never gets the list."""
    c, cfg = env
    pres, vice, ali, bob = login(c, 70, "pres"), login(c, 71, "vice"), login(c, 72, "ali"), login(c, 73, "bob")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    for u, role in ((pres, "president"), (vice, "vice"), (ali, "member")):
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, ?, 0)", (u["id"], role))
    o = c.get("/api/orgs/1", headers=tma(73)).json()
    assert [m["role"] for m in o["leaders"]] == ["president", "vice"] and o["membersHidden"] is False
    everyone = c.get("/api/orgs/1/people", headers=tma(73)).json()
    assert [m["person"]["id"] for m in everyone] == [pres["id"], vice["id"], ali["id"]] and "username" not in everyone[0]
    assert c.patch("/api/orgs/1", headers=tma(72), json={"membersHidden": True}).status_code == 403   # a member can't
    assert c.patch("/api/orgs/1", headers=tma(70), json={"membersHidden": True}).json()["membersHidden"] is True
    assert c.get("/api/orgs/1/people", headers=tma(73)).status_code == 403                             # a stranger now can't
    assert len(c.get("/api/orgs/1/people", headers=tma(72)).json()) == 3                               # its own people can
    assert c.get("/api/orgs/1", headers=tma(73)).json()["leaders"] == []                               # nor its leaders
    assert len(c.get("/api/orgs/1", headers=tma(72)).json()["leaders"]) == 2                           # its own people still see them
    c.patch("/api/orgs/1", headers=tma(70), json={"membersHidden": False})
    assert c.get("/api/orgs/1/people", headers=tma(74, "Guest")).status_code == 401                    # a guest account: never the list


def test_club_abbr(env, con):
    """A club's short name: the clubs made before take their initials at start and keep a set one; a new
    club has its initials from the first day; Vice+ edit it (one word, 2-8 characters), a member can't; DMP and the
    admin may set any club's, and only that."""
    c, cfg = env
    pres, vice, ali, dmp, boss = (login(c, 70 + i, n) for i, n in enumerate(("pres", "vice", "ali", "dmp", "boss")))
    film = "\u041a\u043b\u0443\u0431 \u043a\u0438\u043d\u043e \u0438 \u0442\u0435\u0430\u0442\u0440\u0430"  # "Club of film and theatre" in Russian
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'mic', 'club', 'Open Mic Club of KBTU', 'OM', 'laptop_3d', 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (2, 'film', 'club', ?, 'F', 'popcorn_3d', 0)", (film,))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, abbr, emoji, created_at) VALUES (3, 'go', 'club', 'Go Club', 'G', 'Baduk', 'laptop_3d', 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, can_oversee, created_at) VALUES (9, 'dmp', 'office', 'DMP', 'D', 'trophy_3d', 1, 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)",
                    [(1, pres["id"], "president"), (1, vice["id"], "vice"), (1, ali["id"], "member"), (9, dmp["id"], "head")])
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (boss["id"],))
    logic.fill_abbrs(con)
    logic.fill_abbrs(con)   # every start: nothing left to fill
    assert [r[0] for r in con.execute("SELECT abbr FROM orgs WHERE id IN (1, 2, 3) ORDER BY id")] == ["OMC", "\u041a\u041a\u0422", "Baduk"]
    assert logic.orgnames.initials("Studex") == "STUDEX" and logic.orgnames.initials("The Club") == "CLUB"
    assert con.execute("SELECT abbr FROM orgs WHERE id = ?", (logic.create_org(con, None, "Robotics and AI Society", "R", "laptop_3d", False),)).fetchone()[0] == "RAS"

    patch = lambda uid, body: c.patch("/api/orgs/1", headers=tma(uid), json=body)  # noqa: E731
    assert c.get("/api/orgs/1", headers=tma(72)).json()["abbr"] == "OMC"
    assert patch(72, {"abbr": "MIC"}).status_code == 403                         # a member can't
    assert patch(71, {"abbr": "MIC"}).json()["abbr"] == "MIC"                    # the Vice can
    for bad in ("M", "TOO LONG", "NINECHARS", ""):
        assert patch(70, {"abbr": bad}).status_code == 400, bad
    assert patch(73, {"abbr": "OMC"}).json()["abbr"] == "OMC"                    # DMP on any club
    assert patch(73, {"abbr": "OMC", "name": "Mic Night"}).status_code == 403    # and nothing else
    assert patch(74, {"abbr": "MIC"}).json()["abbr"] == "MIC"                    # the admin too


def test_membership_oversee(env, con):
    """DMP is an org in Studio: a membership says whether I lead in an overseeing org, so Studio shows
    the registry with it picked; a plain member of DMP, or a club's Vice, doesn't get it."""
    c, cfg = env
    dana, ali = login(c, 90, "dana"), login(c, 91, "ali")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, can_oversee, created_at) VALUES (1, 'dmp', 'office', 'DMP', 'D', 'trophy_3d', 1, 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (2, 'mic', 'club', 'Open Mic', 'OM', 'laptop_3d', 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)",
                    [(1, dana["id"], "head"), (2, dana["id"], "vice"), (1, ali["id"], "member")])
    mine = {m["org"]["id"]: m["oversee"] for m in c.get("/api/me", headers=tma(90)).json()["memberships"]}
    assert mine == {1: True, 2: False} and c.get("/api/me", headers=tma(90)).json()["oversee"] is True
    assert [m["oversee"] for m in c.get("/api/me", headers=tma(91)).json()["memberships"]] == [False]


def test_student_government_mark(env, con):
    """The Student Government: a mark and first in the clubs list, no rights beyond any club's."""
    c, cfg = env
    login(c, 31, "student")
    h = tma(31)
    big = logic.create_org(con, None, "Chess Club", "CH", "trophy_3d", True, "chess")
    gov = logic.create_org(con, None, "Student Government", "SG", "trophy_3d", True, logic.core.GOV_SLUG)
    con.execute("INSERT INTO subscriptions (user_id, org_id, created_at) SELECT id, ?, 0 FROM users", (big,))
    login(c, 32, "o1")
    login(c, 33, "o2")
    for o in (big, gov):  # a club of one isn't listed
        con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT ?, id, 'member', 0 FROM users WHERE tg_id = ?", [(o, 32), (o, 33)])
    con.close()
    found = [o for o in c.get("/api/orgs", headers=h).json() if o["id"] in (big, gov)]
    assert [(o["id"], o.get("gov")) for o in found] == [(gov, True), (big, None)]   # first though followed less
    g = c.get(f"/api/orgs/{gov}", headers=h).json()
    assert g["gov"] is True and not g.get("canOversee") and g["myRole"] is None


def test_org_names(env):
    """Org names, one style: "KBTU" and "Club" off either end on create and rename, an acronym the name carried
    goes to the abbr (in brackets, or before a dash), else the initials without "KBTU"."""
    import dataclasses
    for typed, name, abbr in [("KBTU Open Mic", "Open Mic", "OM"), ("Debate Club | kbtu", "Debate", "DC"),
                              ("IEEE KBTU Chapter", "IEEE", "IEEE"), ("AIESEC in KBTU", "AIESEC", "AIESEC"),
                              ("KBTU’s Music Club", "Music", "MC"), ("Society of Petroleum Engineers (SPE)", "Society of Petroleum Engineers", "SPE"),
                              ("SPE – Society of Petroleum Engineers", "Society of Petroleum Engineers", "SPE"),
                              ("Chess (beginners)", "Chess (beginners)", "CB"), ("Data KBTU Club", "Data", "DC"), ("Japanese Culture Club KBTU", "Japanese Culture", "JCC"),
                              ("\u0428\u0430\u0445\u043c\u0430\u0442\u043d\u044b\u0439 \u043a\u043b\u0443\u0431", "\u0428\u0430\u0445\u043c\u0430\u0442\u043d\u044b\u0439 \u043a\u043b\u0443\u0431", "\u0428\u041a"),
                              ("\u041a\u043b\u0443\u0431 \u00ab\u0414\u0435\u0431\u0430\u0442\u044b\u00bb", "\u0414\u0435\u0431\u0430\u0442\u044b", "\u041a\u0414"), ("Club", "Club", "CLUB"),
                              ("3D Printing (KBTU)", "3D Printing", "3P"), ("KBTU", "KBTU", "KBTU"),
                              ("\u041a\u0411\u0422\u0423 \u0414\u0435\u0431\u0430\u0442\u044b", "\u0414\u0435\u0431\u0430\u0442\u044b", "\u0414\u0415\u0411\u0410\u0422\u042b")]:
        assert (logic.org_name(typed)[0], logic.orgnames.guess_abbr(typed)) == (name, abbr), typed
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({20}))))
    A = tma(20)
    c.get("/api/me", headers=A)
    club = c.post("/api/admin/orgs", headers=A, json={"name": "KBTU Society of Petroleum Engineers (SPE)", "short": "sp", "emoji": "trophy_3d"}).json()
    assert (club["name"], club["abbr"], club["slug"]) == ("Society of Petroleum Engineers", "SPE", "societyofpetroleumengi")
    login(c, 21, "pres")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT ?, id, 'president', 0 FROM users WHERE tg_id = 21", (club["id"],))
    con.close()
    def edit(body):
        assert c.patch(f"/api/orgs/{club['id']}", headers=tma(21), json=body).status_code == 200
        o = c.get(f"/api/orgs/{club['id']}", headers=tma(21)).json()
        return o["name"], o["abbr"]
    assert edit({"name": "Petroleum KBTU"}) == ("Petroleum", "SPE")                  # renamed: the abbr it had stays
    assert edit({"name": "PC \u2013 Petroleum"}) == ("Petroleum", "PC")    # one the new name carries
    assert edit({"name": "KBTU Oil (OC)", "abbr": "Oil"}) == ("Oil", "Oil")  # an abbr sent with it wins


def test_club_rename_review3(env):
    """Review 3: a club's own "Club" survives the next start (fill_abbrs cut it again at every start); a rename takes
    no other org's name in other letters or case, no KBTU alone or in look-alike letters, no check mark."""
    c, cfg = env
    pres = login(c, 21, "pres")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'phys', 'club', 'Physics', 'P', 'laptop_3d', 1, 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (2, 'chess', 'club', '\u0428\u0430\u0445\u043c\u0430\u0442\u044b', 'C', 'laptop_3d', 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (3, 'go', 'club', 'Go', 'G', 'laptop_3d', 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (4, 'cheer', 'club', 'Cheerleading', 'C', 'laptop_3d', 1, 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'president', 0)", [(o, pres["id"]) for o in (1, 3, 4)])
    rename = lambda oid, name: c.patch(f"/api/orgs/{oid}", headers=tma(21), json={"name": name})  # noqa: E731
    assert rename(3, "Go Club").json()["message"] == "club_word"               # owner, Nov 3: no "Club" in a name
    con.execute("UPDATE orgs SET name = 'Go Club' WHERE id = 3")              # one named before stays
    logic.fill_abbrs(con)                                                      # the next deploy's start
    assert con.execute("SELECT name FROM orgs WHERE id = 3").fetchone()[0] == "Go Club"
    for name in ("KBTU", "\u041a\u0412\u0422\u0423 Go", "\uff2b\uff22\uff34\uff35 Go", "K.B.T.U. Go", "Go \u2705"):
        assert rename(3, name).status_code == 400, name                       # KBTU look-alikes, a fake badge
    for name in ("\u0448\u0430\u0445\u043c\u0430\u0442\u044b", "\u0428\u0410\u0425\u041c\u0410\u0422\u042b", "\u0420hysics", "physics."):
        assert rename(3, name).json()["message"] == "taken", name             # another club's, in other case or letters
    assert rename(4, "Cheerleading Club").status_code == 403 and rename(1, "Physics Lab").status_code == 403  # official: DMP's
    assert rename(1, "Physics").status_code == 200                            # unchanged: no check


def test_guard_read_non_ascii_is_forbidden():
    assert api_code(logic.guard_read, b"k" * 32, "abc.ééé") == "forbidden"


def test_join_ping_only_to_who_can_answer(env, con):
    """A join request pings the President and Vices who hold the "team" right (the inbox's own); a Vice whose role
    lost it, or who left the club before the ping went out, hears nothing."""
    c, cfg = env
    pres, vice, quiet, ali = (login(c, i, n) for i, n in ((20, "pres"), (21, "vice"), (22, "quiet"), (23, "ali")))
    it_club(con, pres["id"], (vice["id"], "vice"), (quiet["id"], "vice"))
    con.execute("INSERT INTO org_roles (id, org_id, name, color, level, created_at, rights) VALUES (9, 1, 'PR', '#111111', 'vice', 0, 'events,posts')")
    con.execute("UPDATE org_members SET role_id = 9 WHERE user_id = ?", (quiet["id"],))
    assert c.post("/api/orgs/1/join-requests", headers=tma(23, "Ali")).json()["myRequest"] == "pending"
    pinged = {r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'join_request'")}
    assert pinged == {pres["id"], vice["id"]}                                       # not the Vice without "team"
    assert c.get("/api/orgs/1/join-requests", headers=tma(22, "Quiet")).status_code == 403  # who couldn't open it anyway
    ping = con.execute("SELECT b.*, 'en' AS lang FROM bot_outbox b WHERE kind = 'join_request' AND user_id = ?", (vice["id"],)).fetchone()
    assert outbox._render(con, ping) is not None
    assert c.delete(f"/api/orgs/1/members/{vice['id']}", headers=tma(21, "Vice")).status_code == 204  # left the club
    assert outbox._render(con, ping) is None                                        # an applicant's name never reaches them


def test_an_admin_never_gives_himself_a_club_role(env):
    """Only the creator acts as a club's President without being one: another admin can't make himself its President
    (its whole Studio, the real one stepped down to vice) or any role, nor change the creator's; the creator can."""
    import dataclasses
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({20, 23}))))
    owner, adm = login(c, 20, "owner")["id"], login(c, 23, "adm")["id"]
    login(c, 21, "pres")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET is_founder = 1 WHERE id = ?", (owner,))
    club = c.post("/api/admin/orgs", headers=tma(20), json={"name": "Chess Club", "short": "ch", "emoji": "trophy_3d"}).json()
    put = lambda tg, body: c.put(f"/api/admin/orgs/{club['id']}/role", headers=tma(tg), json=body)  # noqa: E731
    assert put(23, {"who": "21", "role": "president"}).status_code == 200
    for who in ("23", "20"):
        assert put(23, {"who": who, "role": "president"}).status_code == 403
    assert [(m["id"], m["role"]) for m in c.get("/api/admin/orgs", headers=tma(23)).json()[0]["team"]] == [(c.get("/api/me", headers=tma(21)).json()["id"], "president")]
    assert put(20, {"who": "23", "role": "head"}).status_code == 200 and put(20, {"who": "20", "role": "vice"}).status_code == 200
    assert put(23, {"userId": adm, "role": "none"}).status_code == 403
