"""KBTU confirmed with Microsoft inside the iPhone app, with no Telegram: one KBTU person stays one account, and a sign-in
link sent to somebody else ties nothing (routes/signin.py, logic/account/signin.py ms_claim, ms_join)."""
import json
import re
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import app as server, db, logic, msauth, outbox
from kbtu.logic import apple, web_auth
from test_account_move import RIGHTS, claim, give, move, ms_token
from test_apple import DEVICE, apple_in, phone, proof  # noqa: F401
from test_core import env, ev_row, it_club, login, tma  # noqa: F401
from test_web_auth import ORIGIN, WEB, WRITE, widget

UA = {"User-Agent": "Mozilla/5.0 (iPhone) KBTUApp/4"}
READ, POST = {**WEB, **UA}, {**WRITE, **UA}
WHO = {"id": "oid-ann", "givenName": "Ann", "surname": "Real", "userPrincipalName": "a_real@kbtu.kz"}


@pytest.fixture
def graph(monkeypatch):
    who = dict(WHO)

    async def get(*args, **kwargs):
        return httpx.Response(200, json=who)
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    return who


def guest(c, sub="sub.ann"):
    """A phone signed in with this Apple ID"""
    p = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(p, proof(sub)).status_code == 204
    return p


def uid(p):
    return p.get("/api/me", headers=READ).json()["id"]


def sheet(p, anyone):
    """The phone asks for the link; whoever opens it signs in at Microsoft: what /ms.html gets"""
    url = p.post("/api/ms/start", headers=POST).json()["url"]
    state = httpx.URL(url).params["state"]
    r = anyone.post("/api/ms/finish", json={"state": state, "token": ms_token()})
    assert r.status_code == 200, r.text
    return r.json()


def confirm(p, c):
    held = sheet(p, c)
    assert held["app"] is True
    return p.post("/api/ms/claim", headers=POST, json={"claim": held["claim"]})


def in_telegram(c, con):
    """Ann's account, confirmed in Telegram, where the bot may write to her"""
    ann = login(c, 30, "ann")["id"]
    con.execute("UPDATE students SET ms_oid = 'oid-ann' WHERE user_id = ?", (ann,))
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (ann,))
    return ann


def offer(p):
    return p.get("/api/me", headers=READ).json()["msMove"]


def join(p, **body):
    return p.post("/api/ms/join", headers=POST, json={"token": (offer(p) or {}).get("token", ""), **body})


def test_a_new_student_with_no_telegram(phone, con, graph):
    c, _ = phone
    p = guest(c)
    assert p.post("/api/ms/start", headers=WRITE).json()["message"] == "telegram"  # a browser still goes to Telegram
    assert confirm(p, c).status_code == 200
    me = p.get("/api/me", headers=READ).json()
    assert me["msPending"]["email"] == "a_real@kbtu.kz" and me["msMove"] is None
    done = p.post("/api/kbtu/manual", headers=POST, json={"studentId": "24B031234", "consentVersion": me["consentNow"]})
    assert done.status_code == 200 and done.json()["id"] == me["id"]
    s = p.get("/api/me", headers=READ).json()["student"]
    assert (s["firstName"], s["ms"], s["manual"]) == ("Ann", True, False)
    # someone writes to them: no dead Telegram link
    assert logic.forum.telegram_of(con, me["id"]) == ""
    steps = "SELECT key, n FROM usage_days WHERE key LIKE 'ms.%' OR key LIKE 'verify.%' ORDER BY key"
    road = [("ms.claim", 1), ("ms.finish", 1), ("ms.start", 1), ("verify.complete", 1)]
    assert [tuple(r) for r in con.execute(steps)] == road
    assert p.post("/api/ms/start", headers=POST).status_code == 200  # a student already: not a newcomer's step
    assert [tuple(r) for r in con.execute(steps)] == road


def test_a_forwarded_link_ties_nothing(phone, con, graph):
    """The attacker's own link, opened and signed in by the victim: the claim reaches the attacker's phone by no road"""
    c, _ = phone
    attacker, victim = guest(c, "sub.attacker"), guest(c, "sub.victim")
    held = sheet(attacker, c)
    assert attacker.post("/api/ms/claim", headers=POST, json={"claim": ""}).status_code == 403
    assert c.post("/api/ms/release", json={"claim": held["claim"]}).status_code == 403  # no "Doesn't open?" on this road
    assert attacker.post("/api/ms/claim", headers=POST, json={"claim": ""}).status_code == 403
    assert victim.post("/api/ms/claim", headers=POST, json={"claim": held["claim"]}).status_code == 403  # nor the victim's
    assert attacker.post("/api/ms/claim", headers=POST, json={"claim": held["claim"]}).status_code == 403  # and it is gone
    for p in (attacker, victim):
        me = p.get("/api/me", headers=READ).json()
        assert me["msPending"] is None and me["msMove"] is None and me["student"] is None


def test_the_two_roads_never_cross(phone, con, graph):
    """A link of the app is claimed by a session, a link of Telegram by its Mini App"""
    c, cfg = phone
    p = guest(c)
    c.get("/api/me", headers=tma(40))
    u = con.execute("SELECT id FROM users WHERE tg_id = 40").fetchone()[0]
    tg = c.post("/api/ms/finish", json={"state": msauth.state_for(cfg.token_key, u, 40), "token": ms_token()}).json()
    assert set(tg) == {"claim"}
    signed = TestClient(c.app, base_url=ORIGIN)  # the same Telegram account, on the phone
    with db.tx(con):
        signed.cookies.set(web_auth.COOKIE, web_auth.issue(con, u, "", logic.now()), domain="kbtu.sow.kz")
    assert signed.post("/api/ms/claim", headers=POST, json=tg).status_code == 403
    app = sheet(signed, c)
    assert c.post("/api/ms/claim", headers=tma(40), json={"claim": app["claim"]}).status_code == 403
    state = httpx.URL(p.post("/api/ms/start", headers=POST).json()["url"]).params["state"]
    for forged in (state.replace("app-", ""), state.replace(".app-", ".aqq-")):  # the mark is signed
        assert c.post("/api/ms/finish", json={"state": forged, "token": ms_token()}).status_code == 403


def test_another_session_of_the_account_takes_nothing(phone, con, graph):
    """The claim and the offer are the session's that asked, not the account's; a signed-out one's are nobody's"""
    c, _ = phone
    ann = in_telegram(c, con)
    p, second = guest(c), guest(c)
    held = sheet(p, c)
    assert second.post("/api/ms/claim", headers=POST, json={"claim": held["claim"]}).status_code == 403
    assert confirm(p, c).status_code == 200
    assert second.post("/api/ms/join", headers=POST, json={"token": offer(p)["token"]}).status_code == 403
    assert p.get("/api/me", headers=WEB).json()["msMove"] is None  # and a browser isn't shown what it can't take
    assert join(p).status_code == 204


def test_the_account_in_telegram_is_joined_not_doubled(phone, con, graph):
    c, _ = phone
    ann = in_telegram(c, con)
    p, second = guest(c), guest(c)  # two phones of one Apple ID
    was = uid(p)
    assert p.post("/api/me/devices", headers=POST, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    it_club(con, ann)
    con.execute("INSERT INTO subscriptions (user_id, org_id, created_at) VALUES (?, 1, 0)", (was,))
    con.execute("INSERT INTO link_opens (sharer_id, opener_id, day, link) VALUES (?, ?, 1, 'ev_1')", (ann, was))  # a shared link opened first: no reason to refuse
    assert confirm(p, c).status_code == 200
    got = offer(p)
    assert got["join"] is True and got["name"] == "Ann Testov"
    assert join(p, token="another").status_code == 403
    assert p.post("/api/ms/move", headers=POST, json={"token": got["token"]}).json()["message"] == "telegram"
    old = p.cookies[web_auth.COOKIE]
    assert join(p).status_code == 204
    assert p.cookies[web_auth.COOKIE] != old
    me = p.get("/api/me", headers=READ).json()
    assert me["id"] == ann and me["logins"] == {"telegram": True, "apple": True}
    assert c.get("/api/me", headers=tma(30)).json()["id"] == ann  # Telegram keeps it
    assert second.get("/api/me", headers=READ).status_code == 401  # the emptied guest has no session left
    assert uid(guest(c)) == ann  # the Apple ID opens the account from now on
    assert con.execute("SELECT user_id FROM push_devices WHERE token = ?", (DEVICE,)).fetchone()[0] == ann
    assert con.execute("SELECT user_id FROM subscriptions").fetchall()[0][0] == ann
    assert con.execute("SELECT COUNT(*) FROM students WHERE ms_oid = 'oid-ann'").fetchone()[0] == 1
    assert con.execute("SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'apple_linked'", (ann,)).fetchone()  # Telegram hears
    # and can take it off again
    assert c.post("/api/web/logout-all", headers={**tma(30), **WRITE}).status_code == 204
    assert not logic.apple.logins(con, ann)["apple"] and p.get("/api/me", headers=READ).status_code == 401


@pytest.mark.parametrize("why", [*RIGHTS, "admin", "listed", "founder", "banned", "deleting", "apple", "mute", "ticket", "moved", "stale"])
def test_join_refused(phone, con, graph, monkeypatch, why):
    c, _ = phone
    monkeypatch.setattr(logic.vol, "ORG", "vol")
    monkeypatch.setattr(logic.mc_smp, "ORG", "mc")
    ann = in_telegram(c, con)
    if why == "apple":  # a stolen KBTU password never replaces the Apple ID that is there
        assert c.post("/api/me/logins/apple", headers=tma(30), json=proof("sub.first")).status_code == 204
    if why == "listed":  # in ADMIN_TG_IDS, promoted at the next request: not by this road
        c = TestClient(server.create(replace(phone[1], admins=frozenset({77}))), base_url=ORIGIN)
        con.execute("UPDATE users SET tg_id = 77 WHERE id = ?", (ann,))
    p = guest(c)
    was = uid(p)
    assert confirm(p, c).status_code == 200
    token = offer(p)["token"]
    if why == "ticket":  # a guest list's ticket is this row's own: never dropped
        it_club(con, ann)
        con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 'T-1', 0, 0)", (ev_row(con), was))
    elif why == "stale":
        con.execute("UPDATE meta SET value = json_set(value, '$.at', 1) WHERE key = ?", (f"ms_move:{was}",))
    elif why in RIGHTS:
        it_club(con, ann)
        give(con, ann, why)
    elif why not in ("apple", "listed"):
        con.execute("UPDATE users SET " + {"admin": "role = 'admin'", "founder": "is_founder = 1", "banned": "banned_at = 1", "deleting": "delete_at = 9999999999", "mute": "can_dm = 0",
                                           "moved": "tg_id = 31"}[why] + " WHERE id = ?", (ann,))
    r = p.post("/api/ms/join", headers=POST, json={"token": token})
    assert (r.status_code, r.json()["message"]) == {"apple": (409, "apple_linked"), "mute": (409, "join_bot"), "moved": (403, "ms"), "stale": (403, "ms")}.get(why, (409, "move_refused"))
    assert uid(p) == was and logic.apple.owner(con, "sub.ann") == was  # nothing moved


def test_a_sign_out_during_the_claim_wins(phone, con, graph, monkeypatch):
    c, _ = phone
    p = guest(c)
    held, was, lookup, calls = sheet(p, c), uid(p), web_auth.lookup, []

    def signed_out(con_, token, *a):  # the sign-out lands after the first look, before the write
        calls.append(con_.in_transaction)
        if con_.in_transaction:
            con_.execute("DELETE FROM web_sessions")
        return lookup(con_, token, *a)
    monkeypatch.setattr(web_auth, "lookup", signed_out)
    assert p.post("/api/ms/claim", headers=POST, json={"claim": held["claim"]}).status_code in (401, 403)
    assert calls[-1] is True and logic.ms_pending(con, was) is None


@pytest.mark.parametrize("manual", [1, 0])
def test_an_account_from_before_microsoft_is_confirmed_in_telegram_first(phone, con, graph, manual):
    """Typed in (relink) or the old portal's: never doubled, its timetable stays; confirmed there, it opens here"""
    c, _ = phone
    ann = login(c, 30, "ann")["id"]
    con.execute("UPDATE students SET student_id = '24B031234', manual = ? WHERE user_id = ?", (manual, ann))
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (ann,))
    p = guest(c)
    assert confirm(p, c).status_code == 200
    form = {"studentId": "24B031234", "consentVersion": p.get("/api/me", headers=READ).json()["consentNow"]}
    r = p.post("/api/kbtu/manual", headers=POST, json=form)
    assert (r.status_code, r.json()["message"]) == (409, "sid_telegram")
    assert con.execute("SELECT COUNT(*) FROM schedule_classes WHERE user_id = ?", (ann,)).fetchone()[0]
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind IN ('sid_check', 'sid_free')").fetchone()  # nobody else is asked
    assert p.get("/api/me", headers=READ).json()["msPending"] is None  # the button again
    secret = logic.ms_hold(con, ann, {"oid": "oid-ann", "email": "a_real@kbtu.kz", "first": "Ann", "last": "Real", "profile": {}})
    assert c.post("/api/ms/claim", headers=tma(30), json={"claim": secret}).status_code == 200
    assert p.post("/api/kbtu/manual", headers=POST, json={**form, "firstName": "Ann", "lastName": "Real"}).json()["message"] == "ms_first"  # the used sign-in is spent
    assert confirm(p, c).status_code == 200
    assert join(p).status_code == 204 and uid(p) == ann


def test_rights_given_after_a_join_end_it(phone, con, graph):
    """Joined as an ordinary student, a DMP Head since: the Apple ID and its phone are out at the next request; Telegram stays, and links one anew"""
    c, _ = phone
    ann = in_telegram(c, con)
    it_club(con, ann)
    p = guest(c)
    assert confirm(p, c).status_code == 200 and join(p).status_code == 204 and uid(p) == ann
    con.execute("UPDATE users SET cal_token = 'copied' WHERE id = ?", (ann,))
    give(con, ann, "dmp")
    assert p.get("/api/me", headers=READ).status_code == 401
    assert con.execute("SELECT cal_token FROM users WHERE id = ?", (ann,)).fetchone()[0] is None  # nor the calendar link copied there
    assert apple.owner(con, "sub.ann") is None and not con.execute("SELECT 1 FROM web_sessions WHERE user_id = ?", (ann,)).fetchone()
    assert c.post("/api/me/logins/apple", headers=tma(30), json=proof("sub.ann")).status_code == 204  # from inside the account: his own yes
    again = guest(c)
    assert uid(again) == ann


def test_the_joined_phone_cannot_hide_its_apple_id_and_stay(phone, con, graph):
    """Its Apple ID taken off from the phone itself: that session ends too, and the calendar link copied there"""
    c, _ = phone
    ann = in_telegram(c, con)
    it_club(con, ann)
    p = guest(c)
    assert confirm(p, c).status_code == 200 and join(p).status_code == 204
    con.execute("UPDATE users SET cal_token = 'copied' WHERE id = ?", (ann,))
    assert p.delete("/api/me/logins/apple", headers=POST).status_code == 204
    assert p.get("/api/me", headers=READ).status_code == 401
    assert p.post("/api/me/logins/apple", headers=POST, json=proof("sub.second")).status_code == 401
    assert con.execute("SELECT cal_token FROM users WHERE id = ?", (ann,)).fetchone()[0] is None


@pytest.mark.parametrize("out", ["logout-all", "unlink", "move"])
def test_a_joined_phone_put_out_leaves_no_mark(phone, con, graph, out):
    """The owner's own Apple ID, linked after it, stays when rights come"""
    c, _ = phone
    ann = in_telegram(c, con)
    it_club(con, ann)
    p, tg = guest(c), 30
    assert confirm(p, c).status_code == 200 and join(p).status_code == 204
    assert con.execute("SELECT notify_via FROM users WHERE id = ?", (ann,)).fetchone()[0] == "telegram"  # not to the phone just let in
    badge = p.get("/api/me", headers=READ).json()["qr"]
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 'T-1', 0, 0)", (ev_row(con), ann))
    if out == "logout-all":
        assert c.post("/api/web/logout-all", headers={**tma(30), **WRITE}).status_code == 204
    elif out == "unlink":
        assert c.delete("/api/me/logins/apple", headers=tma(30)).status_code == 204
    else:
        tg, new = 31, c.get("/api/me", headers=tma(31)).json()["id"]
        claim(c, con, new, {"oid": "oid-ann", "email": "a_real@kbtu.kz", "first": "Ann", "last": "Real", "profile": {}})
        assert move(c, con).status_code == 204
    assert p.get("/api/me", headers=READ).status_code == 401
    assert c.get("/api/me", headers=tma(tg)).json()["qr"] != badge  # nor the badge and the ticket copied there
    assert con.execute("SELECT ticket_code FROM registrations").fetchone()[0] != "T-1"
    assert c.post("/api/me/logins/apple", headers=tma(tg), json=proof("sub.own")).status_code == 204
    give(con, ann, "dmp")
    assert uid(guest(c, "sub.own")) == ann and apple.owner(con, "sub.own") == ann


@pytest.mark.parametrize("out", ["logout-all", "unlink"])
def test_signing_out_ends_the_minecraft_server_token_too(phone, con, out):
    """On any account: a borrowed browser session made it, no KBTU password joined a phone"""
    c, _ = phone
    ann = in_telegram(c, con)
    it_club(con, ann)
    con.execute("INSERT INTO mc_sync_tokens (org_id, digest, created_by, created_at) VALUES (1, x'01', ?, 0)", (ann,))
    r = c.post("/api/web/logout-all", headers={**tma(30), **WRITE}) if out == "logout-all" else c.delete("/api/me/logins/apple", headers=tma(30))
    assert r.status_code == 204 and not con.execute("SELECT 1 FROM mc_sync_tokens").fetchone()


@pytest.mark.parametrize("before", ["join", "undo", "support"])
def test_a_password_put_out_once_does_not_walk_back_in(phone, con, graph, before):
    """Signed out everywhere, or moved back: the same KBTU password joins no iPhone for a month; its Telegram still links one"""
    c, _ = phone
    ann = in_telegram(c, con)
    if before == "join":
        p = guest(c)
        assert confirm(p, c).status_code == 200 and join(p).status_code == 204
        assert c.post("/api/web/logout-all", headers={**tma(30), **WRITE}).status_code == 204
    else:
        logic.log_action(con, ann, "account_self_move", f"user:{ann}", '{"undo": true}') if before == "undo" else logic.log_action(con, None, "account_move", f"user:{ann}")
    p = guest(c)
    assert confirm(p, c).status_code == 200
    r = join(p)
    assert (r.status_code, r.json()["message"]) == (409, "move_refused") and uid(p) != ann
    if before == "join":  # nor to a Telegram of the thief's
        claim(c, con, c.get("/api/me", headers=tma(31)).json()["id"], {"oid": "oid-ann", "email": "a_real@kbtu.kz", "first": "Ann", "last": "Real", "profile": {}})
        assert move(c, con).json()["message"] == "move_refused"
    assert c.post("/api/me/logins/apple", headers=tma(30), json=proof("sub.own")).status_code == 204
    c.delete("/api/me/logins/apple", headers=tma(30))
    con.execute("UPDATE audit_log SET at = at - ?", (31 * 86400,))
    assert join(p).status_code == 204 and uid(p) == ann


def test_a_link_from_telegram_ends_the_joined_phone(phone, con, graph):
    c, _ = phone
    ann = in_telegram(c, con)
    p = guest(c)
    assert confirm(p, c).status_code == 200 and join(p).status_code == 204
    assert p.delete("/api/me/logins/apple", headers=POST).status_code == 204
    assert c.post("/api/me/logins/apple", headers=tma(30), json=proof("sub.own")).status_code == 204
    assert p.get("/api/me", headers=READ).status_code == 401 and uid(guest(c, "sub.own")) == ann


def test_a_joined_account_listed_as_admin_is_not_served_as_one(phone, con, graph):
    c, cfg = phone
    ann = in_telegram(c, con)
    p = guest(c)
    assert confirm(p, c).status_code == 200 and join(p).status_code == 204
    listed = TestClient(server.create(replace(cfg, admins=frozenset({30}))), base_url=ORIGIN)
    listed.cookies.set(web_auth.COOKIE, p.cookies[web_auth.COOKIE], domain="kbtu.sow.kz")
    assert listed.get("/api/me", headers=READ).status_code == 401 and apple.owner(con, "sub.ann") is None


def test_signed_out_by_new_rights_the_apple_id_is_linked_again(phone, con, graph):
    """Sign in with Apple out of habit made an empty guest: it gives way to the link; one with a ticket does not"""
    c, _ = phone
    ann = login(c, 30, "ann")["id"]
    p = guest(c)
    was = uid(p)
    it_club(con, ann)
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 'T-1', 0, 0)", (ev_row(con), was))
    link = lambda: c.post("/api/me/logins/apple", headers=tma(30), json=proof("sub.ann"))  # noqa: E731
    assert link().json()["message"] == "apple_taken"
    con.execute("DELETE FROM registrations")
    assert link().status_code == 204 and apple.owner(con, "sub.ann") == ann
    assert p.get("/api/me", headers=READ).status_code == 401 and uid(guest(c)) == ann


@pytest.mark.parametrize("right", ["appeals", "listed"])
def test_the_sweep_ends_such_a_join_with_no_request(phone, con, graph, right):
    c, _ = phone
    ann = in_telegram(c, con)
    p = guest(c)
    assert confirm(p, c).status_code == 200 and join(p).status_code == 204
    logic.ms_sweep(con)
    assert apple.owner(con, "sub.ann") == ann
    if right == "appeals":
        give(con, ann, "appeals")
    con.execute("DELETE FROM meta WHERE key = 'ms_sweep'")
    logic.ms_sweep(con, frozenset({30} if right == "listed" else ()))  # ADMIN_TG_IDS, before a request promotes it
    assert apple.owner(con, "sub.ann") is None


def test_a_check_in_scanned_before_the_join_comes_along(phone, con, graph):
    c, _ = phone
    ann = in_telegram(c, con)
    it_club(con, ann)
    p = guest(c)
    sid = con.execute("INSERT INTO qr_sessions (org_id, title, pin_hash, created_at, started_at, ended_at) VALUES (1, 'Meeting', 'x', 0, 1, 2)").lastrowid
    con.execute("INSERT INTO qr_marks (session_id, user_id, scanned_at) VALUES (?, ?, 1)", (sid, uid(p)))
    assert confirm(p, c).status_code == 200 and join(p).status_code == 204
    assert con.execute("SELECT user_id FROM qr_marks").fetchone()[0] == ann


def test_an_account_with_telegram_is_moved_in_telegram_alone(phone, con, graph):
    """Signed in to the app through another Telegram: that is the rebind, whose own rules stand"""
    c, _ = phone
    ann = in_telegram(c, con)
    other = c.get("/api/me", headers=tma(31)).json()["id"]
    p = TestClient(c.app, base_url=ORIGIN)
    with db.tx(con):
        p.cookies.set(web_auth.COOKIE, web_auth.issue(con, other, "", logic.now()), domain="kbtu.sow.kz")
    r = confirm(p, c)
    assert (r.status_code, r.json()["message"]) == (409, "linked") and offer(p) is None


def made_on_the_phone(c, p, con):
    assert confirm(p, c).status_code == 200
    me = p.get("/api/me", headers=READ).json()
    assert p.post("/api/kbtu/manual", headers=POST, json={"studentId": "24B031234", "consentVersion": me["consentNow"]}).status_code == 200
    assert p.post("/api/me/devices", headers=POST, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    return me["id"], {"oid": "oid-ann", "email": "a_real@kbtu.kz", "first": "Ann", "last": "Real", "profile": {}}


def test_the_iphone_first_then_telegram(phone, con, graph):
    """The account made on the iPhone gets its Telegram from that phone; a KBTU password in some Telegram only reads where"""
    c, _ = phone
    p = guest(c)
    ann, who = made_on_the_phone(c, p, con)
    new = c.get("/api/me", headers=tma(31)).json()["id"]
    it_club(con, ann)
    con.execute("INSERT INTO subscriptions (user_id, org_id, created_at) VALUES (?, 1, 0)", (new,))
    con.execute("INSERT INTO android_app (user_id, seen_at) VALUES (?, 0)", (new,))  # opened in the Android app too, with its notifications on
    with db.tx(con):
        apple.save_device(con, new, web_auth._digest(web_auth.issue(con, new, "", logic.now())), "https://push.example/x a b", "webpush", "1", logic.now())
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (2, 'b', 'club', 'B', 'B', 'laptop_3d', 0)")
    con.execute("INSERT INTO org_bans (org_id, user_id, created_at) VALUES (2, ?, 0)", (new,))
    claim(c, con, new, who)
    offered = c.get("/api/me", headers=tma(31)).json()["msMove"]
    assert (offered["join"], offered["apple"]) == (False, True)
    r = move(c, con)
    assert (r.status_code, r.json()["message"]) == (409, "move_refused") and uid(p) == ann
    # the phone links it: the empty guest there gives way, with what it follows
    assert p.post("/api/me/logins/telegram", headers=POST, json=widget(31)).status_code == 204
    me = c.get("/api/me", headers=tma(31)).json()
    assert me["id"] == ann and me["logins"] == {"telegram": True, "apple": True} and me["msMove"] is None
    assert uid(p) == ann and uid(guest(c)) == ann
    assert con.execute("SELECT user_id FROM push_devices WHERE token = ?", (DEVICE,)).fetchone()[0] == ann
    assert [r[0] for r in con.execute("SELECT user_id FROM subscriptions")] == [ann]
    assert con.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 1
    assert con.execute("SELECT user_id FROM org_bans").fetchone()[0] == ann  # a club's ban stays with the person


@pytest.mark.parametrize("why", ["student", "ticket", "dmp", "leaving", "banned"])
def test_a_telegram_with_an_account_of_its_own_is_not_linked(phone, con, graph, why):
    c, _ = phone
    p = guest(c)
    was, other = uid(p), (login(c, 31, "bob") if why == "student" else c.get("/api/me", headers=tma(31)).json())["id"]
    if why == "ticket":
        it_club(con, was)
        con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 'T-1', 0, 0)", (ev_row(con), other))
    elif why == "dmp":
        con.execute("INSERT INTO dmp_list (tg_id, added_at) VALUES (31, 0)")
    elif why != "student":
        con.execute(f"UPDATE users SET {'delete_at = 9999999999' if why == 'leaving' else 'banned_at = 1'} WHERE id = ?", (other,))
    r = p.post("/api/me/logins/telegram", headers=POST, json=widget(31))
    assert (r.status_code, r.json()["message"]) == (409, "telegram_taken")
    assert con.execute("SELECT id FROM users WHERE tg_id = 31").fetchone()[0] == other and uid(p) == was


def test_the_notice_goes_to_telegram_never_to_the_new_phone(phone, monkeypatch):
    _, cfg = phone
    monkeypatch.setattr(outbox.push, "on", lambda cfg: True)
    row = {"kind": "apple_linked", "pushable": 1, "can_dm": 1}
    assert not outbox._pushes(cfg, row, "me")
    assert not outbox._pushes(cfg, {**row, "can_dm": 0}, "me") and outbox._pushes(cfg, {**row, "kind": "account_moved"}, "me")
    gone = {**row, "kind": "delete_soon"}  # a joined phone may be the one asking
    assert not outbox._pushes(cfg, gone, "me") and outbox._pushes(cfg, {**gone, "can_dm": 0}, "me")


def test_a_session_the_bot_just_let_in_confirms_nothing(phone, con, graph):
    c, _ = phone
    u = c.get("/api/me", headers=tma(40)).json()["id"]
    p = TestClient(c.app, base_url=ORIGIN)
    with db.tx(con):
        token = web_auth.issue(con, u, "", logic.now())
        con.execute("INSERT INTO web_bot_logins (digest, ip, created_at, device, tg_id, session) VALUES (x'01', x'', ?, '', 40, ?)", (logic.now(), web_auth._digest(token)))
    p.cookies.set(web_auth.COOKIE, token, domain="kbtu.sow.kz")
    assert p.post("/api/ms/start", headers=POST).json()["message"] == "web_login"
    # nor finishes the Microsoft sign-in the account's own Mini App left waiting
    logic.account.ms_remember(con, u, {"oid": "oid-ann", "email": "a_real@kbtu.kz", "first": "Ann", "last": "Real", "profile": {}})
    form = {"studentId": "24B031234", "consentVersion": p.get("/api/me", headers=READ).json()["consentNow"]}
    assert p.post("/api/kbtu/manual", headers=POST, json=form).json()["message"] == "web_login"
    con.execute("UPDATE web_sessions SET created_at = created_at - 601")
    assert p.post("/api/ms/start", headers=POST).status_code == 200


def test_the_apps_link_opens_on_no_other_platform(phone):
    c, _ = phone
    url = guest(c).post("/api/ms/start", headers=POST).json()["url"]
    for ua, there in (("Mozilla/5.0 (Linux; Android 15)", False), ("Mozilla/5.0 (Windows NT 10.0)", False), ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", True)):
        to = c.get("/ms/go", params=dict(httpx.URL(url).params), headers={"User-Agent": ua}, follow_redirects=False).headers["location"]
        assert to.startswith("https://login.microsoftonline.com/") is there


def test_chat_sync_never_asks_telegram_about_them(phone, con, graph):
    """No such Telegram user: any refusal would pause the club's link"""
    c, _ = phone
    p = guest(c)
    ann, _ = made_on_the_phone(c, p, con)
    assert not logic.chatsync._eligible(con, ann)
    con.execute("UPDATE users SET tg_id = 77 WHERE id = ?", (ann,))
    logic.chatsync.POLICY, was = c.app.state.policy, logic.chatsync.POLICY
    try:
        assert logic.chatsync._eligible(con, ann)
    finally:
        logic.chatsync.POLICY = was


def test_the_page_goes_back_to_the_app(phone):
    c, _ = phone
    html = c.get("/ms.html").text
    assert "kbtuapp://mslink?claim=" in html and 'state.includes(".app-")' in html and "__SCHEME__" not in html
    words = json.loads(re.search(r"const T = (\{.*?\}), L = ", html, re.S)[1])
    assert all("okApp" in x and "openApp" in x for x in words.values())
