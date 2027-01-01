"""Sign in with KBTU App (logic/oidc.py): OpenID Connect's code flow for the sites in APPS. Each security rule has its
own test: the return address as a whole string, the code's one use and bindings, PKCE, state and nonce untouched and
never logged, who gets no code, the page's headers, one number per app, the cheap refusals and the limits."""
import base64
import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient

import helpers
from helpers import env, tma  # noqa: F401
from kbtu import app, db, logic, restore
from kbtu.logic import gpaquest, oidc, web_auth

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
SECRET = "s3cret-" + "x" * 40
VERIFIER = "v" * 43
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
NOTES = oidc.App("notes", "Study Notes", ("https://notes.example/back",), confidential=False)
OTHER = oidc.App("other", "Other", ("https://other.example/cb",), confidential=False)
BACK = {"nobody": "https://notes.example/back", "notes": NOTES.redirects[0], "other": OTHER.redirects[0], "gpaquest": oidc.APPS["gpaquest"].redirects[0]}
ISS = "https://kbtu.sow.kz"
STATE, NONCE = "st/1 +=:\"<x>", "n-0S6_WzA2Mj"


@pytest.fixture
def si(env, monkeypatch):
    c, cfg = env
    monkeypatch.setattr(oidc, "_asks", {})
    monkeypatch.setitem(oidc.APPS, "notes", NOTES)
    monkeypatch.setitem(oidc.APPS, "other", OTHER)
    cfg = replace(cfg, domain="kbtu.sow.kz", enable_signin=True, enable_gpaquest=True, enable_gpaquest_signin=True, signin_testers=frozenset({7}), signin_key=PEM,
                  signin_secrets=frozenset({("gpaquest", hashlib.sha256(SECRET.encode()).hexdigest())}))
    return c, TestClient(app.create(cfg), follow_redirects=False), cfg


def query(app_id="notes", **kw) -> str:
    q = {"client_id": app_id, "redirect_uri": BACK[app_id], "response_type": "code", "scope": "openid profile", "state": STATE}
    q |= {"nonce": NONCE} if app_id == "gpaquest" else {"code_challenge": CHALLENGE, "code_challenge_method": "S256"}
    q |= kw
    return "?" + urlencode({k: v for k, v in q.items() if v is not None})


def sign_in(si, tg_id=7, student=True):
    c, _, cfg = si
    me = helpers.login(c, tg_id, "ali") if student else c.get("/api/me", headers=tma(tg_id)).json()
    with closing(db.connect(cfg.db_path)) as con:
        con.execute("UPDATE students SET consent_version = ? WHERE user_id = ?", (logic.CONSENT, me["id"]))
        session = web_auth.issue(con, me["id"], "", logic.now())
    return me, {"X-KBTU": "1", "Origin": f"https://{cfg.domain}", "Cookie": f"{web_auth.COOKIE}={session}"}


def approve(on, me, headers, q=None, app_id="notes", consent=True, **body):
    version = gpaquest.CONSENT if app_id == "gpaquest" else oidc.CONSENT
    return on.post("/api/signin/approve", headers=headers, json={
        "query": q or query(app_id), "account": me["id"], "name": "Ali T.", **({"consent": version} if consent else {}), **body})


def code_of(r) -> str:
    assert r.status_code == 200, r.text
    back = parse_qs(urlsplit(r.json()["redirect"]).query)
    return back["code"][0]


def token(on, code, app_id="notes", verifier=VERIFIER, secret=None, basic=False, **over):
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": BACK[app_id], "client_id": app_id}
    if verifier is not None:
        form["code_verifier"] = verifier
    headers = {}
    if secret is not None and basic:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{app_id}:{secret}".encode()).decode()
    elif secret is not None:
        form["client_secret"] = secret
    form |= over
    return on.post("/oauth/token", data={k: v for k, v in form.items() if v is not None}, headers=headers)


def claims(on, jwt: str) -> dict:
    head, body, sig = jwt.split(".")
    pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
    h = json.loads(pad(head))
    key = next(k for k in on.get("/oauth/jwks").json()["keys"] if k["kid"] == h["kid"])
    n, e = (int.from_bytes(pad(key[x]), "big") for x in ("n", "e"))
    rsa.RSAPublicNumbers(e, n).public_key().verify(pad(sig), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    assert h["alg"] == "RS256"
    return json.loads(pad(body))


def ready(si, app_id="notes", **kw):
    me, headers = sign_in(si)
    return me, headers, code_of(approve(si[1], me, headers, app_id=app_id, q=query(app_id, **kw)))


def test_discovery_and_keys(si):
    _, on, _ = si
    d = on.get("/.well-known/openid-configuration").json()
    assert d["issuer"] == ISS and d["authorization_endpoint"] == ISS + "/oauth/authorize"
    assert d["id_token_signing_alg_values_supported"] == ["RS256"] and d["response_types_supported"] == ["code"]
    assert d["authorization_response_iss_parameter_supported"] is True and "email" not in d["scopes_supported"]
    [k] = on.get("/oauth/jwks").json()["keys"]
    assert {k["kty"], k["use"], k["alg"]} == {"RSA", "sig", "RS256"} and "d" not in k and k["kid"]


def test_whole_flow_id_token_and_userinfo(si, caplog):
    caplog.set_level(logging.DEBUG)
    _, on, _ = si
    me, headers, code = ready(si)
    r = token(on, code)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    out = r.json()
    assert out["token_type"] == "Bearer" and "refresh_token" not in out
    c = claims(on, out["id_token"])
    assert c["iss"] == ISS and c["aud"] == "notes" and c["name"] == "Ali T." and c["exp"] - c["iat"] == oidc.TOKEN_LIFE
    assert "auth_time" not in c and "nonce" not in c  # the same second at two sites would link the person
    assert isinstance(claims(on, token(on, code_of(approve(on, me, headers, q=query(max_age="9999")))).json()["id_token"])["auth_time"], int)
    assert not {"email", "student_id", "phone", "tg", "school"} & set(c)
    assert c["sub"] != str(me["id"]) and len(c["sub"]) >= 32
    u = on.get("/oauth/userinfo", headers={"Authorization": "Bearer " + out["access_token"]})
    assert u.json() == {"sub": c["sub"], "name": "Ali T."}
    # an ID token is not an access token
    assert on.get("/oauth/userinfo", headers={"Authorization": "Bearer " + out["id_token"]}).status_code == 401
    assert all(x not in caplog.text for x in (code, VERIFIER, out["id_token"], STATE, NONCE))
    # a withdrawal reaches an access token at once
    assert on.delete("/api/signin/apps/notes", headers=headers).status_code < 300
    assert on.get("/oauth/userinfo", headers={"Authorization": "Bearer " + out["access_token"]}).status_code == 401


def test_the_authorize_page_is_guarded_with_a_trailing_slash_too(si):
    plain, slash = (si[1].get(p + query()) for p in ("/oauth/authorize", "/oauth/authorize/"))
    assert slash.status_code == 200 and slash.headers["x-frame-options"] == "DENY"
    assert all(slash.headers[h] == plain.headers[h] for h in ("content-security-policy", "cache-control", "referrer-policy"))


@pytest.mark.parametrize("uri", ["https://notes.example/back/", "https://notes.example/backx", "https://notes.example/back?x=1",
                                 "https://notes.example/back#f", "https://notes.example:444/back", "http://notes.example/back",
                                 "https://NOTES.example/back", "https://notes.example", "https://evil.example/back", ""])
def test_return_address_is_a_whole_string_and_an_unknown_one_never_redirects(si, uri):
    _, on, _ = si
    for q in (query(redirect_uri=uri), query(client_id="nobody")):
        page = on.get("/oauth/authorize" + q)
        assert page.status_code == 200 and "location" not in page.headers  # our page, which shows its own error
        assert on.get("/api/signin/app" + q, headers={"X-KBTU": "1"}).status_code == 400
    me, headers = sign_in(si)
    assert approve(on, me, headers, q=query(redirect_uri=uri)).status_code == 400
    # a parameter twice is as unknown
    assert on.get("/api/signin/app" + query() + "&redirect_uri=" + BACK["notes"], headers={"X-KBTU": "1"}).status_code == 400


@pytest.mark.parametrize(("change", "error"), [
    ({"scope": "profile"}, "invalid_scope"), ({"response_type": "token"}, "unsupported_response_type"),
    ({"response_type": "code id_token"}, "unsupported_response_type"), ({"prompt": "none"}, "interaction_required"),
    ({"prompt": "login"}, "login_required"), ({"code_challenge": None, "code_challenge_method": None}, "invalid_request"),
    ({"code_challenge_method": "plain"}, "invalid_request"), ({"code_challenge": "short"}, "invalid_request"),
    ({"request": "x"}, "request_not_supported"), ({"max_age": "-1"}, "invalid_request"),
])
def test_errors_go_back_only_to_the_verified_address_with_state_and_issuer(si, change, error):
    _, on, _ = si
    r = on.get("/oauth/authorize" + query(**change))
    assert r.status_code == 303
    back = urlsplit(r.headers["location"])
    assert f"{back.scheme}://{back.netloc}{back.path}" == BACK["notes"]
    assert parse_qs(back.query) == {"error": [error], "state": [STATE], "iss": [ISS]}


def test_a_state_that_is_not_visible_ascii_is_refused_and_never_echoed(si):
    _, on, _ = si
    r = on.get("/oauth/authorize" + query(state="aéb"))
    assert r.status_code == 303 and parse_qs(urlsplit(r.headers["location"]).query) == {"error": ["invalid_request"], "iss": [ISS]}
    assert on.get("/oauth/authorize" + query(state="x" * 1025)).status_code == 303


def test_pkce_required_for_a_public_app_and_a_secret_app_without_it_needs_a_nonce(si):
    _, on, _ = si
    assert on.get("/api/signin/app" + query("gpaquest", nonce=None), headers={"X-KBTU": "1"}).json()["redirect"].startswith(BACK["gpaquest"] + "?error=invalid_request")
    assert "redirect" not in on.get("/api/signin/app" + query("gpaquest"), headers={"X-KBTU": "1"}).json()


def test_code_is_one_use_and_stored_as_a_digest(si):
    _, on, cfg = si
    _, _, code = ready(si)
    with closing(db.connect(cfg.db_path)) as con:
        assert con.execute("SELECT digest FROM signin_codes").fetchone()[0] == hashlib.sha256(code.encode()).digest()
    with ThreadPoolExecutor(2) as pool:
        a, b = sorted(pool.map(lambda _: token(on, code), range(2)), key=lambda r: r.status_code)
    assert a.status_code == 200 and b.status_code == 400 and b.json() == {"error": "invalid_grant"}


def test_code_expires_at_sixty_seconds(si, monkeypatch):
    _, on, cfg = si
    _, _, code = ready(si)
    with closing(db.connect(cfg.db_path)) as con:
        expires = con.execute("SELECT expires_at FROM signin_codes").fetchone()[0]
    helpers.set_clock(monkeypatch, lambda: expires)
    assert token(on, code).json() == {"error": "invalid_grant"}


@pytest.mark.parametrize("wrong", ["verifier", "no_verifier", "app", "address", "secret", "no_secret", "short_secret"])
def test_a_wrong_verifier_app_secret_or_address_spends_the_code(si, wrong):
    _, on, _ = si
    gq = wrong in ("secret", "no_secret", "short_secret")
    _, _, code = ready(si, "gpaquest" if gq else "notes")
    bad = {"verifier": lambda: token(on, code, verifier="w" * 43), "no_verifier": lambda: token(on, code, verifier=None),
           "app": lambda: token(on, code, "other"), "address": lambda: token(on, code, redirect_uri=BACK["notes"] + "/"),
           "secret": lambda: token(on, code, "gpaquest", verifier=None, secret="y" * 47),
           "no_secret": lambda: token(on, code, "gpaquest", verifier=None),
           "short_secret": lambda: token(on, code, "gpaquest", verifier=None, secret=SECRET[:40])}[wrong]()
    assert bad.status_code in (400, 401)
    right = token(on, code, "gpaquest", verifier=None, secret=SECRET) if gq else token(on, code)
    assert right.json() == {"error": "invalid_grant"}


def test_a_verifier_without_a_challenge_is_refused(si):
    _, on, _ = si
    _, _, code = ready(si, "gpaquest")
    assert token(on, code, "gpaquest", verifier=VERIFIER, secret=SECRET).json() == {"error": "invalid_grant"}


def test_secret_app_by_basic_or_post_gets_the_nonce_back_untouched(si):
    _, on, _ = si
    for basic in (True, False):
        _, _, code = ready(si, "gpaquest")
        r = token(on, code, "gpaquest", verifier=None, secret=SECRET, basic=basic)
        assert r.status_code == 200, r.text
        assert claims(on, r.json()["id_token"])["nonce"] == NONCE
    _, _, code = ready(si, "gpaquest")
    both = token(on, code, "gpaquest", verifier=None, secret=SECRET, basic=True, client_secret=SECRET)
    assert both.json() == {"error": "invalid_request"}


def test_gpaquest_keeps_the_number_of_a_yes_given_in_its_frame(si):
    c, on, cfg = si
    me, headers = sign_in(si)
    with closing(db.connect(cfg.db_path)) as con:
        con.execute("INSERT INTO gpaquest_people (user_id, sub, version, at) VALUES (?, 'frame-number', ?, 1)", (me["id"], gpaquest.CONSENT))
    assert on.get("/api/signin/account" + query("gpaquest"), headers=headers).json()["agreed"] is True
    code = code_of(approve(on, me, headers, app_id="gpaquest", consent=False))
    r = token(on, code, "gpaquest", verifier=None, secret=SECRET)
    assert claims(on, r.json()["id_token"])["sub"] == "frame-number"


def test_two_apps_two_numbers_and_one_yes_never_opens_another(si):
    _, on, _ = si
    me, headers = sign_in(si)
    a = token(on, code_of(approve(on, me, headers))).json()
    assert approve(on, me, headers, q=query("other"), app_id="other", consent=False).status_code == 403
    b = token(on, code_of(approve(on, me, headers, q=query("other"), app_id="other")), "other").json()
    assert claims(on, a["id_token"])["sub"] != claims(on, b["id_token"])["sub"]
    # a code for one app never redeems for the other
    code = code_of(approve(on, me, headers, consent=False))
    assert token(on, code, "other").json() == {"error": "invalid_grant"}


@pytest.mark.parametrize("who", ["banned", "leaving", "unconfirmed", "policy", "tester", "off", "demo"])
def test_no_code_for_who_may_not_sign_in(si, monkeypatch, who):
    c, on, cfg = si
    if who == "demo":
        with closing(db.connect(cfg.db_path)) as con:
            uid = web_auth.demo_user(con, logic.now())
            tok = web_auth.issue(con, uid, "", logic.now())
        headers = {"X-KBTU": "1", "Origin": f"https://{cfg.domain}", "Cookie": f"{web_auth.COOKIE}={tok}"}
        assert approve(on, {"id": uid}, headers).status_code in (401, 403)
        return
    me, headers = sign_in(si, 7, who != "unconfirmed")
    sql = {"banned": "UPDATE users SET banned_at = 1 WHERE tg_id = 7", "leaving": "UPDATE users SET delete_at = 1 WHERE tg_id = 7",
           "policy": "UPDATE students SET consent_version = 'old' WHERE user_id = (SELECT id FROM users WHERE tg_id = 7)"}.get(who)
    if sql:
        with closing(db.connect(cfg.db_path)) as con:
            con.execute(sql)
    if who == "tester":
        on = TestClient(app.create(replace(cfg, signin_testers=frozenset({8}))))
    if who == "off":
        monkeypatch.setitem(oidc.APPS, "notes", replace(NOTES, on=False))
        assert on.get("/api/signin/app" + query(), headers={"X-KBTU": "1"}).status_code == 400
    assert approve(on, me, headers).status_code in (400, 401, 403)
    with closing(db.connect(cfg.db_path)) as con:
        assert not con.execute("SELECT 1 FROM signin_codes").fetchone()


@pytest.mark.parametrize("changed", ["withdraw", "ban", "unlink", "logout"])
def test_a_code_dies_with_the_yes_the_account_or_the_session(si, changed):
    c, on, cfg = si
    _, headers, code = ready(si)
    if changed == "withdraw":
        assert on.delete("/api/signin/apps/notes", headers=headers).status_code == 204
    elif changed == "logout":
        assert on.post("/api/web/logout", headers=headers).status_code == 204
    else:
        with closing(db.connect(cfg.db_path)) as con:
            con.execute({"ban": "UPDATE users SET banned_at = 1 WHERE tg_id = 7",
                         "unlink": "DELETE FROM students WHERE user_id = (SELECT id FROM users WHERE tg_id = 7)"}[changed])
    assert token(on, code).json() == {"error": "invalid_grant"}


def test_max_age_past_the_session_is_login_required(si, monkeypatch):
    _, on, _ = si
    me, headers = sign_in(si)
    t = logic.now()
    helpers.set_clock(monkeypatch, lambda: t + 100)
    r = approve(on, me, headers, q=query(max_age="10"))
    assert parse_qs(urlsplit(r.json()["redirect"]).query)["error"] == ["login_required"]
    assert "code" not in r.json()["redirect"]


def test_page_headers_csrf_and_embedded_views(si):
    c, on, cfg = si
    r = on.get("/oauth/authorize" + query())
    assert r.headers["content-security-policy"] == "frame-ancestors 'none'" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    me, headers = sign_in(si)
    assert approve(on, me, {**headers, "Origin": "https://notes.example"}).status_code == 403  # a same-origin POST alone
    assert approve(on, me, {k: v for k, v in headers.items() if k != "X-KBTU"}).status_code == 403
    r = approve(on, me, headers)
    assert "no-store" in r.headers["cache-control"]
    android = "Mozilla/5.0 (Linux; Android 14; Pixel 7 Build/UQ1A; wv) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
    ios_app = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"
    for ua in (android, ios_app, ios_app + " Instagram 300.0"):
        assert on.get("/api/signin/app" + query(), headers={"X-KBTU": "1", "User-Agent": ua}).json()["message"] == "embedded"
    for ua in (ios_app + " KBTUApp/1.0", ios_app.replace("Mobile/15E148", "Version/17.0 Mobile/15E148 Safari/604.1")):
        assert on.get("/api/signin/app" + query(), headers={"X-KBTU": "1", "User-Agent": ua}).status_code == 200


def test_issued_codes_are_counted_spent_or_not(si):
    _, on, _ = si
    me, headers = sign_in(si)
    for i in range(oidc.PERSON_MINUTE):
        assert token(on, code_of(approve(on, me, headers, consent=i == 0))).status_code == 200
    assert approve(on, me, headers).status_code == 429


def test_per_app_limit(si, monkeypatch):
    _, on, _ = si
    monkeypatch.setattr(oidc, "APP_MINUTE", 1)
    me, headers = sign_in(si)
    code_of(approve(on, me, headers))
    assert approve(on, me, headers).status_code == 429


def test_token_endpoint_has_its_own_bound(si, monkeypatch):
    _, on, _ = si
    monkeypatch.setattr(oidc, "TOKEN_MINUTE", 2)
    assert [token(on, "A" * 43).status_code for _ in range(3)] == [400, 400, 429]


def test_junk_without_the_secret_never_starves_the_app(si, monkeypatch):
    _, on, _ = si
    monkeypatch.setattr(oidc, "TOKEN_MINUTE", 2)
    me, headers, code = ready(si, "gpaquest")
    assert [token(on, "A" * 43, "gpaquest", verifier=None).status_code for _ in range(3)][-1] == 429
    assert token(on, code, "gpaquest", verifier=None, secret=SECRET).status_code == 200


def test_refusals_of_approve_never_take_the_writer_lock(si, monkeypatch):
    _, on, cfg = si
    me, headers = sign_in(si)
    t = logic.now()
    helpers.set_clock(monkeypatch, lambda: t + 100)
    on.get("/api/me", headers=headers)  # the session's own "seen" write happens here, not under the lock below
    with closing(db.connect(cfg.db_path)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        started = time.monotonic()
        assert approve(on, me, headers, consent=False).status_code == 403
        assert "login_required" in approve(on, me, headers, q=query(max_age="10")).json()["redirect"]
        assert time.monotonic() - started < 2
        lock.rollback()


def test_gpaquest_switches_close_its_new_door_too(si):
    _, _, cfg = si
    on = TestClient(app.create(replace(cfg, enable_gpaquest_signin=False)), follow_redirects=False)
    me, headers = sign_in(si)
    assert approve(on, me, headers, app_id="gpaquest").status_code == 403


def test_a_miss_on_the_token_endpoint_never_takes_the_writer_lock(si):
    _, on, cfg = si
    with closing(db.connect(cfg.db_path)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        started = time.monotonic()
        assert token(on, "A" * 43).json() == {"error": "invalid_grant"}
        assert token(on, "A" * 43, "nobody").status_code == 401
        assert on.get("/api/signin/app" + query(), headers={"X-KBTU": "1"}).status_code == 200
        assert time.monotonic() - started < 2
        lock.rollback()


def test_form_body_only(si):
    _, on, _ = si
    assert on.post("/oauth/token", json={"grant_type": "authorization_code"}).json() == {"error": "invalid_request"}
    assert on.post("/oauth/token", content="grant_type=a&grant_type=b",
                   headers={"Content-Type": "application/x-www-form-urlencoded"}).json() == {"error": "invalid_request"}


def test_settings_list_withdraw_journal_and_an_older_copy(si):
    c, on, cfg = si
    me, headers = sign_in(si)
    code_of(approve(on, me, headers))
    code_of(approve(on, me, headers, q=query("gpaquest"), app_id="gpaquest"))
    names = {s["id"] for s in c.get("/api/me", headers=tma(7)).json()["signins"]}
    assert names == {"notes", "gpaquest"}
    con = db.connect(cfg.db_path)
    snapshot = Path(cfg.db_path).with_name("before.db")
    con.execute("VACUUM INTO ?", (str(snapshot),))
    assert on.delete("/api/signin/apps/notes", headers=headers).status_code == 204
    assert on.delete("/api/signin/apps/gpaquest", headers=headers).status_code == 204
    assert "signins" not in c.get("/api/me", headers=tma(7)).json()
    con.close()
    old = db.connect(str(snapshot))
    logic.account.replay_deletions(old)
    assert not old.execute("SELECT 1 FROM signin_people").fetchone()
    assert not old.execute("SELECT 1 FROM gpaquest_people").fetchone()
    old.close()


def test_a_restored_copy_asks_again_and_the_student_takes_the_numbers(si):
    c, on, cfg = si
    me, headers = sign_in(si)
    code_of(approve(on, me, headers))
    with closing(db.connect(cfg.db_path)) as con:
        restore.settle(cfg, con)
        assert con.execute("SELECT version FROM signin_people").fetchone()[0] == ""
        assert not con.execute("SELECT 1 FROM signin_codes").fetchone()
        assert ("signin_people", "user_id") in logic.account._DEL_GONE
        con.execute("DELETE FROM students WHERE user_id = ?", (me["id"],))
        assert not con.execute("SELECT 1 FROM signin_people").fetchone()


def test_off_without_a_good_key_and_withdraw_still_works(si, caplog):
    c, _, cfg = si
    off = TestClient(app.create(replace(cfg, signin_key="not a key")))
    assert "SIGNIN_KEY" in caplog.text
    for path in ("/.well-known/openid-configuration", "/oauth/jwks", "/oauth/authorize" + query(), "/api/signin/app" + query()):
        assert off.get(path).status_code == 404
    assert off.post("/oauth/token", data={"grant_type": "authorization_code"}).status_code == 404
    me, headers = sign_in(si)
    assert off.delete("/api/signin/apps/notes", headers=headers).status_code == 204
