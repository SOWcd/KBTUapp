"""A friend's current username, one explicit permission at a time; CI only."""
import asyncio
import dataclasses
import json
from contextlib import closing
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from kbtu import admin, auth, db, logic, outbox, push
from kbtu import app as server
from kbtu.logic import friend_contact as contact
from kbtu.logic import web_auth
from kbtu.logic.friends import _befriend
from helpers import BOT, delete_now, env, it_club, login, racing, set_clock  # noqa: F401


def tma(tg):
    person = {"id": tg, "first_name": "Test"}
    if tg == 32:
        person["username"] = "ben_example"
    return {"Authorization": "tma " + auth.sign_init_data(person, BOT)}


@pytest.fixture
def pair(env, con):
    c, cfg = env
    a, b, stranger = (login(c, tg, name)["id"] for tg, name in ((31, "ann"), (32, "ben"), (33, "cat")))
    _befriend(con, a, b)
    con.execute("UPDATE users SET tg_username = 'ben_example' WHERE id = ?", (b,))
    contact.set_enabled(con, True)
    return c, cfg, a, b, stranger


def write(c, uid, tg=31):
    return c.post(f"/api/friends/{uid}/contact", headers=tma(tg))


def answer(c, rid, yes=True, tg=32, **more):
    return c.post(f"/api/friends/contact/{rid}/answer", headers=tma(tg), json={"yes": yes, **more})


def request_id(con):
    return con.execute("SELECT id FROM friend_contacts ORDER BY id DESC LIMIT 1").fetchone()[0]


def test_stranger_self_friend_and_per_friend_yes(pair, con):
    c, _, a, b, stranger = pair
    assert write(c, b, 33).status_code == 404
    assert write(c, a).status_code == 404
    assert c.get("/api/me", headers=tma(32)).json()["settings"]["friendsWrite"] is False
    con.execute("UPDATE users SET tg_username = 'ben_example' WHERE id = ?", (b,))
    first = write(c, b)
    assert first.json() == {"state": "waiting"}
    assert "no-store" in first.headers["cache-control"]
    rid = request_id(con)
    owner = c.get("/api/friends", headers=tma(32)).json()
    assert owner["contactRequests"][0]["id"] == rid
    assert c.get(f"/api/users/{a}", headers=tma(32)).json()["contactRequest"] == rid
    assert c.get("/api/me", headers=tma(32)).json()["counters"]["friendRequests"] == 1
    assert answer(c, rid, tg=33).status_code == 204
    assert answer(c, rid, yes="true").status_code == 400
    assert write(c, b).json() == {"state": "waiting"}
    assert answer(c, rid).status_code == 204
    assert c.get(f"/api/users/{b}", headers=tma(31)).json()["contactAllowed"] is True
    con.execute("UPDATE users SET tg_username = 'ben_current' WHERE id = ?", (b,))
    assert write(c, b).json() == {"state": "ready", "username": "ben_current"}
    _befriend(con, stranger, b)
    assert write(c, b, 33).json() == {"state": "waiting"}  # no blanket permission
    for path in (f"/api/users/{b}", "/api/friends", "/api/friends/contact/export"):
        assert "ben_current" not in c.get(path, headers=tma(31)).text
    assert "ben_current" not in str([tuple(r) for r in con.execute("SELECT * FROM friend_contacts")])
    assert "ben_current" not in str([tuple(r) for r in con.execute("SELECT * FROM bot_outbox")])


def test_no_and_silence_are_identical_in_api_profile_and_export(pair, con):
    c, _, _, b, _ = pair
    assert write(c, b).json() == {"state": "waiting"}
    rid = request_id(con)
    before = [c.get(p, headers=tma(31)).json() for p in (f"/api/users/{b}", "/api/friends", "/api/friends/contact/export")]
    assert answer(c, rid, False).status_code == 204
    assert write(c, b).json() == {"state": "waiting"}
    after = [c.get(p, headers=tma(31)).json() for p in (f"/api/users/{b}", "/api/friends", "/api/friends/contact/export")]
    assert before == after
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind LIKE 'friend_contact_%'").fetchone()
    assert con.execute("SELECT COUNT(*) FROM friend_contacts").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM friend_contact_attempts").fetchone()[0] == 1
    own = c.get("/api/friends/contact/export", headers=tma(32))
    assert "no-store" in own.headers["cache-control"]
    assert own.json()["received"][0]["status"] == "no"
    assert answer(c, rid, True).status_code == 204
    assert write(c, b).json() == {"state": "waiting"}


@pytest.mark.parametrize("yes", [False, True])
@pytest.mark.parametrize("end", ["unfriend-a", "unfriend-b", "block-a", "block-b"])
def test_permission_question_and_notices_end_together(pair, con, yes, end):
    c, _, a, b, _ = pair
    write(c, b)
    rid = request_id(con)
    if yes:
        answer(c, rid)
    tg, uid = (31, b) if end.endswith("a") else (32, a)
    if end.startswith("block"):
        assert c.post("/api/forum/blocks", headers=tma(tg), json={"user": uid}).is_success
    else:
        assert c.delete(f"/api/friends/{uid}", headers=tma(tg)).status_code == 204
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind LIKE 'friend_contact_%'").fetchone()
    assert write(c, b).status_code == 404
    assert answer(c, rid).status_code == 204
    con.execute("DELETE FROM blocks")
    _befriend(con, a, b)
    assert write(c, b).json() == {"state": "waiting"}
    assert request_id(con) != rid
    assert answer(c, rid).status_code == 204  # old deep link cannot answer the new question
    assert write(c, b).json() == {"state": "waiting"}
    assert con.execute("SELECT COUNT(*) FROM friend_contact_attempts").fetchone()[0] == 2


def test_no_username_before_and_after_yes_is_the_same(pair, con):
    c, _, _, b, _ = pair
    con.execute("UPDATE users SET tg_username = NULL WHERE id = ?", (b,))
    empty = write(c, b).json()
    assert empty == {"state": "unavailable"}
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()
    assert not con.execute("SELECT 1 FROM friend_contact_attempts").fetchone()
    con.execute("UPDATE users SET tg_username = 'ben_example' WHERE id = ?", (b,))
    write(c, b)
    answer(c, request_id(con))
    con.execute("UPDATE users SET tg_username = NULL WHERE id = ?", (b,))
    assert write(c, b).json() == empty
    assert con.execute("SELECT COUNT(*) FROM friend_contacts").fetchone()[0] == 1


def test_setting_is_explicit_off_by_default_and_not_a_persistent_individual_yes(pair, con):
    c, _, a, b, stranger = pair
    assert c.patch("/api/me", headers=tma(32), json={"friendsWrite": "false"}).status_code == 400
    assert c.patch("/api/me", headers=tma(32), json={"friendsWrite": True}).json()["settings"]["friendsWrite"]
    con.execute("UPDATE users SET tg_username = 'ben_example' WHERE id = ?", (b,))
    assert write(c, b).json()["state"] == "ready"
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()
    assert write(c, b, 33).status_code == 404
    c.patch("/api/me", headers=tma(32), json={"friendsWrite": False})
    con.execute("UPDATE users SET tg_username = 'ben_example' WHERE id = ?", (b,))
    assert write(c, b).json() == {"state": "waiting"}
    answer(c, request_id(con))
    c.patch("/api/me", headers=tma(32), json={"friendsWrite": True})
    c.patch("/api/me", headers=tma(32), json={"friendsWrite": False})
    con.execute("UPDATE users SET tg_username = 'ben_example' WHERE id = ?", (b,))
    assert write(c, b).json()["state"] == "ready"


def test_cap_and_concurrent_duplicate_asks(pair, con, monkeypatch):
    c, cfg, a, b, stranger = pair
    monkeypatch.setattr(contact, "ASKS_A_DAY", 1)
    def tap():
        connection = db.connect(cfg.db_path)
        try:
            return contact.contact(connection, logic.Viewer(a, "user", True), b)
        finally:
            connection.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: tap(), range(2))) == [{"state": "waiting"}] * 2
    assert con.execute("SELECT COUNT(*) FROM friend_contacts").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM friend_contact_attempts").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'friend_contact_ask'").fetchone()[0] == 1
    _befriend(con, a, stranger)
    con.execute("UPDATE users SET tg_username = 'cat_example' WHERE id = ?", (stranger,))
    assert write(c, stranger).status_code == 429
    c.delete(f"/api/friends/{b}", headers=tma(31))
    _befriend(con, a, b)
    assert write(c, b).status_code == 429  # unfriending does not reset the allowance
    at = logic.core.now()
    set_clock(monkeypatch, lambda: at + 86401)
    assert write(c, b).json() == {"state": "waiting"}
    contact.sweep(con)
    assert con.execute("SELECT COUNT(*) FROM friend_contact_attempts").fetchone()[0] == 1


def test_cap_is_checked_inside_the_transaction(pair, con, monkeypatch):
    c, _, a, b, _ = pair
    monkeypatch.setattr(contact, "ASKS_A_DAY", 1)
    racing(monkeypatch, contact, lambda c: c.execute("INSERT INTO friend_contact_attempts (user_id, owner_id, at) VALUES (?, ?, ?)", (a, b, logic.core.now())))
    assert write(c, b).status_code == 429
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()


@pytest.mark.parametrize("operation", ["reveal", "answer"])
def test_revocation_is_checked_inside_the_transaction(pair, con, monkeypatch, operation):
    c, _, a, b, _ = pair
    write(c, b)
    rid = request_id(con)
    if operation == "reveal":
        answer(c, rid)
    racing(monkeypatch, contact, lambda connection: connection.execute(
        "DELETE FROM friendships WHERE a = ? AND b = ?", (min(a, b), max(a, b))))
    assert (write(c, b).status_code if operation == "reveal" else answer(c, rid).status_code) == (404 if operation == "reveal" else 204)
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind LIKE 'friend_contact_%'").fetchone()


@pytest.mark.parametrize("column", ["user_id", "blocked_id"])
@pytest.mark.parametrize("yes", [False, True])
def test_recovered_block_revokes_permissions_even_after_unblock(pair, con, column, yes):
    c, _, a, b, stranger = pair
    write(c, b)
    rid = request_id(con)
    if yes:
        answer(c, rid)
    left, right = (stranger, b) if column == "user_id" else (b, stranger)
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, ?)", (left, right, logic.core.now()))
    from kbtu.logic.account.move import fold_into
    with db.tx(con):
        fold_into(con, a, stranger)
        assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()
        assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind LIKE 'friend_contact_%'").fetchone()
    assert write(c, b).status_code == 404
    con.execute("DELETE FROM blocks")
    assert answer(c, rid).status_code == 204
    # the folded block ended the friendship too, as a fresh one does (forum.sever): nothing to ask after the unblock
    assert not con.execute("SELECT 1 FROM friendships").fetchone() and write(c, b).status_code != 200


def test_teammates_keep_their_existing_profile_contact(pair, con):
    c, _, a, b, _ = pair
    it_club(con, a, (b, "member"))
    assert c.get(f"/api/users/{b}", headers=tma(31)).json()["username"] == "ben_example"
    c.delete(f"/api/friends/{b}", headers=tma(31))
    assert c.get(f"/api/users/{b}", headers=tma(31)).json()["username"] == "ben_example"
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()


def test_non_student_and_invalid_ids_cannot_request_or_answer(pair, con):
    c, _, _, b, _ = pair
    for uid in (-1, 0, 2**80):
        assert write(c, uid).status_code == 404
        assert answer(c, uid).status_code == 204
    guest = {"Authorization": "tma " + auth.sign_init_data({"id": 34, "first_name": "Guest"}, BOT)}
    assert c.post(f"/api/friends/{b}/contact", headers=guest).status_code == 401
    assert c.post("/api/friends/contact/1/answer", headers=guest, json={"yes": True}).status_code == 401


@pytest.mark.parametrize("moved", ["asker", "owner"])
def test_changing_telegram_ends_individual_permissions_and_sharing(pair, con, moved):
    c, _, a, b, _ = pair
    con.execute("UPDATE users SET tg_username = 'ann_example' WHERE id = ?", (a,))
    write(c, b)
    answer(c, request_id(con))
    write(c, a, 32)
    uid = a if moved == "asker" else b
    con.execute("UPDATE users SET friends_write = 1 WHERE id = ?", (uid,))
    con.execute("UPDATE users SET tg_id = 42 WHERE id = ?", (uid,))
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind LIKE 'friend_contact_%'").fetchone()
    assert con.execute("SELECT friends_write FROM users WHERE id = ?", (uid,)).fetchone()[0] == 0


def test_recent_self_move_does_not_open_friends_who_enabled_sharing(pair, con):
    c, _, a, b, _ = pair
    con.execute("UPDATE users SET friends_write = 1 WHERE id = ?", (b,))
    logic.log_action(con, a, "account_self_move", f"user:{a}", "{}")
    refused = write(c, b)
    assert refused.status_code == 409 and refused.json()["message"] == "just_moved"
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()


def test_microsoft_joined_session_cannot_share_or_open_telegram_contacts(pair, con):
    c, cfg, a, b, _ = pair
    con.execute("UPDATE users SET tg_username = 'ann_example' WHERE id = ?", (a,))
    write(c, b)
    rid = request_id(con)
    con.execute("UPDATE users SET friends_write = 1 WHERE id = ?", (a,))
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"ms_joined:{b}",))
    token = web_auth.issue(con, b, "", logic.core.now())
    c.cookies.set(web_auth.COOKIE, token)
    web = {"X-KBTU": "1", "Origin": f"https://{cfg.domain}"}
    assert c.post(f"/api/friends/{a}/contact", headers=web).status_code == 403
    assert c.patch("/api/me", headers=web, json={"friendsWrite": True}).status_code == 403
    con.execute("UPDATE users SET friends_write = 1 WHERE id = ?", (b,))
    assert c.patch("/api/me", headers=web, json={"friendsWrite": False}).json()["settings"]["friendsWrite"] is False  # off, from any session
    assert c.post(f"/api/friends/contact/{rid}/answer", headers=web, json={"yes": True}).status_code == 403
    assert c.get("/api/friends/contact/export", headers=web).status_code == 403
    assert c.get(f"/api/users/{a}", headers=web).json().get("contactRequest") is None
    assert c.get("/api/friends", headers=web).json()["contactRequests"] == []
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (b,))
    m = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'friend_contact_ask'").fetchone()) | {"lang": "en", "tg_id": 32}
    assert contact.notice_allowed(con, m)
    assert not contact.notice_allowed(con, m, app=True)
    assert answer(c, rid).status_code == 204
    assert write(c, b).json() == {"state": "ready", "username": "ben_example"}


@pytest.mark.parametrize("tg", [31, 32])
def test_deletion_erases_permissions_notices_counters_and_setting(pair, con, tg):
    c, cfg, a, b, _ = pair
    write(c, b)
    answer(c, request_id(con))
    con.execute("UPDATE users SET friends_write = 1 WHERE id IN (?, ?)", (a, b))
    delete_now(c, cfg, tma(tg))
    uid = a if tg == 31 else b
    assert not con.execute("SELECT 1 FROM friend_contacts").fetchone()
    assert not con.execute("SELECT 1 FROM friend_contact_attempts WHERE ? IN (user_id, owner_id)", (uid,)).fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind LIKE 'friend_contact_%'").fetchone()
    assert con.execute("SELECT friends_write FROM users WHERE id = ?", (uid,)).fetchone()[0] == 0


def test_notice_links_to_authenticated_question_and_yes_never_carries_handle(pair, con):
    c, _, a, b, stranger = pair
    write(c, b)
    m = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'friend_contact_ask'").fetchone()) | {"lang": "en", "tg_id": 32}
    assert m["payload"] == "{}" and m["send_after"] >= logic.core.now() + contact.ASK_DELAY - 1
    text, _, link = contact.render(con, m)
    assert "ben_example" not in text and link == f"fc_{a}_{request_id(con)}"
    assert c.get(f"/api/users/{a}", headers=tma(33)).json().get("contactRequest") is None
    assert c.get(f"/api/users/{a}", headers=tma(32)).json()["contactRequest"] == request_id(con)
    answer(c, request_id(con))
    assert contact.render(con, m) is None
    yes = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'friend_contact_yes'").fetchone()) | {"lang": "en", "tg_id": 31}
    assert contact.render(con, yes)[2] == f"u_{b}"
    assert "ben_example" not in str(contact.render(con, yes))
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (a,))
    assert contact.notice_allowed(con, yes)
    con.execute("UPDATE users SET n_friends = 0 WHERE id = ?", (a,))
    assert not contact.notice_allowed(con, yes)
    con.execute("UPDATE users SET n_friends = 1 WHERE id = ?", (a,))
    c.delete(f"/api/friends/{b}", headers=tma(31))
    assert contact.render(con, yes) is None and not contact.notice_allowed(con, yes)


def test_revoke_after_render_before_delivery_sends_nothing(pair, con, monkeypatch):
    c, cfg, a, b, _ = pair
    write(c, b)
    con.execute("UPDATE users SET can_dm = 1")
    con.execute("UPDATE bot_outbox SET send_after = 0")
    monkeypatch.setattr(outbox, "_hold", lambda *_: 0)
    original, sent = outbox._take, []
    def take(*args, **kwargs):
        msg = original(*args, **kwargs)
        con.execute("DELETE FROM friendships WHERE a = ? AND b = ?", (min(a, b), max(a, b)))
        return msg
    monkeypatch.setattr(outbox, "_take", take)
    async def send(*args, **kwargs):
        sent.append(args)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
    monkeypatch.setattr(outbox, "_send", send)
    async def deliver():
        async with httpx.AsyncClient() as http:
            await outbox._batch(cfg, http, con, outbox._due(con))
    asyncio.run(deliver())
    assert sent == []


@pytest.mark.parametrize("change", ["unfriend", "notifications-off", "maybe"])
def test_app_push_rechecks_permission_and_never_duplicates_an_uncertain_send(pair, con, monkeypatch, change):
    c, cfg, a, b, _ = pair
    write(c, b)
    con.execute("UPDATE users SET can_dm = 1")
    con.execute("UPDATE bot_outbox SET send_after = 0")
    monkeypatch.setattr(outbox, "_hold", lambda *_: 0)
    monkeypatch.setattr(outbox, "_pushes", lambda *_: True)
    sent, checked = [], []

    async def app_send(cfg, connection, uid, text, start, at, lock, still, until):
        assert uid == b and start == f"fc_{a}_{request_id(con)}" and "ben_example" not in text
        async with lock:
            assert still()  # the outbox already marked this attempt before asking the app provider
            checked.append(True)
            if change == "maybe":
                return "maybe"
            if change == "unfriend":
                connection.execute("DELETE FROM friendships WHERE a = ? AND b = ?", (min(a, b), max(a, b)))
            else:
                connection.execute("UPDATE users SET n_friends = 0 WHERE id = ?", (b,))
            assert not still()  # what the real push sender checks before each device
        return ""

    async def telegram_send(*args, **kwargs):
        sent.append(args)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    monkeypatch.setattr(push, "deliver", app_send)
    monkeypatch.setattr(outbox, "_send", telegram_send)

    async def deliver():
        async with httpx.AsyncClient() as http:
            await outbox._batch(cfg, http, con, outbox._due(con))

    asyncio.run(deliver())
    assert checked == [True] and sent == []
    if change == "maybe":
        assert con.execute("SELECT error FROM bot_outbox WHERE kind = 'friend_contact_ask'").fetchone()[0] == "lost"


def notices(con):
    return [r[0] for r in con.execute("SELECT kind FROM bot_outbox WHERE kind LIKE 'friend_contact_%'")]


@pytest.mark.parametrize("how", ["late-no", "take-back"])
def test_a_yes_ends_by_a_later_no_or_when_taken_back(pair, con, how):
    c, _, a, b, _ = pair
    write(c, b)
    rid = request_id(con)
    given = lambda tg, uid: c.get(f"/api/users/{uid}", headers=tma(tg)).json().get("contactGiven")  # noqa: E731
    assert given(32, a) is None
    answer(c, rid)
    assert notices(con) == ["friend_contact_yes"]
    assert given(32, a) is True and given(31, b) is None  # only who gave it can take it back
    assert c.delete(f"/api/friends/{b}/contact", headers=tma(31)).status_code == 204  # the asker's own call ends nothing
    assert write(c, b).json()["state"] == "ready"
    if how == "late-no":
        assert answer(c, rid, False).status_code == 204
    else:
        assert c.delete(f"/api/friends/{a}/contact", headers=tma(32)).status_code == 204
    assert notices(con) == []
    assert write(c, b).json() == {"state": "waiting"}
    assert given(32, a) is None
    assert "contactAllowed" not in c.get(f"/api/users/{b}", headers=tma(31)).json()
    assert answer(c, rid, True).status_code == 204  # a stale Yes brings nothing back
    assert write(c, b).json() == {"state": "waiting"}
    assert c.get("/api/friends/contact/export", headers=tma(32)).json()["received"][0]["status"] == "no"


def test_a_no_holds_30_days_across_a_new_friendship_and_the_asker_cannot_tell(pair, con, monkeypatch):
    c, _, a, b, stranger = pair
    con.execute("UPDATE users SET tg_username = 'cat_example' WHERE id = ?", (stranger,))
    _befriend(con, a, stranger)
    write(c, b)
    answer(c, request_id(con), False)
    write(c, stranger)  # never answered
    at = logic.core.now()
    set_clock(monkeypatch, lambda: at + 86401)  # past the pair's one notice a day
    for uid in (b, stranger):
        assert c.delete(f"/api/friends/{uid}", headers=tma(31)).status_code == 204
        _befriend(con, a, uid)
        assert write(c, uid).json() == {"state": "waiting"}
    assert [r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'friend_contact_ask'")] == [stranger]
    assert c.get("/api/friends", headers=tma(32)).json()["contactRequests"] == []
    seen = c.get("/api/friends/contact/export", headers=tma(31)).json()
    assert [r["status"] for r in seen["sent"]] == ["waiting", "waiting"] and set(seen["sent"][0]) == {"id", "owner_id", "created_at", "status"}
    assert seen["holds"] == [] and [r["owner_id"] for r in seen["attempts"]] == [b, stranger, b, stranger]
    states = [{k: v for k, v in c.get(f"/api/users/{uid}", headers=tma(31)).json().items() if k.startswith("contact")} for uid in (b, stranger)]
    assert states == [{}, {}]
    assert [h["asker_id"] for h in c.get("/api/friends/contact/export", headers=tma(32)).json()["holds"]] == [a]
    set_clock(monkeypatch, lambda: at + contact.HOLD - 60)
    contact.sweep(con)
    assert con.execute("SELECT 1 FROM friend_contact_holds").fetchone()
    set_clock(monkeypatch, lambda: at + contact.HOLD + 60)
    contact.sweep(con)
    assert not con.execute("SELECT 1 FROM friend_contact_holds").fetchone()
    con.execute("DELETE FROM friendships")
    _befriend(con, a, b)
    write(c, b)
    assert con.execute("SELECT status FROM friend_contacts").fetchone()[0] == "pending"  # may ask again


def test_a_no_to_one_friend_beats_a_yes_to_all(pair, con):
    c, _, a, b, stranger = pair
    _befriend(con, b, stranger)
    write(c, b)
    assert c.patch("/api/me", headers=tma(32), json={"friendsWrite": True}).is_success
    assert write(c, b).json()["state"] == "ready"
    seen = c.get("/api/friends/contact/export", headers=tma(31)).json()
    assert answer(c, request_id(con), False).status_code == 204
    assert write(c, b).json() == {"state": "waiting"}
    assert c.get("/api/friends/contact/export", headers=tma(31)).json() == seen
    assert write(c, b, 33).json()["state"] == "ready"  # everybody else as before
    assert c.delete(f"/api/friends/{b}", headers=tma(31)).status_code == 204
    _befriend(con, a, b)
    assert write(c, b).json() == {"state": "waiting"}  # the hold, with no request of this friendship yet
    assert notices(con) == [] and c.get("/api/friends", headers=tma(32)).json()["contactRequests"] == []


def test_one_notice_per_pair_a_day_across_a_new_friendship(pair, con, monkeypatch):
    c, _, a, b, _ = pair
    at = logic.core.now()

    def again():
        assert c.delete(f"/api/friends/{b}", headers=tma(31)).status_code == 204  # its notice goes with it
        _befriend(con, a, b)
        assert write(c, b).json() == {"state": "waiting"}
        assert [q["id"] for q in c.get("/api/friends", headers=tma(32)).json()["contactRequests"]] == [request_id(con)]
        return notices(con)

    write(c, b)
    assert notices(con) == ["friend_contact_ask"]
    assert again() == []
    set_clock(monkeypatch, lambda: at + 86000)
    assert again() == []
    set_clock(monkeypatch, lambda: at + 86000 + 86401)
    assert again() == ["friend_contact_ask"]


@pytest.mark.parametrize("asked_again", [False, True])
def test_a_no_on_an_older_open_question_starts_the_hold(pair, con, asked_again):
    c, _, a, b, _ = pair
    write(c, b)
    old = request_id(con)
    assert c.delete(f"/api/friends/{b}", headers=tma(31)).status_code == 204
    if asked_again:
        _befriend(con, a, b)
        write(c, b)
    for bad in ("1", True, -1, 2**63):
        assert answer(c, old, False, asker=bad).status_code == 400
    assert answer(c, old, True, asker=a).status_code == 204  # a Yes to an erased question grants nothing
    assert not con.execute("SELECT 1 FROM friend_contacts WHERE status = 'yes'").fetchone()
    for nobody in (b, 10**9):
        assert answer(c, old, False, asker=nobody).status_code == 204
    assert not con.execute("SELECT 1 FROM friend_contact_holds").fetchone()
    assert answer(c, old, False, asker=a).status_code == 204
    assert [tuple(h) for h in con.execute("SELECT asker_id, owner_id FROM friend_contact_holds")] == [(a, b)]
    if not asked_again:
        _befriend(con, a, b)
    assert write(c, b).json() == {"state": "waiting"}
    assert con.execute("SELECT status FROM friend_contacts").fetchone()[0] == "no" and notices(con) == []
    assert c.get("/api/friends", headers=tma(32)).json()["contactRequests"] == []


@pytest.mark.parametrize("tg", [31, 32])
def test_either_ones_deletion_erases_the_hold(pair, con, tg):
    c, cfg, _, b, _ = pair
    write(c, b)
    answer(c, request_id(con), False)
    assert con.execute("SELECT 1 FROM friend_contact_holds").fetchone()
    delete_now(c, cfg, tma(tg))
    assert not con.execute("SELECT 1 FROM friend_contact_holds").fetchone()


def test_the_switch_stops_everything_but_a_no_a_taking_back_and_the_export(pair, con, monkeypatch, capsys):
    c, cfg, a, b, stranger = pair
    _befriend(con, b, stranger)
    write(c, b)
    answer(c, request_id(con))
    write(c, b, 33)
    rid = request_id(con)
    con.execute("UPDATE users SET can_dm = 1")
    waiting = [dict(r) | {"lang": "en", "tg_id": tg} for tg, kind in ((31, "yes"), (32, "ask"))
               for r in con.execute("SELECT * FROM bot_outbox WHERE kind = ?", (f"friend_contact_{kind}",))]
    assert len(waiting) == 2 and all(contact.notice_allowed(con, m) for m in waiting)
    assert c.get("/api/me", headers=tma(31)).json()["friendWrite"] is True
    c.patch("/api/me", headers=tma(32), json={"friendsWrite": True})
    monkeypatch.setattr(admin.config, "load", lambda: cfg)
    admin.main(["friend-write", "off"])
    assert capsys.readouterr().out.split()[-1] == "off"
    assert not any(contact.notice_allowed(con, m) for m in waiting)
    me = c.get("/api/me", headers=tma(32)).json()
    assert "friendWrite" not in me and me["counters"]["friendRequests"] == 0
    assert write(c, b).status_code == 404 and write(c, b, 33).status_code == 404
    assert c.get("/api/friends", headers=tma(32)).json()["contactRequests"] == []
    assert "contactAllowed" not in c.get(f"/api/users/{b}", headers=tma(31)).json()
    assert "contactRequest" not in c.get(f"/api/users/{stranger}", headers=tma(32)).json()
    assert answer(c, rid).status_code == 404
    assert c.patch("/api/me", headers=tma(33), json={"friendsWrite": True}).status_code == 404
    # what takes a permission away, or shows it to its owner, stays
    assert c.patch("/api/me", headers=tma(32), json={"friendsWrite": False}).json()["settings"]["friendsWrite"] is False
    assert answer(c, rid, False).status_code == 204
    assert c.get(f"/api/users/{a}", headers=tma(32)).json()["contactGiven"] is True
    assert c.delete(f"/api/friends/{a}/contact", headers=tma(32)).status_code == 204
    assert [r["status"] for r in c.get("/api/friends/contact/export", headers=tma(32)).json()["received"]] == ["no", "no"]
    capsys.readouterr()
    admin.main(["friend-write", "export", str(b)])
    assert json.loads(capsys.readouterr().out) == c.get("/api/friends/contact/export", headers=tma(32)).json()
    for bad in ("0", "999999999", "ben"):
        with pytest.raises(SystemExit):
            admin.main(["friend-write", "export", bad])
    con.execute("DELETE FROM meta WHERE key = ?", (contact.SWITCH,))
    assert not contact.enabled(con)  # no row, as on a new server: off


def test_a_restored_copy_brings_no_permission_back(pair, con):
    c, cfg, _, b, _ = pair
    write(c, b)
    answer(c, request_id(con))
    con.execute("UPDATE users SET friends_write = 1 WHERE id = ?", (b,))
    copy = str(Path(cfg.db_path).with_name("copy.db"))
    db.copy(con, copy)
    server.create(dataclasses.replace(cfg, db_path=copy))
    with closing(db.connect(copy)) as new:
        assert not new.execute("SELECT 1 FROM friend_contacts").fetchone() and notices(new) == []
        assert not new.execute("SELECT 1 FROM users WHERE friends_write = 1").fetchone()
        assert not contact.enabled(new)
    assert write(c, b).json()["state"] == "ready"  # the live one is untouched


def test_opened_usernames_share_the_daily_cap_with_questions(pair, con, monkeypatch):
    c, _, a, b, stranger = pair
    dan = login(c, 34, "dan")["id"]
    for uid in (stranger, dan):
        _befriend(con, a, uid)
        con.execute("UPDATE users SET tg_username = 'person_' || id WHERE id = ?", (uid,))
    con.execute("UPDATE users SET friends_write = 1 WHERE id IN (?, ?)", (b, dan))
    monkeypatch.setattr(contact, "ASKS_A_DAY", 2)
    assert write(c, b).json()["state"] == "ready"
    assert write(c, stranger).json() == {"state": "waiting"}
    assert write(c, dan).status_code == 429
    assert write(c, b).json()["state"] == "ready"  # the same person again is no new one
    answer(c, request_id(con), tg=33)
    con.execute("UPDATE users SET tg_username = 'cat_example' WHERE id = ?", (stranger,))
    assert write(c, stranger).json()["state"] == "ready"  # counted when asked
    at = logic.core.now()
    set_clock(monkeypatch, lambda: at + 86401)
    assert write(c, dan).json()["state"] == "ready"
