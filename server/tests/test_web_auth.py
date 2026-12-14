"""The Telegram Login Widget and bot entrances through the real API."""
import asyncio
import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from kbtu import app as server, bot, bot_dm, db, logic, texts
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


def bot_finish(c, nonce, **headers):
    return c.post("/api/web/bot/finish", headers={**WRITE, **headers}, json={"nonce": nonce})


def bot_reply(cfg, nonce, uid=715, **sender):
    msg = {"date": bot_dm.now(), "chat": {"type": "private", "id": uid},
           "from": {"id": uid, "first_name": "Test", "language_code": "en", **sender}, "text": f"/start login_{nonce}"}
    with db.connect(cfg.db_path) as con:
        return bot_dm._welcome(con, cfg, msg)


def bot_button(cfg, nonce, uid=715):
    reply = bot_reply(cfg, nonce, uid)
    keys = reply["reply_markup"]["inline_keyboard"]
    if not keys:
        return None
    [[back], [undo]] = keys
    assert back["url"] == f"https://{cfg.domain}/#bot_login={nonce}"
    assert "callback_data" not in back and "url" not in undo
    assert undo["callback_data"].startswith("wr:") and len(undo["callback_data"].encode()) <= 64
    # Most tests begin after the notice was delivered; delivery failures have their own coverage below.
    with db.connect(cfg.db_path) as con:
        web_auth.bot_delivered(con, undo["callback_data"][3:], uid)
    return undo["callback_data"]


def bot_text(kind):
    return {texts.bot_message(lang, kind)[0] for lang in ("ru", "kk", "en")}


def bot_tap(cfg, button, monkeypatch, uid=715, chat=None, sender=None):
    calls = []

    async def tg(_cfg, _http, method, body):
        calls.append((method, body))
        return {}

    monkeypatch.setattr(bot_dm, "_tg", tg)
    cq = {"id": "query", "data": button, "from": sender or {"id": uid, "language_code": "en"},
          "message": {"message_id": 1, "chat": chat or {"id": uid, "type": "private"}}}
    with db.connect(cfg.db_path) as con:
        asyncio.run(bot_dm._tapped(cfg, None, con, cq))
    return [body for method, body in calls if method == "editMessageText"]


def test_bot_nonce_and_cookie_are_fresh_and_hashed(browser):
    c, cfg = browser
    r = c.post("/api/web/bot/start", headers=WRITE)
    nonce, cookie = r.json()["nonce"], c.cookies[web_auth.BOT_COOKIE]
    assert len(bytes.fromhex(nonce)) == 16 and web_auth.BOT_AGE == 120
    assert r.json()["url"] == f"https://t.me/{cfg.bot_username}?start=login_{nonce}"
    assert "no-store" in r.headers["cache-control"]
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=180"):
        assert flag in r.headers["set-cookie"]
    assert "Domain=" not in r.headers["set-cookie"]
    with db.connect(cfg.db_path) as con:
        row = con.execute("SELECT * FROM web_bot_logins").fetchone()
        assert row["digest"] == hashlib.sha256(bytes.fromhex(nonce)).digest()
        assert row["browser"] == hashlib.sha256(bytes.fromhex(cookie)).digest()
        assert row["tg_id"] is None and row["session"] is None
    assert bot_finish(c, nonce).json() == {"pending": True}
    bot_button(cfg, nonce)
    assert bot_start(c) != nonce and c.cookies[web_auth.BOT_COOKIE] != cookie
    assert bot_finish(c, nonce, Cookie=f"{web_auth.BOT_COOKIE}={cookie}").status_code == 403
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 0


def test_bot_start_registers_and_issues_a_session_without_a_tap(browser):
    c, cfg = browser
    nonce = bot_start(c)
    undo = bot_button(cfg, nonce)
    with db.connect(cfg.db_path) as con:
        u = con.execute("SELECT id, can_dm FROM users WHERE tg_id = 715").fetchone()
        assert u is not None and u["can_dm"] == 1
        assert con.execute("SELECT COUNT(*) FROM web_sessions WHERE user_id = ?", (u["id"],)).fetchone()[0] == 1
        row = con.execute("SELECT * FROM web_bot_logins").fetchone()
        assert row["revocation"] == hashlib.sha256(bytes.fromhex(undo[3:])).digest()
    assert bot_button(cfg, nonce) == undo and bot_button(cfg, nonce, 716) is None
    assert bot_finish(c, nonce).status_code == 204
    assert c.get("/api/me", headers=WEB).json()["id"] == u["id"]


def test_bot_collection_retries_the_same_normal_session(browser):
    c, cfg = browser
    photo = "https://t.me/i/userpic/320/test.jpg"
    assert sign_in(c, widget(photo_url=photo)).status_code == 204
    classic = c.get("/api/me", headers=WEB).json()
    old = c.cookies[web_auth.COOKIE]
    nonce = bot_start(c)
    cookie = c.cookies[web_auth.BOT_COOKIE]
    bot_button(cfg, nonce)
    signed = bot_finish(c, nonce)
    assert signed.status_code == 204 and "no-store" in signed.headers["cache-control"]
    assert c.get("/api/me", headers=WEB).json()["id"] == classic["id"]
    assert c.get("/api/me", headers={**WEB, "Cookie": f"{web_auth.COOKIE}={old}"}).status_code == 401
    assert c.cookies[web_auth.BOT_COOKIE] == cookie
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1
        assert con.execute("SELECT tg_photo_url FROM users WHERE tg_id = 715").fetchone()[0] == photo
        row = con.execute("SELECT browser, tg_id, session, revocation, collected_at FROM web_bot_logins").fetchone()
        assert row["browser"] == web_auth._digest(cookie) and row["collected_at"] is not None and row["tg_id"] == 715 and row["session"] is not None and row["revocation"] is not None
        log = con.execute("SELECT actor_id, target, data FROM audit_log WHERE action = 'web_sign_in' ORDER BY id DESC").fetchone()
        assert tuple(log) == (classic["id"], f"user:{classic['id']}", '{"provider": "bot"}')
    token = c.cookies[web_auth.COOKIE]
    assert bot_finish(c, nonce, Cookie=f"{web_auth.BOT_COOKIE}={cookie}").status_code == 204
    assert c.cookies[web_auth.COOKIE] == token
    assert bot_finish(c, nonce).status_code == 204  # Retrying with the new session cookie must not revoke itself.
    assert c.get("/api/me", headers=WEB).status_code == 200


def test_bot_two_finish_requests_collect_the_same_session(browser):
    c, cfg = browser
    nonce = bot_start(c)
    bot_button(cfg, nonce)
    cookies = dict(c.cookies)
    barrier = Barrier(2)

    def finish():
        other = TestClient(c.app, base_url=ORIGIN, cookies=cookies)
        try:
            barrier.wait(timeout=10)
            response = bot_finish(other, nonce)
            return response.status_code, other.cookies.get(web_auth.COOKIE)
        finally:
            other.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: finish(), range(2)))
    assert results[0] == results[1] and results[0][0] == 204 and results[0][1]
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1


def test_bot_return_nonce_requires_original_browser_cookie(browser):
    c, cfg = browser
    nonce = bot_start(c)
    bot_button(cfg, nonce)
    other = TestClient(c.app, base_url=ORIGIN)
    assert bot_finish(other, nonce).status_code == 403
    bot_start(other)
    assert bot_finish(other, nonce).status_code == 403
    # A new tab in the original browser has its cookie even without localStorage.
    same = TestClient(c.app, base_url=ORIGIN, cookies=dict(c.cookies))
    assert bot_finish(same, nonce).status_code == 204
    assert same.get("/api/me", headers=WEB).status_code == 200


@pytest.mark.parametrize("collected", [False, True])
def test_bot_forwarded_link_can_be_revoked_before_or_after_collection(browser, monkeypatch, collected):
    c, cfg = browser
    nonce = bot_start(c)
    undo = bot_button(cfg, nonce, 716)  # The owner accepts a forwarded login link signing in its opener.
    if collected:
        assert bot_finish(c, nonce).status_code == 204
    edits = bot_tap(cfg, undo, monkeypatch, uid=716)
    assert edits[0]["text"] in bot_text("web_login_revoked") and edits[0]["reply_markup"] == {"inline_keyboard": []}
    assert bot_finish(c, nonce).status_code == 403
    assert c.get("/api/me", headers=WEB).status_code == 401
    assert bot_button(cfg, nonce) is None
    assert bot_tap(cfg, undo, monkeypatch, uid=716)[0]["text"] in bot_text("web_login_gone")


@pytest.mark.parametrize("age", [0, 86400])
def test_bot_revocation_survives_nonce_expiry_and_ends_all_user_sessions(browser, monkeypatch, age):
    c, cfg = browser
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    other = TestClient(c.app, base_url=ORIGIN)
    assert sign_in(other).status_code == 204
    stranger = TestClient(c.app, base_url=ORIGIN)
    assert sign_in(stranger, widget(716)).status_code == 204
    pending = TestClient(c.app, base_url=ORIGIN)
    pending_nonce = bot_start(pending)
    bot_button(cfg, pending_nonce)
    nonce = bot_start(c)
    undo = bot_button(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204
    set_clock(monkeypatch, lambda: start + age)
    with db.connect(cfg.db_path) as con:
        web_auth.forget(con, logic.now())
    assert c.get("/api/me", headers=WEB).status_code == 200
    bot_tap(cfg, undo, monkeypatch)
    assert c.get("/api/me", headers=WEB).status_code == 401
    assert other.get("/api/me", headers=WEB).status_code == 401
    assert bot_finish(pending, pending_nonce).status_code == 403
    assert stranger.get("/api/me", headers=WEB).status_code == 200


@pytest.mark.parametrize("chat,sender", [
    ({"id": 716, "type": "private"}, {"id": 715}),
    ({"id": 716, "type": "private"}, {"id": 716}),
    ({"id": 715, "type": "group"}, {"id": 715}),
    ({"id": 715, "type": "private"}, {"id": 715, "is_bot": True}),
    ({"id": 715, "type": "private"}, {"id": "715"}),
])
def test_bot_revoke_checks_private_chat_and_owner(browser, monkeypatch, chat, sender):
    c, cfg = browser
    nonce = bot_start(c)
    undo = bot_button(cfg, nonce)
    bot_tap(cfg, undo, monkeypatch, chat=chat, sender=sender)
    assert bot_finish(c, nonce).status_code == 204


def test_bot_public_nonce_and_legacy_buttons_cannot_revoke(browser, monkeypatch):
    c, cfg = browser
    nonce = bot_start(c)
    bot_button(cfg, nonce)
    for button in ("wr:" + nonce, "wl:" + nonce, "wr:bad"):
        bot_tap(cfg, button, monkeypatch)
    assert bot_finish(c, nonce).status_code == 204


@pytest.mark.parametrize(("age", "status"), [(119, 204), (120, 403)])
@pytest.mark.parametrize("start_at_end", [False, True])
def test_bot_expiry(browser, monkeypatch, age, status, start_at_end):
    c, cfg = browser
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    if not start_at_end:
        bot_button(cfg, nonce)
    set_clock(monkeypatch, lambda: start + age)
    if start_at_end:
        assert bool(bot_button(cfg, nonce)) == (age < 120)
    assert bot_finish(c, nonce).status_code == status
    if age == 120:
        with db.connect(cfg.db_path) as con:
            web_auth.forget(con, logic.now())
            assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 0


@pytest.mark.parametrize("sender", [{"id": 716}, {"is_bot": True}])
def test_bot_start_checks_telegram_sender(browser, sender):
    c, cfg = browser
    assert bot_reply(cfg, bot_start(c), **sender) is None


@pytest.mark.parametrize("uid", [-1, web_auth.DEMO_TG_ID, True])
def test_bot_start_refuses_made_up_ids(browser, uid):
    c, cfg = browser
    assert bot_button(cfg, bot_start(c), uid) is None


def test_bot_creation_cap_counts_spent_and_expired_attempts(browser, monkeypatch):
    c, cfg = browser
    monkeypatch.setattr(web_auth, "BOT_LIMIT", 3)
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    bot_button(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204
    for _ in range(2):
        bot_start(c)
    for age in (0, 120, 299):
        set_clock(monkeypatch, lambda: start + age)
        r = c.post("/api/web/bot/start", headers=WRITE)
        assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    assert c.post("/api/web/bot/start", headers={**WRITE, "CF-Connecting-IP": "192.0.2.2"}).status_code == 200
    set_clock(monkeypatch, lambda: start + web_auth.BOT_WINDOW)
    bot_start(c)


def test_bot_csrf_and_malformed_nonce(browser):
    c, cfg = browser
    nonce = bot_start(c)
    for headers in (WEB, {"Origin": ORIGIN}, {**WEB, "Origin": "https://other.example"}):
        for path in ("start", "finish"):
            assert c.post(f"/api/web/bot/{path}", headers=headers, json={"nonce": nonce}).json()["message"] == "csrf"
    for bad in (None, 123456, [], {}, "", "a" * 31, "a" * 33, "g" * 32):
        assert bot_finish(c, bad).status_code == 403
    assert c.post("/api/web/bot/finish", headers=WRITE, json={"code": "123456"}).status_code == 403
    bot_button(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204


@pytest.mark.parametrize("action", ["delete", "ban", "widget"])
def test_bot_pending_session_revoked(browser, action):
    c, cfg = browser
    login(c, 715, "Test")
    nonce = bot_start(c)
    bot_button(cfg, nonce)
    if action == "delete":
        delete_now(c, cfg, tma(715))
    elif action == "ban":
        with db.connect(cfg.db_path) as con:
            con.execute("UPDATE users SET banned_at = ? WHERE tg_id = 715", (logic.now(),))
            con.execute("UPDATE users SET banned_at = NULL WHERE tg_id = 715")
    else:
        assert sign_in(c).status_code == 204
    assert bot_finish(c, nonce).status_code == 403


def test_bot_device_is_allowlisted(browser):
    c, cfg = browser
    nonce = c.post("/api/web/bot/start", headers={**WRITE, "User-Agent": "iPhone Safari/605.1 <b>injected</b>"}).json()["nonce"]
    reply = bot_reply(cfg, nonce)
    assert reply["text"].startswith("\u2705") and "iPhone, Safari" in reply["text"]
    assert "injected" not in reply["text"] and "<b>" not in reply["text"]
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT device FROM web_bot_logins").fetchone()[0] == "iPhone, Safari"


def test_bot_old_link_cannot_be_registered_again(browser, monkeypatch):
    c, cfg = browser
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    old = bot_start(c)
    set_clock(monkeypatch, lambda: start + web_auth.BOT_AGE)
    new = c.post("/api/web/bot/start", headers=WRITE, json={"nonce": old}).json()["nonce"]
    assert new != old and bot_button(cfg, old) is None
    assert bot_finish(c, new).json() == {"pending": True}


@pytest.mark.parametrize("failure", ["network", "refused", "success"])
def test_bot_collection_waits_for_notice_delivery(browser, monkeypatch, failure):
    import httpx

    c, cfg = browser
    nonce = bot_start(c)
    reply = bot_reply(cfg, nonce)
    assert bot_finish(c, nonce).json() == {"pending": True}

    async def send(_cfg, _http, method, body):
        assert method == "sendMessage" and body == reply
        if failure == "network":
            raise httpx.ConnectError("offline")
        return httpx.Response(200 if failure == "success" else 400, json={"ok": failure == "success"})

    monkeypatch.setattr(bot, "_tg", send)
    if failure == "network":
        with pytest.raises(httpx.ConnectError):
            asyncio.run(bot._send(cfg, None, reply))
    else:
        asyncio.run(bot._send(cfg, None, reply))
    if failure == "success":
        assert bot_finish(c, nonce).status_code == 204
    else:
        assert bot_finish(c, nonce).json() == {"pending": True}
        assert bot_reply(cfg, nonce) == reply  # A replay recovers the original private button without reissuing.
        assert bot_button(cfg, nonce)
        assert bot_finish(c, nonce).status_code == 204
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1


def test_bot_revokes_even_if_telegram_acknowledgement_fails(browser, monkeypatch):
    import httpx

    c, cfg = browser
    nonce = bot_start(c)
    undo = bot_button(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204

    async def fail(*args):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(bot_dm, "_tg", fail)
    cq = {"id": "query", "data": undo, "from": {"id": 715},
          "message": {"message_id": 1, "chat": {"id": 715, "type": "private"}}}
    with db.connect(cfg.db_path) as con, pytest.raises(httpx.ConnectError):
        asyncio.run(bot_dm._tapped(cfg, None, con, cq))
    assert c.get("/api/me", headers=WEB).status_code == 401


def test_bot_revoke_racing_collection_always_ends_the_session(browser):
    c, cfg = browser
    nonce = bot_start(c)
    undo = bot_button(cfg, nonce)
    barrier = Barrier(2)

    def revoke():
        with db.connect(cfg.db_path) as con:
            barrier.wait(timeout=10)
            return web_auth.bot_revoke(con, undo[3:], {"id": 715})

    def finish():
        barrier.wait(timeout=10)
        return bot_finish(c, nonce).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        revoked, finished = pool.submit(revoke), pool.submit(finish)
        assert revoked.result() is True
        assert finished.result() in (204, 403)
    assert c.get("/api/me", headers=WEB).status_code == 401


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


def test_bot_lost_collection_response_recovers_for_sixty_seconds(browser, monkeypatch):
    c, cfg = browser
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    cookie = c.cookies[web_auth.BOT_COOKIE]
    bot_button(cfg, nonce)
    set_clock(monkeypatch, lambda: start + 119)
    # The server commits but its response, including Set-Cookie, never reaches this browser.
    lost = TestClient(c.app, base_url=ORIGIN, cookies=dict(c.cookies))
    assert bot_finish(lost, nonce).status_code == 204
    token = lost.cookies[web_auth.COOKIE]
    set_clock(monkeypatch, lambda: start + 178)
    with db.connect(cfg.db_path) as con:
        web_auth.forget(con, logic.now())  # The original nonce expired; a collected session must survive.
    assert bot_finish(c, nonce).status_code == 204
    assert c.cookies[web_auth.COOKIE] == token
    assert c.get("/api/me", headers=WEB).status_code == 200
    set_clock(monkeypatch, lambda: start + 179)
    # A retry does not extend the original collection deadline.
    assert bot_finish(c, nonce, Cookie=f"{web_auth.BOT_COOKIE}={cookie}").status_code == 403
    with db.connect(cfg.db_path) as con:
        web_auth.forget(con, logic.now())
        assert con.execute("SELECT browser FROM web_bot_logins").fetchone()[0] is None
    assert c.get("/api/me", headers=WEB).status_code == 200


@pytest.mark.parametrize("action", ["logout", "logout-all", "not-me"])
def test_bot_collection_retry_never_restores_a_revoked_session(browser, monkeypatch, action):
    c, cfg = browser
    nonce = bot_start(c)
    cookie = c.cookies[web_auth.BOT_COOKIE]
    undo = bot_button(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204
    if action == "not-me":
        bot_tap(cfg, undo, monkeypatch)
    else:
        assert c.post(f"/api/web/{action}", headers=WRITE).status_code == 204
    assert bot_finish(c, nonce, Cookie=f"{web_auth.BOT_COOKIE}={cookie}").status_code == 403
    assert c.get("/api/me", headers=WEB).status_code == 401
