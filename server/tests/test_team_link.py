"""A club's member link for the whole team (logic.team_link): who belongs
to what, so each test tries to abuse them."""
from __future__ import annotations

import json

import httpx

from kbtu import app as server, auth, db, logic, roster
from helpers import BOT, env, it_club, login, set_clock, tma  # noqa: F401  (env: the fixture)


def _club(cfg, pres: int, **people: str):
    con = db.connect(cfg.db_path)
    it_club(con, pres)
    for uid, role in people.items():
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, ?, 0)", (int(uid[1:]), role))
    return con


def test_team_link(env, monkeypatch):
    """Many join by one link, as plain Members only; Vice+ make it; one per club (shared again, not replaced); 7 days;
    turned off early it's closed at once; guests, the banned and other clubs' tokens get nothing; every join audited."""
    c, cfg = env
    pres, vice, mem = login(c, 20, "pres"), login(c, 21, "vice"), login(c, 22, "mem")
    a, b, d, x = (login(c, 30 + i, n) for i, n in enumerate(("aaa", "bbb", "ddd", "xxx")))
    con = _club(cfg, pres["id"], **{f"u{vice['id']}": "vice", f"u{mem['id']}": "member"})
    P, V, M = tma(20, "Pres"), tma(21, "Vice"), tma(22, "Mem")
    assert c.post("/api/orgs/1/team-link", headers=M).status_code == 403                 # a plain member can't
    assert c.post("/api/orgs/1/team-link", headers=tma(30)).status_code == 403           # nor an outsider
    assert c.delete("/api/orgs/1/team-link", headers=M).status_code == 403               # nor turn it off
    t0 = logic.now()
    set_clock(monkeypatch, lambda: t0)                                                 # a second ticking by can't skew the TTL
    link = c.post("/api/orgs/1/team-link", headers=V).json()
    assert link["expiresAt"] - t0 == logic.teams.TEAM_LINK_TTL
    assert c.post("/api/orgs/1/team-link", headers=P).json() == link                     # one per club: the live one again
    assert c.get("/api/orgs/1/team", headers=P).json()["teamLink"] == {"expiresAt": link["expiresAt"]}
    assert "teamLink" not in c.get("/api/orgs/1/team", headers=M).json()            # members don't see it
    tok = link["token"]
    assert c.post(f"/api/invites/{tok}", headers=tma(99, "Guest")).status_code == 401   # signed-in KBTU students only
    for h in (tma(30), tma(31), tma(32)):                                              # many, not the first one only
        assert c.post(f"/api/invites/{tok}", headers=h).json()["id"] == 1
    assert c.post(f"/api/invites/{tok}", headers=tma(30)).status_code == 200            # opened twice: fine, nothing more
    roles = dict(con.execute("SELECT user_id, role FROM org_members WHERE org_id = 1").fetchall())
    assert [roles[p["id"]] for p in (a, b, d)] == ["member"] * 3 and roles[vice["id"]] == "vice"
    assert con.execute("SELECT used_by FROM org_invites WHERE token = ?", (tok,)).fetchone()[0] is None
    log = con.execute("SELECT actor_id, data FROM audit_log WHERE action = 'team_link_join' ORDER BY id").fetchall()
    assert [r[0] for r in log] == [a["id"], b["id"], d["id"]] and all(json.loads(r[1])["by"] == vice["id"] for r in log)
    assert [tuple(r) for r in con.execute("SELECT actor_id FROM audit_log WHERE action = 'team_link'")] == [(vice["id"],)]
    assert con.execute("SELECT COUNT(*) FROM bot_outbox").fetchone()[0] == 0              # nobody pinged
    # a member's role isn't given by a link, even if a row were tampered to say so
    con.execute("UPDATE org_invites SET role = 'president' WHERE token = ?", (tok,))
    assert c.post(f"/api/invites/{tok}", headers=tma(33)).status_code == 404
    con.execute("UPDATE org_invites SET role = 'member' WHERE token = ?", (tok,))
    # a ban outranks the link
    con.execute("INSERT OR IGNORE INTO org_bans (org_id, user_id, created_at) VALUES (1, ?, 0)", (d["id"],))
    con.execute("DELETE FROM org_members WHERE org_id = 1 AND user_id = ?", (d["id"],))
    assert c.post(f"/api/invites/{tok}", headers=tma(32)).status_code == 403
    # turned off: closed now, those in stay; the next one is a new token
    assert c.delete("/api/orgs/1/team-link", headers=P).status_code == 204
    assert c.post(f"/api/invites/{tok}", headers=tma(33)).status_code == 404
    assert c.get("/api/orgs/1/team", headers=P).json()["teamLink"] is None
    assert con.execute("SELECT COUNT(*) FROM org_members WHERE org_id = 1 AND user_id = ?", (a["id"],)).fetchone()[0] == 1
    fresh = c.post("/api/orgs/1/team-link", headers=P).json()["token"]
    assert fresh != tok
    assert con.execute("SELECT COUNT(*) FROM org_invites WHERE multi = 1 AND revoked_at IS NULL").fetchone()[0] == 1
    # 7 days
    later = logic.now() + logic.teams.TEAM_LINK_TTL + 1
    set_clock(monkeypatch, lambda: later)
    assert c.post(f"/api/invites/{fresh}", headers=tma(33)).status_code == 404
    assert c.post("/api/orgs/1/team-link", headers=P).json()["token"] != fresh           # an old one isn't "live"
    assert x["id"] not in dict(con.execute("SELECT user_id, role FROM org_members WHERE org_id = 1").fetchall())


def test_team_link_card(env, monkeypatch):
    """The card says it's for the whole team and until when; its button carries the club's one live link."""
    c, cfg = env
    pres, mem = login(c, 20, "pres"), login(c, 22, "mem")
    _club(cfg, pres["id"], **{f"u{mem['id']}": "member"})
    sent = []

    def telegram(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"id": "prep1"}})
    real = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(telegram)))
    tok = c.post("/api/orgs/1/team-link", headers=tma(20)).json()["token"]
    assert c.post("/api/share", headers=tma(20), json={"kind": "join", "id": 1, "many": True}).status_code == 200
    card = sent[-1]["result"]
    assert card["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"startapp=join_1_{tok}")
    text = card["input_message_content"]["message_text"]
    assert "IT Club" in text and "\u0434\u043e" in text.lower() and "http" not in text      # "until" its day, no bare link
    assert c.post("/api/share", headers=tma(22), json={"kind": "join", "id": 1, "many": True}).status_code == 403
    assert c.post("/api/share", headers=tma(20), json={"kind": "join", "id": 1}).status_code == 200   # the one-time card stays
    assert sent[-1]["result"]["reply_markup"]["inline_keyboard"][0][0]["url"].split("_")[-1] != tok


def test_team_link_back(env, monkeypatch):
    """Undo of turning the link off: the same token opens again, Vice+ only, only moments after, never over a newer one
    or past its end."""
    c, cfg = env
    pres, mem = login(c, 20, "pres"), login(c, 22, "mem")
    login(c, 30, "aaa"), login(c, 31, "bbb")
    _club(cfg, pres["id"], **{f"u{mem['id']}": "member"})
    P, M = tma(20, "Pres"), tma(22, "Mem")
    t0 = logic.now()
    set_clock(monkeypatch, lambda: t0)
    assert c.post("/api/orgs/1/team-link/back", headers=P).status_code == 404            # nothing turned off
    link = c.post("/api/orgs/1/team-link", headers=P).json()
    assert c.post("/api/orgs/1/team-link/back", headers=P).status_code == 404            # still on: nothing to undo
    assert c.delete("/api/orgs/1/team-link", headers=P).status_code == 204
    assert c.post("/api/orgs/1/team-link/back", headers=M).status_code == 403            # a member can't
    assert c.post("/api/orgs/1/team-link/back", headers=P).json() == {"expiresAt": link["expiresAt"]}
    assert c.post("/api/orgs/1/team-link", headers=P).json() == link                     # the same token, live again
    assert c.post(f"/api/invites/{link['token']}", headers=tma(30)).json()["id"] == 1
    # too late for the toast's Undo
    assert c.delete("/api/orgs/1/team-link", headers=P).status_code == 204
    set_clock(monkeypatch, lambda: t0 + logic.teams.TEAM_LINK_UNDO + 1)
    assert c.post("/api/orgs/1/team-link/back", headers=P).status_code == 404
    # a newer link made since: Undo brings back that one, the old token stays closed
    fresh = c.post("/api/orgs/1/team-link", headers=P).json()["token"]
    assert c.delete("/api/orgs/1/team-link", headers=P).status_code == 204
    assert c.post("/api/orgs/1/team-link/back", headers=P).status_code == 200
    assert c.post("/api/orgs/1/team-link", headers=P).json()["token"] == fresh
    assert c.post(f"/api/invites/{link['token']}", headers=tma(31)).status_code == 404




def test_links_of_a_removed_vice(env):
    """A Vice who made the team link and a one-time link, then removed and banned: neither lets anyone in, nor the Vice
    back. ponytail: no revocation on removal, the maker's right is checked when a link is opened."""
    c, cfg = env
    pres, vice = login(c, 20, "pres"), login(c, 21, "vice")
    login(c, 30, "aaa"), login(c, 31, "bbb")
    con = _club(cfg, pres["id"], **{f"u{vice['id']}": "vice"})
    V = tma(21, "Vice")
    team = c.post("/api/orgs/1/team-link", headers=V).json()["token"]
    once = c.post("/api/orgs/1/invites", headers=V).json()["token"]
    assert c.delete(f"/api/orgs/1/members/{vice['id']}", headers=tma(20, "Pres")).status_code == 204  # out, not banned
    assert c.post(f"/api/invites/{once}", headers=V).status_code == 404     # not back by their own leftover link
    assert c.post(f"/api/invites/{team}", headers=tma(30)).status_code == 404
    assert c.post(f"/api/invites/{once}", headers=tma(31)).status_code == 404
    assert con.execute("SELECT COUNT(*) FROM org_members WHERE org_id = 1").fetchone()[0] == 1


def test_president_link_of_a_demoted_admin(env, con):
    """An admin's President link, the admin then demoted: it makes nobody the President."""
    from kbtu import logic
    c, cfg = env
    boss, ali = login(c, 60, "boss"), login(c, 61, "ali")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'chess', 'club', 'Chess Club', 'CH', 'trophy_3d', 0)")
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (boss["id"],))
    token = logic.president_link(con, logic.Viewer(id=boss["id"], role="admin", student=True), 1)["token"]
    con.execute("UPDATE users SET role = 'user' WHERE id = ?", (boss["id"],))
    assert c.post(f"/api/invites/{token}", headers=tma(61, "Ali")).status_code == 404
    assert con.execute("SELECT COUNT(*) FROM org_members WHERE user_id = ?", (ali["id"],)).fetchone()[0] == 0


def test_presidency_invite_stays_closed_across_erasure(env):
    from kbtu import logic
    from test_core import delete_now
    c, cfg = env
    boss, ali, new = (login(c, i, name) for i, name in ((60, "boss"), (61, "ali"), (62, "new")))
    con = _club(cfg, boss["id"])
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (boss["id"],))
    token = logic.president_link(con, logic.Viewer(boss["id"], "admin", True), 1)["token"]
    assert c.post(f"/api/invites/{token}", headers=tma(61)).json()["myRole"] == "president"
    delete_now(c, cfg, tma(61))
    assert con.execute("SELECT used_by FROM org_invites WHERE token = ?", (token,)).fetchone()[0] is None
    assert c.post(f"/api/invites/{token}", headers=tma(62)).status_code == 404


def test_invite_waits_for_recipient_to_cancel_deletion(env):
    c, cfg = env
    boss = login(c, 60, "boss")
    login(c, 61, "ali")
    _club(cfg, boss["id"])
    token = c.post("/api/orgs/1/invites", headers=tma(60)).json()["token"]
    assert c.post("/api/me/delete", headers=tma(61)).status_code == 200
    assert c.post(f"/api/invites/{token}", headers=tma(61)).status_code == 403


def test_invitation_authority_checked_under_write_lock(env, monkeypatch):
    from kbtu import logic
    c, cfg = env
    pres, ali = login(c, 60, "pres"), login(c, 61, "ali")
    con = _club(cfg, pres["id"])
    recipient = logic.Viewer(ali["id"], "user", True)
    token = c.post("/api/orgs/1/invites", headers=tma(60)).json()["token"]
    read = logic.teams.one

    def checked_read(con, sql, *params):
        if "FROM org_invites" in sql or "FROM users" in sql:
            assert con.in_transaction
        return read(con, sql, *params)

    monkeypatch.setattr(logic.teams, "one", checked_read)
    assert logic.accept_invite(con, recipient, token)["myRole"] == "member"


def _tg(uid: int, username: str) -> dict:
    return {"Authorization": "tma " + auth.sign_init_data({"id": uid, "first_name": "X", "username": username}, BOT)}


def _row(**k) -> dict:
    return {"sheet": "S", "position": None, "title": None, "role": "member", "dept": None, "full_name": "Someone Else", "school": None,
            "year": None, "course": None, "city": None, "phone": None, "tg": None, "email": None, **k}


def _member(con, uid: int) -> str | None:
    r = con.execute("SELECT role FROM org_members WHERE org_id = 1 AND user_id = ?", (uid,)).fetchone()
    return r[0] if r else None


def test_roster_match_ignores_club_ban(env):
    """A banned student whose name and username match a newly loaded sheet row joins the club at once."""
    c, cfg = env
    pres, ali = login(c, 60, "pres"), login(c, 61, "ali")
    c.get("/api/me", headers=_tg(61, "ali_u"))
    con = _club(cfg, pres["id"])
    con.execute("INSERT INTO org_bans (org_id, user_id, by_id, created_at) VALUES (1, ?, ?, 0)", (ali["id"], pres["id"]))
    con.execute("UPDATE students SET email = 'ali@kbtu.kz' WHERE user_id = ?", (ali["id"],))
    roster.load(con, [_row(full_name="Ali Testov", email="ali@kbtu.kz", tg="ali_u", position="Head of SMM", title="Head of SMM", role="head")], {"S": "it"})
    assert _member(con, ali["id"]) is None, "a banned student joined the club (as a Head) by the roster load"


def test_roster_title_rights_above_role(env):
    """A sheet row "member, HR" where the club has its own Vice-level role named HR: the student joins as a Member
    holding that role's rights (team), a Member with the Vice's powers (role and role level out of step)."""
    c, cfg = env
    pres, ali = login(c, 60, "pres"), login(c, 61, "ali")
    c.get("/api/me", headers=_tg(61, "ali_u"))
    con = _club(cfg, pres["id"])
    assert c.post("/api/orgs/1/roles", headers=tma(60), json={"name": "HR", "color": "#112233", "rights": ["team", "profile"]}).status_code == 200
    con.execute("UPDATE students SET email = 'ali@kbtu.kz' WHERE user_id = ?", (ali["id"],))
    roster.load(con, [_row(full_name="Ali Testov", email="ali@kbtu.kz", tg="ali_u", position="HR", title="HR")], {"S": "it"})
    assert _member(con, ali["id"]) == "member"
    assert "team" not in logic.rights_of(con, ali["id"], 1), "a Member holds Roster through a mismatched role"
    assert c.post("/api/orgs/1/team-link", headers=tma(61)).status_code == 403


def test_delete_role_grants_level_rights(env):
    """A Vice who lacks 'people' deletes a Head-level role that carried 'events' only: its holder now has every Head
    right ('people', 'posts', 'casting'), rights no one gave them and the Vice doesn't have."""
    c, cfg = env
    pres, vice, mem = login(c, 20, "pres"), login(c, 21, "vice"), login(c, 22, "mem")
    con = _club(cfg, pres["id"], **{f"u{vice['id']}": "vice", f"u{mem['id']}": "member"})
    P = tma(20)
    roles = c.post("/api/orgs/1/roles", headers=P, json={"name": "Events", "color": "#112233", "rights": ["events"]}).json()["roles"]
    ev = next(r["id"] for r in roles if r["name"] == "Events")
    roles = c.post("/api/orgs/1/roles", headers=P, json={"name": "Gate", "color": "#112233", "rights": ["team", "profile"]}).json()["roles"]
    gate = next(r["id"] for r in roles if r["name"] == "Gate")
    assert c.patch(f"/api/orgs/1/members/{mem['id']}", headers=P, json={"roleId": ev}).status_code == 200
    assert c.patch(f"/api/orgs/1/members/{vice['id']}", headers=P, json={"roleId": gate}).status_code == 200
    assert "people" not in logic.rights_of(con, vice["id"], 1) and logic.rights_of(con, mem["id"], 1) == {"door", "events"}
    c.delete(f"/api/orgs/1/roles/{ev}", headers=tma(21))
    assert logic.rights_of(con, mem["id"], 1) <= {"door", "events"}, "deleting a role's name gave its holder more rights"


def test_roster_load_from_the_gate(env, monkeypatch, capsys):
    """The prod gate passes arguments only: `roster load --gz <b64 gzip {"rows", "map"}>` loads like the two files."""
    import base64
    import gzip
    import json
    from kbtu import admin, config
    monkeypatch.setattr(config, "load", lambda: env[1])
    row = {"sheet": "S", "full_name": "Test Person", "tg": "someone_x", "email": None, "phone": None, "position": "member",
           "role": "member", "title": None, "dept": None, "school": None, "course": None, "year": None, "city": None}
    blob = base64.b64encode(gzip.compress(json.dumps({"rows": [row], "map": {"S": {"new": {"name": "Gz Club", "short": "GZ"}}}}).encode())).decode()
    admin.main(["roster", "load", "--gz", blob])
    out = capsys.readouterr().out
    assert "rows 1, new 1, clubs made 1" in out
    admin.main(["roster", "load", "--gz", blob])  # again: nothing more
    assert "new 0" in capsys.readouterr().out


def test_roster_reload_never_refills_consumed_rows(env):
    """H2: a consumed row cannot restore cleared data or assign it to a recycled handle."""
    c, cfg = env
    pres, ali = login(c, 64, "pres"), login(c, 65, "ali")
    c.get("/api/me", headers=_tg(65, "ali_f"))
    con = _club(cfg, pres["id"])
    con.execute("UPDATE students SET email = 'alif@kbtu.kz', phone = NULL WHERE user_id = ?", (ali["id"],))
    con.execute("UPDATE users SET city = 'Shymkent' WHERE id = ?", (ali["id"],))
    row = _row(full_name="Ali Testov", email="alif@kbtu.kz", tg="ali_f")
    roster.load(con, [row], {"S": "it"})
    assert _member(con, ali["id"]) == "member"
    con.execute("UPDATE users SET city = NULL, tg_username = NULL WHERE id = ?", (ali["id"],))
    new_owner = login(c, 67, "new")
    c.get("/api/me", headers=_tg(67, "ali_f"))
    roster.load(con, [{**row, "phone": "+7 701 234 56 78", "city": "Almaty"}], {"S": "it"})
    profiles = con.execute("SELECT s.phone, u.city FROM users u JOIN students s ON s.user_id = u.id WHERE u.id IN (?, ?)", (ali["id"], new_owner["id"]))
    assert [tuple(r) for r in profiles] == [(None, None), (None, None)]


def test_roster_handle_only_match_still_requires_a_claim(env):
    """An existing role does not identify the owner of a different person's roster row."""
    c, cfg = env
    pres = login(c, 66, "pres")
    c.get("/api/me", headers=_tg(66, "boss_u"))
    con = _club(cfg, pres["id"])
    roster.load(con, [_row(full_name="Someone Else", tg="boss_u", position="President")], {"S": "it"})
    assert con.execute("SELECT 1 FROM roster_pending").fetchone()
    assert roster.asks(con, pres["id"])
    assert _member(con, pres["id"]) == "president"


def test_deleted_role_falls_back_to_the_official_one(env):
    """The President deletes a Head-level role: its holder keeps the club's official Head role and its rights (here
    events only), never every Head right the club took away from its Heads."""
    c, cfg = env
    pres, mem = login(c, 20, "pres"), login(c, 22, "mem")
    con = _club(cfg, pres["id"], **{f"u{mem['id']}": "member"})
    con.execute("INSERT INTO org_roles (id, org_id, name, color, level, created_at, rights, fixed) VALUES (7, 1, 'Head', '#111111', 'head', 0, 'events', 1)")
    P = tma(20)
    roles = c.post("/api/orgs/1/roles", headers=P, json={"name": "Events", "color": "#112233", "rights": ["events"]}).json()["roles"]
    ev = next(r["id"] for r in roles if r["name"] == "Events")
    assert c.patch(f"/api/orgs/1/members/{mem['id']}", headers=P, json={"roleId": ev}).status_code == 200
    assert c.delete(f"/api/orgs/1/roles/{ev}", headers=P).status_code == 200
    assert tuple(con.execute("SELECT role, role_id FROM org_members WHERE user_id = ?", (mem["id"],)).fetchone()) == ("head", 7)
    assert logic.rights_of(con, mem["id"], 1) == {"door", "events"}


def test_dead_team_link_is_replaced(env):
    """The team link of a Vice removed since lets nobody in: Studio neither shows it as live nor hands it out again."""
    c, cfg = env
    pres, vice = login(c, 20, "pres"), login(c, 21, "vice")
    login(c, 30, "aaa")
    con = _club(cfg, pres["id"], **{f"u{vice['id']}": "vice"})
    dead = c.post("/api/orgs/1/team-link", headers=tma(21, "Vice")).json()["token"]
    assert c.delete(f"/api/orgs/1/members/{vice['id']}", headers=tma(20, "Pres")).status_code == 204
    assert c.get("/api/orgs/1/team", headers=tma(20, "Pres")).json()["teamLink"] is None
    fresh = c.post("/api/orgs/1/team-link", headers=tma(20, "Pres")).json()["token"]
    assert fresh != dead
    assert c.post(f"/api/invites/{fresh}", headers=tma(30)).status_code == 200
