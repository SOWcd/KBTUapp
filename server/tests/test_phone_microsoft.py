"""KBTU confirmed with Microsoft inside the iPhone app, with no Telegram: one KBTU person stays one account, and a sign-in
link sent to somebody else ties nothing (routes/signin.py, logic/account/signin.py ms_claim, ms_join)."""
import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import db, logic, msauth
from kbtu.logic import apple, web_auth
from test_account_move import claim, move, ms_token
from test_apple import DEVICE, apple_in, phone, proof  # noqa: F401
from test_core import env, ev_row, it_club, login, tma  # noqa: F401
from test_web_auth import ORIGIN, WEB, WRITE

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


def test_the_account_in_telegram_is_joined_not_doubled(phone, con, graph):
    c, _ = phone
    ann = login(c, 30, "ann")["id"]
    con.execute("UPDATE students SET ms_oid = 'oid-ann' WHERE user_id = ?", (ann,))
    p, second = guest(c), guest(c)  # two phones of one Apple ID
    was = uid(p)
    assert p.post("/api/me/devices", headers=POST, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    it_club(con, ann)
    con.execute("INSERT INTO subscriptions (user_id, org_id, created_at) VALUES (?, 1, 0)", (was,))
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


@pytest.mark.parametrize("why", ["admin", "founder", "banned", "deleting", "apple", "ticket", "moved", "stale"])
def test_join_refused(phone, con, graph, why):
    c, _ = phone
    ann = login(c, 30, "ann")["id"]
    con.execute("UPDATE students SET ms_oid = 'oid-ann' WHERE user_id = ?", (ann,))
    if why == "apple":  # a stolen KBTU password never replaces the Apple ID that is there
        assert c.post("/api/me/logins/apple", headers=tma(30), json=proof("sub.first")).status_code == 204
    p = guest(c)
    was = uid(p)
    assert confirm(p, c).status_code == 200
    token = offer(p)["token"]
    if why == "ticket":  # a guest list's ticket is this row's own: never dropped
        it_club(con, ann)
        con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 'T-1', 0, 0)", (ev_row(con), was))
    elif why == "stale":
        con.execute("UPDATE meta SET value = json_set(value, '$.at', 1) WHERE key = ?", (f"ms_move:{was}",))
    elif why != "apple":
        con.execute("UPDATE users SET " + {"admin": "role = 'admin'", "founder": "is_founder = 1", "banned": "banned_at = 1", "deleting": "delete_at = 9999999999",
                                           "moved": "tg_id = 31"}[why] + " WHERE id = ?", (ann,))
    r = p.post("/api/ms/join", headers=POST, json={"token": token})
    assert (r.status_code, r.json()["message"]) == {"apple": (409, "apple_linked"), "moved": (403, "ms"), "stale": (403, "ms")}.get(why, (409, "move_refused"))
    assert uid(p) == was and logic.apple.owner(con, "sub.ann") == was  # nothing moved


def test_an_account_with_telegram_is_moved_in_telegram_alone(phone, con, graph):
    """Signed in to the app through another Telegram: that is the rebind, whose own rules stand"""
    c, _ = phone
    ann = login(c, 30, "ann")["id"]
    con.execute("UPDATE students SET ms_oid = 'oid-ann' WHERE user_id = ?", (ann,))
    other = c.get("/api/me", headers=tma(31)).json()["id"]
    p = TestClient(c.app, base_url=ORIGIN)
    with db.tx(con):
        p.cookies.set(web_auth.COOKIE, web_auth.issue(con, other, "", logic.now()), domain="kbtu.sow.kz")
    r = confirm(p, c)
    assert (r.status_code, r.json()["message"]) == (409, "linked") and offer(p) is None


def test_the_iphone_first_then_telegram(phone, con, graph):
    """The account made on the iPhone moves to its owner's Telegram; the phone signs in again and joins it"""
    c, _ = phone
    p = guest(c)
    assert confirm(p, c).status_code == 200
    me = p.get("/api/me", headers=READ).json()
    assert p.post("/api/kbtu/manual", headers=POST, json={"studentId": "24B031234", "consentVersion": me["consentNow"]}).status_code == 200
    new = c.get("/api/me", headers=tma(31)).json()["id"]
    who = {"oid": "oid-ann", "email": "a_real@kbtu.kz", "first": "Ann", "last": "Real", "profile": {}}
    claim(c, con, new, who)
    assert c.get("/api/me", headers=tma(31)).json()["msMove"]["join"] is False
    assert move(c, con).status_code == 204
    assert c.get("/api/me", headers=tma(31)).json()["id"] == me["id"]
    assert p.get("/api/me", headers=READ).status_code == 401  # whoever held the Apple ID proves KBTU anew
    p = guest(c)
    assert uid(p) != me["id"] and confirm(p, c).status_code == 200 and join(p).status_code == 204
    assert uid(p) == me["id"]
    assert con.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 1


def test_the_page_goes_back_to_the_app(phone):
    c, _ = phone
    html = c.get("/ms.html").text
    assert "kbtuapp://mslink?claim=" in html and "__SCHEME__" not in html
    words = json.loads(re.search(r"const T = (\{.*?\}), L = ", html, re.S)[1])
    assert all("okApp" in x and "openApp" in x for x in words.values())
