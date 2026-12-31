"""A club's team in Studio: who outranks whom, the member, invite and President links, departments and tags, the
official roles, volunteers."""
from __future__ import annotations

import re
import time

from fastapi.testclient import TestClient

from kbtu import db, logic, app as server, texts
from kbtu.logic.seats import ev_ref
from helpers import env, ev_row, INTAKE, it_club, login, new_club, tma  # noqa: F401  (env: the fixture)


def test_team_rank_rule(env, con):
    """The club's own team: everyone in it sees the roster; Roster holders manage only people below them and give only
    roles below their own; the President hands the club over and becomes Vice; anyone but the President can leave."""
    c, cfg = env
    ids = {n: login(c, i, n)["id"] for i, n in ((20, "pres"), (21, "vice"), (22, "head"), (23, "memb"), (24, "out"))}
    H = {n: tma(i, n.title()) for i, n in ((20, "pres"), (21, "vice"), (22, "head"), (23, "memb"), (24, "out"))}
    it_club(con, ids["pres"], (ids["vice"], "vice"), (ids["head"], "head"), (ids["memb"], "member"))
    roles = lambda: {m["fullName"].split()[-1].lower(): m["role"] for m in c.get("/api/orgs/1/members", headers=H["pres"]).json()}
    patch = lambda who, uid, role: c.patch(f"/api/orgs/1/members/{uid}", headers=H[who], json={"role": role})

    assert c.get("/api/orgs/1/members", headers=H["out"]).status_code == 403             # not in the club
    assert [m["role"] for m in c.get("/api/orgs/1/members", headers=H["memb"]).json()] == ["president", "vice", "head", "member"]
    assert patch("head", ids["memb"], "head").status_code == 403                          # a Head manages nobody
    assert patch("vice", ids["head"], "vice").status_code == 403                          # only roles below your own
    assert patch("vice", ids["pres"], "member").status_code == 403                        # only people below you
    assert patch("vice", ids["memb"], "head").status_code == 200 and roles()["memb"] == "head"
    assert patch("pres", ids["vice"], "member").status_code == 200 and roles()["vice"] == "member"
    assert c.delete(f"/api/orgs/1/members/{ids['pres']}", headers=H["pres"]).json()["message"] == "president"   # hand it over first
    assert c.delete(f"/api/orgs/1/members/{ids['vice']}", headers=H["vice"]).status_code == 204                 # leaving by yourself
    assert c.post("/api/orgs/1/transfer", headers=H["head"], json={"userId": ids["memb"]}).status_code == 403
    assert c.post("/api/orgs/1/transfer", headers=H["pres"], json={"userId": ids["out"]}).status_code == 404    # not in the club
    for bad in (2**70, True, None, [ids["memb"]]):                                                               # not an id: refused, not a 500
        assert c.post("/api/orgs/1/transfer", headers=H["pres"], json={"userId": bad}).status_code == 400
    team = c.post("/api/orgs/1/transfer", headers=H["pres"], json={"userId": ids["head"]}).json()
    assert {m["fullName"].split()[-1].lower(): m["role"] for m in team} == {"head": "president", "pres": "vice", "memb": "head"}
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'presidency_transfer'").fetchone()[0] == 1


def test_transfer_only_to_a_verified_active_member(env, con):
    """The club is never handed to someone who can't run it: a member banned from the app, leaving it (deletion
    pending) or not verified by Microsoft is refused, and the President stays."""
    c, cfg = env
    ids = {n: login(c, i, n)["id"] for i, n in ((20, "pres"), (21, "vice"))}
    P = tma(20, "Pres")
    it_club(con, ids["pres"], (ids["vice"], "vice"))
    give = lambda: c.post("/api/orgs/1/transfer", headers=P, json={"userId": ids["vice"]}).status_code  # noqa: E731
    for bad, undo in (("UPDATE users SET banned_at = 1, ban_reason = 'spam' WHERE id = ?", "UPDATE users SET banned_at = NULL, ban_reason = NULL WHERE id = ?"),
                      ("UPDATE users SET delete_at = 1 WHERE id = ?", "UPDATE users SET delete_at = NULL WHERE id = ?"),
                      ("UPDATE students SET manual = 1 WHERE user_id = ?", "UPDATE students SET manual = 0 WHERE user_id = ?")):
        con.execute(bad, (ids["vice"],))
        assert give() == 404, bad
        assert con.execute("SELECT role FROM org_members WHERE org_id = 1 AND user_id = ?", (ids["pres"],)).fetchone()[0] == "president"
        con.execute(undo, (ids["vice"],))
    assert give() == 200                                                                   # control: a verified, active member


def test_invite_link(env, con):
    """A club's invite link: Roster holders get a fresh one each time; a student who opens it is a Member at once (a
    pending application is settled); one person, once, within 48 hours; a member opening it doesn't use it up."""
    c, cfg = env
    pres, ali, zhan = login(c, 20, "pres"), login(c, 21, "ali"), login(c, 22, "zhan")
    it_club(con, pres["id"])
    P, A, Z = tma(20, "Pres"), tma(21, "Ali"), tma(22, "Zhan")
    assert c.post("/api/orgs/1/invites", headers=A).status_code == 403                      # requires Roster
    token = c.post("/api/orgs/1/invites", headers=P).json()["token"]
    assert re.fullmatch(r"[0-9a-f]{24}", token) and c.post("/api/orgs/1/invites", headers=P).json()["token"] != token   # fresh each time
    c.post("/api/orgs/1/join-requests", headers=A)                                           # applied earlier
    assert c.post(f"/api/invites/{token}", headers=tma(23, "Guest")).status_code == 401
    assert c.post(f"/api/invites/{token}", headers=P).status_code == 200                    # already in: not used up
    assert c.post(f"/api/invites/{token}", headers=A).json()["id"] == 1
    assert [(m["org"]["id"], m["role"]) for m in c.get("/api/me", headers=A).json()["memberships"]] == [(1, "member")]
    assert c.get("/api/orgs/1/join-requests", headers=P).json() == []                        # the application is settled
    assert c.post(f"/api/invites/{token}", headers=Z).status_code == 404                     # once
    late = c.post("/api/orgs/1/invites", headers=P).json()["token"]
    con.execute("UPDATE org_invites SET expires_at = 1 WHERE token = ?", (late,))
    assert c.post(f"/api/invites/{late}", headers=Z).status_code == 404                      # 48 hours


def test_invite_cards(env, monkeypatch):
    """Invites go out as our bot's card: a line of text and a button — the link only behind the button,
    never in the text; a club's card requires Roster."""
    import json
    import httpx
    c, cfg = env
    ali, mem = login(c, 61, "ali"), login(c, 62, "mem")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'vice', 0), (1, ?, 'member', 0)", (ali["id"], mem["id"]))
    sent = []

    def telegram(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"id": "prep1"}})
    real = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(telegram)))
    A = tma(61, "Ali")
    assert c.post("/api/share", headers=A, json={"kind": "rf"}).json() == {"id": "prep1"}
    card = sent[-1]["result"]
    url = card["reply_markup"]["inline_keyboard"][0][0]["url"]
    code = c.get("/api/me", headers=A).json()["referrals"]["code"]
    assert card["type"] == "article" and url.endswith(f"startapp=r_{code}")
    assert card["reply_markup"]["inline_keyboard"][0][0]["text"] == "\U0001f91d \u0414\u043e\u0431\u0430\u0432\u0438\u0442\u044c \u0432 \u0434\u0440\u0443\u0437\u044c\u044f"
    assert "http" not in card["input_message_content"]["message_text"] and "Ali T" in card["input_message_content"]["message_text"]
    assert c.post("/api/share", headers=A, json={"kind": "join", "id": 1}).status_code == 200
    assert "startapp=join_1_" in sent[-1]["result"]["reply_markup"]["inline_keyboard"][0][0]["url"]
    con.execute("INSERT INTO org_tags (id, org_id, name, color, department, created_at) VALUES (5, 1, 'Design', '#FF4FA3', 1, 0)")
    assert c.post("/api/share", headers=A, json={"kind": "join", "id": 1, "dept": 5}).status_code == 200  # "Invite to Design"
    assert [x[0] for x in con.execute("SELECT dept_id FROM org_invites ORDER BY rowid")] == [None, 5]
    assert c.post("/api/share", headers=A, json={"kind": "join", "id": 1, "dept": 6}).status_code == 400
    assert c.post("/api/share", headers=tma(62, "Mem"), json={"kind": "join", "id": 1}).status_code == 403
    assert c.post("/api/share", headers=A, json={"kind": "nope"}).status_code == 400
    assert c.post("/api/share", headers=A, json={"kind": "aw", "code": "regular"}).status_code == 400    # not earned
    con.execute("INSERT INTO achievement_grants (user_id, code, created_at) VALUES (?, 'bugs', 0)", (ali["id"],))
    assert c.post("/api/share", headers=A, json={"kind": "aw", "code": "bugs"}).status_code == 200
    card = sent[-1]["result"]
    assert card["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"startapp=aw_bugs_{ev_ref(ali['id'])}") and "· I" in card["input_message_content"]["message_text"]
    # Admin → Badges, a link for everyone: the owner's alone; many open it, each gets the badge once
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (ali["id"],))
    assert c.post("/api/share", headers=A, json={"kind": "gl", "code": "creator_laugh"}).status_code == 403  # the creator's own: not an admin's
    con.execute("UPDATE users SET is_founder = 1 WHERE id = ?", (ali["id"],))
    assert c.post("/api/share", headers=A, json={"kind": "gl", "code": "init26p", "uses": None, "days": 14}).status_code == 200
    token = sent[-1]["result"]["reply_markup"]["inline_keyboard"][0][0]["url"].split("gl_")[1]
    assert "\u0434\u043e" in sent[-1]["result"]["input_message_content"]["message_text"].lower()                   # "until" its day
    login(c, 63, "zed")
    assert c.post(f"/api/grant-links/{token}", headers=tma(62)).json() == c.post(f"/api/grant-links/{token}", headers=tma(63)).json() == {"code": "init26p"}
    assert con.execute("SELECT COUNT(*) FROM achievement_grants WHERE code = 'init26p'").fetchone()[0] == 2


def test_member_link(env, con):
    """"My link" (a member's KPI): who signs up by a club member's link (ev_<id>_<its own code>, never the badge's secret
    nor the friend link's code) is that member's; the first link wins, never myself, never a stranger's code; the
    organizers see who brought whom, the Team page the ones who came, not counting those the member checked in themself."""
    c, cfg = env
    pres, ali, zhan, dana = login(c, 90, "pres"), login(c, 91, "ali"), login(c, 92, "zhan"), login(c, 93, "dana")
    it_club(con, pres["id"])
    ev_row(con, by=pres["id"])
    code = {u["id"]: ev_ref(u["id"]) for u in (pres, ali, dana)}
    assert logic._qr_code(con, ali["id"]) != code[ali["id"]]                                            # the badge keeps its own secret
    P, A, Z, D = tma(90, "Pres"), tma(91, "Ali"), tma(92, "Zhan"), tma(93, "Dana")
    by = lambda u: con.execute("SELECT invited_by FROM registrations WHERE user_id = ?", (u["id"],)).fetchone()[0]  # noqa: E731
    c.post("/api/events/1/registration", headers=A, json={"ref": code[ali["id"]]})
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (ali["id"],))  # a guest's seat from before he joined
    eve = login(c, 94, "eve")
    c.post("/api/events/1/registration", headers=tma(94, "Eve"), json={"ref": logic._qr_code(con, ali["id"])})
    assert by(eve) is None                                                                              # a badge's secret isn't a link
    fay = login(c, 95, "fay")
    c.post("/api/events/1/registration", headers=tma(95, "Fay"), json={"ref": logic._qr_code(con, ali["id"], "link_code")})
    assert by(fay) is None                                                                              # nor the friend link's code
    c.delete("/api/events/1/registration", headers=tma(95, "Fay"))
    c.delete("/api/events/1/registration", headers=tma(94, "Eve"))
    c.post("/api/events/1/registration", headers=D, json={"ref": code[dana["id"]]})
    assert by(ali) is None and by(dana) is None                                                         # myself; not in the club
    c.post("/api/events/1/registration", headers=Z, json={"ref": code[ali["id"]]})
    c.delete("/api/events/1/registration", headers=Z)
    c.post("/api/events/1/registration", headers=Z, json={"ref": code[pres["id"]]})
    assert by(zhan) == ali["id"]                                                                        # the first link wins
    seen = {a["person"]["id"]: a["by"] and a["by"]["id"] for a in c.get("/api/events/1/attendees", headers=P).json()}
    assert seen == {ali["id"]: None, dana["id"]: None, zhan["id"]: ali["id"]}                         # Eve, Fay cancelled: not listed
    con.execute("UPDATE registrations SET checked_in_at = ?, checked_in_by = ? WHERE user_id = ?", (int(time.time()), ali["id"], zhan["id"]))
    team = {m["person"]["id"]: m.get("brought") for m in c.get("/api/orgs/1/members", headers=P).json()}
    assert team == {pres["id"]: 0, ali["id"]: 0}                                                        # Ali checked his own friend in
    assert not next(a for a in c.get("/api/events/1/attendees", headers=P).json() if a["person"]["id"] == zhan["id"])["byCame"]
    con.execute("UPDATE registrations SET checked_in_by = ? WHERE user_id = ?", (pres["id"], zhan["id"]))
    team = {m["person"]["id"]: m.get("brought") for m in c.get("/api/orgs/1/members", headers=P).json()}
    assert team == {pres["id"]: 0, ali["id"]: 1}
    assert "brought" not in c.get("/api/orgs/1/members", headers=A).json()[0]                           # Head+ only


def test_president_link(env, monkeypatch):
    """A new club's President by link: only the admin makes one, as our bot's card; the first student to open it
    leads the club (the old President steps down to Vice); once, within 7 days; a new link ends the unused old one."""
    import dataclasses
    import json
    import httpx
    c, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({60}))))
    login(c, 60, "boss"); ali, zhan, old = login(c, 61, "ali"), login(c, 62, "zhan"), login(c, 63, "old")
    B, A, Z = tma(60, "Boss"), tma(61, "Ali"), tma(62, "Zhan")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'chess', 'club', 'Chess Club', 'CH', 'trophy_3d', 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'president', 0)", (old["id"],))
    sent = []
    real = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(
        lambda r: (sent.append(json.loads(r.content)), httpx.Response(200, json={"ok": True, "result": {"id": "prep"}}))[1])))
    assert c.post("/api/share", headers=A, json={"kind": "pres", "id": 1}).status_code == 403             # the admin only
    start = lambda: re.search(r"startapp=pres_1_([0-9a-f]{24})", sent[-1]["result"]["reply_markup"]["inline_keyboard"][0][0]["url"]).group(1)  # noqa: E731
    assert c.post("/api/share", headers=B, json={"kind": "pres", "id": 1}).status_code == 200
    first = start()
    assert "http" not in sent[-1]["result"]["input_message_content"]["message_text"]
    c.post("/api/share", headers=B, json={"kind": "pres", "id": 1})
    token = start()
    assert c.post(f"/api/invites/{first}", headers=A).status_code == 404                                  # replaced
    assert c.post(f"/api/invites/{token}", headers=A).json()["myRole"] == "president"
    roles = dict(con.execute("SELECT user_id, role FROM org_members WHERE org_id = 1").fetchall())
    assert roles == {ali["id"]: "president", old["id"]: "vice"}
    assert c.post(f"/api/invites/{token}", headers=Z).status_code == 404                                  # once
    c.post("/api/share", headers=B, json={"kind": "pres", "id": 1})
    con.execute("UPDATE org_invites SET expires_at = 1 WHERE token = ?", (start(),))
    assert c.post(f"/api/invites/{start()}", headers=Z).status_code == 404                                # 7 days


def test_departments(env, con):
    """Departments: tags marked department, a person in several or none, each given or taken alone. A
    Vice+ gives and takes any on anyone; a Head only their own (given by hand) on those below them, never themselves;
    plain tags leave the departments alone."""
    c, cfg = env
    for tg, name in ((20, "pres"), (21, "vic"), (22, "hed"), (23, "hed2"), (10, "ann"), (11, "bob")):
        login(c, tg, name)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    for tg, role in ((20, "president"), (21, "vice"), (22, "head"), (23, "head"), (10, "member"), (11, "member")):
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT 1, id, ?, 0 FROM users WHERE tg_id = ?", (role, tg))
    uid = {tg: con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0] for tg in (20, 21, 22, 23, 10, 11)}
    put = lambda by, tg, body: c.patch(f"/api/orgs/1/members/{uid[tg]}", headers=tma(by), json=body)  # noqa: E731
    depts = lambda tg: next(m for m in c.get("/api/orgs/1/members", headers=tma(20)).json() if m["person"]["id"] == uid[tg])["depts"]  # noqa: E731
    tags = c.post("/api/orgs/1/tags", headers=tma(21), json={"name": "SMM", "color": "#18A9DB", "department": True}).json()["tags"]
    smm = tags[0]["id"]
    assert tags[0]["department"] is True
    dev = c.post("/api/orgs/1/tags", headers=tma(21), json={"name": "Dev", "color": "#2FBF71", "department": True}).json()["tags"][1]["id"]
    star = c.post("/api/orgs/1/tags", headers=tma(21), json={"name": "Star", "color": "#FFB23D"}).json()["tags"][2]["id"]
    assert put(21, 22, {"addDept": smm}).status_code == 200 and put(21, 23, {"addDept": dev}).status_code == 200
    assert put(21, 10, {"addDept": star}).status_code == 400                    # a plain tag isn't a department
    assert put(21, 10, {"dept": smm}).status_code == 400                        # the one-department field is gone
    assert put(22, 10, {"addDept": smm}).status_code == 200 and depts(10) == [smm]  # a Head: into their own
    assert put(22, 10, {"addDept": dev}).status_code == 403                     # not into another's
    assert put(23, 10, {"dropDept": smm}).status_code == 403                    # not out of another's
    assert put(22, 22, {"dropDept": smm}).status_code == 403                    # not themselves
    assert put(22, 23, {"addDept": smm}).status_code == 403                     # not a peer
    assert put(23, 10, {"addDept": dev}).status_code == 200 and depts(10) == sorted([smm, dev])  # several at once
    assert put(21, 10, {"tags": [star]}).status_code == 200 and depts(10) == sorted([smm, dev])  # tags leave departments alone
    assert put(23, 10, {"dropDept": dev}).status_code == 200 and depts(10) == [smm]  # the other one stays
    meet = {"title": "SMM sync", "place": "305", "startsAt": int(time.time()) + 86400, "emoji": "laptop_3d", "color": "#3B6BFF", "seats": None, "visibility": "members", "meeting": True}
    assert c.post("/api/orgs/1/events", headers=tma(22), json={**meet, "meetingTag": dev}).json().get("message") == "dept"  # a Head calls only their department
    assert c.post("/api/orgs/1/events", headers=tma(22), json=meet).json().get("message") == "dept"                # not the whole club
    assert c.post("/api/orgs/1/events", headers=tma(22), json={**meet, "meetingTag": smm}).status_code == 200
    assert c.post("/api/orgs/1/events", headers=tma(21), json=meet).status_code == 200                              # a Vice calls anyone
    assert c.get("/api/orgs/1/team", headers=tma(22)).json()["myDepts"] == [smm]
    # a department the chat sync gave a Head is theirs, but gives no powers over it
    con.execute("INSERT INTO member_tags (tag_id, user_id, sync) VALUES (?, ?, 1)", (dev, uid[22]))
    assert depts(22) == sorted([smm, dev]) and c.get("/api/orgs/1/team", headers=tma(22)).json()["myDepts"] == [smm]
    assert put(22, 11, {"addDept": dev}).status_code == 403
    assert c.post("/api/orgs/1/events", headers=tma(22), json={**meet, "meetingTag": dev}).json().get("message") == "dept"
    assert c.post("/api/orgs/1/invites", headers=tma(22), json={"dept": dev}).status_code == 403
    assert put(21, 22, {"addDept": dev}).status_code == 200 and c.get("/api/orgs/1/team", headers=tma(22)).json()["myDepts"] == sorted([smm, dev])  # by hand: now theirs
    assert put(21, 22, {"dropDept": dev}).status_code == 200
    assert put(22, 11, {"addDept": smm}).status_code == 200
    assert c.patch(f"/api/orgs/1/tags/{smm}", headers=tma(22), json={"name": "SMM", "color": "#18A9DB", "department": False}).status_code == 403  # Vice+ only
    assert c.post("/api/orgs/1/tags", headers=tma(22), json={"name": "Mine", "color": "#18A9DB", "department": True}).status_code == 403
    assert c.delete(f"/api/orgs/1/tags/{smm}", headers=tma(22)).status_code == 403                    # nor deletes one
    assert c.patch(f"/api/orgs/1/tags/{smm}", headers=tma(22), json={"name": "SMM team", "color": "#18A9DB", "department": True}).status_code == 200  # a rename is fine
    c.patch(f"/api/orgs/1/tags/{smm}", headers=tma(21), json={"name": "SMM", "color": "#18A9DB", "department": False})
    assert depts(11) == [] and smm in next(m for m in c.get("/api/orgs/1/members", headers=tma(20)).json() if m["person"]["id"] == uid[11])["tags"]
    login(c, 12, "cat"); login(c, 13, "dan")                                     # a link straight into a department
    assert c.post("/api/orgs/1/invites", headers=tma(21), json={"dept": star}).status_code == 400
    assert c.post("/api/orgs/1/invites", headers=tma(21), json={"dept": "x"}).status_code == 400
    tok = c.post("/api/orgs/1/invites", headers=tma(21), json={"dept": dev}).json()["token"]
    assert c.post(f"/api/invites/{tok}", headers=tma(12)).status_code == 200
    uid[12] = con.execute("SELECT id FROM users WHERE tg_id = 12").fetchone()[0]
    assert depts(12) == [dev]
    tok = c.post("/api/orgs/1/invites", headers=tma(21)).json()["token"]                # no department, as before
    assert c.post(f"/api/invites/{tok}", headers=tma(13)).status_code == 200
    uid[13] = con.execute("SELECT id FROM users WHERE tg_id = 13").fetchone()[0]
    assert depts(13) == []


def test_team_two(env, con):
    """Default roles: a Vice manages custom roles, clears probation and removes a member at once.
    A Head applies probation, manages tags and asks for removal. A ban blocks applications and links until lifted."""
    from kbtu import outbox as kbtu_outbox  # "outbox" below is this test's own query helper
    c, cfg = env
    for uid, name in ((20, "pres"), (21, "vic"), (22, "hed"), (10, "ann"), (11, "bob"), (12, "cat")):
        login(c, uid, name)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")
    for tg, role in ((20, "president"), (21, "vice"), (22, "head"), (10, "member"), (11, "member"), (12, "member")):
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT 1, id, ?, 0 FROM users WHERE tg_id = ?", (role, tg))
    uid = {tg: con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0] for tg in (20, 21, 22, 10, 11, 12)}
    member = lambda viewer, tg: next(m for m in c.get("/api/orgs/1/members", headers=tma(viewer)).json() if m["person"]["id"] == uid[tg])  # noqa: E731
    outbox = lambda kind: [r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = ?", (kind,))]  # noqa: E731

    # roles: a name and colour on a level below the maker's own
    smm = {"name": "SMM lead", "color": "#FF4FA3", "rights": list(logic.core.LEVEL_RIGHTS["head"])}
    vice_rights = list(logic.core.LEVEL_RIGHTS["vice"])
    assert c.post("/api/orgs/1/roles", headers=tma(22), json=smm).status_code == 403                  # a Head makes none
    assert c.post("/api/orgs/1/roles", headers=tma(21), json={**smm, "rights": vice_rights}).status_code == 403
    for bad in ({"color": "pink"}, {"name": ""}, {"name": "x" * 25}, {"rights": ["president"]}, {"rights": [["head"]]}):
        assert c.post("/api/orgs/1/roles", headers=tma(21), json={**smm, **bad}).status_code == 400
    rid = c.post("/api/orgs/1/roles", headers=tma(21), json=smm).json()["roles"][0]["id"]
    assert c.post("/api/orgs/1/roles", headers=tma(20), json={**smm, "name": "smm LEAD"}).json()["message"] == "taken"
    treasurer = c.post("/api/orgs/1/roles", headers=tma(20), json={"name": "Treasurer", "color": "#2FBF71", "rights": vice_rights}).json()["roles"]
    assert [r["name"] for r in treasurer] == ["Treasurer", "SMM lead"]  # by level: a Vice's role above a Head's, whichever came first
    treasurer = treasurer[0]["id"]
    assert c.patch(f"/api/orgs/1/members/{uid[10]}", headers=tma(21), json={"roleId": treasurer}).status_code == 403
    c.patch(f"/api/orgs/1/members/{uid[10]}", headers=tma(21), json={"roleId": rid})
    ann = member(11, 10)
    assert (ann["role"], ann["title"], ann["titleColor"]) == ("head", "SMM lead", "#FF4FA3")
    assert c.get("/api/me", headers=tma(10)).json()["memberships"][0]["title"] == "SMM lead"
    assert c.get("/api/orgs/1", headers=tma(10)).json()["myTitle"] == "SMM lead"
    # its title in Kazakh and English: everywhere the title goes (typed once in English here; the AI's turn: test_role_titles)
    kk = "SMM \u0436\u0435\u0442\u0435\u043a\u0448\u0456\u0441\u0456"
    for bad in ({"tr": {"kk": "x" * 25}}, {"tr": "kk"}):
        assert c.patch(f"/api/orgs/1/roles/{rid}", headers=tma(21), json={**smm, **bad}).status_code == 400
    role = next(r for r in c.patch(f"/api/orgs/1/roles/{rid}", headers=tma(21), json={**smm, "tr": {"kk": f" {kk} ", "en": "ignored: the typed one"}}).json()["roles"] if r["id"] == rid)
    assert (role["name"], role["nameKk"], role["nameEn"], role["src"], role["hand"]) == ("SMM lead", kk, "SMM lead", "en", ["kk"])
    titles = lambda o, k="title": (o[k], o[k + "Kk"], o[k + "En"])  # noqa: E731
    want = ("SMM lead", kk, "SMM lead")
    assert titles(member(11, 10)) == titles(c.get("/api/me", headers=tma(10)).json()["memberships"][0]) == want
    assert titles(c.get("/api/orgs/1", headers=tma(10)).json(), "myTitle") == want
    assert titles(c.get(f"/api/users/{uid[10]}", headers=tma(11)).json()["clubs"][0]) == want
    assert titles(next(m for m in c.get("/api/orgs/1/people", headers=tma(11)).json() if m["person"]["id"] == uid[10])) == want
    c.patch(f"/api/orgs/1/roles/{rid}", headers=tma(21), json=smm)                     # no `tr`: the correction stays
    assert titles(member(11, 10)) == want
    c.patch(f"/api/orgs/1/roles/{rid}", headers=tma(21), json={**smm, "tr": {}})        # dropped: the AI's again
    assert titles(member(11, 10)) == ("SMM lead", None, "SMM lead")
    # the memo signs with them; a known word still wins
    assert texts.memo_pos("head", "SMM lead", kk, None) == {"kk": kk, "ru": "SMM lead", "en": "SMM lead"}
    assert texts.memo_pos("head", "Head of SMM", kk, "x") == texts.memo_pos("head", "Head of SMM")
    assert c.patch(f"/api/orgs/1/roles/{treasurer}", headers=tma(21), json={**smm, "name": "Cash"}).status_code == 403
    c.patch(f"/api/orgs/1/roles/{rid}", headers=tma(20), json={**smm, "rights": ["door"]})          # its people move with it
    assert member(20, 10)["role"] == "member"
    c.delete(f"/api/orgs/1/roles/{rid}", headers=tma(21))
    assert (member(20, 10)["role"], member(20, 10)["title"]) == ("member", None)
    assert c.patch(f"/api/orgs/1/members/{uid[10]}", headers=tma(21), json={"role": "head"}).json()[2]["role"] == "head"  # the old way still works
    c.patch(f"/api/orgs/1/members/{uid[10]}", headers=tma(21), json={"role": "member"})

    # the toggles: a role is its rights; the highest ranks it; only rights I have, below my level
    made = c.post("/api/orgs/1/roles", headers=tma(21), json={"name": "SMM", "color": "#FF4FA3", "rights": ["posts", "posts"]}).json()["roles"]
    r_smm = next(r for r in made if r["name"] == "SMM")
    assert (r_smm["rights"], r_smm["level"]) == (["door", "posts"], "head")  # the door is everyone's
    assert c.post("/api/orgs/1/roles", headers=tma(21), json={"name": "Cashier", "color": "#2FBF71", "rights": ["money"]}).status_code == 403
    assert c.post("/api/orgs/1/roles", headers=tma(21), json={"name": "X", "color": "#2FBF71", "rights": ["nope"]}).status_code == 400
    c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(21), json={"roleId": r_smm["id"]})
    assert c.get("/api/me", headers=tma(11)).json()["memberships"][0]["rights"] == ["door", "posts"]
    assert c.get("/api/orgs/1", headers=tma(11)).json()["myRights"] == ["door", "posts"]
    post = {"title": "Hello", "body": "We meet on Friday", "audience": "public"}
    assert c.post("/api/orgs/1/posts", headers=tma(11), json=post).status_code == 200            # their toggle
    assert c.post("/api/orgs/1/tags", headers=tma(11), json={"name": "Nope", "color": "#18A9DB"}).status_code == 403  # not theirs
    assert c.get("/api/orgs/1/join-requests", headers=tma(11)).status_code == 403
    assert c.get("/api/me", headers=tma(22)).json()["memberships"][0]["rights"] == ["door", "events", "posts", "people", "casting"]  # a level: its rights
    c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(21), json={"role": "member"})
    c.delete(f"/api/orgs/1/roles/{r_smm['id']}", headers=tma(21))

    # tags: groups of people, Head+, on themselves or anyone below them
    assert c.post("/api/orgs/1/tags", headers=tma(10), json={"name": "SMM", "color": "#18A9DB"}).status_code == 403
    tag = c.post("/api/orgs/1/tags", headers=tma(22), json={"name": "SMM", "color": "#18A9DB"}).json()["tags"][0]["id"]
    assert c.patch(f"/api/orgs/1/members/{uid[22]}", headers=tma(22), json={"tags": [tag]}).status_code == 200
    assert c.patch(f"/api/orgs/1/members/{uid[21]}", headers=tma(22), json={"tags": [tag]}).status_code == 403
    assert c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(22), json={"tags": [tag + 99]}).status_code == 400
    # the Vice and the President tag each other and themselves; a Vice takes a role of their own level
    assert c.patch(f"/api/orgs/1/members/{uid[20]}", headers=tma(21), json={"tags": [tag]}).status_code == 200
    assert c.patch(f"/api/orgs/1/members/{uid[20]}", headers=tma(20), json={"tags": []}).status_code == 200
    assert c.patch(f"/api/orgs/1/members/{uid[21]}", headers=tma(21), json={"roleId": treasurer}).status_code == 200
    assert c.patch(f"/api/orgs/1/members/{uid[21]}", headers=tma(21), json={"role": "head"}).status_code == 403
    assert c.patch(f"/api/orgs/1/members/{uid[20]}", headers=tma(21), json={"roleId": treasurer}).status_code == 403
    c.patch(f"/api/orgs/1/members/{uid[21]}", headers=tma(20), json={"role": "vice"})
    c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(22), json={"tags": [tag]})
    assert member(12, 11)["tags"] == [tag] and c.get("/api/orgs/1/team", headers=tma(12)).json()["tags"][0]["count"] == 2
    assert "removals" not in c.get("/api/orgs/1/team", headers=tma(22)).json()                         # Vice+ only

    # probation: a label Head+ put on, only the President or a Vice take off (passed: the bot congratulates)
    assert c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(10), json={"probation": True}).status_code == 403
    c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(22), json={"probation": True})
    assert member(22, 11)["probation"] and member(11, 11)["probation"] and "probation" not in member(12, 11)  # theirs and the leaders' only
    assert "probation" not in member(22, 21) and "probation" in member(21, 22)                    # a Head can't see the Vice's (L10)
    assert texts._cell("\t=1+1") == "'\t=1+1" and texts._cell("\r@x")[0] == "'"                  # CSV: no formula behind a tab (L4)
    assert c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(22), json={"probation": False}).status_code == 403
    c.patch(f"/api/orgs/1/members/{uid[11]}", headers=tma(21), json={"probation": False})               # passed
    assert not member(22, 11)["probation"] and outbox("probation_passed") == [uid[11]]

    # removal: a Head asks, the President or a Vice decides; a ban keeps them out until lifted
    assert c.post(f"/api/orgs/1/members/{uid[12]}/remove", headers=tma(10), json={}).status_code == 403
    assert c.post(f"/api/orgs/1/members/{uid[12]}/remove", headers=tma(22), json={"ban": True, "note": "spam"}).json() == {"done": False}
    q = c.get("/api/orgs/1/team", headers=tma(20)).json()["removals"][0]
    assert (q["by"]["id"], q["ban"], q["note"]) == (uid[22], True, "spam")
    ask = con.execute("SELECT ref, user_id FROM bot_outbox WHERE kind = 'removal_ask' AND ref = ?", (f"rm:{q['id']}",)).fetchone()
    assert "and ban them" in kbtu_outbox._render(con, {"kind": "removal_ask", "ref": ask[0], "lang": "en", "user_id": ask[1]})[0]
    notice = {"kind": "removal_ask", "ref": ask[0], "lang": "en", "user_id": uid[21]}
    assert kbtu_outbox._render(con, notice)
    con.execute("UPDATE org_members SET role = 'member' WHERE org_id = 1 AND user_id = ?", (uid[21],))
    assert kbtu_outbox._render(con, notice) is None
    con.execute("UPDATE org_members SET role = 'vice' WHERE org_id = 1 AND user_id = ?", (uid[21],))
    assert c.post(f"/api/removals/{q['id']}", headers=tma(22), json={"approve": True}).status_code == 403
    c.post(f"/api/removals/{q['id']}", headers=tma(20), json={"approve": False})
    assert member(20, 12)["role"] == "member"                                                         # kept
    q = c.post(f"/api/orgs/1/members/{uid[12]}/remove", headers=tma(22), json={"ban": True}).json()
    rid2 = c.get("/api/orgs/1/team", headers=tma(21)).json()["removals"][0]["id"]
    assert c.post(f"/api/removals/{rid2}", headers=tma(21), json={"approve": True}).status_code == 204
    assert c.post(f"/api/removals/{rid2}", headers=tma(20), json={"approve": True}).status_code == 409  # answered already
    assert all(m["person"]["id"] != uid[12] for m in c.get("/api/orgs/1/members", headers=tma(20)).json())
    assert c.post("/api/orgs/1/join-requests", headers=tma(12)).json()["message"] == "banned"
    token = c.post("/api/orgs/1/invites", headers=tma(21)).json()["token"]
    assert c.post(f"/api/invites/{token}", headers=tma(12)).json()["message"] == "banned"
    assert [b["person"]["id"] for b in c.get("/api/orgs/1/team", headers=tma(21)).json()["bans"]] == [uid[12]]
    assert c.delete(f"/api/orgs/1/bans/{uid[12]}", headers=tma(22)).status_code == 403
    assert c.delete(f"/api/orgs/1/bans/{uid[12]}", headers=tma(21)).status_code == 204
    assert c.post(f"/api/invites/{token}", headers=tma(12)).status_code == 200                           # back by the link
    assert c.post(f"/api/orgs/1/members/{uid[11]}/remove", headers=tma(21), json={}).json() == {"done": True}  # a Vice at once


def test_official_roles(env):
    """Every club has the three official roles: the President (the level) and the fixed Vice
    and Head, which can't be renamed, deleted or raised (their rights below the level may be tuned); a Vice or Head
    without a role name holds them, the old President too after handing the club over."""
    c, cfg = env
    for uid, name in ((20, "pres"), (21, "vic"), (22, "hed")):
        login(c, uid, name)
    con = db.connect(cfg.db_path)
    oid = logic.create_org(con, None, "Chess", "CH", "crown_3d", False)
    ids = {tg: con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0] for tg in (20, 21, 22)}
    for tg, role in ((20, "president"), (21, "vice"), (22, "head")):
        logic.set_role(con, None, ids[tg], oid, role, "test")
    roles = c.get(f"/api/orgs/{oid}/team", headers=tma(20)).json()["roles"]
    assert [(r["name"], r["level"], r["fixed"], r["count"]) for r in roles] == [("Vice", "vice", True, 1), ("Head", "head", True, 1)]
    vp, head = roles[0]["id"], roles[1]["id"]
    assert c.delete(f"/api/orgs/{oid}/roles/{head}", headers=tma(20)).status_code == 403
    assert c.patch(f"/api/orgs/{oid}/roles/{head}", headers=tma(20), json={"name": "Boss", "color": "#2FBF71", "rights": ["money"]}).status_code == 403
    out = c.patch(f"/api/orgs/{oid}/roles/{head}", headers=tma(21), json={"name": "Boss", "color": "#2FBF71", "rights": ["door", "events"]}).json()["roles"]
    assert next((r["name"], r["level"], r["rights"]) for r in out if r["id"] == head) == ("Head", "head", ["door", "events"])
    c.post(f"/api/orgs/{oid}/transfer", headers=tma(20), json={"userId": ids[21]})
    assert con.execute("SELECT role, role_id FROM org_members WHERE org_id = ? AND user_id = ?", (oid, ids[20])).fetchone()[:] == ("vice", vp)
    # a clubmate sees the role; outside the club, the card shows no clubs at all since audit M2 (it showed the club, not the role)
    login(c, 30, "out")
    clubs = lambda viewer: c.get(f"/api/users/{ids[21]}", headers=tma(viewer)).json()["clubs"]  # noqa: E731
    assert clubs(30) == [] and next(m for m in clubs(22) if m["org"]["id"] == oid)["role"] == "president"


def test_official_head_roster(env, con):
    c, _ = env
    president, vice, head, peer, member, applicant, invitee = (
        login(c, tg, name)["id"] for tg, name in enumerate(
            ("pres", "vice", "head", "peer", "member", "applicant", "invitee"), 20))
    p, v, h, a, i = (tma(tg) for tg in (20, 21, 22, 25, 26))
    oid = new_club(con, "Chess", True, president, (vice, "vice"), (head, "head"), (peer, "head"), (member, "member"))
    org = f"/api/orgs/{oid}"
    assert c.patch(org, headers=p, json={"recruiting": True}).status_code == 200
    setup = c.get(f"{org}/team", headers=p).json()
    official = next(r for r in setup["roles"] if r["level"] == "head")
    assert official["fixed"] and "team" not in official["rights"]
    roles = f"{org}/roles"
    official_url = f"{roles}/{official['id']}"
    off = {k: official[k] for k in ("name", "color", "rights")}
    on = {**off, "rights": [*off["rights"], "team"]}
    applications = f"{org}/join-requests"
    assert c.post(applications, headers=a).status_code == 200
    assert c.get(applications, headers=h).status_code == 403
    request = c.get(applications, headers=p).json()[0]["id"]
    assert c.post(f"/api/join-requests/{request}/accept", headers=h).status_code == 403

    for editor in (p, v):
        assert c.patch(official_url, headers=editor, json=on).status_code == 200
        assert c.get(applications, headers=h).status_code == 200
        if editor == p:
            assert c.patch(official_url, headers=p, json=off).status_code == 200
            assert c.get(applications, headers=h).status_code == 403

    assert c.post(f"/api/join-requests/{request}/accept", headers=h).status_code == 204
    assert c.post(f"{org}/members/{applicant}/remove", headers=h, json={}).json() == {"done": True}
    assert not con.execute("SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", (oid, applicant)).fetchone()

    team_link = f"{org}/team-link"
    token = c.post(team_link, headers=h).json()["token"]
    assert c.post(f"/api/invites/{token}", headers=i).status_code == 200
    assert con.execute("SELECT role, role_id FROM org_members WHERE org_id = ? AND user_id = ?",
                       (oid, invitee)).fetchone()[:] == ("member", None)

    member_role = {"name": "Helper", "color": "#2FBF71", "rights": ["door"]}
    made = c.post(roles, headers=h, json=member_role)
    assert made.status_code == 200
    helper = next(r for r in made.json()["roles"] if r["name"] == "Helper")
    helper_url = f"{roles}/{helper['id']}"
    assert c.patch(helper_url, headers=h, json={**member_role, "name": "Assistant"}).status_code == 200
    assert c.patch(f"{org}/members/{member}", headers=h, json={"roleId": helper["id"]}).status_code == 200
    assert c.patch(f"{org}/members/{member}", headers=h, json={"probation": True}).status_code == 200
    assert c.patch(f"{org}/members/{member}", headers=h, json={"probation": False}).status_code == 200

    head_role = {**member_role, "name": "Roster Lead", "rights": ["team"]}
    made = c.post(roles, headers=v, json=head_role)
    assert made.status_code == 200
    lead = next(r for r in made.json()["roles"] if r["name"] == "Roster Lead")
    assert lead["level"] == "head"
    assert c.post(roles, headers=h, json={**head_role, "name": "Another Lead"}).status_code == 403
    assert c.patch(f"{roles}/{lead['id']}", headers=h, json=member_role).status_code == 403
    assert c.patch(f"{org}/members/{member}", headers=h, json={"roleId": lead["id"]}).status_code == 403
    assert c.patch(f"{org}/members/{head}", headers=h, json={"roleId": lead["id"]}).status_code == 403
    vice_role = next(r for r in setup["roles"] if r["level"] == "vice")
    assert c.patch(f"{org}/members/{head}", headers=h, json={"roleId": vice_role["id"]}).status_code == 403
    assert c.patch(official_url, headers=h, json=off).status_code == 403
    for higher in (peer, vice):
        assert c.patch(f"{org}/members/{higher}", headers=h, json={"role": "member"}).status_code == 403
        assert c.post(f"{org}/members/{higher}/remove", headers=h, json={}).status_code == 403
        assert c.patch(f"{org}/members/{higher}", headers=h, json={"probation": False}).status_code == 403

    member_removal, peer_removal = (
        con.execute("INSERT INTO removal_requests (org_id, user_id, by_id, created_at) VALUES (?, ?, ?, 0)",
                    (oid, target, vice)).lastrowid for target in (member, peer))
    assert [r["id"] for r in c.get(f"{org}/team", headers=h).json()["removals"]] == [member_removal]
    assert c.post(f"/api/removals/{peer_removal}", headers=h, json={"approve": True}).status_code == 403
    assert c.post(f"/api/removals/{member_removal}", headers=h, json={"approve": True}).status_code == 204
    assert c.post(f"{org}/members/export", headers=h).status_code == 403
    assert c.post(f"{org}/members/{member}/back", headers=h).status_code == 403
    con.execute("INSERT INTO org_bans (org_id, user_id, by_id, created_at) VALUES (?, ?, ?, 0)", (oid, member, president))
    assert c.delete(f"{org}/bans/{member}", headers=h).status_code == 403
    post = {"title": "Club news", "body": "The club meets on Friday."}
    assert c.post(f"{org}/posts", headers=h, json={**post, "tag": "important"}).status_code == 403
    ordinary = c.post(f"{org}/posts", headers=h, json=post)
    assert ordinary.status_code == 200
    assert c.patch(f"/api/posts/{ordinary.json()['id']}", headers=h, json={"tag": "important"}).status_code == 403
    assert c.patch(org, headers=h, json={"recruiting": False}).status_code == 403

    assert c.patch(official_url, headers=v, json=off).status_code == 200
    assert c.get(applications, headers=h).status_code == 403
    assert c.post(f"/api/join-requests/{request}/accept", headers=h).status_code == 403
    assert c.post(team_link, headers=h).status_code == 403
    assert c.delete(team_link, headers=h).status_code == 403
    assert c.post(f"/api/invites/{token}", headers=a).status_code == 404
    assert c.post(team_link, headers=v).json()["token"] != token
    assert c.post(roles, headers=h, json=member_role).status_code == 403
    assert c.patch(f"{org}/members/{invitee}", headers=h, json={"roleId": helper["id"]}).status_code == 403
    assert c.patch(f"{org}/members/{invitee}", headers=h, json={"probation": False}).status_code == 403
    assert c.post(f"{org}/members/{invitee}/remove", headers=h, json={}).json() == {"done": False}
    assert "removals" not in c.get(f"{org}/team", headers=h).json()


def test_legacy_roster_role_stays_vice(env, con):
    c, _ = env
    president = login(c, 20, "pres")["id"]
    officer = login(c, 21, "officer")["id"]
    oid = new_club(con, "Chess", True, president, (officer, "vice"))
    rid = con.execute("""INSERT INTO org_roles (org_id, name, color, level, rights, created_at)
        VALUES (?, 'Roster Lead', '#2FBF71', 'vice', 'profile', 0)""", (oid,)).lastrowid
    con.execute("UPDATE org_members SET role_id = ? WHERE org_id = ? AND user_id = ?", (rid, oid, officer))
    r = c.patch(f"/api/orgs/{oid}/roles/{rid}", headers=tma(20),
                json={"name": "Roster Manager", "color": "#2FBF71", "rights": ["team"]})
    assert r.status_code == 200
    role = next(r for r in r.json()["roles"] if r["id"] == rid)
    assert (role["nameEn"], role["level"], role["rights"]) == ("Roster Manager", "vice", ["door", "team"])
    assert con.execute("SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", (oid, officer)).fetchone()[0] == "vice"


def test_volunteers(env, con):
    """Volunteers: an event asks for N, maybe not year 1; a student applies with a "why", the organizer
    says yes or no and the bot tells them; no more yeses than places."""
    c, cfg = env
    for uid, name in ((20, "pres"), (21, "ali"), (22, "bota"), (23, "dan")):
        login(c, uid, name)
    oid = logic.create_org(con, None, "Chess", "CH", "crown_3d", False)
    ids = {tg: con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0] for tg in (20, 21, 22, 23)}
    logic.set_role(con, None, ids[20], oid, "president", "test")
    con.execute("UPDATE students SET course = 1, student_id = printf('%02dB%07d', ?, user_id) WHERE user_id = ?", (INTAKE % 100, ids[23]))
    ev = {"title": "Open day", "place": "Atrium", "startsAt": int(time.time()) + 7 * 86400, "emoji": "crown_3d", "color": "#3B6BFF",
          "seats": 50, "volunteers": 1, "volunteersSenior": True}
    e = c.post(f"/api/orgs/{oid}/events", headers=tma(20), json=ev).json()
    assert c.post(f"/api/events/{e['id']}/publish", headers=tma(20)).status_code == 200
    assert c.post(f"/api/events/{e['id']}/volunteer", headers=tma(23), json={}).status_code == 403          # year 1
    r = c.post(f"/api/events/{e['id']}/volunteer", headers=tma(21), json={"note": "I helped last year"}).json()
    assert r["volunteers"]["mine"] == "asked" and "asked" not in r["volunteers"]                              # a student sees no counts of others waiting
    assert c.post(f"/api/events/{e['id']}/volunteer", headers=tma(22), json={}).status_code == 200
    assert c.get(f"/api/events/{e['id']}/volunteers", headers=tma(21)).status_code == 403
    lst = c.get(f"/api/events/{e['id']}/volunteers", headers=tma(20)).json()
    assert [x["note"] for x in lst] == ["I helped last year", ""] and lst[0]["fullName"]
    assert c.put(f"/api/events/{e['id']}/volunteers/{ids[21]}", headers=tma(20), json={"yes": True}).status_code == 200
    assert c.put(f"/api/events/{e['id']}/volunteers/{ids[22]}", headers=tma(20), json={"yes": True}).status_code == 409   # one place
    assert c.put(f"/api/events/{e['id']}/volunteers/{ids[22]}", headers=tma(20), json={"yes": False}).status_code == 200
    assert {r[0] for r in con.execute("SELECT kind FROM bot_outbox WHERE kind LIKE 'volunteer_%'")} == {"volunteer_yes", "volunteer_no"}
    con.execute("UPDATE bot_outbox SET ref = ref || ':earlier' WHERE kind = 'volunteer_yes'")  # as if a second ago
    assert c.put(f"/api/events/{e['id']}/volunteers/{ids[21]}", headers=tma(20), json={"yes": True}).status_code == 200  # a double tap
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'volunteer_yes'").fetchone()[0] == 1  # told once
    c.delete(f"/api/events/{e['id']}/volunteer", headers=tma(22))                                            # a "no" may withdraw
    assert c.post(f"/api/events/{e['id']}/volunteer", headers=tma(22), json={}).status_code == 409           # full: no new ask
    c.delete(f"/api/events/{e['id']}/volunteer", headers=tma(21))                                            # the place opens
    assert c.post(f"/api/events/{e['id']}/volunteer", headers=tma(22), json={"note": "again"}).status_code == 200  # and apply again
    assert [tuple(r) for r in con.execute("SELECT status, note FROM volunteers WHERE event_id = ? AND user_id = ?", (e["id"], ids[22]))] == [("asked", "again")]
    assert c.get(f"/api/events/{e['id']}", headers=tma(20)).json()["volunteers"] == {"need": 1, "senior": True, "taken": 0, "mine": None, "asked": 1}
    for _ in range(4):  # withdraw and apply again: six applies in 10 min, then the organizer's list is left alone
        c.delete(f"/api/events/{e['id']}/volunteer", headers=tma(22))
        c.post(f"/api/events/{e['id']}/volunteer", headers=tma(22), json={})
    assert c.delete(f"/api/events/{e['id']}/volunteer", headers=tma(22)).status_code == 200
    assert c.post(f"/api/events/{e['id']}/volunteer", headers=tma(22), json={}).status_code == 429


def test_transfer_to_someone_who_left_a_moment_ago(env, con, monkeypatch):
    """The new President leaves just before the hand-over takes the lock: the club keeps its President, never none."""
    from helpers import racing
    from kbtu.logic import teams
    c, cfg = env
    ids = {n: login(c, i, n)["id"] for i, n in ((20, "pres"), (21, "vice"))}
    it_club(con, ids["pres"], (ids["vice"], "vice"))
    racing(monkeypatch, teams, lambda con: con.execute("DELETE FROM org_members WHERE user_id = ?", (ids["vice"],)))
    assert c.post("/api/orgs/1/transfer", headers=tma(20, "Pres"), json={"userId": ids["vice"]}).status_code == 404
    assert con.execute("SELECT role FROM org_members WHERE org_id = 1 AND user_id = ?", (ids["pres"],)).fetchone()[0] == "president"


def test_department_with_meeting_cannot_be_deleted(env, con):
    c, cfg = env
    president = login(c, 20, "pres")["id"]
    it_club(con, president)
    tid = con.execute("INSERT INTO org_tags (org_id, name, color, department, created_at) VALUES (1, 'Design', '#123456', 1, 0)").lastrowid
    eid = ev_row(con, visibility="members", meeting=1, meeting_tag=tid)
    response = c.delete(f"/api/orgs/1/tags/{tid}", headers=tma(20))
    assert response.status_code == 409
    assert con.execute("SELECT meeting_tag FROM events WHERE id = ?", (eid,)).fetchone()[0] == tid
    assert con.execute("SELECT 1 FROM org_tags WHERE id = ?", (tid,)).fetchone()
    con.execute("UPDATE events SET starts_at = 1000, ends_at = 2000 WHERE id = ?", (eid,))  # held: it no longer blocks, and stays closed
    assert c.delete(f"/api/orgs/1/tags/{tid}", headers=tma(20)).status_code == 200
    assert tuple(con.execute("SELECT meeting_tag, for_board FROM events WHERE id = ?", (eid,)).fetchone()) == (None, 1)
