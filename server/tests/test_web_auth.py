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

from kbtu import app as server, bot_dm, db, logic, texts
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


PICKS: dict[str, int] = {}  # each attempt's number, shown only on the starting browser's screen


def bot_start(c):
    r = c.post("/api/web/bot/start", headers=WRITE)
    assert r.status_code == 200
    PICKS[r.json()["nonce"]] = r.json()["pick"]
    return r.json()["nonce"]


def bot_finish(c, nonce, **headers):
    return c.post("/api/web/bot/finish", headers={**WRITE, **headers}, json={"nonce": nonce})


def bot_reply(cfg, nonce, uid=715, **sender):
    msg = {"date": bot_dm.now(), "chat": {"type": "private", "id": uid},
           "from": {"id": uid, "first_name": "Test", "language_code": "en", **sender}, "text": f"/start login_{nonce}"}
    with db.connect(cfg.db_path) as con:
        return bot_dm._welcome(con, cfg, msg)


def bot_buttons(cfg, nonce, uid=715):
    """The bot's three numbers as {number: callback_data}, or None."""
    reply = bot_reply(cfg, nonce, uid)
    assert nonce not in json.dumps(reply)  # outgoing replies contain no starting-browser credential
    keys = reply["reply_markup"]["inline_keyboard"]
    if not keys:
        return None
    [row] = keys
    assert len(row) == 3 and all("url" not in b and len(b["callback_data"].encode()) <= 64 for b in row)
    out = {int(b["text"]): b["callback_data"] for b in row}
    assert len(out) == 3 and all(10 <= n <= 99 and out[n].endswith(f":{n}") for n in out)
    return out


def bot_button(cfg, nonce, uid=715):
    """The button with the number the starting browser shows."""
    buttons = bot_buttons(cfg, nonce, uid)
    return buttons and buttons[PICKS[nonce]]


def bot_wrong(cfg, nonce, uid=715):
    return next(b for n, b in bot_buttons(cfg, nonce, uid).items() if n != PICKS[nonce])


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


def test_bot_nonce_and_cookie_are_fresh_and_hashed(browser, monkeypatch):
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
        assert row["tg_id"] is None and row["profile"] is None and row["confirmed"] == 0
        assert 10 <= r.json()["pick"] <= 99 and row["pick"] == r.json()["pick"]
    assert bot_finish(c, nonce).json() == {"pending": True}
    button = bot_button(cfg, nonce)
    assert bot_start(c) != nonce and c.cookies[web_auth.BOT_COOKIE] != cookie
    bot_tap(cfg, button, monkeypatch)
    assert bot_finish(c, nonce, Cookie=f"{web_auth.BOT_COOKIE}={cookie}").status_code == 403


def test_bot_confirmation_uses_normal_session_once(browser, monkeypatch):
    c, cfg = browser
    photo = "https://t.me/i/userpic/320/test.jpg"
    assert sign_in(c, widget(photo_url=photo)).status_code == 204
    classic = c.get("/api/me", headers=WEB).json()
    old = c.cookies[web_auth.COOKIE]
    nonce = bot_start(c)
    cookie = c.cookies[web_auth.BOT_COOKIE]
    button = bot_button(cfg, nonce)
    assert bot_button(cfg, nonce) == button
    assert bot_button(cfg, nonce, 716) is None
    assert bot_finish(c, nonce).json() == {"pending": True}
    edits = bot_tap(cfg, button, monkeypatch)
    assert edits[0]["text"] in bot_text("web_login_done") and edits[0]["reply_markup"] == {"inline_keyboard": []}
    signed = bot_finish(c, nonce)
    assert signed.status_code == 204 and "no-store" in signed.headers["cache-control"]
    assert c.get("/api/me", headers=WEB).json()["id"] == classic["id"]
    assert c.get("/api/me", headers={**WEB, "Cookie": f"{web_auth.COOKIE}={old}"}).status_code == 401
    assert web_auth.BOT_COOKIE not in c.cookies
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1
        assert con.execute("SELECT tg_photo_url FROM users WHERE tg_id = 715").fetchone()[0] == photo
        row = con.execute("SELECT browser, tg_id, profile, approval FROM web_bot_logins").fetchone()
        assert tuple(row) == (None, None, None, None)
        log = con.execute("SELECT actor_id, target, data FROM audit_log WHERE action = 'web_sign_in' ORDER BY id DESC").fetchone()
        assert tuple(log) == (classic["id"], f"user:{classic['id']}", '{"provider": "bot"}')
    assert bot_finish(c, nonce, Cookie=f"{web_auth.BOT_COOKIE}={cookie}").status_code == 403
    assert bot_button(cfg, nonce) is None
    assert bot_tap(cfg, button, monkeypatch)[0]["text"] in bot_text("web_login_gone")


def test_bot_two_finish_requests_issue_only_one_session(browser, monkeypatch):
    c, cfg = browser
    nonce = bot_start(c)
    bot_tap(cfg, bot_button(cfg, nonce), monkeypatch)
    cookies = dict(c.cookies)
    barrier = Barrier(2)

    def finish():
        other = TestClient(c.app, base_url=ORIGIN, cookies=cookies)
        try:
            barrier.wait(timeout=10)
            return bot_finish(other, nonce).status_code
        finally:
            other.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: finish(), range(2)))
    assert sorted(results) == [204, 403]
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1


def test_bot_forwarded_link_fails_without_the_number(browser, monkeypatch):
    """An attacker's browser starts, the victim (716) opens the forwarded link: only the attacker's screen shows the
    number, and the victim's guess or a made-up button signs no one in; a wrong tap ends the attempt for good."""
    c, cfg = browser
    nonce = bot_start(c)
    buttons = bot_buttons(cfg, nonce, 716)
    assert bot_buttons(cfg, nonce, 716) == buttons  # reopening shows the same three numbers
    assert bot_finish(c, nonce).json() == {"pending": True}  # Start is not permission to sign in
    assert c.get("/api/me", headers=WEB).status_code == 401
    other = TestClient(c.app, base_url=ORIGIN)
    assert bot_finish(other, nonce).status_code == 403
    bot_start(other)
    assert bot_finish(other, nonce).status_code == 403
    assert bot_buttons(cfg, nonce, 715) is None  # pinned to the first account that opened it
    right = buttons[PICKS[nonce]]
    approval = right.split(":")[1]
    for made_up in ("wl:" + nonce, "wl:" + approval, f"wl:{approval}:7", f"wl:{approval}:100"):
        assert bot_tap(cfg, made_up, monkeypatch, uid=716)[0]["text"] in bot_text("web_login_gone")
    bot_tap(cfg, right, monkeypatch, uid=715)  # another account's tap
    assert bot_finish(c, nonce).json() == {"pending": True}
    assert bot_tap(cfg, bot_wrong(cfg, nonce, 716), monkeypatch, uid=716)[0]["text"] in bot_text("web_login_wrong")
    assert bot_finish(c, nonce).status_code == 403
    assert bot_tap(cfg, right, monkeypatch, uid=716)[0]["text"] in bot_text("web_login_gone")
    assert c.get("/api/me", headers=WEB).status_code == 401
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 0


def test_bot_poll_is_rate_limited_per_browser(browser, monkeypatch):
    c, cfg = browser
    monkeypatch.setattr(web_auth, "POLL_PER_MINUTE", 3)
    start = logic.now() // 60 * 60
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    for _ in range(3):
        assert bot_finish(c, nonce).json() == {"pending": True}
    assert bot_finish(c, nonce).status_code == 429
    other = TestClient(c.app, base_url=ORIGIN)
    assert bot_finish(other, bot_start(other)).json() == {"pending": True}  # another browser is not held up
    set_clock(monkeypatch, lambda: start + 60)
    bot_tap(cfg, bot_button(cfg, nonce), monkeypatch)
    assert bot_finish(c, nonce).status_code == 204


@pytest.mark.parametrize("chat,sender", [
    ({"id": 716, "type": "private"}, {"id": 715}),
    ({"id": 715, "type": "group"}, {"id": 715}),
    ({"id": 715, "type": "private"}, {"id": 715, "is_bot": True}),
    ({"id": 715, "type": "private"}, {"id": "715"}),
])
def test_bot_callback_checks_private_chat_and_sender(browser, monkeypatch, chat, sender):
    c, cfg = browser
    nonce = bot_start(c)
    bot_tap(cfg, bot_button(cfg, nonce), monkeypatch, chat=chat, sender=sender)
    assert bot_finish(c, nonce).json() == {"pending": True}


@pytest.mark.parametrize(("age", "status"), [(299, 204), (300, 403)])
@pytest.mark.parametrize("approve_at_end", [False, True])
def test_bot_expiry(browser, monkeypatch, age, status, approve_at_end):
    c, cfg = browser
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    button = bot_button(cfg, nonce)
    if not approve_at_end:
        bot_tap(cfg, button, monkeypatch)
    set_clock(monkeypatch, lambda: start + age)
    if approve_at_end:
        bot_tap(cfg, button, monkeypatch)
    if age == 300:
        assert bot_button(cfg, nonce) is None
    assert bot_finish(c, nonce).status_code == status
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
    assert bot_button(cfg, bot_start(c), uid) is None


def test_bot_creation_cap_counts_spent_attempts_and_expires(browser, monkeypatch):
    c, cfg = browser
    monkeypatch.setattr(web_auth, "BOT_LIMIT", 3)
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    bot_tap(cfg, bot_button(cfg, nonce), monkeypatch)
    assert bot_finish(c, nonce).status_code == 204
    for _ in range(2):
        bot_start(c)
    r = c.post("/api/web/bot/start", headers=WRITE)
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    assert c.post("/api/web/bot/start", headers={**WRITE, "CF-Connecting-IP": "192.0.2.2"}).status_code == 200
    set_clock(monkeypatch, lambda: start + web_auth.BOT_AGE)
    bot_start(c)


def test_bot_csrf_and_malformed_nonce(browser, monkeypatch):
    c, cfg = browser
    nonce = bot_start(c)
    for headers in (WEB, {"Origin": ORIGIN}, {**WEB, "Origin": "https://other.example"}):
        for path in ("start", "finish"):
            assert c.post(f"/api/web/bot/{path}", headers=headers, json={"nonce": nonce}).json()["message"] == "csrf"
    for bad in (None, 123456, [], {}, "", "a" * 31, "a" * 33, "g" * 32):
        assert bot_finish(c, bad).status_code == 403
    assert c.post("/api/web/bot/finish", headers=WRITE, json={"code": "123456"}).status_code == 403
    bot_tap(cfg, bot_button(cfg, nonce), monkeypatch)
    assert bot_finish(c, nonce).status_code == 204


@pytest.mark.parametrize("action", ["delete", "ban", "widget"])
def test_bot_pending_proof_revoked(browser, monkeypatch, action):
    c, cfg = browser
    login(c, 715, "Test")
    nonce = bot_start(c)
    button = bot_button(cfg, nonce)
    bot_tap(cfg, button, monkeypatch)
    if action == "delete":
        delete_now(c, cfg, tma(715))
    elif action == "ban":
        with db.connect(cfg.db_path) as con:
            con.execute("UPDATE users SET banned_at = ? WHERE tg_id = 715", (logic.now(),))
            con.execute("UPDATE users SET banned_at = NULL WHERE tg_id = 715")
    else:
        assert sign_in(c).status_code == 204
    assert bot_finish(c, nonce).status_code == 403
    assert bot_tap(cfg, button, monkeypatch)[0]["text"] in bot_text("web_login_gone")


def test_bot_message_and_creation_time_do_not_move(browser, monkeypatch):
    c, cfg = browser
    start = 1797079320
    set_clock(monkeypatch, lambda: start)
    nonce = c.post("/api/web/bot/start", headers={**WRITE, "User-Agent": "iPhone Safari/605.1 <b>injected</b>"}).json()["nonce"]
    first = bot_reply(cfg, nonce)
    assert first["text"] in bot_text("web_login") and "injected" not in json.dumps(first)
    set_clock(monkeypatch, lambda: start + 60)
    assert bot_reply(cfg, nonce) == first
    with db.connect(cfg.db_path) as con:
        row = con.execute("SELECT * FROM web_bot_logins").fetchone()
        assert row["created_at"] == start
        approval = first["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[1]
        assert row["approval"] == hashlib.sha256(bytes.fromhex(approval)).digest()


def test_bot_old_link_and_button_cannot_be_registered_again(browser, monkeypatch):
    c, cfg = browser
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    old = bot_start(c)
    button = bot_button(cfg, old)
    set_clock(monkeypatch, lambda: start + web_auth.BOT_AGE)
    # Caller-supplied tokens are ignored: only the server can issue a fresh link.
    r = c.post("/api/web/bot/start", headers=WRITE, json={"nonce": old}).json()
    new = r["nonce"]
    PICKS[new] = r["pick"]
    assert new != old and bot_button(cfg, old) is None
    assert bot_button(cfg, new) != button
    bot_tap(cfg, button, monkeypatch)
    assert bot_finish(c, new).json() == {"pending": True}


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
