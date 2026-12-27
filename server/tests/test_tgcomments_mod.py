"""The channel comments' moderation (logic/tgcomments.py): take-downs and their undo, an owner's ban, reports and when
/report closes, an author gone while their comment waits, a lost send found by its copy."""
from __future__ import annotations


from kbtu import db, logic
from helpers import _club_event, delete_now, env, login, tma  # noqa: F401  (env: the fixture)
from test_tgcomments import COPY, Telegram, banned, hear, msg, report, setup, student, tick


def test_moderator_restores_own_takedown(env, con):
    """A moderator can't judge a report about his own comment (resolve_report 403), but can undo another moderator's
    take-down of it himself."""
    c, cfg = env
    pres, m1, m2, ali = login(c, 90, "pres"), login(c, 91, "mone"), login(c, 92, "mtwo"), login(c, 93, "ali")
    _club_event(con, pres["id"])
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id IN (91, 92)")
    M1, M2, A = tma(91), tma(92), tma(93)
    cid = c.post("/api/events/1/comments", headers=M1, json={"body": "rude words"}).json()["items"][0]["id"]
    assert c.post("/api/reports", headers=A, json={"target": "comment", "id": cid, "reason": "insult"}).status_code == 204
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=M1, json={"remove": False}).status_code == 403   # control: not his call
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=M2, json={"remove": True}).status_code == 204
    r = c.post(f"/api/admin/taken-down/comment/{cid}/restore", headers=M1)
    assert r.status_code == 403, r.text  # not his own verdict to undo
    assert con.execute("SELECT deleted_at FROM comments WHERE id = ?", (cid,)).fetchone()[0] is not None
    assert c.post(f"/api/admin/taken-down/comment/{cid}/restore", headers=M2).status_code == 204  # another moderator may

def test_moderator_restores_comment_its_author_deleted(env):
    """restore() brings back any deleted comment, not only a moderation take-down: the author's own delete is undone."""
    c, cfg = env
    pres, mod, ali = login(c, 90, "pres"), login(c, 91, "mone"), login(c, 93, "ali")
    con = db.connect(cfg.db_path)
    _club_event(con, pres["id"])
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 91")
    A, M = tma(93), tma(91)
    cid = c.post("/api/events/1/comments", headers=A, json={"body": "my phone is 8701..."}).json()["items"][0]["id"]
    assert c.delete(f"/api/comments/{cid}", headers=A).status_code == 204
    assert c.post(f"/api/admin/taken-down/comment/{cid}/restore", headers=M).status_code == 404  # the author's delete stays
    assert c.get("/api/events/1/comments", headers=A).json()["items"] == []

def test_report_remove_of_a_comment_its_author_deleted_leaves_nothing_to_restore(env):
    """The author deletes a reported comment, a moderator then answers its report with "take down" (a no-op that still
    logs report_remove): its Undo must not bring the author's own delete back."""
    c, cfg = env
    pres, mod, ali, bob = login(c, 90, "pres"), login(c, 91, "mone"), login(c, 93, "ali"), login(c, 94, "bob")
    con = db.connect(cfg.db_path)
    _club_event(con, pres["id"])
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 91")
    A, M = tma(93), tma(91)
    cid = c.post("/api/events/1/comments", headers=A, json={"body": "my phone is 8701..."}).json()["items"][0]["id"]
    assert c.post("/api/reports", headers=tma(94), json={"target": "comment", "id": cid, "reason": "spam"}).status_code == 204
    assert c.delete(f"/api/comments/{cid}", headers=A).status_code == 204
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=M, json={"remove": True}).status_code == 204
    assert c.post(f"/api/admin/taken-down/comment/{cid}/restore", headers=M).status_code == 404  # the author's delete stays
    assert c.get("/api/events/1/comments", headers=A).json()["items"] == []


def test_restore_after_undo_window(env):
    """The undo list stops at 30 days, restore() doesn't."""
    c, cfg = env
    pres, mod, ali, bob = login(c, 90, "pres"), login(c, 91, "mone"), login(c, 93, "ali"), login(c, 94, "bob")
    con = db.connect(cfg.db_path)
    _club_event(con, pres["id"])
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 91")
    cid = c.post("/api/events/1/comments", headers=tma(93), json={"body": "spam spam"}).json()["items"][0]["id"]
    c.post("/api/reports", headers=tma(94), json={"target": "comment", "id": cid, "reason": "spam"})
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=tma(91), json={"remove": True}).status_code == 204
    con.execute("UPDATE audit_log SET at = at - 40 * 86400"); con.execute("UPDATE comments SET deleted_at = deleted_at - 40 * 86400")
    assert c.post(f"/api/admin/taken-down/comment/{cid}/restore", headers=tma(91)).status_code == 404  # past the window


def test_plain_admin_unbans_admin_the_owner_banned(env):
    """The ban sets role='user', so the 'another admin is the owner's' guard is gone: a plain admin lifts the owner's ban
    of an admin; with ADMIN_TG_IDS he is admin again on his next request."""
    import dataclasses
    from kbtu import app as server
    from fastapi.testclient import TestClient
    c, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({95}))))
    owner, plain, x = login(c, 90, "owner"), login(c, 91, "plain"), login(c, 95, "xadmin")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE tg_id = 90")
    con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 91")
    assert c.post("/api/admin/ban", headers=tma(91), json={"userId": x["id"], "on": True, "reason": "abuse"}).status_code == 403  # control
    assert c.post("/api/admin/ban", headers=tma(90), json={"userId": x["id"], "on": True, "reason": "abuse"}).status_code == 200
    assert c.post("/api/admin/ban", headers=tma(91), json={"userId": x["id"], "on": False}).status_code == 403  # the owner's to lift
    assert c.get("/api/admin/staff", headers=tma(95)).status_code == 403  # still banned
    assert [b["adminBan"] for b in c.get("/api/admin/staff", headers=tma(91)).json()["banned"]] == [True]  # so no button is offered
    assert [b["adminBan"] for b in c.get("/api/admin/people?q=xadmin", headers=tma(91)).json()] == [True]
    assert c.post("/api/admin/ban", headers=tma(90), json={"userId": x["id"], "on": False}).status_code == 200
    assert c.get("/api/me", headers=tma(95)).json()["role"] == "admin"
    # ADMIN_TG_IDS makes him admin on each request: a demotion would be undone, so it is refused, never "done"
    r = c.post("/api/admin/staff", headers=tma(90), json={"userId": x["id"], "role": "user"})
    assert r.status_code == 409 and r.json()["message"] == "env_admin"


def test_restore_during_delete(env, monkeypatch):
    c, cfg, con, _ = setup(env, monkeypatch, {"bad words": False})
    author = student(c, con, 20, "ali")
    student(c, con, 21, "bek"); student(c, con, 22, "dan")
    mod = student(c, con, 24, "mod")
    con.execute("UPDATE users SET role = 'moderator', can_dm = 1 WHERE id = ?", (mod,))
    tg = Telegram()
    bad = msg(50, 20, "bad words")
    hear(cfg, tg, COPY, report(60, 21, bad), report(61, 22, bad))
    cid, status = con.execute("SELECT id, status FROM tgc_comments").fetchone()
    assert status == "deleting"

    class Racy(Telegram):
        def __call__(self, request):
            if request.url.path.endswith("/deleteMessage"):  # the moderator's "keep" lands while the call is out
                assert c.post(f"/api/admin/reports/tgc/{cid}", headers=tma(24), json={"remove": False}).status_code == 204
            return super().__call__(request)
    r = Racy()
    tick(cfg, r, con)
    assert r.of("deleteMessage") == [{"chat_id": -100777, "message_id": 50}]           # out of Telegram
    assert con.execute("SELECT status FROM tgc_comments").fetchone()[0] == "restored"  # gone, and known to be
    assert [r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'tgc_back'")] == [author]  # his words back


def test_redelivered_comment_no_ban(env, monkeypatch):
    c, cfg, con, _ = setup(env, monkeypatch)
    tg = Telegram()
    hear(cfg, tg, COPY, {"message": msg(12, 77, "one comment")})
    assert banned(tg) == [] and len(tg.of("sendMessage")) == 1
    # the process restarted before the next getUpdates confirmed the offset: Telegram hands the same update again
    tg.calls.clear()
    hear(cfg, tg, {"message": msg(12, 77, "one comment")})
    assert banned(tg) == [] and tg.of("sendMessage") == []  # the same message: no ban, no second warning
    hear(cfg, tg, {"message": msg(13, 77, "and again")})
    assert banned(tg) == [77]                                # a second comment still bans


def test_close_counts_abuse_only(env, monkeypatch):
    """5: /report closes after two abuse findings in 30 days (the policy's "twice"); reports a moderator simply kept
    (overturned) don't count toward it."""
    c, cfg, con, _ = setup(env, monkeypatch, {})
    student(c, con, 20, "ali")
    r = student(c, con, 21, "bek")
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (student(c, con, 24, "mod"),))
    tg = Telegram()
    hear(cfg, tg, COPY, *(report(60 + i, 21, msg(50 + i, 20, f"words {i}")) for i in range(3)))
    a, b, d = [x for (x,) in con.execute("SELECT id FROM tgc_comments ORDER BY id")]
    assert c.post(f"/api/admin/reports/tgc/{a}", headers=tma(24), json={"keep": True}).status_code == 204
    assert c.post(f"/api/admin/reports/tgc/{b}", headers=tma(24), json={"abuse": True}).status_code == 204
    assert not con.execute("SELECT 1 FROM tgc_closed").fetchone()             # one kept, one abuse: open still
    assert c.post(f"/api/admin/reports/tgc/{d}", headers=tma(24), json={"abuse": True}).status_code == 204
    assert con.execute("SELECT user_id FROM tgc_closed").fetchone()[0] == r


def test_deleted_author_still_leaves_the_group(env, monkeypatch):
    """8: a comment in the moderators' queue (or being deleted) whose author deletes the account still comes out of
    the group: its ids wait in tgc_undel, nothing personal, and the round deletes it."""
    c, cfg, con, _ = setup(env, monkeypatch, {})
    student(c, con, 20, "ali")
    student(c, con, 21, "bek")
    tg = Telegram()
    hear(cfg, tg, COPY, report(60, 21, msg(50, 20, "rude")))
    con.execute("UPDATE tgc_comments SET status = 'queued'")
    delete_now(c, cfg, tma(20))
    assert not con.execute("SELECT 1 FROM tgc_comments").fetchone()
    assert [tuple(r) for r in con.execute("SELECT chat_id, msg_id FROM tgc_undel")] == [(cfg.tgc_chat, 50)]
    tick(cfg, tg, con)
    assert {"chat_id": cfg.tgc_chat, "message_id": 50} in tg.of("deleteMessage")
    assert not con.execute("SELECT 1 FROM tgc_undel").fetchone()


def test_edits_cap_fresh_looks(env, monkeypatch):
    """10: each edit of a reported comment may cost an AI look, EDIT_LOOKS a day per author; then a moderator decides."""
    c, cfg, con, looked = setup(env, monkeypatch, {})
    student(c, con, 20, "ali")
    student(c, con, 21, "bek")
    monkeypatch.setattr(logic.tgcomments, "EDIT_LOOKS", 2)
    tg = Telegram()
    hear(cfg, tg, COPY, report(60, 21, msg(50, 20, "v0")))
    for i in range(1, 5):
        hear(cfg, tg, {"edited_message": msg(50, 20, f"v{i}")})
    assert looked == ["v0", "v1", "v2"]


def test_lost_send_found_by_its_copy(env):
    """9: a channel send whose answer never came is found when its copy reaches the discussion group: its message id
    kept (a delete or a take-down reaches it), live again; the late answer then changes nothing."""
    c, cfg = env
    ann = login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    F = logic.fchannel
    pid = con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, why, created_at) VALUES (?, 'hello all', 0, 'held', 'lost', 0)",
                      (ann["id"],)).lastrowid
    F.found(con, 77, "Ann T\n\nhello all")
    assert tuple(con.execute("SELECT status, why, tg_msg FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("live", None, 77)
    F.sent(con, pid, 77)                                                          # its answer, late
    assert not con.execute("SELECT 1 FROM tg_unpost").fetchone()
    F.delete(con, logic.Viewer(ann["id"], "user", True), pid)
    assert con.execute("SELECT msg_id FROM tg_unpost").fetchone()[0] == 77

    # another student's same words never become hers: the signature must match, a held message id is never taken,
    # and two equal anonymous texts are nobody's to guess
    bob = login(c, 2, "bob")
    q = lambda sql, *a: con.execute(sql, a).lastrowid  # noqa: E731
    lost = q("INSERT INTO fchan_posts (user_id, body, anon, status, why, created_at) VALUES (?, 'who goes tonight?', 1, 'held', 'lost', 0)", ann["id"])
    q("INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at) VALUES (?, 'who goes tonight?', 0, 'live', 500, 0)", bob["id"])
    anon = F.anon_sign("who goes tonight?")
    F.found(con, 500, "Bob T\n\nwho goes tonight?")
    F.found(con, 500, f"{anon}\n\nwho goes tonight?")
    assert con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (lost,)).fetchone()[0] is None
    q("INSERT INTO fchan_posts (user_id, body, anon, status, why, created_at) VALUES (?, 'who goes tonight?', 1, 'held', 'lost', 0)", bob["id"])
    F.found(con, 501, f"{anon}\n\nwho goes tonight?")
    assert not con.execute("SELECT 1 FROM fchan_posts WHERE tg_msg = 501").fetchone()
    con.execute("DELETE FROM fchan_posts WHERE user_id = ? AND anon = 1", (bob["id"],))
    F.found(con, 501, f"{anon}\n\nwho goes tonight?")                 # hers alone now: found
    assert con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (lost,)).fetchone()[0] == 501
    # a send lost across the Nov 2 deploy went out in the old format (the words, then "- name"): still found
    old = q("INSERT INTO fchan_posts (user_id, body, anon, status, why, created_at) VALUES (?, 'old style', 0, 'held', 'lost', 0)", bob["id"])
    F.found(con, 502, "old style\n\n— Bob T")
    assert con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (old,)).fetchone()[0] == 502


def test_a_moderator_never_undoes_an_admins_takedown(env, con):
    """Access audit (Dec 22): the direct restore route keeps Done's Undo rule (inbox.undo): someone else's take-down is
    theirs or an admin's to undo."""
    c, cfg = env
    pres, adm, mod, ali = login(c, 90, "pres"), login(c, 91, "adm"), login(c, 92, "mod"), login(c, 93, "ali")
    _club_event(con, pres["id"])
    con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 91")
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 92")
    cid = c.post("/api/events/1/comments", headers=tma(93), json={"body": "rude words"}).json()["items"][0]["id"]
    assert c.post("/api/reports", headers=tma(90), json={"target": "comment", "id": cid, "reason": "insult"}).status_code == 204
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=tma(91), json={"remove": True}).status_code == 204
    assert c.post(f"/api/admin/taken-down/comment/{cid}/restore", headers=tma(92)).status_code == 403
    assert con.execute("SELECT deleted_at FROM comments WHERE id = ?", (cid,)).fetchone()[0] is not None
    assert c.post(f"/api/admin/taken-down/comment/{cid}/restore", headers=tma(91)).status_code == 204  # the admin's own


def test_a_comment_resent_after_a_lost_answer_is_kept_once(env, con):
    """The same words sent again soon (the first answer lost on a bad network): the thread with the one comment, not
    two; deleted, or other words, a new one as usual."""
    c, cfg = env
    pres, ali = login(c, 90, "pres"), login(c, 93, "ali")
    _club_event(con, pres["id"])
    A = tma(93)
    send = lambda body: c.post("/api/events/1/comments", headers=A, json={"body": body})  # noqa: E731
    first = send("Where is the entrance?").json()["items"]
    again = send("Where is the entrance?")
    assert again.status_code == 200 and [x["id"] for x in again.json()["items"]] == [x["id"] for x in first]
    assert len(send("And the time?").json()["items"]) == 2
    assert c.delete(f"/api/comments/{first[0]['id']}", headers=A).status_code == 204
    assert sorted(x["body"] for x in send("Where is the entrance?").json()["items"]) == ["And the time?", "Where is the entrance?"]
