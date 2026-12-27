"""Forum audit regressions: privacy, erasure, stale decisions and atomic limits. CI only."""
from __future__ import annotations

import asyncio
import dataclasses
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import ai, app as server, db, logic, outbox, tgc
from kbtu.logic import fchannel
from helpers import _club_event, env, login, set_clock, tma  # noqa: F401
from test_fchan_replies import Tg, gate, note, sent_reply, world
from test_fchannel import G
from test_tgcomments import setup, student, tick


F, T = logic.fchannel, logic.tgcomments


def test_named_visits_are_owner_only(env, con):
    c, cfg = env
    owner, admin, author = [login(c, i, name)["id"] for i, name in ((1, "owner"), (2, "admin"), (3, "author"))]
    con.execute("UPDATE users SET role = 'admin' WHERE id IN (?, ?)", (owner, admin))
    con.execute("UPDATE users SET is_founder = 1 WHERE id = ?", (owner,))
    day = logic.day_of(logic.now())
    public = c.get(f"/api/admin/stats/{day}", headers=tma(2)).json()
    private = c.get(f"/api/admin/stats/{day}", headers=tma(1)).json()
    assert public["people"] is None and public["active"] == private["active"]
    assert author in {p["id"] for p in private["people"]}
    con.close()


@pytest.mark.parametrize("purge", ["sweep", "hidden", "account", "inflight"])
def test_reply_cleanup_survives_parent_erasure(env, monkeypatch, purge):
    w = world(env, monkeypatch)
    now = logic.now()
    set_clock(monkeypatch, lambda: now)
    if purge == "inflight":
        rid, _ = F.reply_reserve(w.con, logic.Viewer(w.ann["id"], "user", True), w.pid, {"body": "An answer on its way"})
        assert F.reply_sending(w.con, rid)
        mid = 999
    else:
        rid, mid = sent_reply(w, None)
    w.con.execute("UPDATE fchan_posts SET created_at = ? WHERE id = ?", (now - 31 * 86400, w.pid))
    if purge in ("hidden", "account"):
        F.mod_decide(w.con, logic.Viewer(w.bob["id"], "moderator", True), w.pid, False)
        w.con.execute("UPDATE audit_log SET at = at - 31 * 86400")  # its thirty days run from the take-down
    else:
        F.delete(w.con, logic.Viewer(w.ann["id"], "user", True), w.pid)
    if purge == "account":  # a taken-down anonymous post outlives its author's account, to its own 30 days
        logic.account.delete_me(w.con, logic.Viewer(w.ann["id"], "user", True))
        ghost = int(w.con.execute("SELECT value FROM meta WHERE key = 'anon_ghost'").fetchone()[0])
        assert w.con.execute("SELECT user_id FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()[0] == ghost
    F.sweep(w.con)
    assert not w.con.execute("SELECT 1 FROM fchan_replies WHERE id = ?", (rid,)).fetchone()
    if purge == "inflight":
        F.reply_sent(w.con, rid, mid)
    w.tg.calls.clear()
    w.tg.say["deleteMessage"] = (400, "Bad Request: message can't be deleted")
    w.tg.say["editMessageText"] = (500, "try later")

    async def cleanup():
        async with httpx.AsyncClient(transport=httpx.MockTransport(w.tg)) as http:
            await tgc._replies(w.cfg, http, w.con)

    asyncio.run(cleanup())
    assert {"chat_id": G, "message_id": mid} in w.tg.of("deleteMessage")
    assert w.tg.of("editMessageText")[-1]["message_id"] == mid
    set_clock(monkeypatch, lambda: now + 601)
    assert any(r[1] == mid for r in F.reply_drops(w.con))  # a failed edit remains retryable
    del w.tg.say["editMessageText"]
    asyncio.run(cleanup())
    assert not F.reply_drops(w.con)
    w.con.close()


def test_parent_deletion_erases_hidden_reply_text(env, monkeypatch):
    w = world(env, monkeypatch)
    rid, mid = sent_reply(w, None)
    mod = logic.Viewer(w.bob["id"], "moderator", True)
    F.reply_mod_decide(w.con, mod, rid, False)
    w.con.execute("UPDATE fchan_replies SET ai_reason = 'Old private explanation' WHERE id = ?", (rid,))
    F.delete(w.con, logic.Viewer(w.ann["id"], "user", True), w.pid)
    assert tuple(w.con.execute("SELECT body, ai_reason, status FROM fchan_replies WHERE id = ?", (rid,)).fetchone()) == ("", None, "gone")
    assert w.c.get(f"/api/forum-posts/{w.pid}/replies", headers=tma(1)).status_code == 404
    assert not any(F.mod_queue(w.con, mod)["replies"].values())
    assert any(r[1] == mid for r in F.reply_drops(w.con))
    w.con.close()


def test_closed_reporter_cannot_report_anonymous_reply(env, monkeypatch):
    w = world(env, monkeypatch)
    rid, mid = sent_reply(w, None)
    w.con.execute("INSERT INTO tgc_closed (user_id, at) VALUES (?, ?)", (w.bob["id"], logic.now()))
    gate(w.cfg, w.tg, w.con, note(80, 2, to=mid, bot=True, text="/report"))
    assert not w.con.execute("SELECT 1 FROM fchan_reply_reports WHERE reply_id = ?", (rid,)).fetchone()
    assert w.con.execute("SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'tgc_closed'", (w.bob["id"],)).fetchone()
    w.con.close()


@pytest.mark.parametrize("kind", ["report", "comment"])
def test_concurrent_writes_share_last_quota_slot(env, con, monkeypatch, kind):
    c, cfg = env
    uid, a, b = [login(c, i, name)["id"] for i, name in ((1, "reporter"), (2, "ann"), (3, "bob"))]
    v = logic.Viewer(uid, "user", True)
    if kind == "report":
        limit, table = logic.moderation.REPORTS_A_DAY, "reports"
        con.executemany("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) VALUES (?, 'user', ?, 'spam', ?)",
                        [(uid, i + 1000, logic.now()) for i in range(limit - 1)])
    else:
        limit, table = logic.moderation.COMMENTS_A_MINUTE, "comments"
        _club_event(con, a)
        con.executemany("INSERT INTO comments (event_id, user_id, body, created_at) VALUES (1, ?, 'Earlier comment', ?)",
                        [(uid, logic.now()) for _ in range(limit - 1)])
    barrier = Barrier(2)
    probe = Lock()
    one = logic.moderation.one

    def counted(conn, sql, *args):
        row = one(conn, sql, *args)
        if sql.startswith(f"SELECT COUNT(*) FROM {table} WHERE"):
            # A separate connection can acquire the write lock only if the quota read was unprotected.
            with probe:
                unlocked = db.maybe(con, lambda: True, ms=0)
            if unlocked:
                barrier.wait(timeout=2)  # unprotected readers both see the last free slot
        return row

    monkeypatch.setattr(logic.moderation, "one", counted)

    def write(target):
        other = db.connect(cfg.db_path)
        try:
            if kind == "report":
                logic.moderation.report(other, v, "user", target, "spam")
            else:
                logic.moderation.add_comment(other, v, "event", 1, "Another comment", False)
            return "ok"
        except logic.ApiError as exc:
            return exc.code
        finally:
            other.close()

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(write, (a, b))) == ["ok", "rate_limited"]
    assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == limit
    con.close()


def test_forum_screening_is_reserved_before_ai(env, monkeypatch):
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, forum=True)))
    uid = login(c, 1, "mod")["id"]
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (uid,))
    now = logic.now()
    set_clock(monkeypatch, lambda: now)
    calls = []

    async def screen(*args, **kw):
        calls.append(args[2])
        return False

    monkeypatch.setattr(ai, "screen", screen)
    ask = {"kind": "help", "title": "Study help", "body": "Help with calculus", "days": 1}
    assert c.post("/api/forum/asks", headers=tma(1), json={**ask, "title": "x"}).status_code == 400
    assert not calls
    for _ in range(logic.forum.OPEN_ASKS):
        assert c.post("/api/forum/asks", headers=tma(1), json=ask).status_code == 200
    assert c.post("/api/forum/asks", headers=tma(1), json=ask).status_code == 429
    assert len(calls) == logic.forum.OPEN_ASKS
    # Rejected skill names consume the remaining screening budget without creating catalog rows.
    for _ in range(logic.forum.SCREENS_AN_HOUR - len(calls)):
        assert c.post("/api/forum/skills", headers=tma(1), json={"name": "campus photo walks", "force": True}).status_code == 400
    assert c.post("/api/forum/skills", headers=tma(1), json={"name": "campus photo walks", "force": True}).status_code == 429
    assert len(calls) == logic.forum.SCREENS_AN_HOUR
    con.close()


def test_duplicate_ask_report_does_not_repeat_ai(env, monkeypatch):
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, forum=True)))
    people = [login(c, i, f"person{i}")["id"] for i in range(1, 6)]
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator', created_at = 0")
    ask = logic.create_ask(con, logic.Viewer(people[0], "moderator", True), {"kind": "help", "title": "Study together"}, True)
    calls = []

    async def screen(*args, **kw):
        calls.append(args[2])
        return True

    monkeypatch.setattr(ai, "screen", screen)
    for tg in (2, 3, 4, 4, 5):
        assert c.post("/api/reports", headers=tma(tg), json={"target": "ask", "id": ask["id"], "reason": "spam"}).status_code == 204
    assert len(calls) == 1
    con.close()


def test_comment_ids_and_author_notices_survive_retention(env, monkeypatch):
    c, cfg, con, _ = setup(env, monkeypatch)
    ann, bob, reporter = [student(c, con, i, name) for i, name in ((1, "ann"), (2, "bob"), (3, "reporter"))]
    _, old = T.report(con, 3, G, 50, 1, "Ann's words", None)
    logic.notify(con, ann, "tgc_back", f"tb:{old}")
    logic.notify(con, reporter, "tgc_report_ok", "rr:999")
    con.execute("UPDATE tgc_comments SET created_at = 0")
    now = logic.now()
    set_clock(monkeypatch, lambda: now + 300)
    T.sweep(con)
    _, new = T.report(con, 3, G, 51, 2, "Bob's words", None)
    assert new > old
    with pytest.raises(logic.ApiError, match="not_found"):
        T.resolve(con, logic.Viewer(reporter, "moderator", True), old, "remove")
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE ref = ?", (f"tb:{old}",)).fetchone()
    assert con.execute("SELECT 1 FROM bot_outbox WHERE ref = 'rr:999'").fetchone()
    con.execute("UPDATE tgc_comments SET status = 'restored', dm_id = 77, dm_chat_id = 2 WHERE id = ?", (new,))
    wrong = {"kind": "tgc_back", "ref": f"tb:{new}", "user_id": ann, "tg_id": 1}
    assert tgc.render(con, wrong, "en") is None
    assert tgc.first_dm(con, wrong, 2) is None
    tgc.sent(con, wrong, {"result": {"message_id": 88}})
    assert tuple(con.execute("SELECT dm_id, dm_chat_id FROM tgc_comments WHERE id = ?", (new,)).fetchone()) == (77, 2)
    assert "Bob&#x27;s words" in tgc.render(con, {**wrong, "user_id": bob}, "en")[0]
    con.execute("UPDATE tgc_comments SET body = ? WHERE id = ?", ("x" * 4096, new))  # the longest a comment is kept
    assert len(tgc.render(con, {**wrong, "user_id": bob}, "en")[0]) <= 4096  # still one message Telegram takes
    con.close()


def test_stale_ai_verdict_cannot_remove_edited_comment(env, monkeypatch):
    c, cfg, con, _ = setup(env, monkeypatch)
    for i, name in ((1, "author"), (2, "ann"), (3, "bob")):
        student(c, con, i, name)
    for tg in (2, 3):
        _, cid = T.report(con, tg, G, 50, 1, "Old text", None)

    async def screen(*args, **kw):
        T.edited(con, G, 50, "Corrected text")
        return False, "abuse"

    monkeypatch.setattr(ai, "screen_comment", screen)
    asyncio.run(tgc._judge(cfg, None, cid))
    assert tuple(con.execute("SELECT status, body, ai_hash FROM tgc_comments WHERE id = ?", (cid,)).fetchone()) == ("open", "Corrected text", None)
    assert T.judge(con, cid, True, body="Corrected text") == "queue"
    assert T.looked(con, cid) == (True, None)
    assert not T.to_delete(con)
    con.close()


@pytest.mark.parametrize("reverify", [False, True])
def test_erasure_rejects_stale_post_and_processed_upload(env, con, monkeypatch, reverify):
    c, cfg = env
    uid = login(c, 1, "ann")["id"]
    v = server._viewer_user(con, con.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
    logic.account.delete_me(con, v)
    if reverify:
        set_clock(monkeypatch, lambda: v.student_since + 1)
        login(c, 1, "ann")
    with pytest.raises(logic.ApiError, match="need_student"):
        F.reserve(con, v, {"body": "Words from before erasure", "anon": True})
    with pytest.raises(logic.ApiError, match="need_student"):
        F.photo_room(con, v)
    with pytest.raises(logic.ApiError, match="need_student"):
        F.add_photo(con, v, {"path": "processed-before-erasure", "width": 100, "height": 100, "color": ""})
    assert not con.execute("SELECT 1 FROM fchan_posts WHERE user_id = ?", (uid,)).fetchone()
    assert not con.execute("SELECT 1 FROM fchan_photos WHERE user_id = ?", (uid,)).fetchone()
    con.close()


@pytest.mark.parametrize("error", ["message can't be deleted", "chat not found"])
def test_refused_comment_deletion_is_not_announced_as_removed(env, monkeypatch, error):
    c, cfg, con, _ = setup(env, monkeypatch)
    author, reporter, mod = [student(c, con, i, name) for i, name in ((1, "author"), (2, "reporter"), (3, "mod"))]
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (mod,))
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at) VALUES (1, ?, 'Thread', 1, 'live', 100, 0)", (reporter,))
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:100', '40')")
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, body, at) VALUES (50, 1, ?, 'Comment still in Telegram', 1)", (author,))
    viewer = logic.Viewer(reporter, "user", True)
    assert F.thread(con, viewer, 1, chat=G)[0]["body"] == "Comment still in Telegram"
    _, cid = T.report(con, 2, G, 50, 1, "Comment still in Telegram", None)
    T.resolve(con, logic.Viewer(mod, "moderator", True), cid, "remove", "pdata")
    notice = {"kind": "tgc_confirmed", "ref": f"tc:{cid}", "user_id": author}
    assert tgc.render(con, notice, "en") is None  # no success before the API answer
    tg = Tg()
    tg.say["deleteMessage"] = (400, f"Bad Request: {error}")
    tick(cfg, tg, con)
    assert con.execute("SELECT status FROM tgc_comments WHERE id = ?", (cid,)).fetchone()[0] == "queued"
    assert tgc.render(con, notice, "en") is None
    assert T.take_saved(con, logic.Viewer(author, "user", True)) is None
    queue = T.queue_items(con, logic.Viewer(mod, "moderator", True))
    assert any(r["id"] == cid and not r["removed"] for r in queue)
    alert = con.execute("SELECT * FROM bot_outbox WHERE kind = 'tgc_delete_failed' AND user_id = ?", (mod,)).fetchone()
    assert alert and "manually in Telegram" in tgc.render(con, alert, "en")[0]
    assert F.thread(con, viewer, 1, chat=G) == []
    with pytest.raises(logic.ApiError) as refused:
        F.reply_reserve(con, viewer, 1, {"body": "My answer", "link": "https://t.me/KBTUappForum/100?comment=50"})
    assert refused.value.message == "comment"
    T.resolve(con, logic.Viewer(mod, "moderator", True), cid, "keep")
    assert F.thread(con, viewer, 1, chat=G)[0]["body"] == "Comment still in Telegram"
    con.close()


def test_forum_notifications_do_not_forward_custom_skills(env, con):
    c, cfg = env
    a, b = [logic.Viewer(login(c, i, name)["id"], "user", True) for i, name in ((1, "ann"), (2, "bob"))]
    skill = logic.add_skill(con, a, "campus photo walks")
    for v in (a, b):
        logic.set_my_forum(con, v, {"skills": [skill["id"]], "open": True, "pings": True})
    logic.create_ask(con, a, {"kind": "project", "title": "Photo project", "skills": [skill["id"]]}, True)
    logic.contact(con, a, to=b.id)
    for kind in ("ask_match", "contact_ask"):
        m = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = ?", (kind,)).fetchone())
        for lang in ("ru", "kk", "en"):
            rendered = outbox._render(con, {**m, "lang": lang})
            assert rendered and "campus photo walks" not in rendered[0]
    con.close()


def test_lost_post_goes_again_only_when_asked(env, monkeypatch):
    """2: a post whose send got no answer may be in the channel already, untracked; releasing it puts a second copy
    there that the app can't take down. As replies: refused without again=True, by the logic and the route."""
    c, cfg = env
    ann, bob = login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (bob["id"],))
    pid = con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, why, created_at) VALUES (?, 'hello all', 1, 'held', 'lost', 0)",
                      (ann["id"],)).lastrowid
    mod = logic.Viewer(bob["id"], "moderator", True)
    with pytest.raises(logic.ApiError) as e:
        fchannel.mod_decide(con, mod, pid, True)
    assert (e.value.code, e.value.message) == ("conflict", "lost")
    with pytest.raises(logic.ApiError):
        fchannel.mod_decide(con, mod, pid, True, "yes")  # only a real true
    assert con.execute("SELECT status, why FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[:] == ("held", "lost")
    fchannel.mod_decide(con, mod, pid, True, True)
    assert con.execute("SELECT status, why FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[:] == ("live", None)
    # a lost one may still be removed without asking; a held one that isn't lost goes out as before
    lost = con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, why, created_at) VALUES (?, 'bb', 0, 'held', 'lost', 0)", (ann["id"],)).lastrowid
    fchannel.mod_decide(con, mod, lost, False)
    held = con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, why, created_at) VALUES (?, 'cc', 0, 'held', 'person', 0)", (ann["id"],)).lastrowid
    fchannel.mod_decide(con, mod, held, True)
    assert con.execute("SELECT status FROM fchan_posts WHERE id = ?", (held,)).fetchone()[0] == "live"


# a minus sign, a fullwidth hyphen, a small em dash, a non-breaking hyphen, a plain one; box drawing light and heavy, a two-em dash
@pytest.mark.parametrize("dash", ["\u2212", "\uff0d", "\ufe58", "\u2011", "-", "\u2500", "\u2501", "\u2e3a"])
def test_signature_lookalikes_refused(dash):
    """An anonymous post posing as a named one: a last line "<dash> Dana S" that looks like the bot's signature is
    refused, the dashes NFKC doesn't fold to the bot's em dash among them."""
    with pytest.raises(logic.ApiError):
        logic.fchannel._clean(f"I saw it all\n{dash} Dana S")
