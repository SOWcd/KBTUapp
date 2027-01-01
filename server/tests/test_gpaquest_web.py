"""The browser handoff uses the same pass, with a one-minute, single-use code."""
import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import helpers
from helpers import env, tma  # noqa: F401
from kbtu import app, db, logic
from kbtu.logic import gpaquest, web_auth
from test_gpaquest import _claims

GAME = "https://gpaquest.web.app"
TOKEN = "/api/gpaquest/token"
BROWSER = "/api/gpaquest/browser"
VERIFIER = "a" * 43
GAME_REQUEST = {"state": "a" * 16, "code_challenge": gpaquest._b64(hashlib.sha256(VERIFIER.encode()).digest()),
                "code_challenge_method": "S256"}
BAD = {"error": "bad_input"}


@pytest.fixture
def browser(env, monkeypatch):
    c, cfg = env
    monkeypatch.setattr(gpaquest, "_asks", {})
    cfg = replace(cfg, enable_gpaquest=True, enable_gpaquest_signin=True, gpaquest_testers=frozenset({7}))
    return c, TestClient(app.create(cfg)), cfg


def sign_in(browser, tg_id=7, student=True):
    c, _, cfg = browser
    me = helpers.login(c, tg_id, "ali") if student else c.get("/api/me", headers=tma(tg_id)).json()
    with closing(db.connect(cfg.db_path)) as con:
        con.execute("UPDATE students SET consent_version = ? WHERE user_id = ?", (logic.CONSENT, me["id"]))
        session = web_auth.issue(con, me["id"], "", logic.now())
    return me, {"X-KBTU": "1", "Origin": f"https://{cfg.domain}", "Cookie": f"{web_auth.COOKIE}={session}"}


def approve(client, me, headers, **overrides):
    return client.post(BROWSER, headers=headers, json={**GAME_REQUEST, "account": me["id"], "name": "Ali T.",
                                                      "consent": gpaquest.CONSENT, **overrides})


def ready(browser):
    me, headers = sign_in(browser)
    _, c, _ = browser
    r = approve(c, me, headers)
    assert r.status_code == 200, r.text
    return r.json()["code"], headers


def redeem(c, code, verifier=VERIFIER, *, origin=GAME):
    body = {"code": code}
    if verifier is not None:
        body["code_verifier"] = verifier
    return c.post(TOKEN, headers={"Origin": origin} if origin is not None else {}, json=body)


def refused(r):
    assert r.status_code == 400 and r.json() == BAD
    assert r.headers["cache-control"] == "no-store"
    assert "access-control-allow-credentials" not in r.headers


def test_same_pass_and_code_is_spent_atomically(browser, caplog):
    _, c, cfg = browser
    caplog.set_level(logging.INFO)
    code, _ = ready(browser)
    with closing(db.connect(cfg.db_path)) as con:
        row = con.execute("SELECT digest, challenge FROM gpaquest_codes").fetchone()
    assert tuple(row) == (hashlib.sha256(code.encode()).digest(), GAME_REQUEST["code_challenge"])
    app_pass = c.post("/api/gpaquest/pass", headers=tma(7)).json()["pass"]
    with ThreadPoolExecutor(2) as pool:
        a, b = sorted(pool.map(lambda _: redeem(c, code), range(2)), key=lambda r: r.status_code)
    refused(b)
    assert a.status_code == 200
    assert a.headers["access-control-allow-origin"] == GAME
    assert a.headers["cache-control"] == "no-store"
    assert "access-control-allow-credentials" not in a.headers and "set-cookie" not in a.headers
    game_pass = a.json()["pass"]
    assert _claims(game_pass)[1]["sub"] == _claims(app_pass)[1]["sub"]
    assert _claims(game_pass)[1]["name"] == "Ali T."
    refused(redeem(c, code))
    assert all(value not in caplog.text for value in (code, VERIFIER, game_pass))


@pytest.mark.parametrize("verifier", ["b" * 43, "short", None])
def test_invalid_verifier_burns_code(browser, verifier):
    code, _ = ready(browser)
    _, c, _ = browser
    refused(redeem(c, code, verifier))
    refused(redeem(c, code))


def test_code_expires_at_sixty_seconds(browser, monkeypatch):
    code, _ = ready(browser)
    _, c, cfg = browser
    with closing(db.connect(cfg.db_path)) as con:
        expires = con.execute("SELECT expires_at FROM gpaquest_codes").fetchone()[0]
    helpers.set_clock(monkeypatch, lambda: expires)
    refused(redeem(c, code))
    with closing(db.connect(cfg.db_path)) as con:
        assert not con.execute("SELECT 1 FROM gpaquest_codes").fetchone()


@pytest.mark.parametrize("changed", ["withdraw", "ban", "delete", "unlink", "logout"])
def test_revocation_between_approval_and_exchange(browser, changed):
    code, headers = ready(browser)
    _, c, cfg = browser
    if changed == "withdraw":
        assert c.delete("/api/gpaquest/consent", headers=headers).status_code == 204
        # A subsequent approval makes a new game identity and cannot revive the old authorization.
        ready(browser)
    elif changed == "logout":
        assert c.post("/api/web/logout", headers=headers).status_code == 204
    else:
        with closing(db.connect(cfg.db_path)) as con:
            sql = {
                "ban": "UPDATE users SET banned_at = 1 WHERE tg_id = 7",
                "delete": "UPDATE users SET delete_at = 1 WHERE tg_id = 7",
                "unlink": "DELETE FROM students WHERE user_id = (SELECT id FROM users WHERE tg_id = 7)",
            }
            con.execute(sql[changed])
    refused(redeem(c, code))


def test_origin_and_credential_free_preflight(browser):
    code, _ = ready(browser)
    _, c, _ = browser
    h = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    for origin in ("https://gpaquest.web.app.example", "null", "https://kbtu.sow.kz"):
        r = c.options(TOKEN, headers={**h, "Origin": origin})
        assert r.status_code == 400 and "access-control-allow-origin" not in r.headers
        r = redeem(c, code, origin=origin)
        refused(r)
        assert "access-control-allow-origin" not in r.headers
    r = c.options(TOKEN, headers={**h, "Origin": GAME})
    assert r.status_code == 204 and r.headers["access-control-allow-origin"] == GAME
    assert "access-control-allow-credentials" not in r.headers
    r = redeem(c, code, origin=None)
    assert r.status_code == 200 and "access-control-allow-origin" not in r.headers


def test_authorization_needs_s256_and_the_account_shown(browser):
    _, c, a = browser
    me, headers = sign_in(browser)
    assert c.get(BROWSER, headers=headers).json() == {"account": me["id"], "name": "Ali T.", "agreed": False}
    for bad in ({"code_challenge": None}, {"code_challenge_method": "plain"}, {"state": "short"}):
        assert approve(c, me, headers, **bad).status_code == 400
    assert approve(c, me, headers, name="Someone E.").status_code == 403
    assert approve(c, me, headers, account=me["id"] + 1).status_code == 403
    with closing(db.connect(a.db_path)) as con:
        assert not con.execute("SELECT 1 FROM gpaquest_people").fetchone()


def test_unconfirmed_and_non_testers_cannot_approve(browser):
    _, c, _ = browser
    for tg_id, student in ((7, False), (9, True)):
        me, headers = sign_in(browser, tg_id, student)
        assert c.get(BROWSER, headers=headers).status_code == 404
        assert approve(c, me, headers).status_code == 403


def test_demo_cannot_get_browser_approval(browser):
    _, _, cfg = browser
    cfg = replace(cfg, play_demo="demo-fixture", gpaquest_testers=frozenset({web_auth.DEMO_TG_ID}))
    with closing(db.connect(cfg.db_path)) as con:
        uid = web_auth.demo_user(con, logic.now())
        token = web_auth.issue(con, uid, "", logic.now())
    c = TestClient(app.create(cfg))
    headers = {"X-KBTU": "1", "Origin": f"https://{cfg.domain}", "Cookie": f"{web_auth.COOKIE}={token}"}
    assert c.get(BROWSER, headers=headers).status_code == 403
    assert approve(c, {"id": uid}, headers).status_code == 403


def test_page_headers_and_ordinary_session_gate(browser):
    _, c, cfg = browser
    for path in ("/gpaquest", "/gpaquest/"):
        r = c.get(path, params=GAME_REQUEST)
        assert r.status_code == 200
        assert r.headers["content-security-policy"] == "frame-ancestors 'none'"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert '<base href="/">' in r.text
        assert r.headers["cache-control"] == "no-store"
    assert c.get(BROWSER, headers={"X-KBTU": "1"}).status_code == 401
    assert c.post("/api/ms/start", headers={"X-KBTU": "1", "Origin": f"https://{cfg.domain}"}).status_code == 401
