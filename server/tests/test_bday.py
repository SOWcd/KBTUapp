"""The birthday card (logic/bday.py, bday_send.py): a test for each promise. Off is off; a yes to one thing allows only
that; never two greetings for a day; a missed day is skipped; Telegram and every yes are asked just before the send."""
import asyncio
import dataclasses
import json
import re
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from helpers import delete_now, env, it_club, login, set_clock, tma  # noqa: F401
from kbtu import app as server, bday_send, bot, bot_groups, db, logic, outbox, texts
from kbtu.logic import bday, core
from kbtu.logic.friends import _befriend

CLUB, FREE, DAY = -100500, -100600, "2026-12-02"  # a Wednesday; the Monday after it is December 7


@pytest.fixture
def clock(monkeypatch):
    tick = [core.at(DAY, "11:05")]
    set_clock(monkeypatch, lambda: tick[0])
    monkeypatch.setattr(outbox, "now", lambda: tick[0])
    nap = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda s, *a, **k: nap(0, *a, **k))
    return tick


class Telegram:
    """Its answers, and everything it was sent."""
    def __init__(self):
        self.size, self.inside, self.admins, self.sent, self.asked, self.lose = 40, set(range(1, 1000)), {123}, [], [], []

    def __call__(self, request):
        method, body = request.url.path.rsplit("/", 1)[1], json.loads(request.content)
        self.asked.append((method, body))
        if method == "getChatMemberCount":
            return self.ok(self.size)
        if method == "getChatMember":
            who = body["user_id"]
            return self.ok({"status": "administrator" if who in self.admins else "member" if who in self.inside else "left"})
        if method == "getChat":
            return self.ok({"type": "supergroup", "title": "Friends", "birthdate": {"day": 5, "month": 3, "year": 2004}})
        self.sent.append((method, body))
        if self.lose:
            answer = self.lose.pop()
            if isinstance(answer, Exception):
                raise answer
            return answer() if callable(answer) else answer
        return self.ok({"message_id": 70 + len(self.sent), "date": 0})

    @staticmethod
    def ok(result):
        return httpx.Response(200, json={"ok": True, "result": result})

    @property
    def greetings(self):
        return [b for m, b in self.sent if m == "sendMessage"]


@pytest.fixture
def tg(monkeypatch):
    t = Telegram()
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: real(transport=httpx.MockTransport(t)))
    return t


def rounds(cfg, con, n: int = 1):
    async def go():
        async with httpx.AsyncClient() as http:
            for _ in range(n):  # each with no memory of the last, as after a restart
                await bday_send.step(cfg, http, con, {})
    asyncio.run(go())


def road(c, con, *, big=0, chat=CLUB, md="12-02", people=((10, "ann"),)) -> list[int]:
    """The switch on, the club's group greeting, and each person's date and yes to it, given ten days before."""
    ids = [login(c, t, name)["id"] for t, name in people]
    if not core.one(con, "SELECT 1 FROM orgs"):
        it_club(con, ids[0])
        con.execute("INSERT INTO chats (title, kind, url, org_id, tg_chat_id, created_at) VALUES ('IT', 'group', 'https://t.me/it', 1, ?, 0)", (CLUB,))
    con.execute("UPDATE users SET can_dm = 1, lang = 'en'")
    bday.switch(con, True)
    con.execute("INSERT OR IGNORE INTO bday_chats (chat_id, title, lang, on_at, big, org_id) VALUES (?, 'IT', 'en', 1, ?, ?)", (chat, big, 1 if chat == CLUB else None))
    for uid in ids:
        con.execute("INSERT INTO bday (user_id, md, consent, at, set_day) VALUES (?, ?, 'x', 1, ?)", (uid, md, bday.today() - 10))
        con.execute("INSERT INTO bday_yes (user_id, chat_id, big, at, wrote) VALUES (?, ?, ?, 1, ?)", (uid, chat, big, bday.today()))
    return ids


def test_off_every_route_is_closed_and_nothing_is_sent(env, con, clock, tg):
    c, cfg = env
    road(c, con)
    con.execute("INSERT INTO bday_cards (user_id, day) VALUES (1, ?)", (bday.today(),))
    con.execute("INSERT INTO bday_signs (card_id, user_id, wish, at) VALUES (1, 1, 1, 0)")
    bday.switch(con, False)
    h = tma(10)
    for method, path, body in (("GET", "/api/bday", None), ("PUT", "/api/bday", {"date": "01-02", "consent": True}), ("POST", "/api/bday/no", None),
                               ("PUT", "/api/bday/friends", {"on": True}), ("GET", "/api/bday/telegram", None), ("PUT", f"/api/bday/chats/{CLUB}", {"on": True}),
                               ("GET", "/api/bday/cards/x", None), ("POST", "/api/bday/sign", {"card": 1, "wish": 1}), ("GET", "/api/bday/run", None),
                               ("PUT", f"/api/bday/run/{FREE}", {"on": True}), ("GET", "/api/orgs/1/chats/bday", None), ("PUT", "/api/orgs/1/chats/1/bday", {"on": True})):
        assert c.request(method, path, headers=h, json=body).status_code == 404, path
    assert "bday" not in c.get("/api/me", headers=h).json()
    rounds(cfg, con)
    clock[0] = core.at(DAY, "20:30")
    rounds(cfg, con)
    assert not tg.asked and not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'bday_card'").fetchone()
    assert c.delete("/api/bday", headers=h).status_code == 204  # taking it back works all the same
    assert not con.execute("SELECT 1 FROM bday").fetchone()


def test_a_yes_to_the_date_or_to_friends_allows_no_chat(env, con, clock, tg):
    c, cfg = env
    ann, ben = road(c, con, people=((10, "ann"), (11, "ben")))
    con.execute("DELETE FROM bday_yes WHERE user_id = ?", (ben,))
    con.execute("UPDATE bday SET friends_at = 1")
    con.execute("UPDATE users SET birth_date = '2000-12-02', birthday_notify = 1, birth_date_consent_at = 1")
    rounds(cfg, con)
    message, = tg.greetings
    assert "Ann T" in message["text"] and "Ben" not in message["text"]
    assert ben and not any(b.get("user_id") == 11 for _, b in tg.asked)  # Telegram isn't even asked about him
    # a yes to one chat is not a yes to another
    con.execute("INSERT INTO bday_chats (chat_id, title, lang, on_at, big) VALUES (?, 'Friends', 'en', 1, 0)", (FREE,))
    rounds(cfg, con)
    assert len(tg.greetings) == 1


def test_one_greeting_a_day_whatever_restarts(env, con, clock, tg):
    c, cfg = env
    road(c, con)
    rounds(cfg, con, 3)
    assert len(tg.greetings) == 1
    con.execute("DELETE FROM bday_posts")  # even with its row lost the same morning: the person was named (their card), a new day's rules hold
    con.execute("DELETE FROM bday_cards")
    bday.restored(con)
    bday.switch(con, True)
    rounds(cfg, con)
    assert len(tg.greetings) == 1


@pytest.mark.parametrize("answer", [httpx.ReadTimeout("lost"), httpx.Response(502, text="gateway"), httpx.Response(400, json={"ok": False, "description": "no"})])
def test_a_lost_answer_is_never_sent_again(env, con, clock, tg, answer):
    c, cfg = env
    road(c, con)
    tg.lose = [answer]
    rounds(cfg, con, 3)
    assert len(tg.greetings) == 1


def test_too_fast_waits_and_looks_again(env, con, clock, tg):
    c, cfg = env
    road(c, con)
    slow = lambda: httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 1}})  # noqa: E731
    tg.lose = [slow]
    rounds(cfg, con, 2)
    assert len(tg.greetings) == 2 and con.execute("SELECT message_id FROM bday_posts").fetchone()[0]  # turned away, then taken: one message

    def left():
        tg.inside = set()  # while it waited
        return slow()
    con.execute("DELETE FROM bday_posts")
    tg.lose = [left]
    rounds(cfg, con, 2)
    assert len(tg.greetings) == 3 and not con.execute("SELECT 1 FROM bday_posts").fetchone()


def test_a_missed_day_is_skipped(env, con, clock, tg):
    c, cfg = env
    road(c, con)
    for hm in ("00:01", "10:59", "13:00", "23:59"):
        clock[0] = core.at(DAY, hm)
        rounds(cfg, con)
    clock[0] = core.at("2026-12-03", "11:05")  # the bot was down on the day
    rounds(cfg, con)
    assert not tg.greetings


def test_a_restored_copy_sends_nothing_that_day_and_keeps_what_was_taken_back(env, con, clock, tg):
    c, cfg = env
    ann, ben, cat = road(c, con, people=((10, "ann"), (11, "ben"), (12, "cat")))
    con.execute("UPDATE bday SET friends_at = 5")
    con.execute("INSERT INTO bday_chats (chat_id, title, lang, on_at, big) VALUES (?, 'Friends', 'en', 9, 0)", (FREE,))
    con.execute("UPDATE bday_cards SET told = 0")
    bday.open_today(con)
    con.execute("INSERT INTO bday_signs SELECT id, ?, 1, 0 FROM bday_cards WHERE user_id = ?", (ben, cat))
    con.execute("INSERT INTO bday_signs SELECT id, ?, 1, 0 FROM bday_cards WHERE user_id = ?", (cat, ben))
    dan = login(c, 13, "dan")["id"]
    copy = str(Path(cfg.db_path).with_name("copy.db"))
    db.copy(con, copy)  # made in the morning; then the greeting goes, and three people change their minds
    rounds(cfg, con)
    assert len(tg.greetings) == 1
    assert c.delete("/api/bday", headers=tma(10)).status_code == 204
    clock[0] += 60
    for on in (True, False):  # a second yes, then the no: the copy's first yes goes too
        assert c.put(f"/api/bday/chats/{CLUB}", headers=tma(11), json={"on": on, "big": False}).status_code == 200
    mine, = c.get("/api/bday", headers=tma(12)).json()["signed"]
    bday.switch(con, False)  # a signature comes off with the switch off too
    assert (mine["name"], mine["wish"]) == ("Ben T", 1) and c.post("/api/bday/sign", headers=tma(12), json={"card": mine["card"], "wish": None}).status_code == 200
    bday.switch(con, True)
    assert c.post("/api/bday/no", headers=tma(13)).status_code == 204
    assert c.put("/api/bday/friends", headers=tma(12), json={"on": False}).status_code == 200
    bday.pause(con, logic.Viewer(ann, "user", True), FREE)
    restored = dataclasses.replace(cfg, db_path=copy)
    server.create(restored)
    with closing(db.connect(copy)) as new:
        assert [r[0] for r in new.execute("SELECT user_id FROM bday ORDER BY user_id")] == [ben, cat]
        assert [r[0] for r in new.execute("SELECT user_id FROM bday_yes")] == [cat]
        assert new.execute("SELECT friends_at FROM bday WHERE user_id = ?", (cat,)).fetchone()[0] is None
        assert new.execute("SELECT on_at FROM bday_chats WHERE chat_id = ?", (FREE,)).fetchone()[0] is None
        assert [r[0] for r in new.execute("SELECT user_id FROM bday_signs")] == [ben] and not bday.offered(new, dan)
        assert not bday.on(new)  # it may have been switched off since the copy
        bday.switch(new, True)
        rounds(restored, new, 2)
        clock[0] = core.at(DAY, "20:30")
        rounds(restored, new)
        assert len(tg.greetings) == 1 and not new.execute("SELECT 1 FROM bot_outbox WHERE kind = 'bday_card'").fetchone()


def test_membership_is_asked_just_before_the_send(env, con, clock, tg):
    c, cfg = env
    road(c, con, people=((10, "ann"), (11, "ben")))
    tg.inside = {11}
    rounds(cfg, con)
    assert "Ben T" in tg.greetings[0]["text"] and "Ann" not in tg.greetings[0]["text"]
    last = [m for m, _ in tg.asked].index("sendMessage")
    assert {b["user_id"] for m, b in tg.asked[:last] if m == "getChatMember"} == {10, 11}


@pytest.mark.parametrize("change", [
    "DELETE FROM bday_yes", "DELETE FROM bday", "UPDATE bday_chats SET on_at = NULL", "DELETE FROM meta WHERE key = 'bday'", "UPDATE users SET banned_at = 1",
    "UPDATE users SET delete_at = 1", "UPDATE bday SET md = '12-03'", "UPDATE chats SET org_id = NULL",
    "UPDATE orgs SET status = 'archived'", "DELETE FROM students", "UPDATE users SET birth_date = '2012-12-02'"])
def test_consent_is_checked_again_after_telegram_answered(env, con, clock, tg, change):
    """What changes while Telegram is being asked stops the greeting."""
    c, cfg = env
    ann, = road(c, con)
    assert [chat for chat, _ in bday.due(con)] == [CLUB]
    con.execute(change)
    assert bday.claim(con, CLUB, 40, {10}) is None and not con.execute("SELECT 1 FROM bday_posts").fetchone()


def test_a_grown_chat_asks_again(env, con, clock, tg):
    c, cfg = env
    ann, = road(c, con)
    tg.size = 151
    rounds(cfg, con)
    assert not tg.greetings and con.execute("SELECT big FROM bday_chats").fetchone()[0] == 1
    assert bday.mine(con, logic.Viewer(ann, "user", True))["chats"] == [{"id": CLUB, "title": "IT", "big": True, "yes": False, "grew": True}]
    assert [bday._size(1, n) for n in (150, 120, 119)] == [1, 1, 0] and [bday._size(0, n) for n in (150, 151)] == [0, 1]
    assert c.put(f"/api/bday/chats/{CLUB}", headers=tma(10), json={"on": True, "big": False}).json()["message"] == "changed"
    assert c.put(f"/api/bday/chats/{CLUB}", headers=tma(10), json={"on": True, "big": True}).json()["chats"][0]["yes"] is True


def test_a_big_chat_hears_once_a_week_of_those_who_wrote_there(env, con, clock, tg):
    c, cfg = env
    clock[0] = core.at("2026-12-05", "11:05")
    ann, ben, cat = road(c, con, big=1, md="12-10", people=((10, "ann"), (11, "ben"), (12, "cat")))
    tg.size = 900
    con.execute("UPDATE bday SET md = '12-14' WHERE user_id = ?", (cat,))  # next week's
    con.execute("UPDATE bday_yes SET wrote = NULL WHERE user_id = ?", (ben,))
    for day in ("2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08", "2026-12-10"):
        clock[0] = core.at(day, "11:05")
        rounds(cfg, con)
    message, = tg.greetings
    assert message["text"] == texts.bday_chat("en", "week", ["Ann T"])[0]
    key = message["reply_markup"]["inline_keyboard"][0][0]["url"].split("bd_")[1]
    clock[0] = core.at("2026-12-07", "11:30")
    assert [x["day"] for x in c.get(f"/api/bday/cards/{key}", headers=tma(11)).json()] == [None]  # "this week", no more
    clock[0] = core.at("2026-12-07", "12:00")
    con.execute("DELETE FROM bday_posts")
    con.execute("UPDATE bday_yes SET wrote = ?", (bday.today() - 61,))
    assert not bday.due(con)
    msg = {"chat": {"id": CLUB}, "from": {"id": 11, "first_name": "Ben"}}
    bot_groups._seen(con, {**msg, "new_chat_members": [{"id": 11}]})  # joining isn't writing
    assert not bday.due(con)
    bot_groups._seen(con, {**msg, "text": "hi"})
    assert bday.due(con) == [(CLUB, [11])]


def test_the_new_years_week_and_february_29():
    day = lambda d: core.day_of(core.at(d, "12:00"))  # noqa: E731
    assert bday.monday(day("2026-12-28")) and [bday.md_of(d)[0] for d in bday._days(True, day("2026-12-28"))][3:5] == ["12-31", "01-01"]
    assert bday.md_of(day("2027-02-28")) == ["02-28", "02-29"] and bday.md_of(day("2028-02-28")) == ["02-28"] and bday.md_of(day("2028-02-29")) == ["02-29"]
    assert bday._days(True, day("2026-12-29")) == []


def test_no_second_birthday_in_a_year(env, con, clock, tg):
    c, cfg = env
    ann, = road(c, con)
    rounds(cfg, con)
    assert len(tg.greetings) == 1 and c.get("/api/bday", headers=tma(10)).json()["later"] is False
    r = c.put("/api/bday", headers=tma(10), json={"date": "12-12", "consent": True})
    assert r.status_code == 200 and r.json()["later"] is True  # said, not silently skipped
    clock[0] = core.at("2026-12-12", "11:05")
    rounds(cfg, con)
    assert c.delete("/api/bday", headers=tma(10)).status_code == 204
    c.put("/api/bday", headers=tma(10), json={"date": "12-25", "consent": True})
    con.execute("INSERT INTO bday_yes (user_id, chat_id, big, at) VALUES (?, ?, 0, 1)", (ann, CLUB))
    clock[0] = core.at("2026-12-25", "11:05")
    rounds(cfg, con)
    assert len(tg.greetings) == 1 and c.get("/api/bday", headers=tma(10)).json()["later"] is True


def test_a_new_date_counts_at_once(env, con, clock, tg):
    c, cfg = env
    ann, = road(c, con)
    c.put("/api/bday", headers=tma(10), json={"date": "12-08", "consent": True})
    for day in ("2026-12-02", "2026-12-08"):  # the old day is gone, the new one comes
        clock[0] = core.at(day, "11:05")
        rounds(cfg, con)
        assert len(tg.greetings) == (day == "2026-12-08")
    ben = login(c, 11, "ben")["id"]
    bday.open_today(con)  # the day's cards are already made
    assert c.put("/api/bday", headers=tma(11), json={"date": "12-08", "consent": True}).status_code == 200
    assert con.execute("SELECT COUNT(*) FROM bday_cards WHERE user_id = ?", (ben,)).fetchone()[0] == 1


def test_a_name_taken_back_leaves_the_message(env, con, clock, tg):
    c, cfg = env
    road(c, con, people=((10, "ann"), (11, "ben")))
    rounds(cfg, con)
    bday.switch(con, False)  # kept with the switch off too
    c.delete("/api/bday", headers=tma(10))
    rounds(cfg, con, 2)
    (method, edit), = tg.sent[1:]
    assert method == "editMessageText" and "Ann" not in edit["text"] and "Ben T" in edit["text"]
    con.execute("UPDATE bday_posts SET redo = 1")
    assert bday.redo(con)[0]["names"] == ["Ben T"]
    con.execute("UPDATE students SET manual = 1 WHERE user_id = 2")
    assert bday.redo(con)[0]["names"] == []  # no confirmed name, no words of their own in its place
    con.execute("UPDATE students SET manual = 0 WHERE user_id = 2")
    con.execute("UPDATE bday_posts SET redo = 0")
    delete_now(c, cfg, tma(11))  # a deleted account's name goes the same way
    rounds(cfg, con, 2)
    assert [m for m, _ in tg.sent] == ["sendMessage", "editMessageText", "deleteMessage"]
    for t in ("bday", "bday_yes", "bday_cards", "bday_named"):
        assert not con.execute(f"SELECT 1 FROM {t}").fetchone(), t


def test_the_card_its_signatures_and_the_evening(env, con, clock, tg):
    c, cfg = env
    ann, ben, cat, dan = road(c, con, people=((10, "ann"),)) + [login(c, t, n)["id"] for t, n in ((11, "ben"), (12, "cat"), (13, "dan"))]
    con.execute("UPDATE users SET can_dm = 1, lang = 'en'")
    rounds(cfg, con)
    url = tg.greetings[0]["reply_markup"]["inline_keyboard"][0][0]["url"]
    key = url.split("startapp=bd_")[1]
    card, = c.get(f"/api/bday/cards/{key}", headers=tma(11)).json()
    assert (card["name"], card["wish"], card["me"]) == ("Ann T", None, False) and not {"signs", "count", "n"} & set(card)
    sign = lambda t, **b: c.post("/api/bday/sign", headers=tma(t), json={"card": card["id"], "key": key, **b})  # noqa: E731
    for bad in (0, 6, "1", True, "my own words"):
        assert sign(11, wish=bad).status_code == 400
    assert sign(11, wish=2).json() == {"wish": 2, "offer": True} and sign(10, wish=1).status_code == 404  # not my own
    assert sign(12, wish=3).status_code == 200 and sign(12, wish=None).status_code == 200
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (ann, dan))
    assert c.get(f"/api/bday/cards/{key}", headers=tma(13)).status_code == 404 and sign(13, wish=1).status_code == 404
    assert c.post("/api/bday/sign", headers=tma(12), json={"card": card["id"], "wish": 1}).status_code == 404  # no key, no friend
    assert [(s["name"], s["wish"]) for s in c.get("/api/bday", headers=tma(10)).json()["card"]["signs"]] == [("Ben T", 2)]
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'bday_card'").fetchone()
    clock[0] = core.at(DAY, "20:05")
    rounds(cfg, con, 3)
    row, = con.execute("SELECT * FROM bot_outbox WHERE kind = 'bday_card'").fetchall()
    assert row["user_id"] == ann

    async def deliver():
        async with httpx.AsyncClient() as http:
            await outbox._batch(cfg, http, con, outbox._due(con))
    con.execute("DELETE FROM bot_outbox WHERE kind != 'bday_card'")
    asyncio.run(deliver())
    asyncio.run(deliver())
    notice, = tg.greetings[1:]
    assert notice["chat_id"] == 10 and notice["text"] == texts.bot_message("en", "bday_card")[0] and not re.search(r"\d", notice["text"])
    clock[0] = core.at("2026-12-06", "12:00")
    assert sign(11, wish=1).status_code == 404  # three days after, the card is closed


def test_the_evening_says_nothing_of_an_unsigned_card_and_rechecks(env, con, clock, tg):
    c, cfg = env
    ann, ben = road(c, con)[0], login(c, 11, "ben")["id"]
    bday.open_today(con)
    clock[0] = core.at(DAY, "20:05")
    rounds(cfg, con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'bday_card'").fetchone()
    con.execute("INSERT INTO bday_signs SELECT id, ?, 1, 0 FROM bday_cards", (ben,))
    rounds(cfg, con)
    m = core.one(con, "SELECT o.*, u.lang, u.tg_id FROM bot_outbox o JOIN users u ON u.id = o.user_id WHERE kind = 'bday_card'")
    assert bday.render(con, m)
    con.execute("DELETE FROM bday_signs")
    assert bday.render(con, m) is None
    con.execute("INSERT INTO bday_signs SELECT id, ?, 1, 0 FROM bday_cards", (ben,))
    clock[0] = core.at("2026-12-03", "09:00")
    assert bday.render(con, m) is None  # not the day after


def test_friends_see_the_card_only_with_their_own_yes(env, con, clock, tg):
    c, cfg = env
    ann, ben = road(c, con)[0], login(c, 11, "ben")["id"]
    _befriend(con, ann, ben)
    bday.open_today(con)
    see = lambda: c.get(f"/api/users/{ann}", headers=tma(11)).json().get("bday")  # noqa: E731
    assert see() is None
    assert c.put("/api/bday/friends", headers=tma(10), json={"on": True}).json()["friends"] is True
    card = see()
    assert card["name"] == "Ann T" and c.post("/api/bday/sign", headers=tma(11), json={"card": card["id"], "wish": 4}).status_code == 200
    login(c, 12, "cat")
    assert "bday" not in c.get(f"/api/users/{ann}", headers=tma(12)).json()
    clock[0] = core.at("2026-12-03", "12:00")
    assert see() is None


def test_no_age_and_no_year_anywhere(env, con, clock, tg):
    c, cfg = env
    ann, ben = road(c, con)[0], login(c, 11, "ben")["id"]
    con.execute("UPDATE users SET birth_date = '2004-12-02' WHERE id = ?", (ann,))
    assert not [r[1] for t in ("bday", "bday_cards", "bday_posts") for r in con.execute(f"PRAGMA table_info({t})") if re.search("year|age$|birth", r[1])]
    for bad in ("2004-12-02", "12-32", "02-30", "00-10", "13-01", "1-2", "", None, 1202):
        assert c.put("/api/bday", headers=tma(10), json={"date": bad, "consent": True}).status_code == 400
    assert c.put("/api/bday", headers=tma(11), json={"date": "02-29"}).status_code == 400  # no consent, no date
    assert c.put("/api/bday", headers=tma(11), json={"date": "02-29", "consent": True}).json()["date"] == "02-29"
    assert c.get("/api/bday/telegram", headers=tma(11)).json() == {"date": "03-05"}  # its year is dropped, nothing is kept
    rounds(cfg, con)
    key = tg.greetings[0]["reply_markup"]["inline_keyboard"][0][0]["url"].split("bd_")[1]
    said = [tg.greetings[0]["text"], c.get(f"/api/bday/cards/{key}", headers=tma(11)).text, c.get("/api/bday", headers=tma(10)).text]
    assert not any("2004" in s or "birth_date" in s or "birthDate" in s for s in said)
    for lang in ("ru", "kk", "en"):
        for kind in ("day", "week", "gone"):
            for names in ([], ["Ann T", "Ben T"]):
                assert not re.search(r"\d", texts.bday_chat(lang, kind, names)[0])


def test_the_greeting_is_a_fixed_template_with_kbtu_names(env, con, clock, tg):
    c, cfg = env
    ann, = road(c, con)
    con.execute("UPDATE users SET nick = 'my own <words>', bio = 'words', tg_first_name = 'Words' WHERE id = ?", (ann,))
    con.execute("UPDATE students SET first_name = 'A<b>' WHERE user_id = ?", (ann,))
    rounds(cfg, con)
    message, = tg.greetings
    assert message["text"] == texts.bday_chat("en", "day", ["A&lt;b&gt; T"])[0] and "words" not in message["text"].lower()
    (button,), = message["reply_markup"]["inline_keyboard"]
    assert button["text"] == "Sign the card" and "tg://user" not in json.dumps(message)


def test_one_name_or_several_read_as_a_sentence():
    said = lambda kind, *names: re.sub("</?b>", "", texts.bday_chat("en", kind, list(names))[0])  # noqa: E731
    assert said("day", "Ann T") == "\U0001f382 It\u2019s Ann T\u2019s day! The card needs your name on it"
    assert said("day", "Ann T", "Ben T") == "\U0001f382 It\u2019s Ann T and Ben T\u2019s day! Their cards need your name"
    assert "Ann T, Ben T and Cat T\u2019s day" in said("day", "Ann T", "Ben T", "Cat T")
    assert said("week", "Ann T").endswith("this week: Ann T") and said("week", "Ann T", "Ben T").endswith("this week: Ann T, Ben T")
    assert texts.bday_chat("ru", "day", ["Dana B"]) == (  # the owner's own words
        "\U0001f382 \u0421\u0435\u0433\u043e\u0434\u043d\u044f \u0434\u0435\u043d\u044c <b>Dana B</b>! \u0421 \u0442\u0435\u0431\u044f \u043f\u043e\u0434\u043f\u0438\u0441\u044c \u043d\u0430 \u043e\u0442\u043a\u0440\u044b\u0442\u043a\u0435",
        "\u041f\u043e\u0434\u043f\u0438\u0441\u0430\u0442\u044c \u043e\u0442\u043a\u0440\u044b\u0442\u043a\u0443")


def test_a_final_no_and_the_offer(env, con, clock):
    c, _ = env
    login(c, 10, "ann")
    bday.switch(con, True)
    offer = lambda: c.get("/api/me", headers=tma(10)).json()["bday"]  # noqa: E731
    assert offer() == {"offer": True, "today": False}
    assert c.post("/api/bday/no", headers=tma(10)).status_code == 204
    assert offer()["offer"] is False
    c.put("/api/bday", headers=tma(10), json={"date": "12-20", "consent": True})  # their own way back
    c.delete("/api/bday", headers=tma(10))
    assert offer()["offer"] is True


def test_known_minors_are_offered_no_chat(env, con, clock, tg):
    c, cfg = env
    ann, = road(c, con)
    con.execute("UPDATE users SET birth_date = '2012-12-02' WHERE id = ?", (ann,))
    assert c.get("/api/bday", headers=tma(10)).json()["chats"] == []
    assert c.put(f"/api/bday/chats/{CLUB}", headers=tma(10), json={"on": True, "big": False}).status_code == 403
    rounds(cfg, con)
    assert not tg.greetings


def test_one_small_and_one_big_chat_at_most_and_only_mine(env, con, clock, tg):
    c, _ = env
    ann, = road(c, con)
    con.execute("INSERT INTO bday_chats (chat_id, title, lang, on_at, big) VALUES (?, 'Friends', 'en', 1, 0)", (FREE,))
    assert [x["id"] for x in c.get("/api/bday", headers=tma(10)).json()["chats"]] == [CLUB]  # the bot has not seen me in the other
    tg.inside = set()
    assert c.put(f"/api/bday/chats/{FREE}", headers=tma(10), json={"on": True, "big": False}).json()["message"] == "notin"
    tg.inside = {10}
    assert c.put(f"/api/bday/chats/{FREE}", headers=tma(10), json={"on": True, "big": False}).status_code == 200
    assert [r[0] for r in con.execute("SELECT chat_id FROM bday_yes")] == [FREE]


def test_who_switches_a_chat_on(env, con, clock, tg):
    c, cfg = env
    ann, ben = road(c, con)[0], login(c, 11, "ben")["id"]
    con.execute("DELETE FROM bday_chats")
    cid = con.execute("SELECT id FROM chats").fetchone()[0]
    club = lambda t, on: c.put(f"/api/orgs/1/chats/{cid}/bday", headers=tma(t), json={"on": on})  # noqa: E731
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'head', 0)", (ben,))
    assert club(11, True).status_code == 403 and club(10, True).json() == [cid]
    assert club(11, False).status_code == 403 and club(10, False).json() == []
    free = lambda t, on, chat=FREE: c.put(f"/api/bday/run/{chat}", headers=tma(t), json={"on": on})  # noqa: E731
    con.execute("INSERT INTO chat_seen_free (chat_id, tg_id, seen_at) VALUES (?, 11, 1)", (FREE,))
    assert free(11, True).status_code == 403 and c.get("/api/bday/run", headers=tma(11)).json() == []
    tg.admins = {123, 11}
    assert free(11, True, CLUB).json()["message"] == "taken"  # a club's chat is the club's
    assert free(11, True).json() == {"on": True}
    assert c.get("/api/bday/run", headers=tma(11)).json() == [{"id": FREE, "title": "Friends", "on": True}]
    tg.admins = {123}
    assert free(10, False).status_code == 403 and free(11, False).json() == {"on": False}  # who switched it on may always pause it
    tg.admins = {11}
    assert free(11, True).json()["message"] == "rights"  # our bot is no admin there
    con.execute("UPDATE bday_chats SET on_at = 1")
    logic.bot_left(con, FREE)
    assert not con.execute("SELECT 1 FROM bday_chats WHERE chat_id = ? AND on_at IS NOT NULL", (FREE,)).fetchone()


def test_a_chat_that_changed_hands_is_off(env, con, clock, tg):
    c, cfg = env
    road(c, con)
    con.execute("UPDATE chats SET org_id = NULL")
    rounds(cfg, con)
    con.execute("UPDATE chats SET org_id = 1")  # back with the club: nobody has switched it on
    rounds(cfg, con)
    assert not tg.greetings


def test_a_group_that_became_a_supergroup_is_not_greeted_twice(env, con, clock, tg):
    c, cfg = env
    road(c, con)
    rounds(cfg, con)
    asyncio.run(bot_groups._group(cfg, None, con, {"chat": {"id": CLUB, "type": "group"}, "migrate_to_chat_id": -1007}))
    assert con.execute("SELECT chat_id FROM bday_yes").fetchone()[0] == -1007
    rounds(cfg, con)
    assert len(tg.greetings) == 1


def test_a_year_later_the_card_goes(env, con, clock, tg):
    c, cfg = env
    ann, = road(c, con)
    rounds(cfg, con)
    clock[0] += 366 * 86400
    bday.sweep(con)
    assert not con.execute("SELECT 1 FROM bday_cards").fetchone() and not con.execute("SELECT 1 FROM bday_posts").fetchone()
    assert con.execute("SELECT 1 FROM bday").fetchone()  # the date itself stays until taken back


def test_a_stop_lets_the_greeting_being_sent_finish(env, con, clock, tg, monkeypatch):
    """A bad round doesn't end the loop; a stop during a send ends it after the message's number is kept."""
    c, cfg = env
    road(c, con)
    monkeypatch.setattr(bot, "_stop", None)
    step, n = bday_send.step, []

    async def bad(*a):
        n.append(1)
        if len(n) == 1:
            raise RuntimeError("a bad round")
        await step(*a)
    monkeypatch.setattr(bday_send, "step", bad)

    async def go():
        stop = asyncio.Event()

        def stopped():
            monkeypatch.setattr(bot, "_stop", stop)
            stop.set()
            return tg.ok({"message_id": 71, "date": 0})
        tg.lose = [stopped]
        async with httpx.AsyncClient() as http:
            await bday_send.run(cfg, http)
    asyncio.run(go())
    assert len(tg.greetings) == 1 and con.execute("SELECT message_id FROM bday_posts").fetchone()[0] == 71
    assert "tg.create_task(bday_send.run(cfg, http))]" in Path(bot.__file__).read_text()  # among those _wind_down waits for
