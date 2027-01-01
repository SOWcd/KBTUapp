"""GPA Quest: /api/me says `gpaquest` only with ENABLE_GPAQUEST=1 and to a Telegram id in GPAQUEST_TESTERS; its sign-in
(logic/gpaquest.py) behind ENABLE_GPAQUEST_SIGNIN on top: a pass after the student's own yes, signed with a key derived
from TOKEN_KEY whose public half alone is printed, with exactly its claims, a number of its own per person."""
from __future__ import annotations

import base64
import json
import logging
import os
from dataclasses import replace
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fastapi.testclient import TestClient

import helpers
from helpers import BOT, delete_now, env, tma  # noqa: F401  (env is a fixture)
from kbtu import admin, app, config, db, logic, restore
from kbtu.logic import gpaquest

YES = {"consent": gpaquest.CONSENT}


def login(c, uid: int, name: str):
    """helpers.login, on the policy in force: the sign-in asks for it."""
    me = helpers.login(c, uid, name)
    con = db.connect(helpers.DB[0])
    con.execute("UPDATE students SET consent_version = ? WHERE user_id = ?", (logic.CONSENT, me["id"]))
    con.close()
    return me


def test_config_reads_the_switch_and_its_testers(monkeypatch):
    monkeypatch.setattr(config, "_dotenv", lambda: {})
    monkeypatch.setenv("BOT_TOKEN", BOT)
    monkeypatch.setenv("TOKEN_KEY", base64.b64encode(b"0" * 32).decode())
    for k in ("ENABLE_GPAQUEST", "GPAQUEST_TESTERS", "ENABLE_GPAQUEST_SIGNIN"):
        monkeypatch.delenv(k, raising=False)
    cfg = config.load()
    assert (cfg.enable_gpaquest, cfg.gpaquest_testers, cfg.enable_gpaquest_signin) == (False, frozenset(), False)  # off by default
    monkeypatch.setenv("ENABLE_GPAQUEST", "1")
    monkeypatch.setenv("GPAQUEST_TESTERS", "7, 8 x9")
    monkeypatch.setenv("ENABLE_GPAQUEST_SIGNIN", "1")
    cfg = config.load()
    assert (cfg.enable_gpaquest, cfg.gpaquest_testers, cfg.enable_gpaquest_signin) == (True, frozenset({7, 8}), True)  # a typo is left out


def test_me_says_it_to_a_tester_alone(env):
    c, cfg = env
    assert "gpaquest" not in c.get("/api/me", headers=tma(7)).json()  # off: nobody
    listed = TestClient(app.create(replace(cfg, gpaquest_testers=frozenset({7}))))
    assert "gpaquest" not in listed.get("/api/me", headers=tma(7)).json()  # listed, the switch off: nothing
    on = TestClient(app.create(replace(cfg, enable_gpaquest=True, gpaquest_testers=frozenset({7}))))
    assert on.get("/api/me", headers=tma(7)).json()["gpaquest"] is True
    assert "gpaquest" not in on.get("/api/me", headers=tma(8)).json()  # not a tester


def _on(cfg, **k) -> TestClient:
    return TestClient(app.create(replace(cfg, enable_gpaquest=True, enable_gpaquest_signin=True, gpaquest_testers=frozenset({7, 8}), **k)))


def _claims(p: str) -> tuple[dict, dict]:
    h, b, _ = p.split(".")
    pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
    return json.loads(pad(h)), json.loads(pad(b))


def _verifies(p: str, jwk: dict) -> bool:
    i = lambda s: int.from_bytes(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)), "big")  # noqa: E731
    pub = ec.EllipticCurvePublicNumbers(i(jwk["x"]), i(jwk["y"]), ec.SECP256R1()).public_key()
    body, sig = p.rsplit(".", 1)
    raw = base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4))
    assert len(raw) == 64  # raw r||s, never DER
    try:
        pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), body.encode(), ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


@pytest.fixture(autouse=True)
def _fresh_minute(monkeypatch):
    monkeypatch.setattr(gpaquest, "_asks", {})


def test_switched_off_or_not_a_tester_everything_is_404(env):
    c, cfg = env
    login(c, 7, "ali"), login(c, 9, "dan")
    for client, h in ((c, tma(7)),  # the sign-in's switch off
                      (TestClient(app.create(replace(cfg, enable_gpaquest_signin=True, gpaquest_testers=frozenset({7})))), tma(7)),  # the game off
                      (_on(cfg), tma(9))):  # not a tester
        assert client.post("/api/gpaquest/consent", headers=h, json=YES).status_code == 404
        assert client.post("/api/gpaquest/pass", headers=h).status_code == 404
        me = client.get("/api/me", headers=h).json()
        assert "gqSignin" not in me and "gqConsent" not in me
    con = db.connect(cfg.db_path)
    assert not con.execute("SELECT 1 FROM gpaquest_people").fetchone()


def test_switched_off_the_two_posts_are_404_before_who_and_body_taking_back_stays_open(env):
    c, cfg = env
    for client in (c, TestClient(app.create(replace(cfg, enable_gpaquest_signin=True, gpaquest_testers=frozenset({7}))))):
        assert client.post("/api/gpaquest/consent", content=b"not json").status_code == 404  # nobody, no body
        assert client.post("/api/gpaquest/pass").status_code == 404
        assert client.delete("/api/gpaquest/consent").status_code != 404  # asks who, never hidden by the switch
    assert _on(cfg).post("/api/gpaquest/pass").status_code != 404  # on: who is asking comes first


def test_a_pass_needs_the_yes_and_has_exactly_its_claims(env, caplog):
    c, cfg = env
    caplog.set_level(logging.DEBUG)
    on = _on(cfg)
    ali = login(c, 7, "ali")
    assert on.get("/api/me", headers=tma(7)).json()["gqSignin"] is True
    assert "gqConsent" not in on.get("/api/me", headers=tma(7)).json()
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 403  # no yes: no pass
    assert on.post("/api/gpaquest/consent", headers=tma(7), json={"consent": "gq0"}).status_code == 400  # another text's yes
    assert on.post("/api/gpaquest/consent", headers=tma(7), json={}).status_code == 400
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 403
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    assert on.get("/api/me", headers=tma(7)).json()["gqConsent"] is True
    r = on.post("/api/gpaquest/pass", headers=tma(7))
    assert r.status_code == 200 and r.headers["cache-control"] == "private, no-store"
    p = r.json()["pass"]
    head, claims = _claims(p)
    assert head == {"alg": "ES256", "typ": "JWT"}
    assert set(claims) == {"iss", "aud", "sub", "name", "iat", "exp", "jti"}
    assert (claims["iss"], claims["aud"], claims["name"], claims["exp"] - claims["iat"]) == ("kbtuapp", "gpaquest", "Ali T.", 120)
    assert abs(claims["iat"] - logic.now()) < 5
    assert 16 <= len(claims["jti"]) <= 80
    assert claims["sub"] != str(ali["id"]) and len(claims["sub"]) <= 100
    assert all(ch.isalnum() or ch in "_-.:@" for ch in claims["sub"])
    # the printed key verifies it, and only it: another TOKEN_KEY's public key does not
    jwk = gpaquest.public_jwk(cfg.token_key)
    assert set(jwk) == {"kty", "crv", "x", "y"} and (jwk["kty"], jwk["crv"]) == ("EC", "P-256")
    assert _verifies(p, jwk)
    assert not _verifies(p, gpaquest.public_jwk(os.urandom(32)))
    forged = p.rsplit(".", 1)[0][:-2] + "x" + "." + p.rsplit(".", 1)[1]
    assert not _verifies(forged, jwk)
    # a new pass each time: a new jti, the same number
    _, again = _claims(on.post("/api/gpaquest/pass", headers=tma(7)).json()["pass"])
    assert again["jti"] != claims["jti"] and again["sub"] == claims["sub"]
    # never logged
    assert p not in caplog.text and claims["sub"] not in caplog.text
    # a yes again keeps the number
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    assert _claims(on.post("/api/gpaquest/pass", headers=tma(7)).json()["pass"])[1]["sub"] == claims["sub"]


def test_the_policy_in_force_comes_first_and_a_leaving_account_gets_no_pass(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE students SET consent_version = 'old'")
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 403
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 200
    con.execute("UPDATE users SET delete_at = ? WHERE tg_id = 7", (logic.now() + 86400,))
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 403
    con.execute("UPDATE users SET delete_at = NULL WHERE tg_id = 7")
    me = con.execute("SELECT id FROM users WHERE tg_id = 7").fetchone()[0]
    with pytest.raises(logic.ApiError, match="forbidden"):  # banned: the route turns the person away first, so issue() is asked directly
        con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (me,))
        gpaquest.issue(con, logic.Viewer(me, "user", True), cfg.token_key)
    con.close()


def test_an_account_on_its_way_out_cannot_say_yes(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET delete_at = ? WHERE tg_id = 7", (logic.now() + 86400,))
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 409
    assert not con.execute("SELECT 1 FROM gpaquest_people").fetchone()
    con.close()


def test_the_number_differs_between_people_and_the_name_is_short(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali"), login(c, 8, "bob")
    con = db.connect(cfg.db_path)
    for h in (tma(7), tma(8)):
        assert on.post("/api/gpaquest/consent", headers=h, json=YES).status_code == 204
    a, b = (_claims(on.post("/api/gpaquest/pass", headers=h).json()["pass"])[1] for h in (tma(7), tma(8)))
    assert a["sub"] != b["sub"] and (a["name"], b["name"]) == ("Ali T.", "Bob T.")
    # a nickname is not the name; a one-word name alone; no name: no pass (the game opens as a guest)
    con.execute("UPDATE users SET nick = 'zzz' WHERE tg_id = 8")
    con.execute("UPDATE students SET last_name = '' WHERE user_id = (SELECT id FROM users WHERE tg_id = 8)")
    assert _claims(on.post("/api/gpaquest/pass", headers=tma(8)).json()["pass"])[1]["name"] == "Bob"
    con.execute("UPDATE students SET first_name = '' WHERE user_id = (SELECT id FROM users WHERE tg_id = 8)")
    assert on.post("/api/gpaquest/pass", headers=tma(8)).status_code == 404
    con.close()
    assert gpaquest.game_name("  \u0410\u0439\u0433\u0435\u0440\u0438\u043c ", "\u0441\u0430\u0442\u043f\u0430\u0435\u0432\u0430") == "\u0410\u0439\u0433\u0435\u0440\u0438\u043c \u0421."
    assert gpaquest.game_name("Ali", "-Testov") == "Ali T." and gpaquest.game_name(None, "Testov") == "" and gpaquest.game_name("Ali", None) == "Ali"


def test_not_a_student_gets_nothing(env):
    c, cfg = env
    on = _on(cfg)
    on.get("/api/me", headers=tma(7))  # opened the app, never signed in with KBTU
    assert "gqSignin" not in on.get("/api/me", headers=tma(7)).json()
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 401
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 401


def test_the_minute_is_limited(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali")
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    codes = [on.post("/api/gpaquest/pass", headers=tma(7)).status_code for _ in range(gpaquest.A_MINUTE + 1)]
    assert codes == [200] * gpaquest.A_MINUTE + [429]


def test_withdrawal_takes_the_yes_and_the_number_even_switched_off(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali")
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    first = _claims(on.post("/api/gpaquest/pass", headers=tma(7)).json()["pass"])[1]["sub"]
    assert c.get("/api/me", headers=tma(7)).json()["gqConsent"] is True  # switched off: Settings still shows it, to take it back
    assert c.delete("/api/gpaquest/consent", headers=tma(7)).status_code == 204
    con = db.connect(cfg.db_path)
    assert not con.execute("SELECT 1 FROM gpaquest_people").fetchone()
    assert "gqConsent" not in on.get("/api/me", headers=tma(7)).json()
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 403
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204  # a new yes: a new game account
    assert _claims(on.post("/api/gpaquest/pass", headers=tma(7)).json()["pass"])[1]["sub"] != first
    con.close()


def test_account_deletion_takes_it_a_restored_copy_asks_again(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali"), login(c, 8, "bob")
    for h in (tma(7), tma(8)):
        assert on.post("/api/gpaquest/consent", headers=h, json=YES).status_code == 204
    assert ("gpaquest_people", "user_id") in logic.account._DEL_GONE
    con = db.connect(cfg.db_path)
    uid = con.execute("SELECT id FROM users WHERE tg_id = 8").fetchone()[0]
    out = gpaquest.export_account(con, uid)["gpaquest"]
    assert set(out) == {"sub", "version", "at"} and out["version"] == gpaquest.CONSENT
    delete_now(c, cfg, tma(7))
    assert [r[0] for r in con.execute("SELECT user_id FROM gpaquest_people")] == [uid]
    restore.settle(cfg, con)  # a restored copy: the number stays, the yes is asked again
    assert gpaquest.yes(con, uid) is False
    assert on.post("/api/gpaquest/pass", headers=tma(8)).status_code == 403
    assert on.post("/api/gpaquest/consent", headers=tma(8), json=YES).status_code == 204
    assert _claims(on.post("/api/gpaquest/pass", headers=tma(8)).json()["pass"])[1]["sub"] == out["sub"]
    con.close()


def test_a_yes_taken_back_does_not_return_with_an_older_copy(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali"), login(c, 8, "bob")
    for h in (tma(7), tma(8)):
        assert on.post("/api/gpaquest/consent", headers=h, json=YES).status_code == 204
    con = db.connect(cfg.db_path)
    snapshot = Path(cfg.db_path).with_name("before.db")
    con.execute("VACUUM INTO ?", (str(snapshot),))
    bob = con.execute("SELECT sub FROM gpaquest_people g JOIN users u ON u.id = g.user_id WHERE u.tg_id = 8").fetchone()[0]
    assert on.delete("/api/gpaquest/consent", headers=tma(7)).status_code == 204
    con.close()
    old = db.connect(str(snapshot))
    logic.account.replay_deletions(old)
    gpaquest.restored(old)
    assert [tuple(r) for r in old.execute("SELECT sub, version FROM gpaquest_people")] == [(bob, "")]
    old.close()


def test_a_number_gone_with_its_student_does_not_return_with_an_older_copy(env, monkeypatch):
    c, cfg = env
    on = _on(cfg)
    ids = {tg: login(c, tg, name)["id"] for tg, name in ((7, "ali"), (8, "bob"), (9, "cat"))}
    for tg in (7, 8):
        assert on.post("/api/gpaquest/consent", headers=tma(tg), json=YES).status_code == 204
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO gpaquest_people (user_id, sub, version, at) VALUES (?, 'kept', ?, 1)", (ids[9], gpaquest.CONSENT))
    snapshot = Path(cfg.db_path).with_name("before.db")
    con.execute("VACUUM INTO ?", (str(snapshot),))
    monkeypatch.setattr(config, "load", lambda: cfg)
    admin.main(["unlink", "7", "--yes"])
    logic.fix_identity(con, ids[8], "student_id", "24B099999", admin=True)
    assert [r[0] for r in con.execute("SELECT user_id FROM gpaquest_people")] == [ids[9]]
    con.close()
    old = db.connect(str(snapshot))
    logic.account.replay_deletions(old)
    assert [r[0] for r in old.execute("SELECT user_id FROM gpaquest_people")] == [ids[9]]
    old.close()


def test_admin_prints_the_public_key_alone(env, monkeypatch, capsys):
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    admin.main(["gpaquest", "key"])
    out = capsys.readouterr().out
    assert json.loads(out) == gpaquest.public_jwk(cfg.token_key)
    d = gpaquest.key(cfg.token_key).private_numbers().private_value
    assert '"d"' not in out and str(d) not in out
    assert gpaquest.key(cfg.token_key).private_numbers().private_value == d  # derived the same every time: nothing stored
    with pytest.raises(SystemExit, match="no such user"):  # a Telegram id by mistake is not "nothing kept"
        admin.main(["gpaquest", "export", "777000"])
    ali = login(c, 7, "ali")["id"]
    capsys.readouterr()
    admin.main(["gpaquest", "export", str(ali)])
    assert json.loads(capsys.readouterr().out) == {"gpaquest": None, "gpaquestNotices": [], "signin": []}


def test_the_number_never_passes_to_another_student(env):
    """Unlinked, or the same account confirmed as another student: the yes and the number go (the trigger on students)."""
    c, cfg = env
    on = _on(cfg)
    ali = login(c, 7, "ali")
    con = db.connect(cfg.db_path)
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    first = _claims(on.post("/api/gpaquest/pass", headers=tma(7)).json()["pass"])[1]["sub"]
    con.execute("UPDATE students SET student_id = '24Bother' WHERE user_id = ?", (ali["id"],))  # confirmed as someone else
    assert not con.execute("SELECT 1 FROM gpaquest_people").fetchone()
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 403
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    assert _claims(on.post("/api/gpaquest/pass", headers=tma(7)).json()["pass"])[1]["sub"] != first
    con.execute("DELETE FROM students WHERE user_id = ?", (ali["id"],))  # admin unlink
    assert not con.execute("SELECT 1 FROM gpaquest_people").fetchone()
    con.close()


def test_a_yes_to_older_words_is_asked_again_and_can_be_taken_back(env):
    c, cfg = env
    on = _on(cfg)
    login(c, 7, "ali")
    assert on.post("/api/gpaquest/consent", headers=tma(7), json=YES).status_code == 204
    con = db.connect(cfg.db_path)
    con.execute("UPDATE gpaquest_people SET version = 'gq0'")
    assert on.get("/api/me", headers=tma(7)).json()["gqConsent"] is False  # Settings still shows it
    assert on.post("/api/gpaquest/pass", headers=tma(7)).status_code == 403
    assert on.delete("/api/gpaquest/consent", headers=tma(7)).status_code == 204
    assert "gqConsent" not in on.get("/api/me", headers=tma(7)).json()
    con.close()
