"""Important news (logic/newsfeed.py IMPORTANT): a club's Head marks a post important till a last day; its followers get one
notice with a Read button and one reminder the day before, each checked again as it leaves."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from kbtu import bot_dm, logic, outbox, outbox_chores, push, texts
from helpers import env, login, push_only, set_clock, tma  # noqa: F401  (env: the fixture)

H, DAY = 3600, 86400
QUIET = outbox.QUIET  # conftest turns the quiet hours off for the other tests
HEAD, VICE, MEM, FAN, FAN2, OUT = 61, 62, 63, 64, 65, 66


@pytest.fixture
def w(env, con, monkeypatch):
    """Club 1 with a Head, a Vice and a member; two followers outside it; its Head and the member follow it too. It is noon."""
    c, cfg = env
    w = SimpleNamespace(c=c, con=con, t=logic.core.day_start(int(time.time())) + 12 * H, sent=[], edits=[])
    w.noon = w.t
    set_clock(monkeypatch, lambda: w.t)
    monkeypatch.setattr(outbox, "now", lambda: w.t)
    monkeypatch.setattr(outbox, "GAP", 0)
    monkeypatch.setattr(outbox, "QUIET", QUIET)
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    monkeypatch.setattr(logic.newsfeed, "IMPORTANT", True)
    w.id = {tg: login(c, tg, name)["id"] for tg, name in ((HEAD, "head"), (VICE, "vice"), (MEM, "mem"), (FAN, "fan"), (FAN2, "fantwo"), (OUT, "out"))}
    con.execute("UPDATE users SET can_dm = 1, lang = 'en'")
    con.execute("DELETE FROM bot_outbox")  # a new account's own messages
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, ?, 0)",
                    [(w.id[HEAD], "head"), (w.id[VICE], "vice"), (w.id[MEM], "member")])
    con.executemany("INSERT INTO subscriptions (user_id, org_id, created_at) VALUES (?, 1, 0)", [(w.id[x],) for x in (HEAD, MEM, FAN, FAN2)])

    def telegram(request):
        body = json.loads(request.content)
        if request.url.path.endswith("/sendMessage"):
            w.sent.append(body)
        elif "editMessage" in request.url.path:
            w.edits.append(body)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(w.sent), "chat": {"id": body.get("chat_id"), "type": "private"}}})

    async def over(fn):
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await fn(http)

    def go(at=None):
        """The postman's round at this moment: who heard, sorted."""
        w.t = at or w.t
        w.sent.clear()
        asyncio.run(over(lambda http: outbox.send_due(cfg, http)))
        return sorted(m["chat_id"] for m in w.sent)

    def tap(card, data, who):
        asyncio.run(over(lambda http: bot_dm._tapped(cfg, http, con, {
            "id": "tap", "from": {"id": who}, "data": data,
            "message": {**card, "message_id": 5, "chat": {"id": card["chat_id"], "type": "private"}}})))

    w.go, w.tap = go, tap
    w.post = lambda who=HEAD, days=5, code=200, **more: _json(c.post("/api/orgs/1/posts", headers=tma(who), json={
        "title": "Mobility grant", "tag": "important", "importantUntil": w.t + days * DAY, **more}), code)
    w.edit = lambda pid, code=200, who=HEAD, **body: _json(c.patch(f"/api/posts/{pid}", headers=tma(who), json=body), code)
    return w


def _json(r, code):
    assert r.status_code == code, r.text
    return r.json()


def _day_before(w, days=5):
    return w.noon + (days - 1) * DAY


def test_switch_off_is_as_before(w, monkeypatch):
    """Off (the default): no last day, a Head can't, the members hear a Vice's; a notice already queued stays unsaid."""
    w.post()
    monkeypatch.setattr(logic.newsfeed, "IMPORTANT", False)
    assert w.go() == []
    w.post(code=403, importantUntil=None)
    w.post(VICE, code=400)
    p = w.post(VICE, importantUntil=None)
    assert "importantUntil" not in p
    assert w.go() == [HEAD, MEM]
    assert w.con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'important_news' AND ref = ?", (f"post:{p['id']}",)).fetchone()[0] == 0


def test_off_by_default_and_named_in_me(w):
    assert "importantNews" in w.c.get("/api/me", headers=tma(FAN)).json()["off"]


def test_who_may_and_the_day(w):
    w.post(MEM, code=403)
    w.post(FAN, code=403)
    for bad in (None, "soon", True, w.t - DAY, w.t + 181 * DAY):
        w.post(code=400, importantUntil=bad)
    w.post(code=400, tag="news")  # a day without the mark
    p = w.post(days=0)            # today is a day too
    assert p["importantUntil"] == logic.core.day_start(w.t) + DAY - 1


def test_followers_hear_once(w):
    p = w.post()
    assert w.go() == [MEM, FAN, FAN2]   # not the author, not who follows nothing
    m = next(m for m in w.sent if m["chat_id"] == FAN)
    assert "IT Club" in m["text"] and "Mobility grant" in m["text"] and texts.when(p["importantUntil"], "en").split(",")[0] in m["text"]
    (opens, read), (off,) = m["reply_markup"]["inline_keyboard"]
    assert opens["url"].endswith(f"startapp=np_1_{p['id']}") and read["callback_data"] == f"ir:{p['id']}"
    assert off["callback_data"].startswith("nf:off:nNewEvents:")
    assert w.go(w.t + H) == [] == w.go(w.t + DAY)


def test_vice_tells_members_and_followers_each_once(w):
    """The members' own line stays for a Vice's post; a member who follows the club gets the followers' one alone."""
    w.post(VICE)
    assert w.go() == [HEAD, MEM, FAN, FAN2]
    w.con.execute("DELETE FROM subscriptions WHERE user_id = ?", (w.id[MEM],))
    w.t += 8 * DAY
    w.post(VICE)
    assert w.go() == [HEAD, MEM, FAN, FAN2]
    assert "Last day" not in next(m for m in w.sent if m["chat_id"] == MEM)["text"]


def test_read_button(w):
    """Read works in the chat: no reminder after it, its button goes and the rest stays. Another person's tap counts for nobody."""
    p = w.post()
    w.go()
    card = next(m for m in w.sent if m["chat_id"] == FAN)
    readers = lambda: {r[0] for r in w.con.execute("SELECT user_id FROM post_reads WHERE post_id = ?", (p["id"],))}  # noqa: E731
    w.tap(card, f"ir:{p['id']}", OUT)      # never sent to them
    w.tap(card, "ir:999", FAN)
    assert readers() == {w.id[HEAD]} and w.edits == []
    w.tap(card, f"ir:{p['id']}", FAN)
    assert readers() == {w.id[HEAD], w.id[FAN]}
    kept = w.edits[-1]["reply_markup"]["inline_keyboard"]
    assert [len(r) for r in kept] == [1, 1] and "url" in kept[0][0] and kept[1][0]["callback_data"].startswith("nf:off:")
    w.tap(card, f"ir:{p['id']}", FAN)      # twice is once
    assert w.go(_day_before(w)) == [MEM, FAN2]


def test_opened_post_hears_no_more(w):
    p = w.post()
    assert w.c.post("/api/posts/read", headers=tma(FAN2), json={"ids": [p["id"]]}).status_code == 204  # before the notice left
    assert w.go() == [MEM, FAN]
    w.c.post("/api/posts/read", headers=tma(FAN), json={"ids": [p["id"]]})
    assert w.go(_day_before(w)) == [MEM]


def test_one_reminder_the_day_before(w):
    w.post()
    w.go()
    assert w.go(_day_before(w) - 1) == []
    assert w.go(_day_before(w)) == [MEM, FAN, FAN2]
    assert "Tomorrow" in w.sent[0]["text"]
    assert w.go(w.t + H) == [] == w.go(w.t + DAY) == w.go(w.t + 5 * DAY)


@pytest.mark.parametrize("days", [0, 1])
def test_no_reminder_right_after_the_notice(w, days):
    w.post(days=days)
    assert len(w.go()) == 3
    assert w.go(w.t + H) == [] == w.go(w.noon + 20 * H) == w.go(w.noon + DAY)


def test_reminder_late_is_dropped(w):
    """The bot was down on the day before: a "tomorrow" said on the last day would be wrong."""
    w.post()
    w.go()
    assert w.go(_day_before(w) + DAY) == []


def test_never_at_night(w):
    w.t = w.noon + 11 * H + 1800  # 23:30
    w.post()
    assert w.go() == []
    assert w.go(w.noon + 20 * H) == []                  # 08:00
    assert w.go(w.noon + 21 * H) == [MEM, FAN, FAN2]    # 09:00
    # the postman back at 23:30 on the day before: the night takes the reminder past its day
    assert w.go(_day_before(w, 5) + 11 * H + 1800) == []
    assert w.go(_day_before(w, 5) + 21 * H) == []


def test_waits_an_hour_after_a_broadcast(w):
    w.post()
    w.con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, 'app_broadcast', 'b1', ?, ?)", (w.id[FAN], w.t, w.t))
    assert w.go() == [MEM, FAN2]
    assert w.go(w.t + H) == [FAN]


def test_settings_switch(w):
    w.post()
    assert w.c.patch("/api/me", headers=tma(FAN), json={"nNewEvents": False}).status_code == 200
    assert w.go() == [MEM, FAN2]
    w.c.patch("/api/me", headers=tma(FAN2), json={"nNewEvents": False})
    assert w.go(_day_before(w)) == [MEM]


@pytest.mark.parametrize("how", ["deleted", "unmarked", "unfollowed", "club_hidden"])
def test_what_stops_the_reminder(w, how):
    p = w.post()
    w.go()
    if how == "deleted":
        assert w.c.delete(f"/api/posts/{p['id']}", headers=tma(HEAD)).status_code == 204
    elif how == "unmarked":
        assert w.edit(p["id"], tag="news")["importantUntil"] is None
    elif how == "unfollowed":
        w.con.execute("DELETE FROM subscriptions WHERE user_id = ?", (w.id[FAN],))
    else:
        w.con.execute("UPDATE orgs SET status = 'hidden' WHERE id = 1")
    assert w.go(_day_before(w)) == ([MEM, FAN2] if how == "unfollowed" else [])


def test_moved_day_moves_the_reminder(w):
    p = w.post()
    w.go()
    w.edit(p["id"], importantUntil=w.noon + 10 * DAY)
    assert w.go(_day_before(w)) == []                              # the old day before
    assert w.go(_day_before(w, 10)) == [MEM, FAN, FAN2]
    w.edit(p["id"], importantUntil=w.noon + 20 * DAY)              # moved once more: a reminder already said isn't said twice
    assert w.go(_day_before(w, 20)) == []


def test_day_moved_after_a_dropped_reminder(w):
    """Marked for tomorrow (no reminder then), and the day moves on: the reminder comes before the new one."""
    p = w.post(days=1)
    w.go()
    w.edit(p["id"], importantUntil=w.noon + 6 * DAY)
    assert w.go(_day_before(w, 6)) == [MEM, FAN, FAN2]


def test_marked_by_an_edit(w):
    p = w.post(tag="news", importantUntil=None)
    assert w.go() == []
    w.edit(p["id"], 400, tag="important")                          # the day is needed here too
    w.edit(p["id"], 400, importantUntil=w.t + DAY)                 # and the mark with the day
    w.edit(p["id"], 403, MEM, tag="important", importantUntil=w.t + 5 * DAY)
    w.edit(p["id"], tag="important", importantUntil=w.t + 5 * DAY)
    assert w.go() == [MEM, FAN, FAN2]
    w.edit(p["id"], tag="news")
    w.edit(p["id"], tag="important", importantUntil=w.t + 5 * DAY)  # off and on again: the same post, no second notice
    assert w.go() == []
    assert w.edit(p["id"], title="Mobility grant 2027")["importantUntil"]


def test_one_a_week(w):
    """One a club in 7 days, whoever writes it, deleting the first or marking by an edit included; the refusal says why."""
    p = w.post()
    w.c.delete(f"/api/posts/{p['id']}", headers=tma(HEAD))
    assert w.post(code=429)["message"] == "important_week"
    w.post(VICE, code=429)
    q = w.post(tag="news", importantUntil=None)
    w.edit(q["id"], 429, tag="important", importantUntil=w.t + 5 * DAY)
    assert w.con.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 2  # nothing half-made
    w.t += 7 * DAY + 1
    w.post()


def test_push_opens_the_post(w, monkeypatch):
    """The app gets the way in alone: the post, whose opening counts as the Read button."""
    got = []

    async def deliver(cfg, con, uid, text, start, *_):
        got.append((uid, start))
        return "ok"
    monkeypatch.setattr(push, "on", lambda cfg: True)
    monkeypatch.setattr(push, "deliver", deliver)
    push_only(w.con, w.id[FAN], w.t)
    p = w.post()
    assert w.go() == [MEM, FAN2]
    assert got == [(w.id[FAN], f"np_1_{p['id']}")]
