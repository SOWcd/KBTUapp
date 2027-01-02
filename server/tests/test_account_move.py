"""Account recovery ends previous access and uses only the latest fresh sign-in."""
import asyncio
import base64
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import admin, app as server, config, bot, bot_dm, checkin, db, logic, media, msauth, portal, receipt, roll, texts
from kbtu.logic.account import signin
from kbtu.logic import evcal
from kbtu.routes.shared import Setup
from test_core import delete_now, env, ev_row, it_club, login, tma  # noqa: F401
from test_apple import apple_in, phone, proof  # noqa: F401
from test_web_auth import ORIGIN, WEB


def accounts(c, con):
    old = login(c, 30, "lost")["id"]
    new = c.get("/api/me", headers=tma(31)).json()["id"]
    con.execute("UPDATE students SET ms_oid = 'oid-lost' WHERE user_id = ?", (old,))
    who = {"oid": "oid-lost", "email": "lost@kbtu.kz", "first": "Lost", "last": "One", "profile": {}}
    return old, new, who


def claim(c, con, uid, who, tg=31):
    secret = logic.ms_hold(con, uid, who)
    assert c.post("/api/ms/claim", headers=tma(tg), json={"claim": secret}).status_code == 200


def tok(con, uid):
    """The pending offer's one-time token, as the rebind screen has it from /api/me"""
    return (signin.ms_move_pending(con, uid) or {}).get("token", "")


def move(c, con, tg=31, **body):
    uid = con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]
    return c.post("/api/ms/move", headers=tma(tg), json={"token": tok(con, uid), **body})


def test_latest_sign_in_replaces_move_and_registration(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    other = {**who, "oid": "oid-new", "email": "new@kbtu.kz"}
    claim(c, con, new, who)
    claim(c, con, new, other)
    me = c.get("/api/me", headers=tma(31)).json()
    assert not me["msMove"] and me["msPending"]["email"] == other["email"]
    assert move(c, con).status_code == 403
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old
    claim(c, con, new, who)
    me = c.get("/api/me", headers=tma(31)).json()
    assert me["msMove"] and me["msPending"] is None
    assert move(c, con).status_code == 204


def test_a_friends_no_naming_the_new_row_does_not_stop_the_move(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    login(c, 32, "ben")
    for asker in (new, old):  # the empty row of the new Telegram, then a student
        assert c.post("/api/friends/contact/999999999/answer", headers=tma(32), json={"yes": False, "asker": asker}).status_code == 204
    assert [r[0] for r in con.execute("SELECT asker_id FROM friend_contact_holds")] == [old]
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert c.get("/api/me", headers=tma(31)).json()["id"] == old


def test_recovery_revokes_apple_login(phone, con):
    c, _ = phone
    old, new, who = accounts(c, con)
    assert c.post("/api/me/logins/apple", headers=tma(30), json=proof("old-holder")).status_code == 204
    holder = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(holder, proof("old-holder")).status_code == 204
    assert holder.get("/api/me", headers=WEB).json()["id"] == old
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert holder.get("/api/me", headers=WEB).status_code == 401
    assert apple_in(holder, proof("old-holder")).status_code == 204
    assert holder.get("/api/me", headers=WEB).json()["id"] != old
    assert not logic.apple.logins(con, old)["apple"]


def test_apple_link_waiting_during_recovery_is_refused(phone, con, monkeypatch):
    c, _ = phone
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    subject = logic.apple.subject

    def after_recovery(*args):
        sub = subject(*args)
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return sub

    monkeypatch.setattr(logic.apple, "subject", after_recovery)
    r = c.post("/api/me/logins/apple", headers=tma(30), json=proof("late-link"))
    assert r.status_code == 403
    assert logic.apple.owner(con, "late-link") is None
    assert c.get("/api/me", headers=tma(31)).json()["id"] == old


def test_recovery_revokes_calendar_and_badge(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    calendar = c.post("/api/me/calendar", headers=tma(30)).json()
    feed = urlsplit(calendar["feed"]).path
    badge = "u_" + c.get("/api/me", headers=tma(30)).json()["qr"]
    assert c.get(feed).status_code == 200
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert c.get(feed).status_code == 404
    assert c.get(urlsplit(calendar["page"]).path).status_code == 404
    fresh = c.post("/api/me/calendar", headers=tma(31)).json()
    assert fresh != calendar and c.get(urlsplit(fresh["feed"]).path).status_code == 200
    scanner = login(c, 32, "scanner")["id"]
    sid = checkin.new(con, "Test", [])
    con.execute("UPDATE qr_sessions SET started_at = ? WHERE id = ?", (logic.now(), sid))
    v = logic.Viewer(scanner, "admin", True)
    with pytest.raises(logic.ApiError) as refused:
        checkin.badge(con, v, sid, badge)
    assert refused.value.message == "badge"
    fresh_badge = "u_" + c.get("/api/me", headers=tma(31)).json()["qr"]
    assert checkin.badge(con, v, sid, fresh_badge)["done"]


def test_calendar_feed_revoked_during_rendering(env, con, monkeypatch):
    c, _ = env
    _, new, who = accounts(c, con)
    url = c.post("/api/me/calendar", headers=tma(30)).json()["feed"]
    feed = urlsplit(url).path
    claim(c, con, new, who)
    calendar = evcal._calendar

    def after_recovery(*args):
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return calendar(*args)

    assert c.get(feed).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(evcal, "_calendar", after_recovery)
        assert c.get(feed).status_code == 404
    fresh = c.post("/api/me/calendar", headers=tma(31)).json()["feed"]
    assert c.get(urlsplit(fresh).path).status_code == 200


@pytest.mark.parametrize("during", [False, True])
def test_recovery_revokes_csv_download_links(env, con, monkeypatch, during):
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    sid = checkin.new(con, "Meeting", [], 1)
    claim(c, con, new, who)
    url = c.post(f"/api/screens/{sid}/csv", headers=tma(30)).json()["url"]
    assert c.get(url).status_code == 200
    assert c.get(url.replace(f"u={old}&", f"u={new}&")).status_code == 403
    assert c.get(url.replace(f"u={old}&", "")).status_code == 403
    with monkeypatch.context() as patch:
        if during:
            hand_rows = checkin._hand_rows

            def after_recovery(*args):
                signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
                return hand_rows(*args)

            patch.setattr(checkin, "_hand_rows", after_recovery)
        else:
            assert move(c, con).status_code == 204
        assert c.get(url).status_code == 403
    fresh = c.post(f"/api/screens/{sid}/csv", headers=tma(31)).json()["url"]
    assert c.get(fresh).status_code == 200


@pytest.mark.parametrize("method, endpoint, function", [("GET", "/api/me", "me"), ("PATCH", "/api/me", "update_me"),
                                                      ("POST", "/api/me/calendar", "cal_token"), ("GET", "/api/events/1", "event")])
def test_credentials_read_during_recovery_are_refused(env, con, monkeypatch, method, endpoint, function):
    c, _ = env
    old, new, who = accounts(c, con)
    if function == "event":
        pres = login(c, 32, "pres")["id"]
        it_club(con, pres)
        ev_row(con)
        con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (1, ?, 'going', '1-ABCD', 0, 0)", (old,))
    claim(c, con, new, who)
    original = getattr(logic, function)

    def after_recovery(*args, **kwargs):
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(logic, function, after_recovery)
        r = c.request(method, endpoint, headers=tma(30), json={})
    assert r.status_code == 403
    assert c.get("/api/me", headers=tma(31)).json()["id"] == old


@pytest.mark.parametrize("method, endpoint, function, body", [
    ("PATCH", "/api/me", "update_me", {"bio": "Old holder's edit"}),
    ("POST", "/api/me/delete", "ask_delete", {"photos": True}),
])
def test_writes_waiting_during_recovery_are_refused(env, con, monkeypatch, method, endpoint, function, body):
    c, _ = env
    old, new, who = accounts(c, con)
    before = dict(con.execute("SELECT bio, delete_at FROM users WHERE id = ?", (old,)).fetchone())
    claim(c, con, new, who)
    original = getattr(logic, function)

    def after_recovery(*args, **kwargs):
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(logic, function, after_recovery)
        assert c.request(method, endpoint, headers=tma(30), json=body).status_code == 403
    assert dict(con.execute("SELECT bio, delete_at FROM users WHERE id = ?", (old,)).fetchone()) == before
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"delphotos:{old}",)).fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'delete_soon'").fetchone()


def test_telegram_refresh_waiting_during_recovery_keeps_profiles_separate(env, con, monkeypatch):
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    profile = tuple(con.execute("SELECT tg_username, tg_first_name FROM users WHERE id = ?", (new,)).fetchone())
    maybe = db.maybe

    def after_recovery(connection, fn, *args, **kwargs):
        if fn.__name__ == "fresh_seen":
            signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return maybe(connection, fn, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(db, "maybe", after_recovery)
        v = server._upsert(con, {"id": 30, "first_name": "Old holder", "username": "old_holder"}, frozenset())
    assert v.id == new and not v.student
    assert tuple(con.execute("SELECT tg_username, tg_first_name FROM users WHERE id = ?", (old,)).fetchone()) == profile


def test_calendar_reset_waiting_during_recovery_is_refused(env, con, monkeypatch):
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    reset = logic.reset_cal_token

    def after_recovery(*args):
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        con.execute("UPDATE users SET cal_token = 'new-calendar' WHERE id = ?", (old,))
        return reset(*args)

    monkeypatch.setattr(logic, "reset_cal_token", after_recovery)
    assert c.delete("/api/me/calendar", headers=tma(30)).status_code == 403
    assert con.execute("SELECT cal_token FROM users WHERE id = ?", (old,)).fetchone()[0] == "new-calendar"


@pytest.mark.parametrize("status", ["going", "hold", "waitlist"])
def test_recovery_rotates_tickets_without_changing_the_seat(env, con, status):
    c, _ = env
    old, new, who = accounts(c, con)
    pres = login(c, 32, "pres")["id"]
    it_club(con, pres)
    eid = ev_row(con, start=logic.now() - 60, ends=logic.now() + 3600)
    con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at,
        hold_until, phone_shared, note) VALUES (?, ?, ?, '1-ABCD', 1, 2, ?, 1, 'Keep this seat')""",
                (eid, old, status, logic.now() + 600))
    before = dict(con.execute("SELECT * FROM registrations WHERE user_id = ?", (old,)).fetchone())
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    after = dict(con.execute("SELECT * FROM registrations WHERE id = ?", (before["id"],)).fetchone())
    fresh = after.pop("ticket_code")
    assert fresh != before.pop("ticket_code")
    assert after == before
    assert con.execute("SELECT 1 FROM retired_tickets WHERE ticket_code = '1-ABCD' AND event_id = ?", (eid,)).fetchone()
    assert c.post(f"/api/events/{eid}/door-open", headers=tma(32)).status_code == 200
    scan = lambda code: c.post(f"/api/events/{eid}/checkin", headers=tma(32), json={"code": code}).json()  # noqa: E731
    assert scan("KBTUABCD")["result"] == "not_found"
    # A held or waitlisted seat can be admitted later using the new credential.
    con.execute("UPDATE registrations SET status = 'going' WHERE id = ?", (before["id"],))
    assert scan("KBTU" + fresh.split("-", 1)[1])["result"] == "ok"


def ms_token(**over):
    # as Entra issues them: iat backdated by msauth.SKEW, so a sign-in finished seconds after its link still counts
    claims = {"tid": msauth.KBTU, "appid": msauth.CLIENT, "iat": logic.now() - msauth.SKEW, "exp": logic.now() + 3600,
              "uti": secrets.token_hex(12), **over}
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"h.{body}.s"


@pytest.mark.parametrize("kind", ["replayed", "signature_encoding", "stale", "before_start", "missing_iat", "future", "expired"])
def test_move_requires_fresh_single_use_microsoft_token(env, con, monkeypatch, kind):
    c, cfg = env
    old, new, who = accounts(c, con)

    async def graph(*args, **kwargs):
        return httpx.Response(200, json={"id": who["oid"], "userPrincipalName": who["email"]})

    monkeypatch.setattr(httpx.AsyncClient, "get", graph)
    changes = {"stale": {"iat": logic.now() - msauth.TTL - 1}, "before_start": {"iat": logic.now() - msauth.SKEW - 120}, "missing_iat": {"iat": None},
               "future": {"iat": logic.now() + 120}, "expired": {"exp": logic.now() - 1}}
    token = ms_token(**changes.get(kind, {}))
    if kind in ("replayed", "signature_encoding"):
        held = c.post("/api/ms/finish", json={"state": msauth.state_for(cfg.token_key, old, 30), "token": token})
        assert held.status_code == 200
        assert c.post("/api/ms/claim", headers=tma(30), json=held.json()).status_code == 200
        if kind == "signature_encoding":
            token += "="  # the same signed header/payload, even when Graph accepts another signature spelling
    r = c.post("/api/ms/finish", json={"state": msauth.state_for(cfg.token_key, new, 31), "token": token})
    assert r.status_code == 403
    assert not c.get("/api/me", headers=tma(31)).json()["msMove"]
    assert move(c, con).status_code == 403
    held = c.post("/api/ms/finish", json={"state": msauth.state_for(cfg.token_key, new, 31), "token": ms_token()})
    assert held.status_code == 200
    assert c.post("/api/ms/claim", headers=tma(31), json=held.json()).status_code == 200
    assert move(c, con).status_code == 204


def test_competing_moves_commit_once(env, con):
    c, cfg = env
    old, new, who = accounts(c, con)
    third = c.get("/api/me", headers=tma(32)).json()["id"]
    claim(c, con, new, who)
    claim(c, con, third, who, tg=32)
    ready = Barrier(2)

    def move(uid):
        with db.connect(cfg.db_path) as other:
            ready.wait(timeout=10)
            try:
                signin.ms_move(other, logic.Viewer(uid, "user", False), tok(other, uid))
                return "ok"
            except logic.ApiError as e:
                return e.message

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(move, (new, third))) == ["ms", "ok"]  # the loser's offer named the Telegram the account left
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'account_self_move'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'account_moved'").fetchone()[0] == 1
    assert c.get("/api/me", headers=tma(30)).json()["student"] is None
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] in (31, 32)


def test_spent_sign_in_link_does_not_call_graph_again(env, con, monkeypatch):
    c, cfg = env
    _, new, who = accounts(c, con)
    calls = []

    async def graph(*args, **kwargs):
        calls.append(1)
        return httpx.Response(200, json={"id": who["oid"], "userPrincipalName": who["email"]})

    monkeypatch.setattr(httpx.AsyncClient, "get", graph)
    state = msauth.state_for(cfg.token_key, new, 31)
    assert c.post("/api/ms/finish", json={"state": state, "token": ms_token()}).status_code == 200
    assert c.post("/api/ms/finish", json={"state": state, "token": ms_token()}).status_code == 403
    assert len(calls) == 1


@pytest.mark.parametrize("expires", ["state", "token"])
def test_sign_in_expiring_during_graph_request_is_refused(env, con, monkeypatch, expires):
    c, cfg = env
    _, new, who = accounts(c, con)
    now = logic.now()
    monkeypatch.setattr(msauth.time, "time", lambda: now)
    state = msauth.state_for(cfg.token_key, new, 31)
    if expires == "state":
        now += msauth.TTL - 1
    token = ms_token(exp=now + (1 if expires == "token" else 3600))

    async def graph(*args, **kwargs):
        nonlocal now
        now += 2
        return httpx.Response(200, json={"id": who["oid"], "userPrincipalName": who["email"]})

    monkeypatch.setattr(httpx.AsyncClient, "get", graph)
    assert c.post("/api/ms/finish", json={"state": state, "token": token}).status_code == 403
    assert not con.execute("SELECT 1 FROM meta WHERE key GLOB 'ms_claim:*'").fetchone()
    assert not con.execute("SELECT 1 FROM meta WHERE key GLOB 'ms_used:*'").fetchone()


@pytest.mark.parametrize("during_graph", [False, True])
def test_microsoft_link_stops_working_when_telegram_changes(env, con, monkeypatch, during_graph):
    c, _ = env
    _, new, who = accounts(c, con)
    url = c.post("/api/ms/start", headers=tma(30, "Old Telegram")).json()["url"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    browser = TestClient(c.app, base_url="https://testserver")
    assert "code_challenge=" in browser.get("/ms/go", params={"state": state}, follow_redirects=False).headers["location"]
    assert browser.get("/api/ms/verifier", params={"state": state}).json()["name"] == "Old Telegram"
    claim(c, con, new, who)
    requested = False

    async def graph(*args, **kwargs):
        nonlocal requested
        requested = True
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return httpx.Response(200, json={"id": who["oid"], "userPrincipalName": who["email"]})

    monkeypatch.setattr(httpx.AsyncClient, "get", graph)
    if not during_graph:
        assert move(c, con).status_code == 204
    assert browser.post("/api/ms/finish", json={"state": state, "token": ms_token()}).status_code == 403
    assert requested == during_graph
    assert browser.get("/api/ms/verifier", params={"state": state}).status_code == 404
    assert browser.get("/ms/go", params={"state": state}, follow_redirects=False).headers["location"] == "/ms.html"
    assert not con.execute("SELECT 1 FROM meta WHERE key GLOB 'ms_claim:*'").fetchone()


@pytest.mark.parametrize("kind", ["staff", "banned", "target_student", "target_identity", "dmp"])
def test_recovery_rechecks_source_and_target_before_moving(env, con, kind):
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    if kind == "staff":
        con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (old,))
    elif kind == "banned":
        con.execute("UPDATE users SET banned_at = ? WHERE id = ?", (logic.now(), old))
    elif kind == "target_student":
        login(c, 31, "new")
    elif kind == "target_identity":
        con.execute("INSERT INTO identities (provider, subject, user_id, consent, created_at) VALUES ('apple', 'other', ?, '1', 0)", (new,))
    else:
        con.execute("INSERT INTO dmp_list (tg_id, added_at) VALUES (31, 0)")
    assert move(c, con).status_code in (403, 409)
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 30
    assert not con.execute("SELECT 1 FROM audit_log WHERE action = 'account_self_move'").fetchone()


def give(con, uid: int, right: str) -> None:
    """One right over other people's data to this account; it_club made org 1 with it as the President"""
    con.execute({
        "dmp": "UPDATE orgs SET can_oversee = 1", "dmphead": "UPDATE orgs SET can_oversee = 1", "broadcast": "UPDATE orgs SET can_broadcast = 1",
        "akohead": "INSERT INTO ako_programs (org_id, key, kind, info) VALUES (1, 'x', 'short', '{}')",
        "ako": f"INSERT INTO ako_reviewers (org_id, user_id) VALUES (1, {uid})",
        "minecraft": "UPDATE orgs SET slug = 'mc'",
        "ledger": f"INSERT INTO vol_access (org_id, user_id, at) VALUES (1, {uid}, 0)", "ledgervice": "UPDATE orgs SET slug = 'vol'",
        "appeals": f"INSERT INTO appeal_staff (user_id, at) VALUES ({uid}, 0)", "help": f"INSERT INTO help_staff (user_id, at) VALUES ({uid}, 0)",
        "dmplist": f"INSERT INTO dmp_list (tg_id, added_at) SELECT tg_id, 0 FROM users WHERE id = {uid}",
        "dmpname": "INSERT INTO dmp_list (tg_username, added_at) VALUES ('Lost_One', 0)",
        "staffok": f"INSERT INTO staff_ok (user_id, granted_at) VALUES ({uid}, 0)",
        "staff": f"UPDATE students SET consent_version = 'staff' WHERE user_id = {uid}",
        "staffid": f"UPDATE students SET student_id = 'staff{uid}' WHERE user_id = {uid}"}[right])
    con.execute("UPDATE users SET tg_username = 'lost_one' WHERE id = ?", (uid,))
    con.execute("UPDATE org_members SET role = ? WHERE org_id = 1 AND user_id = ?",
                ({"dmphead": "head", "akohead": "head", "broadcast": "head", "minecraft": "head", "ledgervice": "vice"}.get(right, "president" if right == "dmp" else "member"), uid))


RIGHTS = ("dmp", "dmphead", "dmplist", "dmpname", "broadcast", "ako", "akohead", "ledger", "ledgervice", "minecraft", "appeals", "help", "staffok", "staff", "staffid")


@pytest.mark.parametrize("right", RIGHTS)
def test_a_password_alone_never_moves_rights_over_others(env, con, monkeypatch, right):
    c, _ = env
    monkeypatch.setattr(logic.vol, "ORG", "vol")
    monkeypatch.setattr(logic.mc_smp, "ORG", "mc")
    old, new, who = accounts(c, con)
    it_club(con, old)
    claim(c, con, new, who)
    give(con, old, right)  # after the offer: the rule reads it at the tap
    r = move(c, con)
    assert (r.status_code, r.json()["message"]) == (409, "move_refused")
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 30


def test_admissions_reading_given_before_the_membership_counts(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    give(con, old, "ako")
    con.execute("DELETE FROM org_members WHERE user_id = ?", (old,))
    claim(c, con, new, who)
    assert move(c, con).json()["message"] == "move_refused"


def test_a_thiefs_deletion_does_not_stop_the_undo(env, con):
    """Moved by a stolen password, then "Delete my account" from there: the owner's move back ends the deletion too"""
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert c.post("/api/me/delete", headers=tma(31), json={"photos": True}).status_code == 200
    claim(c, con, new, who, tg=30)  # the emptied row is on the old Telegram now
    assert move(c, con, tg=30).status_code == 204
    assert con.execute("SELECT tg_id, delete_at FROM users WHERE id = ?", (old,)).fetchone()[:] == (30, None)
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"delphotos:{old}",)).fetchone()


def test_the_undo_takes_back_rights_got_after_a_thiefs_move(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    give(con, old, "dmphead")
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).status_code == 204
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old
    claim(c, con, new, who)  # and never away again: the rule stands for every other Telegram
    assert move(c, con).json()["message"] == "move_refused"


def test_nothing_the_thief_does_stops_the_undo(env, con):
    """What the thief wrote about the old Telegram's row, or its owner got there meanwhile, used to refuse the move back"""
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    eid = ev_row(con)
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert c.post("/api/pymk/dismiss", headers=tma(31), json={"id": new}).status_code in (200, 204)
    con.execute("INSERT INTO friend_requests (from_id, to_id, created_at) VALUES (?, ?, 0)", (old, new))
    con.execute("INSERT INTO tgc_comments (chat_id, msg_id, author_id, author_tg, body, created_at) VALUES (1, 1, ?, 30, 'Mine', 0)", (new,))
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 'T-1', 0, 0)", (eid, new))
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).status_code == 204
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old
    assert con.execute("SELECT user_id FROM registrations").fetchone()[0] == old  # the owner's own comes along
    assert tuple(con.execute("SELECT author_id, author_tg FROM tgc_comments").fetchone()) == (old, 30)
    for t in ("pymk_dismissed", "friend_requests"):
        assert not con.execute(f"SELECT 1 FROM {t}").fetchone()
    assert json.loads(con.execute("SELECT data FROM audit_log WHERE action = 'account_self_move' ORDER BY id DESC").fetchone()[0])["undo"] is True


def test_a_deletion_planted_before_the_move_does_not_erase_the_way_back(env, con):
    """Asked for by the thief's guest a week ahead: after the move it stood on the row with the owner's Telegram"""
    c, _ = env
    old, new, who = accounts(c, con)
    con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (logic.now() + 60, new))
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"delphotos:{new}",))
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert not con.execute("SELECT 1 FROM users WHERE delete_at IS NOT NULL").fetchone()
    assert not con.execute("SELECT 1 FROM meta WHERE key LIKE 'delphotos:%'").fetchone()
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).status_code == 204


def test_a_ban_the_thief_earned_stays_on_both(env, con):
    """On the account till the support lifts it, and on the Telegram that earned it: the undo is no way out of a ban"""
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    con.execute("UPDATE users SET banned_at = 1, ban_reason = 'spam' WHERE id = ?", (old,))
    logic.log_action(con, None, "ban", f"user:{old}", '{"reason": "spam", "admin": true}')
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).status_code == 204
    assert [tuple(r) for r in con.execute("SELECT id, tg_id, banned_at, ban_reason FROM users WHERE id IN (?, ?) ORDER BY tg_id", (old, new))] \
        == [(old, 30, 1, "spam"), (new, 31, 1, "spam")]
    assert c.get("/api/me", headers=tma(31)).status_code == 403
    assert json.loads(con.execute("SELECT data FROM audit_log WHERE action = 'ban' AND target = ?", (f"user:{new}",)).fetchone()[0])["admin"] is True


def test_the_supports_move_ends_the_hold_and_the_way_back(env, con, monkeypatch):
    """The support's word is the last: rights can be given again, and the first move's old Telegram has no undo any more"""
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    old, new, who = accounts(c, con)
    c.get("/api/me", headers=tma(32))
    claim(c, con, new, who)
    assert move(c, con).status_code == 204 and signin.just_moved(con, old)
    admin.main(["move", "31", "32", "--yes"])
    assert not signin.just_moved(con, old)
    give(con, old, "help")
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).json()["message"] == "move_refused"
    con.execute("DELETE FROM help_staff")
    assert move(c, con, tg=30).json()["message"] == "move_wait"  # nor with no rights: the month's move is spent
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 32


def test_the_password_does_not_undo_the_supports_move(env, con, monkeypatch):
    """With no move of its own that month either"""
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    old, new, who = accounts(c, con)
    c.get("/api/me", headers=tma(32))
    admin.main(["move", "30", "32", "--yes"])
    claim(c, con, new, who)
    assert move(c, con).json()["message"] == "move_wait"
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 32


def test_the_undo_ends_the_links_and_codes_made_meanwhile(env, con, monkeypatch):
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    ally = login(c, 33, "ally")["id"]
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    one_time = c.post("/api/orgs/1/invites", headers=tma(31), json={}).json()["token"]
    team = c.post("/api/orgs/1/team-link", headers=tma(31)).json()["token"]
    sid = checkin.new(con, "Meeting", [], 1)
    con.execute("INSERT INTO vol_hands (session_id, token, made_by, created_at) VALUES (?, 'x', ?, 0)", (sid, old))
    con.execute("""INSERT INTO mc_applications (user_id, org_id, nickname, discord, join_code, consent, consent_at, created_at, updated_at)
        VALUES (?, 1, 'Lost', 'lost', 'COPIED', 'mc1', 0, 0, 0)""", (old,))
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).status_code == 204
    for token in (one_time, team):
        with pytest.raises(logic.ApiError) as refused:
            logic.teams.accept_invite(con, logic.Viewer(ally, "user", True), token)
        assert refused.value.code == "not_found"
    assert con.execute("SELECT revoked_at FROM vol_hands").fetchone()[0]
    assert con.execute("SELECT join_code FROM mc_applications").fetchone()[0] != "COPIED"


def test_the_supports_move_ends_what_the_thief_linked_too(env, con, monkeypatch):
    """Past the three days the support moves it back: the thief's Apple ID, calendar link and Minecraft token stay out"""
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    old, new, who = accounts(c, con)
    it_club(con, old)
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    con.execute("INSERT INTO identities (provider, subject, user_id, consent, created_at) VALUES ('apple', 'thief', ?, '1', 0)", (old,))
    con.execute("INSERT INTO mc_sync_tokens (org_id, digest, created_by, created_at) VALUES (1, x'01', ?, 0)", (old,))
    con.execute("UPDATE users SET cal_token = 'copied' WHERE id = ?", (old,))
    admin.main(["move", "31", "30", "--yes"])
    assert tuple(con.execute("SELECT tg_id, cal_token FROM users WHERE id = ?", (old,)).fetchone()) == (30, None)
    assert not con.execute("SELECT 1 FROM identities").fetchone() and not con.execute("SELECT 1 FROM mc_sync_tokens").fetchone()


def test_a_dismissal_by_a_stranger_never_locks_a_telegram_out(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    login(c, 32, "stranger")
    assert c.post("/api/pymk/dismiss", headers=tma(32), json={"id": new}).status_code in (200, 204)
    claim(c, con, new, who)
    assert move(c, con).status_code == 204


def test_an_admin_not_promoted_yet_is_not_moved(env, con):
    _, cfg = env
    c = TestClient(server.create(replace(cfg, admins=frozenset({30}))))
    old, new, who = accounts(env[0], con)
    claim(c, con, new, who)
    r = move(c, con)
    assert (r.status_code, r.json()["message"]) == (409, "move_refused")
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 30


def test_the_app_gives_a_moved_account_no_rights_over_others(env, con, monkeypatch):
    """A KBTU password moved it this month: every way the app hands out such a right says no; moved back, yes"""
    c, _ = env
    monkeypatch.setattr(logic.vol, "ORG", "vol")
    pres, ann, boss = (login(c, tg, name)["id"] for tg, name in ((20, "pres"), (21, "ann"), (22, "boss")))
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE id = ?", (boss,))
    it_club(con, pres, (ann, "member"))
    con.execute("UPDATE orgs SET can_oversee = 1, slug = 'vol'")
    rid = con.execute("INSERT INTO org_roles (org_id, name, color, level, rights, src, created_at) VALUES (1, 'SMM', '#3B6BFF', 'member', '', 'en', 0)").lastrowid
    con.execute("UPDATE org_members SET role_id = ? WHERE user_id = ?", (rid, ann))
    logic.log_action(con, ann, "account_self_move", f"user:{ann}", "{}")
    assert c.post("/api/me/consent", headers=tma(20), json={"version": c.get("/api/me", headers=tma(20)).json()["consentNow"]}).status_code == 200  # the ledger asks it
    raised = {"name": "SMM", "color": "#3B6BFF", "rights": ["posts"]}
    for tg, method, path, body in ((20, "POST", "/api/orgs/1/transfer", {"userId": ann}), (20, "PATCH", f"/api/orgs/1/members/{ann}", {"role": "head"}),
                                   (20, "PATCH", f"/api/orgs/1/roles/{rid}", raised), (20, "POST", "/api/vol/access", {"user": ann, "on": True}),
                                   (22, "PUT", "/api/admin/orgs/1/role", {"userId": ann, "role": "vice"}), (22, "POST", "/api/admin/staff", {"userId": ann, "role": "moderator"})):
        r = c.request(method, path, headers=tma(tg), json=body)
        assert (r.status_code, r.json()["message"]) == (409, "just_moved"), path
    assert not signin.guarded(con, ann)
    logic.account.deletion._hand_over(con, pres)  # the President's account goes: the club is never handed to it
    assert con.execute("SELECT role FROM org_members WHERE user_id = ?", (ann,)).fetchone()[0] == "member"
    con.execute("DELETE FROM org_members WHERE user_id = ?", (boss,))
    con.execute("UPDATE org_members SET role = 'president' WHERE user_id = ?", (pres,))
    logic.set_role(con, None, ann, 1, "head", "cli")  # the support, by hand
    assert signin.guarded(con, ann)
    logic.set_role(con, None, ann, 1, "member", "cli")
    logic.log_action(con, ann, "account_self_move", f"user:{ann}", '{"undo": true}')
    assert c.patch(f"/api/orgs/1/members/{ann}", headers=tma(20), json={"role": "head"}).status_code == 200


def test_a_month_after_the_undo_nothing_is_held(env, con):
    """The thief's move left the month's window before the owner's undo did: the undo alone is no move"""
    c, _ = env
    ann = login(c, 21, "ann")["id"]
    logic.log_action(con, ann, "account_self_move", f"user:{ann}", '{"undo": true, "other": 77}')
    assert not signin.just_moved(con, ann)
    logic.log_action(con, ann, "account_self_move", f"user:{ann}", "{}")
    assert signin.just_moved(con, ann)


@pytest.mark.parametrize("club", ["own", "dmp", "ledger", "ako", "left"])
def test_everyone_else_still_recovers_a_lost_telegram(env, con, monkeypatch, club):
    """A club's own President, a plain member of DMP, AKO or the ledger's club, one whose reading ended with the membership"""
    c, _ = env
    monkeypatch.setattr(logic.vol, "ORG", "vol")
    old, new, who = accounts(c, con)
    it_club(con, old)
    if club != "own":
        give(con, old, {"dmp": "dmp", "ledger": "ledgervice", "ako": "akohead", "left": "ako"}[club])
        if club == "left":
            logic.teams._remove(con, None, 1, old, False, "team")
        else:
            con.execute("UPDATE org_members SET role = 'member'")
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert c.get("/api/me", headers=tma(31)).json()["id"] == old


@pytest.mark.parametrize("pending", ["claim", "move"])
def test_expired_sign_in_cannot_move_account(env, con, pending):
    c, _ = env
    old, new, who = accounts(c, con)
    secret = logic.ms_hold(con, new, who)
    if pending == "move":
        assert c.post("/api/ms/claim", headers=tma(31), json={"claim": secret}).status_code == 200
    key = f"ms_claim:{secret}" if pending == "claim" else f"ms_move:{new}"
    con.execute("UPDATE meta SET value = json_set(value, '$.at', ?) WHERE key = ?", (logic.now() - signin.MS_CLAIM_TTL - 1, key))
    if pending == "claim":
        assert c.post("/api/ms/claim", headers=tma(31), json={"claim": secret}).status_code == 403
    assert not c.get("/api/me", headers=tma(31)).json()["msMove"]
    assert move(c, con).status_code == 403
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old


def test_deleting_account_clears_pending_move(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    assert set(signin.ms_move_pending(con, new)) == {"oid", "at", "old_tg", "new_tg", "token", "join"}
    logic.account.delete_me(con, logic.Viewer(new, "user", False))
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"ms_move:{new}",)).fetchone()
    assert c.get("/api/me", headers=tma(31)).json()["id"] != new  # someone new to the app, with no move to finish
    assert move(c, con).status_code == 403
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old


def test_move_audit_failure_rolls_back_recovery(env, con, monkeypatch):
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    calendar = c.post("/api/me/calendar", headers=tma(30)).json()

    def fail(*args):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(logic.core, "log_action", fail)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        move(c, con)
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old
    assert c.get("/api/me", headers=tma(31)).json()["msMove"]
    assert c.get(urlsplit(calendar["feed"]).path).status_code == 200
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'account_moved'").fetchone()


def test_roll_export_waiting_during_recovery_sends_nothing(env, con, monkeypatch):
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    started = c.post("/api/roll", headers=tma(30), json={"org": 1, "title": "Meeting"})
    assert started.status_code == 200
    sid = started.json()["session"]
    claim(c, con, new, who)
    export, sent = roll.export, []

    def after_recovery(*args):
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return export(*args)

    async def send(*args):
        sent.append(args)

    monkeypatch.setattr(roll, "export", after_recovery)
    monkeypatch.setattr(Setup, "send_file", send)
    assert c.post(f"/api/roll/{sid}/csv", headers=tma(30)).status_code == 403
    assert not sent
    assert not con.execute("SELECT 1 FROM audit_log WHERE action = 'checkin_csv'").fetchone()


def test_roll_csv_revoked_after_export(env, con, monkeypatch):
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    start = c.post("/api/roll", headers=tma(30), json={"org": 1, "title": "Meeting"})
    assert start.status_code == 200
    url = f"/api/roll/{start.json()['session']}/csv"
    claim(c, con, new, who)
    render, sent = texts.roll_csv, []

    def after_recovery(*args):
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return render(*args)

    async def send(_cfg, _http, method, body, **kwargs):
        sent.append((method, body["chat_id"]))
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(bot, "_tg", send)
    with monkeypatch.context() as patch:
        patch.setattr(texts, "roll_csv", after_recovery)
        assert c.post(url, headers=tma(30)).status_code == 403
    assert not sent
    assert c.post(url, headers=tma(31)).status_code == 204
    assert sent == [("sendDocument", "31")]


def test_comment_claim_waiting_during_recovery_preserves_new_holders_text(env, con, monkeypatch):
    c, _ = env
    _, new, who = accounts(c, con)
    claim(c, con, new, who)
    take = logic.tgcomments.take_saved
    con.execute("INSERT INTO tgc_saved (tg_id, body, at) VALUES (31, 'Synthetic draft', ?)", (logic.now(),))

    def after_recovery(*args):
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return take(*args)

    with monkeypatch.context() as patch:
        patch.setattr(logic.tgcomments, "take_saved", after_recovery)
        assert c.post("/api/me/tg-comment", headers=tma(30)).status_code == 403
    assert con.execute("SELECT body FROM tgc_saved WHERE tg_id = 31").fetchone()[0] == "Synthetic draft"
    assert c.post("/api/me/tg-comment", headers=tma(31)).json()["body"] == "Synthetic draft"


@pytest.mark.parametrize("during", ["download", "match"])
def test_bot_schedule_waiting_during_recovery_cannot_change_account(env, con, monkeypatch, during):
    c, cfg = env
    monkeypatch.setattr(logic.account.schedules, "_day", lambda ts: "2026-11-10")  # the page's days are this term's
    old, new, who = accounts(c, con)
    con.execute("UPDATE students SET student_id = '24B000009' WHERE user_id = ?", (old,))
    before = [tuple(r) for r in con.execute("SELECT * FROM schedule_classes WHERE user_id = ?", (old,))]
    claim(c, con, new, who)
    lesson = portal.Lesson(1, "09:00", "10:00", "New class", "lecture", "305", "Test Teacher")
    week = portal.Week("Lost Testov", [lesson], "en", "24B000009", [(1, 2, 11)])
    monkeypatch.setattr(portal, "page_html", lambda data: "synthetic page")
    monkeypatch.setattr(portal, "parse", lambda page: week)

    def recover():
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))

    class Http:
        async def get(self, url, **kwargs):
            if url.endswith("/getFile"):
                return httpx.Response(200, json={"result": {"file_path": "page"}})
            if during == "download":
                recover()
            return httpx.Response(200, content=b"synthetic page")

    if during == "match":
        merge = logic.account.schedules._merge

        def after_recovery(*args):
            recover()
            return merge(*args)

        monkeypatch.setattr(logic.account.schedules, "_merge", after_recovery)
    msg = {"chat": {"id": 30, "type": "private"}, "document": {"file_id": "F", "file_name": "page.html"}}
    asyncio.run(bot_dm._schedule(cfg, Http(), con, msg))
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 31
    assert con.execute("SELECT student_id FROM students WHERE user_id = ?", (old,)).fetchone()[0] == "24B000009"
    assert [tuple(r) for r in con.execute("SELECT * FROM schedule_classes WHERE user_id = ?", (old,))] == before


def test_bot_receipt_waiting_during_recovery_is_discarded(env, con, monkeypatch):
    c, cfg = env
    old, new, who = accounts(c, con)
    pres = login(c, 32, "pres")["id"]
    it_club(con, pres)
    eid = ev_row(con, price=1000, pay_to_name="Dana S", pay_phone="+77011234567")
    con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, hold_until, created_at, updated_at)
        VALUES (?, ?, 'hold', '1-ABCD', ?, 0, 0)""", (eid, old, logic.now() + 600))
    claim(c, con, new, who)
    root = Path(cfg.db_path).resolve().parent / "receipts"
    root.mkdir(exist_ok=True)
    upload = root / "synthetic-receipt.jpg"

    class Http:
        async def get(self, url, **kwargs):
            return (httpx.Response(200, json={"result": {"file_path": "receipt"}}) if url.endswith("/getFile")
                    else httpx.Response(200, content=b"synthetic receipt"))

    def read(*args):
        upload.write_bytes(b"synthetic receipt")
        signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
        return {"path": upload.stem}, {}  # a saved picture's path is its stem (media.drop adds the extensions)

    def unexpected(*args, **kwargs):
        pytest.fail("the old Telegram's receipt reached the recovered account")

    monkeypatch.setattr(receipt, "take", read)
    monkeypatch.setattr(logic, "add_receipt", unexpected)
    msg = {"chat": {"id": 30, "type": "private"}, "document": {"file_id": "F", "mime_type": "application/pdf"}}
    asyncio.run(bot_dm._receipt(cfg, Http(), con, msg))
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 31
    assert con.execute("SELECT status FROM registrations WHERE user_id = ?", (old,)).fetchone()[0] == "hold"
    assert not con.execute("SELECT 1 FROM receipts").fetchone()
    assert not upload.exists()


@pytest.mark.parametrize("pending", [False, True])
def test_bot_chat_suggestion_waiting_during_recovery_is_discarded(env, con, monkeypatch, pending):
    c, cfg = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    url = "https://t.me/synthetic_chat"
    if pending:
        con.execute("INSERT INTO chats (title, kind, url, status, created_at) VALUES ('Test chat', 'group', ?, 'pending', 0)", (url,))
        asked = logic.chat_asked_too

        def after_recovery(*args, **kwargs):
            signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
            return asked(*args, **kwargs)

        monkeypatch.setattr(logic, "chat_asked_too", after_recovery)
    else:
        async def peek(*args):
            signin.ms_move(con, logic.Viewer(new, "user", False), tok(con, new))
            return {"ok": True, "title": "Test chat", "image": None, "members": 10}

        monkeypatch.setattr(media, "chat_peek", peek)
    msg = {"chat": {"id": 30, "type": "private"}, "date": logic.now(), "text": url}
    asyncio.run(bot_dm._suggest(cfg, None, con, msg))
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] == 31
    assert not con.execute("SELECT 1 FROM chats WHERE added_by = ?", (old,)).fetchone()
    assert not con.execute("SELECT 1 FROM chat_asks WHERE user_id = ?", (old,)).fetchone()


def test_rebind_screen_shows_whose_account_and_cancel_drops_it(env, con):
    """The rebind screen: the account's name and a masked mail, the offer's token; "Not now" ends the offer."""
    c, _ = env
    old, new, who = accounts(c, con)
    con.execute("UPDATE students SET email = 'lost_one@kbtu.kz' WHERE user_id = ?", (old,))
    claim(c, con, new, who)
    offer = c.get("/api/me", headers=tma(31)).json()["msMove"]
    s = con.execute("SELECT first_name, last_name FROM students WHERE user_id = ?", (old,)).fetchone()
    assert offer == {"name": f"{s[0]} {s[1]}", "mail": "l******e@kbtu.kz", "token": tok(con, new), "join": False, "apple": False}
    assert c.delete("/api/ms/move", headers=tma(31)).status_code == 204
    assert c.get("/api/me", headers=tma(31)).json()["msMove"] is None
    assert move(c, con).status_code == 403
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old


@pytest.mark.parametrize("bad", ["none", "wrong", "old_telegram_changed", "new_telegram_changed"])
def test_rebind_needs_this_offers_token_and_both_telegrams_unchanged(env, con, bad):
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    if bad == "old_telegram_changed":  # the account went to another Telegram meanwhile (the creator's admin move)
        con.execute("UPDATE users SET tg_id = 40 WHERE id = ?", (old,))
    if bad == "new_telegram_changed":
        con.execute("UPDATE users SET tg_id = 41 WHERE id = ?", (new,))
    tg = 41 if bad == "new_telegram_changed" else 31
    token = {"none": None, "wrong": "x" * 24}.get(bad, tok(con, new))
    r = c.post("/api/ms/move", headers=tma(tg), json={} if token is None else {"token": token})
    assert r.status_code == 403 and r.json()["message"] == "ms"
    assert con.execute("SELECT 1 FROM students WHERE user_id = ?", (old,)).fetchone()
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (old,)).fetchone()[0] in (30, 40)
    assert not con.execute("SELECT 1 FROM audit_log WHERE action = 'account_self_move'").fetchone()


def test_rebind_token_is_single_use_and_audited(env, con):
    c, _ = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    token = tok(con, new)
    assert c.post("/api/ms/move", headers=tma(31), json={"token": token}).status_code == 204
    assert c.post("/api/ms/move", headers=tma(31), json={"token": token}).status_code == 403
    row = con.execute("SELECT actor_id, target, data, at FROM audit_log WHERE action = 'account_self_move'").fetchone()
    assert row[:2] == (old, f"user:{old}") and row[3] >= logic.now() - 60
    assert json.loads(row[2]) == {"other": new, "old_tg": 30, "new_tg": 31, "ms_oid": "oid-lost"}


@pytest.mark.parametrize("deleted_tg", [30, 31])
def test_deleting_either_telegram_scrubs_rebind_audit(env, con, deleted_tg):
    c, cfg = env
    old, new, who = accounts(c, con)
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    unrelated = c.get("/api/me", headers=tma(32)).json()["id"]
    unrelated_data = json.dumps({"other": unrelated, "old_tg": 32, "new_tg": 33, "ms_oid": "oid-unrelated"})
    logic.log_action(con, unrelated, "account_self_move", f"user:{unrelated}", unrelated_data)
    policy = c.get("/api/me", headers=tma(deleted_tg)).json()["consentNow"]
    assert c.post("/api/me/consent", headers=tma(deleted_tg), json={"version": policy}).status_code == 200
    delete_now(c, cfg, tma(deleted_tg))
    row = con.execute("SELECT actor_id, target, data FROM audit_log WHERE action = 'account_self_move' ORDER BY id").fetchone()
    assert tuple(row) == ((old, f"user:{old}", "{}") if deleted_tg == 30 else (None, "user", "{}"))
    assert con.execute("SELECT data FROM audit_log WHERE action = 'account_self_move' AND target = ?", (f"user:{unrelated}",)).fetchone()[0] == unrelated_data


def test_rebind_folds_the_new_telegrams_own_row(env, con):
    """The new Telegram's own fresh row: its follows, saved events, reactions and blocks come into the account (what the
    account had already stays once); the old Telegram keeps the emptied row and nothing of either."""
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    eid = ev_row(con)
    third = c.get("/api/me", headers=tma(32)).json()["id"]
    for uid in (old, new):  # both follow the club: one row stays
        con.execute("INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) VALUES (?, 1, 0)", (uid,))
    con.execute("INSERT INTO saved_events (user_id, event_id, created_at) VALUES (?, ?, 0)", (new, eid))
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (new, third))
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (new, old))  # one blocked the other
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert c.get("/api/me", headers=tma(31)).json()["id"] == old
    assert con.execute("SELECT COUNT(*) FROM subscriptions WHERE user_id = ? AND org_id = 1", (old,)).fetchone()[0] == 1
    assert con.execute("SELECT 1 FROM saved_events WHERE user_id = ? AND event_id = ?", (old, eid)).fetchone()
    assert [tuple(r) for r in con.execute("SELECT user_id, blocked_id FROM blocks")] == [(old, third)]
    for t in ("subscriptions", "saved_events", "blocks"):
        assert not con.execute(f"SELECT 1 FROM {t} WHERE user_id = ?", (new,)).fetchone()
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (new,)).fetchone()[0] == 30


def test_rebind_refuses_when_the_new_row_holds_more(env, con):
    """Anything else the new Telegram's row holds of its own (a ticket here) is never dropped: the move is refused."""
    c, _ = env
    old, new, who = accounts(c, con)
    it_club(con, old)
    eid = ev_row(con)
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 'T-1', 0, 0)", (eid, new))
    claim(c, con, new, who)
    r = move(c, con)
    assert r.status_code == 409 and r.json()["message"] == "move_refused"
    assert con.execute("SELECT user_id FROM registrations WHERE ticket_code = 'T-1'").fetchone()[0] == new
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old


def test_a_game_number_stays_with_its_account_and_never_comes_with_the_undo(env, con):
    """GPA Quest's number (logic/gpaquest.py) is its account's: the move keeps it there, and the undo leaves the old
    Telegram's row its own (move.fold_into: a game number is never handed on)"""
    c, _ = env
    old, new, who = accounts(c, con)
    con.execute("INSERT INTO gpaquest_people (user_id, sub, version, at) VALUES (?, 'mine', 'gq2', 1)", (old,))
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert [tuple(r) for r in con.execute("SELECT user_id, sub FROM gpaquest_people")] == [(old, "mine")]
    con.execute("DELETE FROM gpaquest_people")  # taken back meanwhile; the row on the old Telegram got a number of its own
    con.execute("INSERT INTO gpaquest_people (user_id, sub, version, at) VALUES (?, 'theirs', 'gq2', 1)", (new,))
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).status_code == 204
    assert c.get("/api/me", headers=tma(30)).json()["id"] == old
    assert [tuple(r) for r in con.execute("SELECT user_id, sub FROM gpaquest_people")] == [(new, "theirs")]


def test_a_block_folded_in_ends_what_a_block_ends(env, con):
    """The new Telegram's own row had blocked someone the account was friends with: after the move they are friends no
    more and the pending request is gone, as after a fresh block (forum.block)."""
    c, _ = env
    old, new, who = accounts(c, con)
    ben = login(c, 32, "ben")["id"]
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 0)", (min(old, ben), max(old, ben)))
    con.execute("INSERT INTO friend_requests (from_id, to_id, created_at) VALUES (?, ?, 0)", (ben, old))
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (new, ben))
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    assert [tuple(r) for r in con.execute("SELECT user_id, blocked_id FROM blocks")] == [(old, ben)]
    assert not con.execute("SELECT 1 FROM friendships").fetchone()
    assert not con.execute("SELECT 1 FROM friend_requests WHERE status = 'pending'").fetchone()
    c.post(f"/api/friends/requests/{ben}/accept", headers=tma(30))  # nothing left to accept across the block
    assert not con.execute("SELECT 1 FROM friendships").fetchone()


def test_the_undo_keeps_a_friend_the_old_telegrams_row_made(env, con):
    """A friend made meanwhile on the old Telegram's row, whose id sits between the two: (ben, new) becomes (old, ben),
    never dropped for breaking a < b"""
    c, _ = env
    old = login(c, 30, "lost")["id"]
    ben = login(c, 32, "ben")["id"]
    new = c.get("/api/me", headers=tma(31)).json()["id"]
    assert old < ben < new
    con.execute("UPDATE students SET ms_oid = 'oid-lost' WHERE user_id = ?", (old,))
    who = {"oid": "oid-lost", "email": "lost@kbtu.kz", "first": "Lost", "last": "One", "profile": {}}
    claim(c, con, new, who)
    assert move(c, con).status_code == 204
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 7)", (ben, new))
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 8)", (old, new))  # with the account itself: nothing to keep
    claim(c, con, new, who, tg=30)
    assert move(c, con, tg=30).status_code == 204
    assert [tuple(r) for r in con.execute("SELECT a, b, created_at FROM friendships")] == [(old, ben, 7)]
