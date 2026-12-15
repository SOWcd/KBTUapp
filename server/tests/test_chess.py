"""Chess writes race across phones, while private games and ratings have separate lifetimes."""
import asyncio
import json

import httpx
import pytest

from helpers import BOT, delete_now, env, login, tma
from kbtu import auth, db, outbox
from kbtu.logic import chess, profiles


def _release(monkeypatch, at):
    monkeypatch.setattr(chess, "INVITE_ALLOWED", chess.INVITE_ALLOWED.replace(
        f">= {chess.STRANGER_RELEASE}", f">= {at}"))
    monkeypatch.setattr(chess, "STRANGER_RELEASE", at)


@pytest.fixture(autouse=True)
def _stranger_release(monkeypatch):
    _release(monkeypatch, 0)  # players here enroll today; test_stranger_challenges_need_post_release_enrollment checks the gate


def _students(c):
    return [login(c, uid, name)["id"] for uid, name in ((101, "alina"), (102, "dana"), (103, "arin"))]


def _join(c, uid):
    assert c.put("/api/chess/player", headers=tma(uid), json={"consent": chess.CONSENT}).status_code == 204


def _queue(c, uid, control=chess.DEFAULT_CONTROL):
    r = c.put("/api/chess/queue", headers=tma(uid), json={"search": True, "control": control})
    assert r.status_code == 200, r.text
    return r.json()


def _send(c, gid, uid, state, move=None, action="move"):
    return c.post(f"/api/chess/games/{gid}/{action}", headers=tma(uid),
                  json={"version": state["version"], "ply": len(state["moves"]), "move": move})


def _position(c, gid, uid):
    r = c.get(f"/api/chess/games/{gid}", headers=tma(uid))
    assert r.status_code == 200, r.text
    return r.json()


def test_friend_challenge_is_private_and_unrated(env):
    c, cfg = env
    a, b, unrelated = _students(c)
    assert c.get("/api/me", headers=tma(104)).status_code == 200
    assert c.get("/api/chess", headers=tma(104)).status_code == 401
    assert c.put("/api/chess/queue", headers=tma(101), json={"search": True}).status_code == 403
    _join(c, 101)
    assert c.post(f"/api/chess/invites/{unrelated}", headers=tma(101)).status_code == 404
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 1)", (a, b))
    con.close()
    invite = c.post(f"/api/chess/invites/{b}", headers=tma(101)).json()["invites"][0]
    route = f"/api/chess/invites/{invite['id']}/accept"
    assert c.get("/api/me", headers=tma(102)).json()["chessInvites"] == 1
    for who in (101, 103):
        assert c.get("/api/chess/challenges", headers=tma(who)).json()["invites"] == []
    inbox = c.get("/api/chess/challenges", headers=tma(102))
    assert inbox.headers["cache-control"] == "private, no-store"
    assert not inbox.json()["enrolled"]
    assert inbox.json()["invites"][0]["person"]["id"] == a
    assert inbox.json()["invites"][0]["id"] == invite["id"]
    assert c.post(route, headers=tma(103)).status_code == 404
    assert c.post(route, headers=tma(102)).status_code == 403
    _join(c, 102)
    gid = c.post(route, headers=tma(102)).json()["active"]
    assert c.get("/api/chess/challenges", headers=tma(102)).json()["invites"] == []
    assert c.post(route, headers=tma(102)).status_code == 404
    assert c.get(f"/api/chess/games/{gid}", headers=tma(103)).status_code == 404
    r = c.get(f"/api/chess/games/{gid}?v=1", headers=tma(101))
    assert r.status_code == 204 and "no-store" in r.headers["cache-control"]
    assert not _position(c, gid, 101)["ranked"]


def test_chess_lifecycle_notices_reach_both_players_once(env):
    c, cfg = env
    a, b, unrelated = _students(c)
    for uid in (101, 102):
        _join(c, uid)
        c.put("/api/chess/player/game-alerts", headers=tma(uid), json={"enabled": True}).raise_for_status()
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 1)", (a, b))
    con.execute("UPDATE users SET can_dm = 1, n_friends = 1, lang = 'en' WHERE id IN (?, ?)", (a, b))
    invite = c.post(f"/api/chess/invites/{b}", headers=tma(101)).json()["invites"][0]
    gid = c.post(f"/api/chess/invites/{invite['id']}/accept", headers=tma(102)).json()["active"]
    def due():
        return [m for m in outbox._due(con) if m["kind"] in chess.GAME_NOTICES]

    assert len(due()) == 2
    assert outbox._render(con, dict(due()[0], user_id=unrelated)) is None
    sent = {101: [], 102: []}

    def telegram(request):
        assert request.url.path.endswith("/sendMessage")
        body = json.loads(request.content)
        assert body["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"?startapp=chess_game_{gid}")
        sent[body["chat_id"]].append(body["text"])
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    async def deliver():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as client:
            pending = due()
            assert len(pending) == 2
            assert await outbox._batch(cfg, client, con, pending)
            assert await outbox._batch(cfg, client, con, pending)

    asyncio.run(deliver())
    for move in ("e2e4", "e7e5"):
        game = _position(c, gid, 101)
        owner = 101 if game["side"] == game["fen"].split()[1] else 102
        _send(c, gid, owner, _position(c, gid, owner), move=move).raise_for_status()
    position = _position(c, gid, 101)
    for _ in range(2):
        _send(c, gid, 101, position, action="resign").raise_for_status()
    finished = due()
    asyncio.run(deliver())
    expected = ["\u265f\ufe0f Your chess game has started.", "\u265f\ufe0f Your chess game has ended."]
    assert sent == {101: expected, 102: expected}
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 1)", (a, b))
    assert outbox._render(con, finished[-1]) is None
    con.close()


def test_ranked_friend_challenge_keeps_terms_and_settles_elo(env):
    c, cfg = env
    a, b, _ = _students(c)
    for uid in (101, 102):
        _join(c, uid)
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 1)", (a, b))
    con.close()
    route = f"/api/chess/invites/{b}"
    c.post(route, headers=tma(101), json={"control": "10+0", "ranked": True}).raise_for_status()
    # Retrying the invitation with different terms cannot change what the recipient saw.
    c.post(route, headers=tma(101), json={"control": "3+0", "ranked": False}).raise_for_status()
    invite = c.get("/api/chess/challenges", headers=tma(102)).json()["invites"][0]
    assert invite["ranked"] and invite["control"] == "10+0"
    game = c.post(f"/api/chess/invites/{invite['id']}/accept", headers=tma(102)).json()["active"]
    position = _position(c, game, 101)
    assert position["ranked"] and position["control"] == "10+0"
    white, black = (101, 102) if position["side"] == "w" else (102, 101)
    position = _send(c, game, white, position, "e2e4").json()
    position = _send(c, game, black, position, "e7e5").json()
    assert _send(c, game, black, position, action="resign").json()["delta"] == -16
    rating = c.get("/api/chess", headers=tma(white)).json()["ratings"]
    assert rating["rapid"] == {"rating": 816, "played": 1}
    assert rating["blitz"] == {"rating": 800, "played": 0}
    c.delete("/api/chess/player", headers=tma(102)).raise_for_status()
    _join(c, 102)
    assert c.post(route, headers=tma(101), json={"ranked": True}).status_code == 429


def test_muting_chess_challenges_is_private_and_stops_telegram_delivery(env, monkeypatch):
    c, cfg = env
    a, b, third = _students(c)
    _join(c, 101)
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 1)", (a, b))
    con.execute("UPDATE users SET nick = '<i>Rook</i>' WHERE id = ?", (a,))
    now = [chess.core.now()]
    monkeypatch.setattr(chess.core, "now", lambda: now[0])
    monkeypatch.setattr(outbox, "now", lambda: now[0])
    mute = f"/api/chess/invites/{a}/mute"
    assert c.put(f"/api/chess/invites/{third}/mute", headers=tma(102), json={"muted": True}).status_code == 404
    route = f"/api/chess/invites/{b}"
    request = c.post(route, headers=tma(101)).json()
    iid = request["invites"][0]["id"]
    c.post(route, headers=tma(101)).raise_for_status()
    messages = con.execute("SELECT * FROM bot_outbox WHERE kind = 'chess_invite'").fetchall()
    assert len(messages) == 1 and messages[0]["user_id"] == b
    message = dict(messages[0], lang="en")
    text, _, link = outbox._render(con, message)
    assert "&lt;i&gt;Rook&lt;/i&gt;" in text and link == "chess_invites"
    assert outbox._render(con, dict(message, user_id=third)) is None
    assert c.put(mute, headers=tma(102), json={"muted": True}).json()["muted"] == [a]
    assert outbox._render(con, message) is None
    assert c.get("/api/chess/challenges", headers=tma(102)).json()["invites"] == []
    assert c.get("/api/chess", headers=tma(102)).json()["invites"][0]["id"] == iid
    assert c.get("/api/chess", headers=tma(101)).json()["muted"] == []
    c.post(f"/api/chess/invites/{iid}/decline", headers=tma(102)).raise_for_status()
    now[0] += 121
    c.post(route, headers=tma(101)).raise_for_status()
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'chess_invite'").fetchone()[0] == 1
    assert c.put(mute, headers=tma(102), json={"muted": False}).json()["muted"] == []
    second = c.get("/api/chess/challenges", headers=tma(102)).json()["invites"][0]
    c.post(f"/api/chess/invites/{second['id']}/decline", headers=tma(102)).raise_for_status()
    now[0] += 121
    c.post(route, headers=tma(101)).raise_for_status()  # the same day: in the app only, no second bot message
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'chess_invite'").fetchone()[0] == 1
    third_id = c.get("/api/chess/challenges", headers=tma(102)).json()["invites"][0]["id"]
    c.post(f"/api/chess/invites/{third_id}/decline", headers=tma(102)).raise_for_status()
    now[0] += chess.INVITE_LIFE
    c.post(route, headers=tma(101)).raise_for_status()
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (b,))
    sent = []

    def telegram(request):
        assert request.url.path.endswith("/sendMessage")
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent)}})

    async def deliver():
        due = [m for m in outbox._due(con) if m["kind"] == "chess_invite"]
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as client:
            assert await outbox._batch(cfg, client, con, due)

    asyncio.run(deliver())
    assert len(sent) == 1 and sent[0]["chat_id"] == 102
    assert sent[0]["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("?startapp=chess_invites")
    con.close()


def test_challenge_from_exact_people_search(env):
    c, cfg = env
    sender, recipient, stranger = _students(c)
    a, third = tma(101), tma(103)
    b = {"Authorization": "tma " + auth.sign_init_data({"id": 102, "first_name": "Dana", "username": "dana_qa"}, BOT)}
    _join(c, 101)
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    found = c.get("/api/search/more", headers=a, params={"q": "@Dana_qa"}).json()["people"]
    assert [row["person"]["id"] for row in found] == [recipient]
    assert found[0]["exactHandle"] == "@dana_qa"
    url = f"/api/chess/invites/{recipient}"
    proposed = {"username": "@DANA_qa", "control": "5+3"}
    assert c.post(url, headers=a).status_code == 404
    assert c.post(url, headers=a, json={**proposed, "username": "@other_qa"}).status_code == 404
    assert c.post(f"/api/chess/invites/{stranger}", headers=a, json=proposed).status_code == 404
    con.execute("UPDATE users SET can_friend = 0 WHERE id = ?", (recipient,))
    assert c.post(url, headers=a, json=proposed).status_code == 404
    con.execute("UPDATE users SET can_friend = 1 WHERE id = ?", (recipient,))
    assert c.post(url, headers=a, json={**proposed, "ranked": True}).status_code == 404
    # Search must never alert someone who has not enrolled in Chess.
    assert c.post(url, headers=a, json=proposed).status_code == 404
    assert c.get("/api/chess/challenges", headers=b).json()["invites"] == []
    assert c.get("/api/me", headers=b).json()["chessInvites"] == 0
    assert not con.execute("SELECT 1 FROM chess_invites").fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'chess_invite'").fetchone()
    c.put("/api/chess/player", headers=b, json={"consent": chess.CONSENT}).raise_for_status()

    invite = c.post(url, headers=a, json=proposed).json()["invites"][0]
    assert c.post(url, headers=a, json=proposed).json()["invites"] == [invite]
    assert invite["person"]["id"] == recipient and not invite["incoming"]
    inbox = "/api/chess/challenges"
    incoming = c.get(inbox, headers=b).json()
    assert incoming["enrolled"]
    assert [(i["id"], i["person"]["id"], i["control"]) for i in incoming["invites"]] == [(invite["id"], sender, "5+3")]
    assert c.get("/api/me", headers=b).json()["chessInvites"] == 1
    assert c.get(inbox, headers=third).json()["invites"] == []
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'chess_invite'").fetchone()
    assert incoming["invites"][0]["viaSearch"]
    accept = f"/api/chess/invites/{invite['id']}/accept"
    assert c.post(accept, headers=third).status_code == 404
    con.execute("UPDATE chess_players SET consent = 'old' WHERE user_id = ?", (recipient,))
    assert c.get(inbox, headers=b).json()["invites"] == []
    assert c.get("/api/me", headers=b).json()["chessInvites"] == 0
    assert c.post(accept, headers=b).status_code == 404
    con.execute("UPDATE chess_players SET consent = ? WHERE user_id = ?", (chess.CONSENT, recipient))

    for blocker, blocked in ((sender, recipient), (recipient, sender)):
        con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 1)", (blocker, blocked))
        assert c.get(inbox, headers=b).json()["invites"] == []
        assert c.get("/api/chess", headers=a).json()["invites"] == []
        assert c.post(url, headers=a, json=proposed).status_code == 404
        assert c.post(accept, headers=b).status_code == 404
        con.execute("DELETE FROM blocks")
    con.execute("UPDATE users SET can_friend = 0 WHERE id = ?", (recipient,))
    assert c.get("/api/me", headers=b).json()["chessInvites"] == 0
    assert c.post(accept, headers=b).status_code == 404
    con.execute("UPDATE users SET can_friend = 1 WHERE id = ?", (recipient,))
    con.close()

    gid = c.post(accept, headers=b).json()["active"]
    game = _position(c, gid, 101)
    assert game["control"] == "5+3" and not game["ranked"]


def test_non_player_sender_learns_nothing_about_the_target(env, con):
    c, _ = env
    _, recipient, _ = _students(c)
    _join(c, 102)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    for uid, name in ((recipient, "@dana_qa"), (recipient, "@other_qa"), (999999, "@dana_qa")):
        r = c.post(f"/api/chess/invites/{uid}", headers=tma(101), json={"username": name})
        assert r.status_code == 403 and r.json()["message"] == "chess_consent"
    assert not con.execute("SELECT 1 FROM chess_search_attempts").fetchone()


def test_stranger_challenges_need_post_release_enrollment(env, con, monkeypatch):
    c, _ = env
    sender, recipient, _ = _students(c)
    for uid in (101, 102):
        _join(c, uid)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    joined = con.execute("SELECT joined_at FROM chess_players WHERE user_id = ?", (recipient,)).fetchone()[0]
    url, body = f"/api/chess/invites/{recipient}", {"username": "@dana_qa"}
    _release(monkeypatch, joined + 1)  # enrolled under the friends-only text
    assert c.post(url, headers=tma(101), json=body).status_code == 404
    _release(monkeypatch, joined)
    invite = c.post(url, headers=tma(101), json=body).json()["invites"][0]
    b = {"Authorization": "tma " + auth.sign_init_data({"id": 102, "first_name": "Dana", "username": "dana_qa"}, BOT)}
    assert c.get("/api/chess/challenges", headers=b).json()["invites"][0]["id"] == invite["id"]
    _release(monkeypatch, joined + 1)  # a pending stranger challenge to a pre-release player is hidden too
    assert c.get("/api/chess/challenges", headers=b).json()["invites"] == []
    assert c.post(f"/api/chess/invites/{invite['id']}/accept", headers=b).status_code == 404


def test_search_invite_failures_are_indistinguishable_and_counted(env, con):
    c, _ = env
    sender, recipient, _ = _students(c)
    _join(c, 101)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    body = {"username": "@dana_qa"}
    missing = c.post("/api/chess/invites/999999", headers=tma(101), json=body)
    assert missing.status_code == 404
    attempts = 1

    def unavailable(uid=recipient, proposal=body):
        nonlocal attempts
        result = c.post(f"/api/chess/invites/{uid}", headers=tma(101), json=proposal)
        assert result.status_code == missing.status_code and result.json() == missing.json()
        attempts += 1
        # A fresh request connection has committed each failed attempt despite its invite rollback.
        assert con.execute("SELECT COUNT(*) FROM chess_search_attempts WHERE viewer_id = ?", (sender,)).fetchone()[0] == attempts

    unavailable()  # no Chess consent on the recipient
    _join(c, 102)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    for proposal in ({}, {"username": "bad"}, {"username": "@other_qa"}, {**body, "ranked": True}):
        unavailable(proposal=proposal)
    for column, value in (("can_friend", 0), ("banned_at", 1), ("delete_at", 1)):
        con.execute(f"UPDATE users SET {column} = ? WHERE id = ?", (value, recipient))
        unavailable()
        con.execute(f"UPDATE users SET {column} = ? WHERE id = ?", (1 if column == "can_friend" else None, recipient))
    for blocker, blocked in ((sender, recipient), (recipient, sender)):
        con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 1)", (blocker, blocked))
        unavailable()
        con.execute("DELETE FROM blocks")
    assert not con.execute("SELECT 1 FROM chess_invites").fetchone()
    invalid_clock = c.post(f"/api/chess/invites/{recipient}", headers=tma(101), json={**body, "control": "bad"})
    assert invalid_clock.status_code == 400
    attempts += 1
    assert c.post(f"/api/chess/invites/{recipient}", headers=tma(101), json=body).status_code == 200
    assert con.execute("SELECT COUNT(*) FROM chess_search_attempts WHERE viewer_id = ?", (sender,)).fetchone()[0] == attempts + 1


def test_search_invite_attempts_share_profile_allowance(env, con, monkeypatch):
    c, _ = env
    sender, recipient, third = _students(c)
    monkeypatch.setattr(profiles, "PROFILES_A_DAY", 3)
    _join(c, 101)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    # An exact search and the profile it opens cost one view together.
    assert c.get("/api/search/more", headers=tma(101), params={"q": "@dana_qa"}).json()["people"]
    assert c.get(f"/api/users/{recipient}", headers=tma(101)).status_code == 200
    for _ in range(2):
        assert c.post("/api/chess/invites/999999", headers=tma(101), json={"username": "@missing"}).status_code == 404
    assert con.execute("SELECT COUNT(*) FROM chess_search_attempts WHERE viewer_id = ?", (sender,)).fetchone()[0] == 2
    for uid in (recipient, 999999):
        assert c.post(f"/api/chess/invites/{uid}", headers=tma(101), json={"username": "@dana_qa"}).status_code == 429
    assert c.get(f"/api/users/{third}", headers=tma(101)).status_code == 429
    con.execute("UPDATE users SET tg_username = 'arin_qa' WHERE id = ?", (third,))
    assert c.get("/api/search/more", headers=tma(101), params={"q": "@arin_qa"}).json()["people"] == []
    assert c.get(f"/api/users/{recipient}", headers=tma(101)).status_code == 200  # reopening remains free
    later = chess.core.now() + 86400
    monkeypatch.setattr(chess.core, "now", lambda: later)
    chess.sweep(con)
    assert not con.execute("SELECT 1 FROM chess_search_attempts").fetchone()
    assert c.post("/api/chess/invites/999999", headers=tma(101), json={"username": "@missing"}).status_code == 404


def test_search_invite_daily_limit_and_decline_survive_withdrawal(env, con, monkeypatch):
    c, _ = env
    sender, recipient, _ = _students(c)
    for uid in (101, 102):
        _join(c, uid)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    now = [chess.core.now()]
    monkeypatch.setattr(chess.core, "now", lambda: now[0])
    url, body = f"/api/chess/invites/{recipient}", {"username": "@dana_qa"}

    def send():
        return c.post(url, headers=tma(101), json=body)

    invite = send().json()["invites"][0]
    assert send().json()["invites"] == [invite]  # retry returns the existing invitation
    assert con.execute("SELECT COUNT(*) FROM chess_search_attempts WHERE viewer_id = ?", (sender,)).fetchone()[0] == 2
    c.post(f"/api/chess/invites/{invite['id']}/cancel", headers=tma(101)).raise_for_status()
    c.delete("/api/chess/player", headers=tma(101)).raise_for_status()
    now[0] += 86400 - 1
    assert send().json()["message"] == "chess_consent"  # enrollment comes before any target check
    _join(c, 101)
    now[0] += 1
    invite = send().json()["invites"][0]
    now[0] += 60
    c.post(f"/api/chess/invites/{invite['id']}/decline", headers=tma(102)).raise_for_status()
    declined = now[0]
    for uid in (101, 102):
        c.delete("/api/chess/player", headers=tma(uid)).raise_for_status()
        _join(c, uid)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    now[0] += 86400 + 1
    chess.sweep(con)
    assert not con.execute("SELECT 1 FROM chess_invites").fetchone()
    assert send().status_code == 404
    now[0] = declined + chess.DECLINE_LIFE - 1
    chess.sweep(con)
    assert send().status_code == 404
    now[0] += 1
    chess.sweep(con)
    assert send().status_code == 200


def test_search_challenge_sender_can_be_muted(env, con, monkeypatch):
    c, _ = env
    sender, recipient, _ = _students(c)
    for uid in (101, 102):
        _join(c, uid)
    con.execute("UPDATE users SET tg_username = 'dana_qa' WHERE id = ?", (recipient,))
    b = {"Authorization": "tma " + auth.sign_init_data({"id": 102, "first_name": "Dana", "username": "dana_qa"}, BOT)}
    url, body = f"/api/chess/invites/{recipient}", {"username": "@dana_qa"}
    invite = c.post(url, headers=tma(101), json=body).json()["invites"][0]
    mute = f"/api/chess/invites/{sender}/mute"
    assert c.put(mute, headers=b, json={"muted": True}).json()["muted"] == [sender]
    assert c.get("/api/chess/challenges", headers=b).json()["invites"] == []
    assert c.get("/api/me", headers=b).json()["chessInvites"] == 0
    assert c.get("/api/chess", headers=tma(101)).json()["muted"] == []
    c.post(f"/api/chess/invites/{invite['id']}/cancel", headers=tma(101)).raise_for_status()
    later = chess.core.now() + 86400
    monkeypatch.setattr(chess.core, "now", lambda: later)
    chess.sweep(con)
    c.delete("/api/chess/player", headers=tma(101)).raise_for_status()
    _join(c, 101)
    assert c.post(url, headers=tma(101), json=body).status_code == 404
    c.put(mute, headers=b, json={"muted": False}).raise_for_status()
    assert c.post(url, headers=tma(101), json=body).status_code == 200
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'chess_invite'").fetchone()
    # Withdrawing cannot prevent the recipient from muting a challenge already displayed.
    c.delete("/api/chess/player", headers=tma(101)).raise_for_status()
    assert c.put(mute, headers=b, json={"muted": True}).json()["muted"] == [sender]


def test_search_invite_attempts_are_erased_with_account(env, con):
    c, cfg = env
    sender, _, _ = _students(c)
    _join(c, 101)
    assert c.post("/api/chess/invites/999999", headers=tma(101), json={"username": "@missing"}).status_code == 404
    assert con.execute("SELECT 1 FROM chess_search_attempts WHERE viewer_id = ?", (sender,)).fetchone()
    delete_now(c, cfg, tma(101))
    assert not con.execute("SELECT 1 FROM chess_search_attempts WHERE viewer_id = ?", (sender,)).fetchone()


def test_matchmaking_requires_the_same_clock(env, monkeypatch):
    c, _ = env
    _students(c)
    for uid in (101, 102):
        _join(c, uid)

    def queue(uid, control):
        return c.put("/api/chess/queue", headers=tma(uid), json={"search": True, "control": control})

    assert queue(101, "17+4").status_code == 400
    assert queue(101, "1+1").json()["searchControl"] == "1+1"
    assert queue(102, "1+0").json()["active"] is None
    now = [chess.now_ms()]
    monkeypatch.setattr(chess, "now_ms", lambda: now[0])
    gid = queue(102, "1+1").json()["active"]
    g = _position(c, gid, 101)
    assert g["control"] == "1+1"
    assert g["whiteMs"] == g["blackMs"] == 60_000
    now[0] += 500
    white = 101 if g["side"] == "w" else 102
    assert _send(c, gid, white, g, "e2e4").json()["whiteMs"] == 60_500


def test_friend_challenge_keeps_the_proposed_clock(env, monkeypatch):
    c, cfg = env
    a, b, _ = _students(c)
    for uid in (101, 102):
        _join(c, uid)
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 1)", (a, b))
    con.close()
    route = f"/api/chess/invites/{b}"
    assert c.post(route, headers=tma(101), json={"control": "121+0"}).status_code == 400
    c.post(route, headers=tma(101), json={"control": "17+4"}).raise_for_status()
    invite = c.get("/api/chess/challenges", headers=tma(102)).json()["invites"][0]
    assert invite["control"] == "17+4"
    now = [chess.now_ms()]
    monkeypatch.setattr(chess, "now_ms", lambda: now[0])
    gid = c.post(f"/api/chess/invites/{invite['id']}/accept", headers=tma(102)).json()["active"]
    g = _position(c, gid, 101)
    assert g["control"] == "17+4" and not g["ranked"]
    assert g["whiteMs"] == g["blackMs"] == 17 * 60_000
    now[0] += 1000
    white = 101 if g["side"] == "w" else 102
    g = _send(c, gid, white, g, "e2e4").json()
    assert g["whiteMs"] == 17 * 60_000 + 3000


def test_board_theme_is_chosen_frozen_and_shared_with_roster_rules(env):
    c, cfg = env
    member, _, _ = _students(c)
    _join(c, 101)
    _join(c, 102)
    route = "/api/chess/player/theme"
    assert c.put(route, headers=tma(102), json={"theme": "larpers"}).status_code == 403
    con = db.connect(cfg.db_path)
    club = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, created_at)
        VALUES ('chesslarpers', 'club', 'Chess Larpers', 'Chess', 'chess', 1)""").lastrowid
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', 1)", (club, member))
    con.execute("UPDATE orgs SET slug = 'chessclub' WHERE id = ?", (club,))
    con.execute("INSERT INTO meta (key, value) VALUES ('slug:chesslarpers', ?)", (str(club),))
    assert c.get("/api/chess", headers=tma(101)).json()["theme"] == "sage"
    assert c.put(route, headers=tma(101), json={"theme": "larpers"}).json()["theme"] == "larpers"
    _queue(c, 101)
    gid = _queue(c, 102)["active"]
    assert _position(c, gid, 101)["theme"] == "larpers"
    assert _position(c, gid, 102)["opponentTheme"] == "larpers"
    con.execute("UPDATE orgs SET members_hidden = 1 WHERE id = ?", (club,))
    assert _position(c, gid, 102)["opponentTheme"] == "slate"
    assert c.put(route, headers=tma(101), json={"theme": "slate"}).json()["theme"] == "slate"
    assert _position(c, gid, 101)["theme"] == "larpers"
    con.close()


def test_legal_moves_and_ratings_settle_once(env):
    c, cfg = env
    _students(c)
    _join(c, 101)
    _join(c, 102)
    assert _queue(c, 101)["searchUntil"]
    gid = _queue(c, 102)["active"]
    g = _position(c, gid, 101)
    assert g["whiteRating"] == g["blackRating"] == 800
    white, black = (101, 102) if g["side"] == "w" else (102, 101)
    assert _send(c, gid, black, g, "e7e5").status_code == 409
    assert _send(c, gid, white, g, "e2e5").status_code == 400
    for i, move in enumerate("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5".split()):
        uid = black if i % 2 else white
        r = _send(c, gid, uid, g, move)
        assert r.status_code == 200, r.text
        retry = _send(c, gid, uid, g, move)
        g = r.json()
        assert retry.json()["moves"] == g["moves"]
    # Draw offer changes the version, without invalidating a move made from the same board.
    offered = _send(c, gid, black, g, action="draw").json()
    assert offered["version"] > g["version"] and offered["drawBy"] == "b"
    g = _send(c, gid, white, g, "a4b3").json()
    assert g["moves"][-1] == "a4b3" and g["drawBy"] is None
    end = _send(c, gid, black, g, action="resign").json()
    assert end["result"] == "w" and end["delta"] == -16
    assert _send(c, gid, black, g, action="resign").json()["version"] == end["version"]
    assert _position(c, gid, white)["delta"] == 16
    board = c.get("/api/chess/standings", headers=tma(101)).json()
    assert [r["rating"] for r in board["rows"]] == [816, 784]
    assert all(r["played"] == 1 for r in board["rows"])
    assert c.get("/api/chess", headers=tma(white)).json()["ratings"]["blitz"] == {"rating": 816, "played": 1}
    delete_now(c, cfg, tma(black))
    assert c.get(f"/api/chess/games/{gid}", headers=tma(white)).status_code == 404
    board = c.get("/api/chess/standings", headers=tma(white)).json()
    assert [r["rating"] for r in board["rows"]] == [816]


def test_ratings_and_standings_are_separate_by_mode(env):
    c, _ = env
    _, dana, _ = _students(c)
    for uid in (101, 102, 103):
        _join(c, uid)

    initial = {mode: {"rating": 800, "played": 0} for mode in chess.MODES}

    def lobby():
        return c.get("/api/chess", headers=tma(101)).json()["ratings"]

    def standings(mode, offset=0):
        return c.get("/api/chess/standings", headers=tma(101), params={"mode": mode, "offset": offset}).json()

    def win(control, opponent):
        _queue(c, 101, control)
        gid = _queue(c, opponent, control)["active"]
        g = _position(c, gid, 101)
        white, black = (101, opponent) if g["side"] == "w" else (opponent, 101)
        g = _send(c, gid, white, g, "e2e4").json()
        g = _send(c, gid, black, g, "e7e5").json()
        _send(c, gid, opponent, g, action="resign").raise_for_status()
        return _position(c, gid, 101)

    assert lobby() == initial
    assert win("1+1", 102)["delta"] == 16
    assert win("10+0", 103)["delta"] == 16
    assert win("1+0", 102)["delta"] == 15
    assert lobby() == initial | {"bullet": {"rating": 831, "played": 2}, "rapid": {"rating": 816, "played": 1}}
    assert standings("blitz") == {"rows": [], "more": False, "place": None}
    bullet = standings("bullet")
    assert bullet["place"] == 1
    assert [row["rating"] for row in bullet["rows"]] == [831, 769]
    assert standings("bullet", 1)["rows"][0]["person"]["id"] == dana
    assert [row["rating"] for row in standings("rapid")["rows"]] == [816, 784]
    assert c.get("/api/chess/standings?mode=other", headers=tma(101)).status_code == 400
    c.delete("/api/chess/player", headers=tma(102)).raise_for_status()
    assert [row["rating"] for row in standings("bullet")["rows"]] == [831]
    _join(c, 102)  # withdrawal erases ratings: re-enrolling starts again from 800
    assert c.get("/api/chess", headers=tma(102)).json()["ratings"]["bullet"] == {"rating": 800, "played": 0}
    assert [row["rating"] for row in standings("bullet")["rows"]] == [831]  # the opponent keeps the Elo already won


def test_migration_recovers_mode_ratings_from_retained_games(tmp_path, monkeypatch):
    path = str(tmp_path / "chess-v282.db")
    with monkeypatch.context() as legacy:
        legacy.setattr(db, "MIGRATIONS", [step for step in db.MIGRATIONS if step[0] <= 282])
        db.init(path)
    con = db.connect(path)
    with db.tx(con):
        con.executemany("INSERT INTO users (id, tg_id, created_at, seen_at) VALUES (?, ?, 1, 1)", [(1, 101), (2, 102)])
        con.executemany("INSERT INTO chess_players (user_id, consent, joined_at, rating, played) VALUES (?, ?, 1, ?, ?)",
                        [(1, chess.CONSENT, 819, 3), (2, chess.CONSENT, 775, 2)])
        con.executemany("""INSERT INTO chess_games (white_id, black_id, ranked, fen, white_ms, black_ms,
            deadline, started_at, white_rating, black_rating, time_control, result, white_delta)
            VALUES (1, 2, 1, '', 0, 0, 0, 0, 819, 775, ?, ?, ?)""",
                        [("1+1", "w", 17), ("10+0", "w", 8), ("10+0", None, None)])
    con.close()
    db.init(path)
    con = db.connect(path)
    assert [tuple(row) for row in con.execute("SELECT * FROM chess_ratings ORDER BY user_id, mode")] == [
        (1, "blitz", 794, 1), (1, "bullet", 817, 1), (1, "rapid", 808, 1),
        (2, "bullet", 783, 1), (2, "rapid", 792, 1),
    ]
    assert [tuple(row) for row in con.execute("SELECT rating_mode, white_rating, black_rating FROM chess_games ORDER BY id")] == [
        ("bullet", 819, 775), ("rapid", 819, 775), ("rapid", 808, 792),
    ]
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    con.close()


def test_timeout_is_authoritative_and_cleans_up_without_players(env, monkeypatch):
    c, cfg = env
    _students(c)
    _join(c, 101)
    _join(c, 102)
    now = [chess.now_ms()]
    monkeypatch.setattr(chess, "now_ms", lambda: now[0])
    _queue(c, 101)
    gid = _queue(c, 102)["active"]
    g = _position(c, gid, 101)
    white, black = (101, 102) if g["side"] == "w" else (102, 101)
    now[0] += 10_000
    g = _send(c, gid, white, g, "e2e4").json()
    assert g["whiteMs"] == 293_000
    now[0] += 5000
    g = _send(c, gid, black, g, "e7e5").json()
    assert g["blackMs"] == 298_000
    now[0] = g["deadline"] + 30_000
    con = db.connect(cfg.db_path)
    chess.round_due(con)
    result = con.execute("SELECT result, white_delta FROM chess_games WHERE id = ?", (gid,)).fetchone()
    assert tuple(result) == ("b", -16)
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'chess_finished' AND ref = ?",
                       (f"cg:{gid}",)).fetchone()[0] == 0
    con.close()
    final = _send(c, gid, white, g, "g1f3").json()
    assert final["whiteMs"] == 0
    assert final["result"] == "b" and final["reason"] == "flag" and final["delta"] == -16
    assert len(final["moves"]) == 2


def test_flag_fall_before_block_decides_game(env, monkeypatch):
    c, cfg = env
    _students(c)
    _join(c, 101)
    _join(c, 102)
    now = [chess.now_ms()]
    monkeypatch.setattr(chess, "now_ms", lambda: now[0])
    _queue(c, 101)
    gid = _queue(c, 102)["active"]
    g = _position(c, gid, 101)
    white, black = (101, 102) if g["side"] == "w" else (102, 101)
    g = _send(c, gid, white, g, "e2e4").json()
    g = _send(c, gid, black, g, "e7e5").json()
    now[0] = g["deadline"] + 1
    assert c.post("/api/forum/blocks", headers=tma(black), json={"user": g["white"]["id"]}).status_code == 204
    con = db.connect(cfg.db_path)
    chess.round_due(con)
    result = con.execute("SELECT result, reason FROM chess_games WHERE id = ?", (gid,)).fetchone()
    con.close()
    assert tuple(result) == ("b", "flag")


def _game_between(c):
    _students(c)
    _join(c, 101)
    _join(c, 102)
    _queue(c, 101)
    gid = _queue(c, 102)["active"]
    g = _position(c, gid, 101)
    return gid, g, ((101, 102) if g["side"] == "w" else (102, 101))


def _play(c, gid, g, sides, moves):
    for move in moves.split():
        r = _send(c, gid, sides[len(g["moves"]) % 2], g, move)
        assert r.status_code == 200, r.text
        g = r.json()
        assert g["moves"][-1] == move
    return g


@pytest.mark.parametrize("moves, fen, result, reason", [
    ("e2e4 a7a6 e4e5 d7d5 e5d6", "rnbqkbnr/1pp1pppp/p2P4/8/8/8/PPPP1PPP/RNBQKBNR b", None, None),  # en passant
    ("a2a4 b7b5 a4b5 a7a6 b5a6 c8b7 a6b7 b8c6 b7a8q", "Q2qkbnr/2pppppp/2n5/8/8/8/1PPPPPPP/RNBQKBNR b", None, None),
    ("f2f3 e7e5 g2g4 d8h4", None, "b", "mate"),
    ("e2e3 a7a5 d1h5 a8a6 h5a5 h7h5 h2h4 a6h6 a5c7 f7f6 c7d7 e8f7 d7b7 d8d3 b7b8 d3h7 b8c8 f7g6 c8e6", None, "draw", "stalemate"),
    ("g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1 f6g8", None, "draw", "repetition"),
])
def test_scripted_games_end_by_the_rules(env, moves, fen, result, reason):
    c, _ = env
    gid, g, sides = _game_between(c)
    g = _play(c, gid, g, sides, moves)
    if fen:
        assert g["fen"].startswith(fen)
    assert (g["result"], g["reason"]) == (result, reason)


@pytest.mark.parametrize("fen, move, reason", [
    ("4k3/8/8/8/8/8/R7/4K3 w - - 99 80", "a2a3", "fifty"),
    ("4k3/8/8/8/8/8/3p4/4K3 w - - 0 40", "e1d2", "material"),
])
def test_fifty_moves_and_insufficient_material_draw(env, con, fen, move, reason):
    c, _ = env
    gid, g, sides = _game_between(c)
    g = _play(c, gid, g, sides, "e2e4 e7e5")
    con.execute("UPDATE chess_games SET fen = ? WHERE id = ?", (fen, gid))
    g = _send(c, gid, sides[0], _position(c, gid, 101), move).json()
    assert (g["result"], g["reason"]) == ("draw", reason)


def test_stale_resign_counts_and_stale_draw_answers_say_so(env):
    c, _ = env
    gid, g, (white, black) = _game_between(c)
    stale = g
    g = _play(c, gid, g, (white, black), "e2e4 e7e5")
    offered = _send(c, gid, white, g, action="draw").json()
    r = _send(c, gid, black, g, action="decline")  # sent from before the offer
    assert r.status_code == 409 and r.json()["message"] == "chess_stale"
    assert _send(c, gid, black, g, action="draw").json()["message"] == "chess_stale"
    assert _position(c, gid, black)["drawBy"] == "w"
    end = _send(c, gid, black, stale, action="resign").json()
    assert end["result"] == "w" and end["reason"] == "resign" and offered["drawBy"] == "w"


def test_one_draw_offer_per_side_per_ten_plies(env):
    c, _ = env
    gid, g, sides = _game_between(c)
    g = _play(c, gid, g, sides, "e2e4 e7e5")
    g = _send(c, gid, sides[0], g, action="draw").json()
    g = _send(c, gid, sides[1], g, action="decline").json()
    g = _play(c, gid, g, sides, "g1f3 b8c6")
    r = _send(c, gid, sides[0], g, action="draw")
    assert r.status_code == 409 and r.json()["message"] == "chess_draw_soon"
    g = _send(c, gid, sides[1], g, action="draw").json()  # the other side has its own allowance
    assert g["drawBy"] == "b"
    g = _send(c, gid, sides[0], g, action="decline").json()
    g = _play(c, gid, g, sides, "f1c4 g8f6 d2d3 f8c5 e1g1 e8g8 c2c3 d7d6")
    assert _send(c, gid, sides[0], g, action="draw").json()["drawBy"] == "w"  # ten plies later


def test_pair_plays_three_rated_games_a_day_and_elo_has_no_floor(env, con):
    c, _ = env
    a, b, _ = _students(c)
    for uid in (101, 102):
        _join(c, uid)
    ranked = []
    for _ in range(4):
        gid = chess._start(con, chess._player(con, a), chess._player(con, b), True, chess.DEFAULT_CONTROL)
        ranked.append(con.execute("SELECT ranked FROM chess_games WHERE id = ?", (gid,)).fetchone()[0])
        con.execute("UPDATE chess_games SET result = 'aborted', ended_at = 1 WHERE id = ?", (gid,))
    assert ranked == [1, 1, 1, 0]
    con.execute("UPDATE chess_games SET started_at = started_at - 86_400_001")
    gid = chess._start(con, chess._player(con, a), chess._player(con, b), True, chess.DEFAULT_CONTROL)
    assert con.execute("SELECT ranked FROM chess_games WHERE id = ?", (gid,)).fetchone()[0] == 1
    assert chess._elo_delta({"white_rating": 1600, "black_rating": 800}, "w") == 0
    assert chess._elo_delta({"white_rating": 800, "black_rating": 1600}, "b") == 0


def test_withdrawal_erases_games_from_opponents_history(env, con):
    c, _ = env
    gid, g, (white, black) = _game_between(c)
    g = _play(c, gid, g, (white, black), "f2f3 e7e5 g2g4 d8h4")
    assert c.get("/api/chess/history", headers=tma(white)).json()["games"][0]["id"] == gid
    c.delete("/api/chess/player", headers=tma(black)).raise_for_status()
    assert c.get(f"/api/chess/games/{gid}", headers=tma(white)).status_code == 404
    assert c.get("/api/chess", headers=tma(white)).json()["latest"] is None
    assert c.get("/api/chess/history", headers=tma(white)).json()["games"] == []  # no trace of the withdrawn player
    assert not c.get("/api/chess", headers=tma(black)).json()["enrolled"]
    assert con.execute("SELECT 1 FROM chess_moves WHERE game_id = ?", (gid,)).fetchone() is None


def test_chess_game_alerts_are_opt_in_bounded_and_skip_aborts(env):
    c, cfg = env
    a, b, _ = _students(c)
    for tg in (101, 102):
        _join(c, tg)
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 1)", (a, b))
    c.put("/api/chess/player/game-alerts", headers=tma(101), json={"enabled": True}).raise_for_status()
    for _ in range(chess.GAME_NOTICE_DAILY + 2):
        with db.tx(con):
            gid = chess._start(con, chess._ready(con, a), chess._ready(con, b), False, chess.DEFAULT_CONTROL, friend_challenge=True)
        _send(c, gid, 101, _position(c, gid, 101), action="resign").raise_for_status()
    alerts = con.execute("""SELECT user_id, kind FROM bot_outbox WHERE kind IN ('chess_started', 'chess_finished')""").fetchall()
    assert [tuple(row) for row in alerts] == [(a, "chess_started")] * chess.GAME_NOTICE_DAILY
    c.put("/api/chess/player/game-alerts", headers=tma(101), json={"enabled": False}).raise_for_status()
    assert all(m["kind"] not in chess.GAME_NOTICES for m in outbox._due(con))
    con.close()
