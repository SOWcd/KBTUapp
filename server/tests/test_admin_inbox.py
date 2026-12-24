"""Admin → Inbox (review Nov 3): one typed queue by role, its count on the shield, a second decision is a conflict that
names who came first, and the Undo for an event's delete, a club application's refusal, a chat declined or removed."""
from __future__ import annotations

import dataclasses
import json
import time

import pytest
from fastapi.testclient import TestClient

from kbtu import app as server, db, logic
from kbtu.logic import Viewer
from helpers import _club_event, ev_row, it_club, racing
from test_core import env, login, tma  # noqa: F401  (env: the fixture)


GOOD = {"name": "Chess Club", "short": "CH", "description": "We play chess every Friday.", "emoji": "laptop_3d", "cover": 0,
        "links": ["https://tiktok.com/@chess"]}


def _setup(env):
    """An admin (60, from the env list), a moderator (61), a club President (62) with an event, a student (63)."""
    c, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({60}))))
    ids = {k: login(c, uid, k)["id"] for uid, k in ((60, "boss"), (61, "mod"), (62, "pres"), (63, "ali"))}
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 61")
    _club_event(con, ids["pres"])
    return c, con, ids


def _report(c, con):
    cid = c.post("/api/events/1/comments", headers=tma(63), json={"body": "rude words"}).json()["items"][0]["id"]
    assert c.post("/api/reports", headers=tma(62), json={"target": "comment", "id": cid, "reason": "insult"}).status_code == 204
    return cid


def _chat(con, status="pending", title="Calc chat", url="https://t.me/calc"):
    return con.execute("INSERT INTO chats (title, kind, url, created_at, status) VALUES (?, 'group', ?, 0, ?)", (title, url, status)).lastrowid


def test_inbox_by_role_and_count(env):
    c, con, ids = _setup(env)
    cid = _report(c, con)
    chat = _chat(con)
    app = c.post("/api/club-applications", headers=tma(63), json=GOOD).json()
    con.execute("INSERT INTO map_flaws (user_id, ver, floor, u, v, body, created_at) VALUES (?, 'main', 1, 0.5, 0.5, 'wrong door', 5)", (ids["mod"],))
    adm = c.get("/api/admin/inbox", headers=tma(60)).json()
    mod = c.get("/api/admin/inbox", headers=tma(61)).json()
    assert {x["key"] for x in adm["items"]} == {f"report:comment:{cid}", f"chat:{chat}", f"capp:{app['id']}"}
    assert adm["flaws"] == 1 and mod["flaws"] == 0  # the map's flaws: a quiet count, not a card nor the badge
    assert {x["key"] for x in mod["items"]} == {f"report:comment:{cid}", f"chat:{chat}"}   # clubs and the map are the admin's
    assert c.get("/api/me", headers=tma(60)).json()["counters"]["inbox"] == 3
    assert c.get("/api/me", headers=tma(61)).json()["counters"]["inbox"] == 2
    assert c.get("/api/me", headers=tma(63)).json()["counters"]["inbox"] == 0
    assert c.get("/api/admin/inbox", headers=tma(63)).status_code == 403
    assert [x["key"] for x in adm["items"]][0] == f"chat:{chat}"  # the oldest first


def test_second_decision_names_the_first(env):
    c, con, ids = _setup(env)
    cid = _report(c, con)
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=tma(61), json={"remove": True}).status_code == 204
    r = c.post(f"/api/admin/reports/comment/{cid}", headers=tma(60), json={"remove": False})
    assert r.status_code == 409 and r.json()["message"] == "decided" and r.json()["by"] == "Mod T" and r.json()["action"] == "report_remove"
    assert con.execute("SELECT deleted_at FROM comments WHERE id = ?", (cid,)).fetchone()[0] is not None   # still down
    app = c.post("/api/club-applications", headers=tma(63), json=GOOD).json()
    assert c.post(f"/api/admin/club-applications/{app['id']}", headers=tma(60), json={"approve": False, "reason": "Not now"}).status_code == 200
    r = c.post(f"/api/admin/club-applications/{app['id']}", headers=tma(60), json={"approve": True})
    assert r.status_code == 409 and r.json()["by"] == "Boss T"
    chat = _chat(con)
    assert c.post(f"/api/admin/chats/{chat}/approve", headers=tma(61)).status_code == 200
    assert c.post(f"/api/admin/chats/{chat}/approve", headers=tma(60)).json()["by"] == "Mod T"


def test_undo_refused_application(env):
    c, con, ids = _setup(env)
    app = c.post("/api/club-applications", headers=tma(63), json=GOOD).json()
    assert c.post(f"/api/admin/club-applications/{app['id']}", headers=tma(60), json={"approve": False, "reason": "Not now"}).status_code == 200
    told = con.execute("SELECT send_after FROM bot_outbox WHERE kind = 'club_application_decided'").fetchone()
    assert told[0] > logic.now() + 30  # the refusal waits the Undo's minute
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(60)).json()["done"] if x["action"] == "capp_no")
    assert row["undo"] and row["by"] == "Boss T" and row["text"] == "Chess Club"
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(61)).status_code == 403   # a moderator: not his
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(60)).status_code == 204
    assert c.get("/api/club-applications/mine", headers=tma(63)).json()["application"]["status"] == "pending"
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'club_application_decided'").fetchone()   # never told
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(60)).status_code == 409   # undone already
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(60)).json()["done"] if x["action"] == "capp_no")
    assert row["undone"] and not row["undo"]


def test_undo_chat_decline_and_remove(env):
    c, con, ids = _setup(env)
    chat = _chat(con)
    live = _chat(con, "live", "News", "https://t.me/news")
    assert c.delete(f"/api/admin/chats/{chat}", headers=tma(61)).status_code == 204
    assert c.delete(f"/api/admin/chats/{chat}", headers=tma(60)).status_code == 409   # declined already
    assert c.delete(f"/api/admin/chats/{live}", headers=tma(61)).status_code == 204
    assert not con.execute("SELECT 1 FROM chats WHERE id IN (?, ?)", (chat, live)).fetchone()
    done = {x["action"]: x for x in c.get("/api/admin/inbox", headers=tma(61)).json()["done"]}
    assert done["chat_decline"]["text"] == "Calc chat" and done["chat_remove"]["text"] == "News"
    for a in ("chat_decline", "chat_remove"):
        assert c.post(f"/api/admin/done/{done[a]['id']}/undo", headers=tma(61)).status_code == 204
    assert {r[0]: r[1] for r in con.execute("SELECT id, status FROM chats")} == {chat: "pending", live: "live"}
    # gone for good a week later: nothing left to undo
    assert c.delete(f"/api/admin/chats/{live}", headers=tma(61)).status_code == 204
    k = con.execute("SELECT value FROM meta WHERE key = ?", (f"chatdel:{live}",)).fetchone()[0]
    con.execute("UPDATE meta SET value = ? WHERE key = ?", (json.dumps({**json.loads(k), "at": 0}), f"chatdel:{live}"))
    logic.chats_gone(con)
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(61)).json()["done"] if x["action"] == "chat_remove")
    assert not row["undo"] and c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(61)).status_code == 404


def test_undo_event_delete(env):
    c, con, ids = _setup(env)
    assert c.delete("/api/admin/events/1", headers=tma(61)).status_code == 403
    assert c.delete("/api/admin/events/1", headers=tma(60)).status_code == 204
    assert c.get("/api/events/1", headers=tma(63)).status_code == 404          # hidden from everyone at once
    assert c.get("/api/admin/orgs/1/events", headers=tma(60)).json() == []
    assert c.delete("/api/admin/events/1", headers=tma(60)).status_code == 409
    assert _done(c, "event_delete")["undo"]
    assert _undo_event(c, con).status_code == 204                                       # the inbox's undo
    assert c.get("/api/events/1", headers=tma(63)).status_code == 200
    # past its day the bot's round deletes it for good
    assert c.delete("/api/admin/events/1", headers=tma(60)).status_code == 204
    con.execute("UPDATE meta SET value = json_set(value, '$.due', 0) WHERE key = 'evdel:1'")
    logic.events_gone(con)
    assert not con.execute("SELECT 1 FROM events WHERE id = 1").fetchone() and not con.execute("SELECT 1 FROM meta WHERE key = 'evdel:1'").fetchone()
    assert not _done(c, "event_delete")["undo"] and _undo_event(c, con).status_code == 404


def test_undo_only_where_it_works(env):
    """Done offers no Undo for a post wiped by its club's right, a comment its author deleted, nor one's own comment."""
    c, con, ids = _setup(env)
    pid = con.execute("INSERT INTO posts (org_id, author_id, title, body, created_at) VALUES (1, ?, 'News', 'x', ?)", (ids["pres"], logic.now())).lastrowid
    con.execute("UPDATE posts SET hidden_at = ? WHERE id = ?", (logic.now(), pid))
    _audit(con, ids["mod"], "post_hide", f"post:{pid}")
    assert _done(c, "post_hide")["undo"]
    with db.tx(con):
        logic.newsfeed.wipe_post(con, pid)
    assert not _done(c, "post_hide")["undo"]
    cid = _report(c, con)
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=tma(61), json={"remove": True}).status_code == 204
    assert _done(c, "report_remove")["undo"]
    con.execute("UPDATE comments SET user_id = ? WHERE id = ?", (ids["boss"], cid))
    row = _done(c, "report_remove")
    assert not row["undo"] and c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(60)).status_code == 403
    con.execute("UPDATE comments SET user_id = ?, deleted_by = ? WHERE id = ?", (ids["ali"], ids["ali"], cid))
    assert not _done(c, "report_remove")["undo"]


def test_no_undo_for_my_photo_an_expired_post_or_a_reply_under_a_gone_one(env):
    c, con, ids = _setup(env)
    undo = lambda row: c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(60)).status_code  # noqa: E731
    f = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
        VALUES ('p', 'event_photo', 'image/webp', 1, 'ab/p', ?, 0)""", (ids["boss"],)).lastrowid
    con.execute("INSERT INTO event_photos (event_id, file_id, sort, added_by) VALUES (1, ?, 1, ?)", (f, ids["boss"]))
    con.execute("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) VALUES (?, 'photo', ?, 'spam', 0)", (ids["ali"], f))
    logic.resolve_report(con, Viewer(ids["mod"], "moderator", True), "photo", f, True)
    row = _done(c, "report_remove")
    assert not row["undo"] and undo(row) == 403
    con.execute("UPDATE takedowns SET user_id = ?", (ids["ali"],))
    assert _done(c, "report_remove")["undo"]                                                             # anyone else's: offered

    pid = _fpost(con, ids["ali"], ids["pres"])
    con.execute("UPDATE fchan_posts SET status = 'hidden', why = 'moderator', help_until = ? WHERE id = ?", (logic.now() + 3600, pid))
    _audit(con, ids["mod"], "fchan_hide", f"fchan:{pid}")
    assert _done(c, "fchan_hide")["undo"]
    con.execute("UPDATE fchan_posts SET help_until = ? WHERE id = ?", (logic.now() - 1, pid))
    row = _done(c, "fchan_hide")
    assert not row["undo"] and undo(row) == 409

    con.execute("UPDATE fchan_posts SET status = 'live', why = NULL, help_until = NULL WHERE id = ?", (pid,))
    rid = con.execute("INSERT INTO fchan_replies (post_id, body, status, why, created_at) VALUES (?, 'a reply', 'hidden', 'moderator', ?)",
                      (pid, logic.now())).lastrowid
    _audit(con, ids["mod"], "fchan_reply_hide", f"fchanr:{rid}")
    assert _done(c, "fchan_reply_hide")["undo"]
    con.execute("UPDATE fchan_posts SET status = 'hidden', why = 'moderator' WHERE id = ?", (pid,))
    row = _done(c, "fchan_reply_hide")
    assert not row["undo"] and undo(row) >= 400


def test_admin_delete_leaves_studio_too(env):
    """The admin's soft delete is gone from its club's Studio at once (it hung there as "Cancelled", each new Delete
    answering "decided"): the list, the event's page and every Studio action, for its President and the admin alike;
    the Undo brings it all back."""
    c, con, ids = _setup(env)
    con.execute("UPDATE events SET status = 'cancelled'")
    assert [e["id"] for e in c.get("/api/orgs/1/events", headers=tma(62)).json()] == [1]
    assert c.delete("/api/events/1", headers=tma(60)).status_code == 204          # Studio's Delete, as the admin
    assert c.get("/api/orgs/1/events", headers=tma(62)).json() == []
    for who in (62, 60):
        assert c.get("/api/events/1", headers=tma(who)).status_code == 404
        assert c.get("/api/events/1/attendees", headers=tma(who)).status_code == 404
    assert c.get("/api/search?q=Hack", headers=tma(62)).json()["events"] == []
    assert c.delete("/api/events/1", headers=tma(62)).status_code == 404          # nothing left for the club to tap
    assert _undo_event(c, con).status_code == 204
    assert [e["id"] for e in c.get("/api/orgs/1/events", headers=tma(62)).json()] == [1]
    assert c.get("/api/events/1/attendees", headers=tma(62)).status_code == 200


def test_done_undo_takedown_and_people(env):
    c, con, ids = _setup(env)
    cid = _report(c, con)
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=tma(61), json={"remove": True}).status_code == 204
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(60)).json()["done"] if x["action"] == "report_remove")
    assert (row["text"], row["by"], row["mine"], row["undo"]) == ("rude words", "Mod T", False, True)
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(60)).status_code == 204
    assert con.execute("SELECT deleted_at FROM comments WHERE id = ?", (cid,)).fetchone()[0] is None
    # People: one search by name, @username or id
    con.execute("UPDATE users SET tg_username = 'ali_k' WHERE id = ?", (ids["ali"],))
    find = lambda q, h=tma(60): c.get("/api/admin/people", params={"q": q}, headers=h)  # noqa: E731
    assert [p["person"]["id"] for p in find("Ali").json()] == [ids["ali"]]
    assert [p["person"]["id"] for p in find("@ALI_K").json()] == [ids["ali"]]
    assert [p["person"]["id"] for p in find(str(ids["pres"])).json()] == [ids["pres"]]
    assert find("Ali", tma(61)).status_code == 403 and find("a").status_code == 400


# ---- the adversarial review's fixes (Nov 3), one test each


def _done(c, action):
    return next(x for x in c.get("/api/admin/inbox", headers=tma(60)).json()["done"] if x["action"] == action)


def _undo_event(c, con):
    aid = con.execute("SELECT MAX(id) FROM audit_log WHERE action = 'event_delete'").fetchone()[0]
    return c.post(f"/api/admin/done/{aid}/undo", headers=tma(60))


def _audit(con, actor, action, target, at=None):
    return con.execute("INSERT INTO audit_log (actor_id, action, target, data, at) VALUES (?, ?, ?, '{}', ?)",
                       (actor, action, target, at or logic.now())).lastrowid


def _fpost(con, uid, reporter):
    pid = con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at) VALUES (?, 'hello all', 1, 'live', 7, ?)",
                      (uid, logic.now())).lastrowid
    con.execute("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) VALUES (?, 'fpost', ?, 'spam', ?)", (reporter, pid, logic.now()))
    return pid


def test_undo_newest_only_fpost_one_thing_and_window(env):
    """1: a forum post's report take-down is one thing with its fchan line; only the newest decision is undone; old ids refused."""
    c, con, ids = _setup(env)
    pid = _fpost(con, ids["ali"], ids["pres"])
    assert c.post(f"/api/admin/reports/fpost/{pid}", headers=tma(61), json={"remove": True}).status_code == 204
    assert c.post(f"/api/admin/reports/fpost/{pid}", headers=tma(60), json={"remove": True}).status_code == 409   # 5: decided, rolled back
    lines = con.execute("SELECT action, target FROM audit_log WHERE target IN (?, ?)", (f"fpost:{pid}", f"fchan:{pid}")).fetchall()
    assert [tuple(x) for x in lines] == [("fchan_hide", f"fchan:{pid}")]                                       # one decision, one line
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(61)).json()["done"] if x["action"] == "fchan_hide")
    assert row["undo"]
    newer = _audit(con, ids["boss"], "fchan_release", f"fchan:{pid}")
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(61)).status_code == 409                    # decided again since
    con.execute("DELETE FROM audit_log WHERE id = ?", (newer,))
    old = _audit(con, ids["mod"], "chat_remove", "chat:999", logic.now() - 40 * 86400)
    assert c.post(f"/api/admin/done/{old}/undo", headers=tma(61)).status_code == 404                         # past the window
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(61)).status_code == 204


def test_decided_reads_only_decisions_and_roster_rights_first(env):
    """2, 6: a lookup's line never names anyone; a claim's audit keeps the club, not the sheet's name; the rights come first."""
    c, con, ids = _setup(env)
    chat = _chat(con, "live")
    _audit(con, ids["boss"], "pd_lookup", f"chat:{chat}")
    assert c.delete(f"/api/admin/chats/{chat}", headers=tma(61)).status_code == 204
    assert c.delete(f"/api/admin/chats/{chat}", headers=tma(61)).json()["action"] == "chat_remove"
    con.execute("UPDATE audit_log SET action = 'pd_lookup' WHERE action = 'chat_remove'")
    assert c.delete(f"/api/admin/chats/{chat}", headers=tma(61)).json()["by"] is None                         # no decision line: nobody named
    rid = con.execute("""INSERT INTO roster_pending (key, org_id, sheet, role, full_name, claimed_by, created_at)
        VALUES ('k1', 1, 's', 'member', 'Secret Sheetname', ?, 0)""", (ids["ali"],)).lastrowid
    assert c.post(f"/api/roster/requests/{rid}", headers=tma(60), json={"ok": False}).status_code == 403      # the club has a President
    assert c.post(f"/api/roster/requests/{rid}", headers=tma(62), json={"ok": False}).status_code == 204
    assert c.post(f"/api/roster/requests/{rid}", headers=tma(60), json={"ok": True}).status_code == 403       # still not his, decided or not
    assert c.post(f"/api/roster/requests/{rid}", headers=tma(62), json={"ok": True}).status_code == 409
    data = con.execute("SELECT data FROM audit_log WHERE target = ?", (f"roster:{rid}",)).fetchone()[0]
    assert "Secret" not in data and json.loads(data) == {"org": 1}


def test_event_delete_restore_ics_and_cancel_first(env):
    """3, 4, 12: a deleting event can't come back by a report's restore; the round re-hides it; a calendar file of a hidden
    event is gone; one with people still ahead is cancelled first; the old DELETE goes the same way for the admin."""
    c, con, ids = _setup(env)
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (1, ?, 'going', 'T1', 0, 0)", (ids["ali"],))
    e = c.get("/api/admin/orgs/1/events", headers=tma(60)).json()[0]
    assert e["endsAt"] == con.execute("SELECT ends_at FROM events WHERE id = 1").fetchone()[0]              # the app cancels one still running first
    r = c.delete("/api/admin/events/1", headers=tma(60))
    assert r.status_code == 409 and r.json()["message"] == "cancel_first"
    assert c.post("/api/events/1/cancel", headers=tma(60)).status_code == 200                               # the admin may cancel
    assert con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'event_cancelled'").fetchone()
    assert c.delete("/api/events/1", headers=tma(60)).status_code == 204                                   # the old route: soft, audited
    assert con.execute("SELECT 1 FROM events WHERE id = 1 AND hidden_at IS NOT NULL").fetchone()
    assert con.execute("SELECT 1 FROM audit_log WHERE action = 'event_delete'").fetchone()
    _audit(con, ids["mod"], "report_remove", "event:1")
    assert c.post("/api/admin/taken-down/event/1/restore", headers=tma(61)).status_code == 409
    assert c.get(f"/api/events/1/ics?k={logic.ics_sig(1)}").status_code == 404
    con.execute("UPDATE events SET hidden_at = NULL, status = 'published' WHERE id = 1")
    assert c.get(f"/api/events/1/ics?k={logic.ics_sig(1)}").status_code == 200
    con.execute("UPDATE events SET hidden_at = 5 WHERE id = 1")
    assert c.get(f"/api/events/1/ics?k={logic.ics_sig(1)}").status_code == 404
    con.execute("UPDATE events SET hidden_at = NULL WHERE id = 1")
    con.execute("UPDATE meta SET value = json_set(value, '$.due', 0) WHERE key = 'evdel:1'")
    seen = []
    real = logic.evgone._delete_event
    logic.evgone._delete_event = lambda con_, eid: (seen.append(con_.execute("SELECT hidden_at FROM events WHERE id = ?", (eid,)).fetchone()[0]), real(con_, eid))[1]
    try:
        logic.events_gone(con)
    finally:
        logic.evgone._delete_event = real
    assert seen and seen[0] is not None                                                                  # hidden again first


def test_undo_rules_chat_snapshot_tgreport_and_old_lines(env):
    """7, 8, 9, 10: the snapshot keeps nobody; a moderator undoes only his own; /report's lines are tgreport:<id>; an
    old line's shape is a 404, never a 500."""
    c, con, ids = _setup(env)
    chat = _chat(con)
    con.execute("UPDATE chats SET added_by = ? WHERE id = ?", (ids["ali"], chat))
    assert c.delete(f"/api/admin/chats/{chat}", headers=tma(60)).status_code == 204
    k = json.loads(con.execute("SELECT value FROM meta WHERE key = ?", (f"chatdel:{chat}",)).fetchone()[0])
    assert k["row"]["added_by"] is None
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(61)).json()["done"] if x["action"] == "chat_decline")
    assert not row["undo"]                                                                               # the admin's, not his
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(61)).status_code == 403
    old = _audit(con, ids["boss"], "tg_report_close", "user:5")
    assert c.post(f"/api/admin/done/{old}/undo", headers=tma(60)).status_code == 404
    gone = _audit(con, ids["boss"], "tg_report_close", "user")                                           # an account deleted since
    assert c.post(f"/api/admin/done/{gone}/undo", headers=tma(60)).status_code == 404
    con.execute("INSERT INTO tgc_closed (user_id, at, by_id) VALUES (?, 0, ?)", (ids["ali"], ids["boss"]))
    close = _audit(con, ids["boss"], "tg_report_close", f"tgreport:{ids['ali']}")
    assert c.post(f"/api/admin/done/{close}/undo", headers=tma(60)).status_code == 204
    assert con.execute("SELECT target FROM audit_log WHERE action = 'tg_report_open'").fetchone()[0] == f"tgreport:{ids['ali']}"


def test_refusal_message_follows_status_and_inbox_get_writes_nothing(env):
    """11, 13: an undone refusal's message renders nothing; GET inbox leaves the reports as they were; the indexes exist."""
    from kbtu import outbox
    c, con, ids = _setup(env)
    app = c.post("/api/club-applications", headers=tma(63), json=GOOD).json()
    c.post(f"/api/admin/club-applications/{app['id']}", headers=tma(60), json={"approve": False, "reason": "Not now"})
    m = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'club_application_decided'").fetchone())
    assert outbox._render(con, {**m, "lang": "en"}) is not None
    con.execute("UPDATE club_applications SET status = 'pending' WHERE id = ?", (app["id"],))
    assert outbox._render(con, {**m, "lang": "en"}) is None
    cid = _report(c, con)
    con.execute("UPDATE comments SET deleted_at = 1 WHERE id = ?", (cid,))
    c.get("/api/admin/inbox", headers=tma(60))
    assert con.execute("SELECT status FROM reports WHERE target_id = ?", (cid,)).fetchone()[0] == "open"
    logic.close_gone(con)
    assert con.execute("SELECT status FROM reports WHERE target_id = ?", (cid,)).fetchone()[0] == "actioned"
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"audit_by_target", "audit_by_at"} <= names


def test_undo_brings_an_album_photo_back_to_every_album(env, con):
    c, cfg = env
    pres, ali, rep, mod = login(c, 20, "pres"), login(c, 21, "ali"), login(c, 22, "rep"), login(c, 23, "mod")
    it_club(con, pres["id"])
    t = int(time.time())
    ev_row(con, 1, start=t - 7200)
    ev_row(con, 2, start=t - 3600)
    f = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
        VALUES ('p', 'event_photo', 'image/webp', 1, 'ab/p', ?, 0)""", (ali["id"],)).lastrowid
    con.execute("INSERT INTO event_photos (event_id, file_id, sort, added_by) VALUES (1, ?, 1, ?), (2, ?, 1, ?)", (f, ali["id"], f, ali["id"]))
    con.execute("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) VALUES (?, 'photo', ?, 'spam', 0)", (rep["id"], f))
    m = Viewer(mod["id"], "moderator", True)
    logic.resolve_report(con, m, "photo", f, True)
    assert not con.execute("SELECT 1 FROM event_photos").fetchone()
    logic.restore(con, m, "photo", f)
    assert [r[0] for r in con.execute("SELECT event_id FROM event_photos WHERE file_id = ? ORDER BY event_id", (f,))] == [1, 2]
    assert not con.execute("SELECT 1 FROM takedowns").fetchone()


def test_resolve_report_is_one_transaction(env, con, monkeypatch):
    """11: a take-down and its reports closing go together: a failure halfway leaves both as they were."""
    c, cfg = env
    for tg_, name in ((20, "pres"), (21, "ali"), (22, "mod")):
        login(c, tg_, name)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    ev_row(con, title="Talk")
    author = con.execute("SELECT id FROM users WHERE tg_id = 21").fetchone()[0]
    cid = con.execute("INSERT INTO comments (event_id, user_id, as_org, body, created_at) VALUES (1, ?, 0, 'rude', 0)", (author,)).lastrowid
    con.execute("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) SELECT id, 'comment', ?, 'insult', 0 FROM users WHERE tg_id = 20", (cid,))
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 22")

    def broken(*a, **kw):
        raise RuntimeError("audit log down")
    monkeypatch.setattr(logic.moderation, "log_action", broken)
    with pytest.raises(RuntimeError):
        logic.resolve_report(con, logic.Viewer(con.execute("SELECT id FROM users WHERE tg_id = 22").fetchone()[0], "moderator", True), "comment", cid, True)
    assert con.execute("SELECT deleted_at FROM comments WHERE id = ?", (cid,)).fetchone()[0] is None
    assert con.execute("SELECT status FROM reports").fetchone()[0] == "open"


def test_two_undos_at_once_take_back_one_decision(env, monkeypatch):
    """Two Undos of one take-down (two staff, a double tap): the newest-decision check and the undo are one write, so the
    second finds the first's restore and is refused, never taking back an older or a newer decision on the same thing."""
    c, con, ids = _setup(env)
    cid = _report(c, con)
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=tma(61), json={"remove": True}).status_code == 204
    aid = con.execute("SELECT MAX(id) FROM audit_log WHERE action = 'report_remove'").fetchone()[0]
    boss = Viewer(ids["boss"], "admin", True)
    racing(monkeypatch, logic.inbox, lambda other: logic.inbox.undo(other, boss, aid))  # the other tap lands first
    r = c.post(f"/api/admin/done/{aid}/undo", headers=tma(61))
    assert r.status_code == 409, r.text
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'restore'").fetchone()[0] == 1
    assert con.execute("SELECT deleted_at FROM comments WHERE id = ?", (cid,)).fetchone()[0] is None
