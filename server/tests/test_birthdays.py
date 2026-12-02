"""A full birth date belongs only to its owner; friends hear only with a separate, current opt-in."""
import asyncio
import json

import httpx
import pytest

from helpers import delete_now, env, it_club, login, set_clock, tma  # noqa: F401
from kbtu import outbox, texts
from kbtu.logic import account, birthdays, career_people, chess, core, fchannel_feed, friends


@pytest.fixture
def clock(monkeypatch):
    tick = [core.at("2026-12-02", "12:00")]
    set_clock(monkeypatch, lambda: tick[0])
    monkeypatch.setattr(outbox, "now", lambda: tick[0])
    return tick


def save(c, tg=10, date="2004-12-02", **extra):
    r = c.patch("/api/me", headers=tma(tg), json={"birthDate": date, "birthDateConsent": True, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def public(value):
    """Check nested people as well as top-level cards, including an accidental bare birth year."""
    if isinstance(value, dict):
        assert all("birth" not in k.lower() or k == "birthdayToday" for k in value)
        for item in value.values():
            public(item)
    elif isinstance(value, list):
        for item in value:
            public(item)
    else:
        assert value not in (2004, "2004", "2004-12-02")


def test_date_requires_consent_and_age_14_to_100(env, con, clock):
    c, _ = env
    me = login(c, 10, "ann")
    assert me["birthDate"] is None and me["birthdayNotify"] is False and me["birthdayToday"] is False
    for consent in (None, False, "true", 1):
        patch = {"birthDate": "2004-12-02"}
        if consent is not None:
            patch["birthDateConsent"] = consent
        assert c.patch("/api/me", headers=tma(10), json=patch).status_code == 400
    for value in ("", "2004-2-02", "04-12-02", "20041202", "2004-12-02T00:00:00Z", "2004-02-30",
                  "2003-02-29", "2004-13-01", "0000-01-01", "2012-12-03", "1925-12-02", "2027-01-01", 2004, False, {}, []):
        assert c.patch("/api/me", headers=tma(10), json={"birthDate": value, "birthDateConsent": True}).status_code == 400
    for value in ("2012-12-02", "1926-12-02", "1925-12-03", "2004-02-29"):
        assert save(c, date=value)["birthDate"] == value
    assert c.patch("/api/me", headers=tma(99), json={"birthDate": "2004-12-02", "birthDateConsent": True}).status_code == 401
    save(c, date=None)
    for value in (True, 1, "true", None):
        assert c.patch("/api/me", headers=tma(10), json={"birthdayNotify": value}).status_code == 400
    mine = save(c, birthdayNotify=True)
    assert mine["birthdayNotify"] is True
    assert con.execute("SELECT birth_date_consent_at FROM users WHERE id = ?", (me["id"],)).fetchone()[0] == clock[0]
    assert c.patch("/api/me", headers=tma(10), json={"birthDate": None, "birthdayNotify": True}).status_code == 400
    assert c.get("/api/me", headers=tma(10)).json()["birthDate"] == "2004-12-02"  # an invalid patch is atomic
    cleared = save(c, date=None)
    assert cleared["birthDate"] is None and cleared["birthdayToday"] is False and cleared["birthdayNotify"] is False
    assert con.execute("SELECT birth_date_consent_at FROM users WHERE id = ?", (me["id"],)).fetchone()[0] is None


def test_birthday_uses_almaty_midnight_and_leap_day(env, clock):
    c, _ = env
    uid = login(c, 10, "ann")["id"]
    login(c, 11, "ben")
    save(c)
    midnight = core.at("2026-12-02", "00:00")  # 19:00 UTC on December 1
    for tick, today in ((midnight - 1, False), (midnight, True), (midnight + 86399, True), (midnight + 86400, False)):
        clock[0] = tick
        mine = c.get("/api/me", headers=tma(10)).json()
        other = c.get(f"/api/users/{uid}", headers=tma(11)).json()
        assert mine["birthdayToday"] is today and other["birthdayToday"] is today
        public(other)
    save(c, date="2004-02-29")
    for day, today in (("2027-02-28", False), ("2027-03-01", False), ("2028-02-29", True)):
        clock[0] = core.at(day, "00:00")
        assert c.get(f"/api/users/{uid}", headers=tma(11)).json()["birthdayToday"] is today
    save(c, date="2004-01-01")
    clock[0] = core.at("2029-01-01", "00:00")
    assert c.get(f"/api/users/{uid}", headers=tma(11)).json()["birthdayToday"] is True


def test_full_date_never_in_other_person_payloads(env, con, clock):
    c, _ = env
    uid, other = login(c, 10, "ann")["id"], login(c, 11, "ben")["id"]
    save(c)
    friends._befriend(con, uid, other)
    it_club(con, uid, (other, "member"))
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (other,))
    for path in (f"/api/users/{uid}", "/api/friends", "/api/orgs/1/people", "/api/admin/people?q=Ann"):
        r = c.get(path, headers=tma(11))
        assert r.status_code == 200, r.text
        public(r.json())
        assert '"birthdayToday": true' in json.dumps(r.json())
    public(c.get(f"/api/users/{uid}", headers=tma(10)).json())  # even the owner's public card
    own = c.get("/api/me", headers=tma(10)).json()
    assert own["birthDate"] == "2004-12-02" and own["birthdayToday"] is True
    con.execute("DELETE FROM friendships")  # career suggestions exclude existing friends
    for tg in (10, 11):
        assert c.put("/api/me/career-people", headers=tma(tg), json={
            "selected": ["site-data-science"], "consent": career_people.CONSENT}).status_code == 200
    candidate = c.get("/api/me/career-people", headers=tma(11)).json()["people"][0]["person"]
    assert candidate["birthdayToday"] is True
    public(candidate)
    row = core.one(con, core.PERSON + " WHERE u.id = ?", uid)
    assert chess._person(row)["birthdayToday"] is True
    public(chess._person(row))
    con.execute("UPDATE students SET consent_version = ? WHERE user_id = ?", (account.CONSENT, uid))
    post = con.execute("INSERT INTO fchan_posts (user_id, body, status, created_at) VALUES (?, 'Hello', 'live', 0)", (other,)).lastrowid
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (1, ?, ?, 0)", (post, uid))
    face = fchannel_feed._faces(con, [post])[post][0]
    assert face["birthdayToday"] is True
    public(face)


def test_notes_need_opt_in_and_accepted_friendship_once_per_day(env, con, clock):
    c, cfg = env
    uid, pal, stranger = [login(c, tg, name)["id"] for tg, name in ((10, "ann"), (11, "ben"), (12, "cat"))]
    con.execute("UPDATE users SET can_dm = 1, lang = 'en'")
    clock[0] = core.at("2026-12-02", "23:30")
    save(c)
    friends._befriend(con, uid, pal)
    birthdays.round_due(con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'birthday'").fetchone()  # switch defaults off
    con.execute("DELETE FROM friendships")
    con.execute("INSERT INTO friend_requests (from_id, to_id, created_at) VALUES (?, ?, 0)", (uid, stranger))
    save(c, birthdayNotify=True)
    birthdays.round_due(con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'birthday'").fetchone()  # a pending request is not friendship
    friends._befriend(con, uid, pal)
    birthdays.round_due(con)  # no wait for midnight after the new friendship
    queued = con.execute("SELECT * FROM bot_outbox WHERE kind = 'birthday'").fetchall()
    assert len(queued) == 1 and queued[0]["user_id"] == pal and queued[0]["payload"] == "{}"
    messages = []
    def telegram(request):
        messages.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"date": clock[0]}})
    async def deliver():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox._batch(cfg, http, con, outbox._due(con))
    asyncio.run(deliver())
    message, = messages
    assert message["chat_id"] == 11 and message["disable_notification"] is True
    assert message["text"] == texts.bot_message("en", "birthday", name="Ann T")[0]
    assert message["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"startapp=u_{uid}")
    assert "2004" not in json.dumps(message)
    con.execute("DELETE FROM meta WHERE key = 'birthdays_hour'")  # a restart or another opt-in cannot resend
    birthdays.round_due(con)
    asyncio.run(deliver())
    assert len(messages) == 1
    clock[0] += 86400
    birthdays.round_due(con)
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'birthday'").fetchone()[0] == 1


@pytest.mark.parametrize("change", ["opt_out", "clear", "unfriend", "mute", "tomorrow", "ban", "delete", "recipient_delete"])
def test_queued_note_rechecks_current_conditions(env, con, clock, change, monkeypatch):
    c, cfg = env
    uid, pal = login(c, 10, "ann")["id"], login(c, 11, "ben")["id"]
    con.execute("UPDATE users SET can_dm = 1")
    friends._befriend(con, uid, pal)
    save(c, birthdayNotify=True)
    birthdays.round_due(con)
    m, = [r for r in outbox._due(con) if r["kind"] == "birthday"]
    assert outbox._render(con, m) is not None
    monkeypatch.setattr(outbox.push, "on", lambda _: True)
    assert not outbox._pushes(cfg, {**dict(m), "pushable": 1}, f"u_{uid}")  # the quiet note stays in the bot
    if change == "opt_out":
        assert c.patch("/api/me", headers=tma(10), json={"birthdayNotify": False}).status_code == 200
    elif change == "clear":
        save(c, date=None)
    elif change == "unfriend":
        assert c.delete(f"/api/friends/{pal}", headers=tma(10)).status_code == 204
    elif change == "mute":
        assert c.patch("/api/me", headers=tma(11), json={"nFriends": False}).status_code == 200
    elif change == "tomorrow":
        clock[0] = core.at("2026-12-03", "00:00")
    elif change == "ban":
        con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (uid,))
    elif change == "delete":
        assert c.post("/api/me/delete", headers=tma(10)).status_code == 200
    else:
        assert c.post("/api/me/delete", headers=tma(11)).status_code == 200
    assert outbox._render(con, m) is None


def test_withdrawal_after_render_prevents_telegram_send(env, con, clock, monkeypatch):
    c, cfg = env
    uid, pal = login(c, 10, "ann")["id"], login(c, 11, "ben")["id"]
    con.execute("UPDATE users SET can_dm = 1")
    friends._befriend(con, uid, pal)
    save(c, birthdayNotify=True)
    birthdays.round_due(con)
    render = outbox._render
    def withdraw(con, m):
        message = render(con, m)
        assert message is not None
        con.execute("UPDATE users SET birthday_notify = 0 WHERE id = ?", (uid,))
        return message
    monkeypatch.setattr(outbox, "_render", withdraw)
    def telegram(request):
        pytest.fail("A withdrawn birthday must not reach Telegram")
    async def deliver():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox._batch(cfg, http, con, outbox._due(con))
    asyncio.run(deliver())
    assert tuple(con.execute("SELECT sent_at, error FROM bot_outbox WHERE kind = 'birthday'").fetchone()) == (None, "gone")


def test_erasure_clears_date_and_notes_and_rejects_stale_save(env, con, clock):
    c, cfg = env
    uid, pal = login(c, 10, "ann")["id"], login(c, 11, "ben")["id"]
    con.execute("UPDATE users SET can_dm = 1")
    friends._befriend(con, uid, pal)
    save(c, birthdayNotify=True)
    save(c, tg=11, birthdayNotify=True)
    birthdays.round_due(con)
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'birthday'").fetchone()[0] == 2
    old = core.Viewer(uid, "user", True, student_since=clock[0])
    delete_now(c, cfg, tma(10))
    assert tuple(con.execute("SELECT birth_date, birth_date_consent_at, birthday_notify FROM users WHERE id = ?", (uid,)).fetchone()) == (None, None, 0)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'birthday'").fetchone()
    for verified_again in (False, True):
        if verified_again:
            clock[0] += 1
            login(c, 10, "ann")
        with pytest.raises(core.ApiError, match="need_student"):
            account.update_me(con, old, {"birthDate": "2004-12-02", "birthDateConsent": True})
        assert con.execute("SELECT birth_date FROM users WHERE id = ?", (uid,)).fetchone()[0] is None
