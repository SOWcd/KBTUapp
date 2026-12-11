"""The Telegram Login Widget and bot entrances through the real API."""
import hashlib
import hmac
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kbtu import app as server, bot_dm, db, logic
from kbtu.logic import web_auth
from test_core import BOT, delete_now, env, login, set_clock, tma  # noqa: F401


ORIGIN = "https://kbtu.sow.kz"
WEB = {"X-KBTU": "1"}
WRITE = {**WEB, "Origin": ORIGIN}


@pytest.fixture
def browser(env):
    client, cfg = env
    return TestClient(client.app, base_url=ORIGIN), cfg


def widget(uid=715, date=None, **profile):
    payload = {"id": uid, "first_name": "Test", "auth_date": logic.now() if date is None else date, **profile}
    check = "\n".join(f"{key}={value}" for key, value in sorted(payload.items()))
    key = hashlib.sha256(BOT.encode()).digest()
    return {**payload, "hash": hmac.new(key, check.encode(), hashlib.sha256).hexdigest()}


def sign_in(client, payload=None):
    return client.post("/api/web/login", headers=WRITE, json=payload if payload is not None else widget())


def test_widget_signature(browser):
    c, _ = browser
    bad = {**widget(), "first_name": "Changed"}
    assert sign_in(c, bad).json()["message"] == "web_login"
    assert c.get("/api/me", headers=WEB).status_code == 401


@pytest.mark.parametrize(("age", "status"), [(-31, 403), (-30, 204), (599, 204), (600, 403)])
def test_widget_age_and_clock_skew(browser, monkeypatch, age, status):
    c, _ = browser
    now = logic.now()
    set_clock(monkeypatch, lambda: now)
    assert sign_in(c, widget(date=now - age)).status_code == status


def test_cookie_matches_mini_app_user_and_slides(browser, monkeypatch):
    c, cfg = browser
    start = logic.now()
    current = start
    set_clock(monkeypatch, lambda: current)
    classic = c.get("/api/me", headers=tma(715)).json()
    signed = sign_in(c, widget(username="qa_user"))
    assert signed.status_code == 204
    cookie = signed.headers["set-cookie"]
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=5184000"):
        assert attribute in cookie
    token = c.cookies[web_auth.COOKIE]
    assert len(bytes.fromhex(token)) == 32
    assert "Domain=" not in cookie
    with db.connect(cfg.db_path) as con:
        row = con.execute("SELECT * FROM web_sessions").fetchone()
        assert tuple(row) == (hashlib.sha256(bytes.fromhex(token)).digest(), classic["id"], start, start)
    current += web_auth.IDLE - 5
    me = c.get("/api/me", headers=WEB)
    assert me.json()["id"] == classic["id"]
    assert me.headers["cache-control"] == "private, no-store"
    assert "Max-Age=5184000" in me.headers["set-cookie"]
    current += 10
    assert c.get("/api/me", headers=WEB).status_code == 200
    current += web_auth.IDLE
    assert c.get("/api/me", headers=WEB).status_code == 401


@pytest.mark.parametrize(("role", "days"), [("user", 90), ("moderator", 14), ("admin", 14), ("staff", 14)])
def test_active_session_expires_at_absolute_limit(browser, monkeypatch, role, days):
    c, cfg = browser
    second = TestClient(c.app, base_url=ORIGIN)
    start = current = logic.now()
    set_clock(monkeypatch, lambda: current)
    if role == "staff":
        uid = login(c, 715, "Test")["id"]
        with db.connect(cfg.db_path) as con:
            con.execute("UPDATE students SET consent_version = 'staff' WHERE user_id = ?", (uid,))
    assert sign_in(c).status_code == 204
    assert sign_in(second, widget(first_name="Second")).status_code == 204
    # A change of platform role applies even when the browser session was issued earlier.
    if role in ("moderator", "admin"):
        with db.connect(cfg.db_path) as con:
            con.execute("UPDATE users SET role = ? WHERE tg_id = 715", (role,))
    current = start + days * 86400 // 2
    assert c.get("/api/me", headers=WEB).status_code == 200
    assert second.get("/api/me", headers=WEB).status_code == 200
    current = start + days * 86400 - 1
    with db.connect(cfg.db_path) as con:
        web_auth.forget(con, current)
    assert c.get("/api/me", headers=WEB).status_code == 200
    current += 1
    expired = c.get("/api/me", headers=WEB)
    assert expired.status_code == 401 and expired.json()["message"] == "web_session"
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1
        web_auth.forget(con, current)
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 0


def test_new_environment_admin_cannot_resume_old_browser_session(browser, monkeypatch):
    c, cfg = browser
    start = current = logic.now()
    set_clock(monkeypatch, lambda: current)
    assert sign_in(c).status_code == 204
    current = start + 14 * 86400
    c.app.state.cfg = replace(cfg, admins=frozenset({715}))
    assert c.get("/api/me", headers=WEB).status_code == 401
    c.app.state.cfg = cfg
    assert c.get("/api/me", headers=WEB).status_code == 401


def test_logout_revokes_cookie_and_does_not_release_proof(browser):
    c, cfg = browser
    proof = widget()
    assert sign_in(c, proof).status_code == 204
    old = c.cookies[web_auth.COOKIE]
    assert sign_in(c, proof).status_code == 403
    done = c.post("/api/web/logout", headers=WRITE)
    assert done.status_code == 204
    assert "Max-Age=0" in done.headers["set-cookie"]
    assert web_auth.COOKIE not in c.cookies
    assert c.get("/api/me", headers={**WEB, "Cookie": f"{web_auth.COOKIE}={old}"}).status_code == 401
    assert sign_in(c, proof).status_code == 403
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 0


@pytest.mark.parametrize("mini_app", [False, True])
def test_logout_all_revokes_only_viewers_browsers(browser, monkeypatch, mini_app):
    c, cfg = browser
    second = TestClient(c.app, base_url=ORIGIN)
    other = TestClient(c.app, base_url=ORIGIN)
    assert sign_in(c).status_code == 204
    assert sign_in(second, widget(first_name="Second")).status_code == 204
    assert sign_in(other, widget(uid=716)).status_code == 204
    token = c.cookies[web_auth.COOKIE]
    url = "/api/web/logout-all"
    caller = other if mini_app else c
    auth = tma(715) if mini_app else {}
    for invalid in (WEB, {"Origin": ORIGIN}, {**WEB, "Origin": "https://other.example"}):
        assert caller.post(url, headers={**auth, **invalid}).json()["message"] == "csrf"
    assert TestClient(c.app, base_url=ORIGIN).post(url, headers=WRITE).status_code == 401
    assert c.get("/api/me", headers=WEB).status_code == 200
    assert second.get("/api/me", headers=WEB).status_code == 200

    # A successful cookie-authenticated request would usually renew its cookie on this tick.
    later = logic.now() + 1
    set_clock(monkeypatch, lambda: later)
    done = caller.post(url, headers={**auth, **WRITE})
    assert done.status_code == 204 and "no-store" in done.headers["cache-control"]
    if mini_app:
        assert "set-cookie" not in done.headers
    else:
        assert len(done.headers.get_list("set-cookie")) == 1
        assert "Max-Age=0" in done.headers["set-cookie"]
        assert web_auth.COOKIE not in c.cookies
    assert c.get("/api/me", headers={**WEB, "Cookie": f"{web_auth.COOKIE}={token}"}).status_code == 401
    assert second.get("/api/me", headers=WEB).status_code == 401
    assert other.get("/api/me", headers=WEB).json()["tg"]["id"] == 716
    assert c.get("/api/me", headers=tma(715)).status_code == 200
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1


def test_account_erasure_revokes_sessions(browser):
    c, cfg = browser
    login(c, 715, "Test")
    proof = widget()
    assert sign_in(c, proof).status_code == 204
    delete_now(c, cfg, tma(715))
    assert c.get("/api/me", headers=WEB).status_code == 401
    assert sign_in(c, proof).status_code == 403
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 0


def test_platform_ban_revokes_every_session(browser):
    c, cfg = browser
    assert sign_in(c).status_code == 204
    second = TestClient(c.app, base_url=ORIGIN)
    assert sign_in(second, widget(username="qa_user")).status_code == 204
    admin = c.get("/api/me", headers=tma(918)).json()
    target = c.get("/api/me", headers=WEB).json()
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE id = ?", (admin["id"],))
    assert c.post("/api/admin/ban", headers=tma(918), json={"userId": target["id"], "on": True, "reason": "Test ban"}).status_code == 200
    assert sign_in(c, widget(first_name="Banned")).json()["message"] == "banned"
    assert c.post("/api/admin/ban", headers=tma(918), json={"userId": target["id"], "on": False}).status_code == 200
    assert c.get("/api/me", headers=WEB).status_code == 401
    assert second.get("/api/me", headers=WEB).status_code == 401


def test_cookie_csrf_and_credential_precedence(browser):
    c, _ = browser
    proof = widget()
    assert c.post("/api/web/login", json=proof, headers=WEB).status_code == 403
    assert sign_in(c, proof).status_code == 204
    assert c.get("/api/me").status_code == 403
    assert c.get("/api/me", headers={**WEB, "Authorization": "tma invalid"}).json()["message"] == "init_data"
    body = {"lang": "kk"}
    for missing in (WEB, {"Origin": ORIGIN}, {**WEB, "Origin": "https://other.example"}):
        assert c.patch("/api/me", headers=missing, json=body).json()["message"] == "csrf"
        assert c.post("/api/web/logout", headers=missing).status_code == 403
    assert c.patch("/api/me", headers=WRITE, json=body).status_code == 200
    assert c.patch("/api/me", headers=tma(715), json={"lang": "en"}).status_code == 200
    assert c.post("/api/ms/start", headers=WRITE).json()["message"] == "telegram"
    assert c.post("/api/ms/start", headers=tma(715)).status_code == 200


def test_award_shared_from_a_browser_is_the_cards_words(browser, monkeypatch):
    """Outside Telegram there is no card: the share sheet gets the card's own words, plain, and its button's link (the
    award's minted gl_ link, never the bare bot link). Only with the app's header, as every browser write."""
    import httpx
    from kbtu import app as server, texts
    sent = []
    real = httpx.AsyncClient

    def telegram(r):
        sent.append(json.loads(r.content)["result"])
        return httpx.Response(200, json={"ok": True, "result": {"id": "prep1"}})
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(telegram)))
    c, cfg = browser
    assert sign_in(c).status_code == 204
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 715")
    card = {"kind": "gl", "code": "init26", "uses": 1, "days": 7}
    assert c.post("/api/share", headers={"Origin": ORIGIN}, json={**card, "link": True}).status_code == 403
    web = c.post("/api/share", headers=WRITE, json={**card, "link": True}).json()
    assert web["link"].startswith(f"https://t.me/{cfg.bot_username}?startapp=gl_") and "id" not in web
    # the Mini App's card, word for word: the same lines without the bold, the button's link below them
    assert c.post("/api/share", headers=tma(715), json=card).json() == {"id": "prep1"}
    html = sent[0]["input_message_content"]["message_text"]
    assert "<b>" in html and web["text"] == html.replace("<b>", "").replace("</b>", "") and "<" not in web["text"]
    assert texts.plain("<b>A &amp; B</b> &lt;3") == "A & B <3"


def test_body_capped_before_it_is_read(browser):
    """A Body(...) route's JSON is capped before FastAPI reads it whole (no account in front of sign-in), by its length
    or, sent in chunks without one, as it streams; a normal one still goes through."""
    c, _ = browser
    big = json.dumps({"hash": "x" * server.BODY_BYTES}).encode()
    r = c.post("/api/web/login", headers={**WRITE, "Content-Type": "application/json"}, content=big)
    assert r.status_code == 400 and r.json()["message"] == "too_big"
    r = c.post("/api/web/login", headers={**WRITE, "Content-Type": "application/json"}, content=iter([big[:600_000], big[600_000:]]))
    assert r.status_code == 400 and r.json()["message"] == "too_big"
    assert sign_in(c).status_code == 204


def bot_start(c):
    r = c.post("/api/web/bot/start", headers=WRITE)
    assert r.status_code == 200
    return r.json()["nonce"]


def bot_finish(c, code, **headers):
    return c.post("/api/web/bot/finish", headers={**WRITE, **headers}, json={"code": code})


def bot_reply(cfg, nonce, uid=715, **sender):
    msg = {"date": bot_dm.now(), "chat": {"type": "private", "id": uid},
           "from": {"id": uid, "first_name": "Test", "language_code": "en", **sender}, "text": f"/start login_{nonce}"}
    with db.connect(cfg.db_path) as con:
        return bot_dm._welcome(con, cfg, msg)


def bot_code(cfg, nonce, uid=715):
    """The code in the bot's answer; None: it says the link is gone."""
    reply = bot_reply(cfg, nonce, uid)
    assert nonce not in json.dumps(reply)  # the bot persists outgoing replies for retries
    keys = reply["reply_markup"]["inline_keyboard"]
    if not keys:
        return None
    [[button]] = keys
    start, code = button["url"].split("#login=")
    assert start == f"https://{cfg.domain}/" and f"<code>{code}</code>" in reply["text"]
    return code


def wrong(code):
    return f"{(int(code) + 1) % 10**6:06d}"


def test_bot_nonce_and_cookie_are_fresh_and_hashed(browser):
    c, cfg = browser
    r = c.post("/api/web/bot/start", headers=WRITE)
    nonce, cookie = r.json()["nonce"], c.cookies[web_auth.BOT_COOKIE]
    assert len(bytes.fromhex(nonce)) == 16
    assert r.json()["url"] == f"https://t.me/{cfg.bot_username}?start=login_{nonce}"
    assert "no-store" in r.headers["cache-control"]
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=300"):
        assert flag in r.headers["set-cookie"]
    assert "Domain=" not in r.headers["set-cookie"]
    with db.connect(cfg.db_path) as con:
        row = con.execute("SELECT * FROM web_bot_logins").fetchone()
        assert row["digest"] == hashlib.sha256(bytes.fromhex(nonce)).digest()
        assert row["browser"] == hashlib.sha256(bytes.fromhex(cookie)).digest()
        assert row["tg_id"] is None and row["profile"] is None
    assert bot_finish(c, web_auth._code(cfg.token_key, row["digest"])).status_code == 403  # not opened in Telegram yet
    code = bot_code(cfg, nonce)
    assert bot_start(c) != nonce and c.cookies[web_auth.BOT_COOKIE] != cookie
    assert bot_finish(c, code).status_code == 403  # a fresh start: the old code signs in nothing here


def test_bot_code_uses_normal_session_once(browser):
    c, cfg = browser
    photo = "https://t.me/i/userpic/320/test.jpg"
    assert sign_in(c, widget(photo_url=photo)).status_code == 204
    classic = c.get("/api/me", headers=WEB).json()
    old = c.cookies[web_auth.COOKIE]
    nonce = bot_start(c)
    cookie = c.cookies[web_auth.BOT_COOKIE]
    code = bot_code(cfg, nonce)
    assert bot_code(cfg, nonce) == code  # Start pressed twice
    assert bot_code(cfg, nonce, 716) is None  # a second Telegram account cannot replace the first
    signed = bot_finish(c, code)
    assert signed.status_code == 204 and "no-store" in signed.headers["cache-control"]
    assert c.get("/api/me", headers=WEB).json()["id"] == classic["id"]
    assert c.get("/api/me", headers={**WEB, "Cookie": f"{web_auth.COOKIE}={old}"}).status_code == 401
    assert web_auth.BOT_COOKIE not in c.cookies
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1
        assert con.execute("SELECT tg_photo_url FROM users WHERE tg_id = 715").fetchone()[0] == photo
        row = con.execute("SELECT browser, tg_id, profile FROM web_bot_logins").fetchone()
        assert tuple(row) == (None, None, None)
        log = con.execute("SELECT actor_id, target, data FROM audit_log WHERE action = 'web_sign_in' ORDER BY id DESC").fetchone()
        assert tuple(log) == (classic["id"], f"user:{classic['id']}", '{"provider": "bot"}')
    assert bot_finish(c, code, Cookie=f"{web_auth.BOT_COOKIE}={cookie}").status_code == 403
    assert bot_code(cfg, nonce) is None


def test_bot_forwarded_link_signs_in_nobody(browser):
    """Someone's start link opened by another person: no session for the sender, and the opener's browser has no cookie."""
    c, cfg = browser
    code = bot_code(cfg, bot_start(c), 716)
    other = TestClient(c.app, base_url=ORIGIN)
    assert bot_finish(other, code).status_code == 403
    bot_start(other)
    assert bot_finish(other, code).status_code == 403
    assert bot_finish(c, code, Cookie=f"{web_auth.BOT_COOKIE}=bad").status_code == 403
    assert c.get("/api/me", headers=WEB).status_code == 401  # the sender, who was never told the code


def test_bot_wrong_codes_kill_the_attempt(browser):
    c, cfg = browser
    code = bot_code(cfg, bot_start(c))
    for _ in range(web_auth.BOT_TRIES - 1):
        assert bot_finish(c, wrong(code)).status_code == 403
    again = TestClient(c.app, base_url=ORIGIN, cookies=dict(c.cookies))
    assert bot_finish(again, wrong(code)).status_code == 403
    assert bot_finish(c, code).status_code == 403
    code = bot_code(cfg, bot_start(c))
    assert bot_finish(c, wrong(code)).status_code == 403 and bot_finish(c, code).status_code == 204


@pytest.mark.parametrize(("age", "status"), [(299, 204), (300, 403)])
def test_bot_expiry(browser, monkeypatch, age, status):
    c, cfg = browser
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    code = bot_code(cfg, nonce)
    set_clock(monkeypatch, lambda: start + age)
    if age == 300:
        assert bot_code(cfg, nonce) is None
    assert bot_finish(c, code).status_code == status
    if age == 300:
        with db.connect(cfg.db_path) as con:
            web_auth.forget(con, logic.now())
            assert con.execute("SELECT COUNT(*) FROM web_bot_logins").fetchone()[0] == 0


@pytest.mark.parametrize("sender", [{"id": 716}, {"is_bot": True}])
def test_bot_start_checks_telegram_sender(browser, sender):
    c, cfg = browser
    assert bot_reply(cfg, bot_start(c), **sender) is None


@pytest.mark.parametrize("uid", [-1, web_auth.DEMO_TG_ID])
def test_bot_start_refuses_made_up_ids(browser, uid):
    c, cfg = browser
    assert bot_code(cfg, bot_start(c), uid) is None


def test_bot_creation_cap_counts_spent_attempts_and_expires(browser, monkeypatch):
    c, cfg = browser
    monkeypatch.setattr(web_auth, "BOT_LIMIT", 3)
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    assert bot_finish(c, bot_code(cfg, bot_start(c))).status_code == 204
    for _ in range(2):
        bot_start(c)
    r = c.post("/api/web/bot/start", headers=WRITE)
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    assert c.post("/api/web/bot/start", headers={**WRITE, "CF-Connecting-IP": "192.0.2.2"}).status_code == 200
    set_clock(monkeypatch, lambda: start + web_auth.BOT_AGE)
    bot_start(c)


def test_bot_csrf_and_malformed_code(browser):
    c, cfg = browser
    code = bot_code(cfg, bot_start(c))
    for headers in (WEB, {"Origin": ORIGIN}, {**WEB, "Origin": "https://other.example"}):
        for path in ("start", "finish"):
            assert c.post(f"/api/web/bot/{path}", headers=headers, json={"code": code}).json()["message"] == "csrf"
    for bad in (None, 123456, [], {}, "", "12345", "1234567", "\u0661" * 6):
        assert bot_finish(c, bad).status_code == 403
    assert bot_finish(c, code).status_code == 204  # malformed ones aren't tries


@pytest.mark.parametrize("action", ["delete", "ban", "widget"])
def test_bot_pending_proof_revoked(browser, action):
    c, cfg = browser
    login(c, 715, "Test")
    code = bot_code(cfg, bot_start(c))
    if action == "delete":
        delete_now(c, cfg, tma(715))
    elif action == "ban":
        with db.connect(cfg.db_path) as con:
            con.execute("UPDATE users SET banned_at = ? WHERE tg_id = 715", (logic.now(),))
            con.execute("UPDATE users SET banned_at = NULL WHERE tg_id = 715")
    else:
        assert sign_in(c).status_code == 204
    assert bot_finish(c, code).status_code == 403


def test_sign_in_log_lasts_ninety_days(browser, monkeypatch):
    c, cfg = browser
    start = (logic.now() + 5 * 3600) // 86400 * 86400 - 4 * 3600  # 01:00 in Almaty: the night's job runs until 03:00
    set_clock(monkeypatch, lambda: start)
    assert sign_in(c).status_code == 204
    for days, left in ((89, 1), (91, 0)):
        set_clock(monkeypatch, lambda: start + days * 86400)
        with db.connect(cfg.db_path) as con:
            logic.stats_day(con)
            assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'web_sign_in'").fetchone()[0] == left
