"""Account erasure includes indirect identifiers and retries filesystem cleanup after a restart."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from kbtu import app, bot_groups, chores, db, logic, media
from helpers import set_clock
from test_core import delete_now, env, login, tma  # noqa: F401
from test_fchannel import setup, Telegram, tick


def _file(con, cfg, uid, path, kind="event_cover"):
    root = Path(cfg.db_path).parent / ("receipts" if kind == "receipt" else "media")
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    for ext in (".webp", ".t.webp", ".jpg"):
        (root / f"{path}{ext}").write_bytes(b"synthetic image")
    return con.execute("""INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at)
        VALUES (?, ?, 'image/webp', 15, ?, ?, 0)""", (path, kind, path, uid)).lastrowid


@pytest.mark.parametrize("username", [None, "", "Example_Ali"])
def test_deletion_erases_username_lists_and_search_counters(env, con, username):
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    con.execute("UPDATE users SET tg_username = ? WHERE id = ?", (username, uid))
    con.execute("UPDATE students SET email = 'ali@example.test' WHERE user_id = ?", (uid,))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'club', 'club', 'Club', 'C', 'laptop_3d', 0)")
    con.execute("INSERT INTO events (id, org_id, title, created_at, updated_at) VALUES (1, 1, 'Guests', 0, 0)")
    for i, handle in enumerate(("EXAMPLE_ali", "example_ali", "example_alice", "", None)):
        con.execute("""INSERT INTO event_guests (event_id, student_id, name, username, team)
            VALUES (1, ?, 'Example guest', ?, 'Team')""", (f"x{i}", handle))
    for key, name, handle, email in (("mine", "Ali Testov", "EXAMPLE_ALI", None),
                                   ("reused", "Bob Testov", "example_ali", None),
                                   ("other", "Ali Testov", "example_alice", None),
                                   ("mail", "Ali Testov", None, "ALI@example.test"),
                                   ("empty", "Ali Testov", "", None)):
        con.execute("""INSERT INTO roster_pending (key, org_id, sheet, role, full_name, tg, email, created_at)
            VALUES (?, 1, 'sheet', 'member', ?, ?, ?, ?)""", (key, name, handle, email, logic.now()))
    mine = {f"gsearch:{uid}:0", f"gsearch:{uid}:999"}
    others = {f"gsearch:{uid}0:0", "gsearch:999:0", f"gsearch:{uid};0"}
    con.executemany("INSERT INTO meta (key, value) VALUES (?, '1')", [(k,) for k in mine | others])
    logic.account.delete_me(con, logic.Viewer(uid, "user", True))
    assert {r[0] for r in con.execute("SELECT student_id FROM event_guests")} == (
        {"x2", "x3", "x4"} if username else {"x0", "x1", "x2", "x3", "x4"})
    assert {r[0] for r in con.execute("SELECT key FROM roster_pending")} == (
        {"reused", "other", "empty"} if username else {"mine", "reused", "other", "empty"})
    assert {r[0] for r in con.execute("SELECT key FROM meta WHERE key LIKE 'roster_done:%'")} == (
        {"roster_done:mail", "roster_done:mine"} if username else {"roster_done:mail"})
    assert {r[0] for r in con.execute("SELECT key FROM meta WHERE key LIKE 'gsearch:%'")} == others


def test_roster_username_erasure_requires_verified_name(env, con):
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    con.execute("UPDATE users SET tg_username = 'example_ali' WHERE id = ?", (uid,))
    con.execute("UPDATE students SET manual = 1 WHERE user_id = ?", (uid,))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'club', 'club', 'Club', 'C', 'laptop_3d', 0)")
    con.execute("""INSERT INTO roster_pending (key, org_id, sheet, role, full_name, tg, claimed_by, created_at)
        VALUES ('unverified', 1, 'sheet', 'member', 'Ali Testov', 'example_ali', ?, 0)""", (uid,))
    logic.account.delete_me(con, logic.Viewer(uid, "user", True))
    assert tuple(con.execute("SELECT key, claimed_by FROM roster_pending").fetchone()) == ("unverified", None)


@pytest.mark.parametrize("photos", [False, True])
def test_deletion_removes_unused_uploads_but_keeps_live_pictures(env, con, photos):
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    other = login(c, 22, "zhan")["id"]
    unused = _file(con, cfg, uid, "aa/unused")
    logo = _file(con, cfg, uid, "aa/logo")
    _file(con, cfg, uid, "aa/shared")
    _file(con, cfg, other, "aa/shared")
    _file(con, cfg, uid, "aa/telegram")
    con.execute("UPDATE users SET tg_photo_path = 'aa/telegram' WHERE id = ?", (other,))
    con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, logo_file_id, created_at)
        VALUES ('club', 'club', 'Club', 'C', 'laptop_3d', ?, 0)""", (logo,))
    assert c.get("/media/aa/unused.webp").status_code == 200
    assert c.post("/api/me/delete", headers=tma(21), json={"photos": photos}).status_code == 200
    con.execute("UPDATE users SET delete_at = 0 WHERE id = ?", (uid,))
    chores.purge(cfg, con)
    assert not con.execute("SELECT 1 FROM files WHERE id = ?", (unused,)).fetchone()
    for ext in (".webp", ".t.webp", ".jpg"):
        assert c.get(f"/media/aa/unused{ext}").status_code == 404
        for kept in ("logo", "shared", "telegram"):
            assert c.get(f"/media/aa/{kept}{ext}").status_code == 200


def test_deletion_scrubs_attendance_identifiers_written_by_others(env, con):
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    other = login(c, 22, "zhan")["id"]
    actions = ("checkin_hand", "checkin_unhand", "seat_remove", "came_by_hand", "unseat_by_hand")
    untouched = []
    for action in actions:
        for who in (uid, other):
            data = {"who": f"u{who}"} if action.startswith("checkin_") else {"user": who, "event": 1}
            logic.log_action(con, other, action, "qr:1" if action.startswith("checkin_") else "registration:1", json.dumps(data))
            if who == other:
                untouched.append(data)
    delete_now(c, cfg, tma(21))
    saved = [json.loads(r[0]) for r in con.execute("SELECT data FROM audit_log WHERE action IN (?, ?, ?, ?, ?) ORDER BY id", actions)]
    assert saved[::2] == [{}] * len(actions)
    assert saved[1::2] == untouched


@pytest.mark.parametrize("sent", [None, 1])
def test_deletion_erases_organizer_requests_in_other_peoples_queues(env, con, sent):
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    other = login(c, 22, "zhan")["id"]
    refs = [f"oa:1:{uid}", f"oa:2:{uid}", f"oa:{uid}:{other}", f"oa:1:{uid}0"]
    for ref in refs:
        con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after, sent_at)
            VALUES (?, 'org_ask', ?, '{"nick":"example_organizer"}', 0, ?)""", (other, ref, sent))
    delete_now(c, cfg, tma(21))
    assert {r[0] for r in con.execute("SELECT ref FROM bot_outbox WHERE kind = 'org_ask'")} == set(refs[2:])


@pytest.mark.parametrize("resume", ["startup", "round"])
def test_committed_deletion_retries_file_cleanup_after_restart(env, monkeypatch, resume):
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    other = login(c, 22, "zhan")["id"]
    con = db.connect(cfg.db_path)
    avatar = _file(con, cfg, uid, "aa/avatar", "avatar")
    _file(con, cfg, uid, "aa/receipt", "receipt")
    _file(con, cfg, uid, "aa/reused")
    con.execute("UPDATE users SET avatar_file_id = ?, delete_at = 0 WHERE id = ?", (avatar, uid))
    logic.delete_due(con)  # commit, then lose the returned paths as a stopped process would
    assert not con.execute("SELECT 1 FROM students WHERE user_id = ?", (uid,)).fetchone()
    con.close()
    con = db.connect(cfg.db_path)
    _file(con, cfg, other, "aa/reused")  # a live reference added before the retry must win
    _file(con, cfg, other, "aa/receipt")  # the same hash in public media cannot retain a private receipt
    home = Path(cfg.db_path).parent
    drop = media.drop

    def interrupted(root, paths):
        if "aa/avatar" in paths:
            (root / "aa/avatar.webp").unlink(missing_ok=True)
            raise OSError("interrupted unlink")
        drop(root, paths)

    with monkeypatch.context() as patch:
        patch.setattr(media, "drop", interrupted)
        with pytest.raises(OSError, match="interrupted unlink"):
            chores.purge(cfg, con)
    assert con.execute("SELECT 1 FROM meta WHERE key GLOB 'del-file:*'").fetchone()
    if resume == "startup":
        app.create(cfg)  # the replay checkpoint is already committed: only pending files remain
    else:
        chores.purge(cfg, con)
    for ext in (".webp", ".t.webp", ".jpg"):
        assert not (home / "media" / f"aa/avatar{ext}").exists()
        assert not (home / "receipts" / f"aa/receipt{ext}").exists()
        assert (home / "media" / f"aa/receipt{ext}").exists()
        assert (home / "media" / f"aa/reused{ext}").exists()
    assert not con.execute("SELECT 1 FROM meta WHERE key GLOB 'del-file:*'").fetchone()


def test_deleted_account_anon_post_not_dropped_from_feed_with_named(env, monkeypatch):
    """Deleting an account spreads its anonymous posts' channel deletions over 3 days so they can't be linked to its
    named ones. But the rows go at once, so every student's Forum tab loses the named and the anonymous post in the
    same instant: whoever polls the feed links them anyway."""
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    c.post("/api/forum-posts", headers=tma(1), json={"body": "My named words here"})
    tick(cfg, Telegram(), con)
    con.execute("""INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at)
        SELECT user_id, 'an anonymous one', 1, 'live', 777, created_at FROM fchan_posts""")
    before = {p["body"] for p in c.get("/api/forum-posts/feed/page?order=new", headers=tma(2)).json()["posts"]}
    assert before == {"My named words here", "an anonymous one"}
    delete_now(c, cfg, tma(1))
    after = {p["body"] for p in c.get("/api/forum-posts/feed/page?order=new", headers=tma(2)).json()["posts"]}
    # the anonymous one must stay up in the app until its own moment in the channel, not vanish with the named one
    assert "an anonymous one" in after
    con.close()


def test_delete_covers_tables_keyed_by_mail_or_id(env, con, monkeypatch):
    """1: account deletion reaches the tables keyed by a mail, a student ID or a Telegram id (no foreign key to users):
    a new one fails here until delete_me handles it; a check-in screen's expected list goes with my account, and 30
    days after its session ended for everyone."""
    c, cfg = env
    keyed = {t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
             if {r[1] for r in con.execute(f"PRAGMA table_info({t})")} & {"email", "student_id", "tg_id", "author_tg", "phone"}}
    # handled in delete_me (or the account row itself); roster_pending: a club's one-off sheet, only the row I claimed goes;
    # ako_apps: an applicant to an org's programs has no account (logic/ako.py): the org deletes it, or retention does
    assert keyed == {"ako_apps", "users", "students", "prefill", "prefill_rest", "qr_expected", "tgc_saved", "tgc_strangers", "chat_seen_free", "tgc_comments",
                     "roster_pending", "swear_hits", "chat_seen", "credits", "event_guests", "dmp_list", "web_bot_logins", "pending_claims",
                     "member_list", "member_codes"}, keyed  # the list holds only people not confirmed yet; the codes are in _DEL_GONE

    ali = login(c, 21, "ali")
    con.execute("UPDATE students SET email = 'ali@kbtu.kz' WHERE user_id = ?", (ali["id"],))
    from kbtu import checkin
    s1 = checkin.new(con, "Fair", [{"email": "ALI@kbtu.kz", "name": "Ali T"}, {"email": "x@kbtu.kz", "name": "Ali Testov", "studentId": "24Bali"},
                                   {"email": "y@kbtu.kz", "name": "Bek Omarov", "studentId": "24Bali"}, {"email": "dan@kbtu.kz", "name": "Dan"}])
    aid = ali["id"]
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.execute("INSERT INTO events (id, org_id, title, guest_list, created_at, updated_at) VALUES (1, 1, 'Guest list', 1, 0, 0)")
    from kbtu.logic import guests
    con.execute("INSERT INTO event_guests (event_id, student_id, surname_hash) VALUES (1, '24Bali', ?), (1, '24Bbob', NULL)",
                (guests._surname_hash(1, "24Bali", "testov"),))
    con.execute("INSERT INTO events (id, org_id, title, guest_list, created_at, updated_at) VALUES (2, 1, 'Other list', 1, 0, 0)")
    con.execute("INSERT INTO event_guests (event_id, student_id, adult, surname_hash) VALUES (2, '24Bali', 0, ?)",
                (guests._surname_hash(2, "24Bali", "other"),))
    mail = con.execute("SELECT lower(email) FROM students WHERE user_id = ?", (aid,)).fetchone()[0]
    for key, claimed, email in (("claimed", aid, mail), ("my_word", aid, None), ("turned_down", None, None), ("someone", None, None)):
        con.execute("""INSERT INTO roster_pending (key, org_id, sheet, role, full_name, phone, email, claimed_by, created_at)
            VALUES (?, 1, 's', 'vice', 'A Name', '+77000000000', ?, ?, 0)""", (key, email, claimed))
    refused = con.execute("SELECT id FROM roster_pending WHERE key = 'turned_down'").fetchone()[0]
    con.execute("INSERT INTO roster_rejections (row_id, user_id) VALUES (?, ?)", (refused, aid))
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1'), ('fsearch:999:1', '1'), ('rclaim:1', ?), ('rclaim:2', '999'), (?, '1'), ('subj:999:1', '1')",
                (f"fsearch:{aid}:1", str(aid), f"subj:{aid}:1"))
    for action, by in (("team_link_join", aid), ("grant_link_used", aid), ("team_link_join", 999)):
        con.execute("INSERT INTO audit_log (action, target, data, at) VALUES (?, 'x', ?, 0)", (action, f'{{"link": "ab", "by": {by}}}'))
    bob = login(c, 22, "bob")["id"]
    con.execute("INSERT INTO roster_rejections (row_id, user_id) VALUES (?, ?)", (refused, bob))
    mine_ = {"friend_new": f"fn:{aid}:1", "friend_request": f"fq:{aid}:1", "join_request": f"jr:1:{aid}:1", "team_ask": f"ta:1:{aid}:1", "friend_invite": f"fi:1:{aid}",
             "roster_claim": f"rq:1:{aid}", "tgc_good": f"gr:{aid}"}
    for kind, ref in mine_.items():  # sent ones too: other people's queues
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, ?, ?, 0, 1)", (bob, kind, ref))
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, 'join_request', ?, 0, 1)", (bob, f"jr:{aid}:999:1"))  # a club's number, not mine
    con.execute("UPDATE users SET announce_ok = 1 WHERE id = ?", (aid,))
    delete_now(c, cfg, tma(21, "Ali"))
    assert [tuple(r) for r in con.execute("SELECT student_id, adult FROM event_guests ORDER BY event_id")] == [("24Bbob", None), ("24Bali", 0)]
    assert con.execute("SELECT announce_ok FROM users WHERE id = ?", (aid,)).fetchone()[0] is None
    assert [r[0] for r in con.execute("SELECT ref FROM bot_outbox WHERE user_id = ?", (bob,))] == [f"jr:{aid}:999:1"]
    # who made the link leaves the line, the line stays
    assert [(r[0], r[1]) for r in con.execute("SELECT json_extract(data, '$.link'), json_extract(data, '$.by') FROM audit_log WHERE target = 'x' ORDER BY id")] == [
        ("ab", None), ("ab", None), ("ab", 999)]
    assert [r[0] for r in con.execute("SELECT key FROM meta WHERE key LIKE 'fsearch:%' OR key LIKE 'rclaim:%' OR key LIKE 'subj:%' ORDER BY key")] == [
        "fsearch:999:1", "rclaim:2", "subj:999:1"]
    # the row with my verified mail goes and a reload doesn't bring it back; one I only said was mine, turned down or never claimed is the club's
    assert [tuple(r) for r in con.execute("SELECT key, claimed_by FROM roster_pending ORDER BY key")] == [
        ("my_word", None), ("someone", None), ("turned_down", None)]
    assert [tuple(r) for r in con.execute("SELECT row_id, user_id FROM roster_rejections")] == [(refused, bob)]
    assert [r[0] for r in con.execute("SELECT key FROM meta WHERE key LIKE 'roster_done:%'")] == ["roster_done:claimed"]
    # by mail; by my ID only with my name (Bek's row with a typo of my ID is his)
    assert [r[0] for r in con.execute("SELECT email FROM qr_expected WHERE session_id = ? ORDER BY email", (s1,))] == ["dan@kbtu.kz", "y@kbtu.kz"]

    s2 = checkin.new(con, "Old", [{"email": "dan@kbtu.kz", "name": "Dan"}])
    t = logic.now()
    con.execute("UPDATE qr_sessions SET started_at = 1, ended_at = ? WHERE id = ?", (t - 32 * 86400, s2))
    s3 = checkin.new(con, "Left running", [{"email": "dan@kbtu.kz", "name": "Dan"}])
    con.execute("UPDATE qr_sessions SET started_at = 1, created_at = ? WHERE id = ?", (t - 92 * 86400, s3))
    night = logic.core.day_start(t) + 3600  # 01:00 in Almaty: the nightly round's hour
    set_clock(monkeypatch, lambda: night)
    logic.stats_day(con)
    assert con.execute("SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", (s2,)).fetchone()[0] == 0  # ended a month ago
    assert con.execute("SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", (s3,)).fetchone()[0] == 0  # never ended, 3 months
    assert con.execute("SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", (s1,)).fetchone()[0] == 2  # new: kept
    assert con.execute("SELECT 1 FROM qr_sessions WHERE id = ?", (s2,)).fetchone()                       # the session stays


def test_deletion_takes_dmp_waiting_row_bot_look_and_ako_review_line(env, con):
    """DMP's row still waiting for my username goes (its next bind would hand the grant back) and is journaled; the
    bot's t.me look time and the admin's ako_review line naming me go too."""
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    con.execute("UPDATE users SET tg_username = 'Example_Ali', delete_at = 0 WHERE id = ?", (uid,))  # a week after asking
    con.execute("INSERT INTO dmp_list (tg_username, added_at) VALUES ('example_ali', 0), ('someone_else', 0)")
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"suggest_at:{uid}",))
    logic.log_action(con, None, "ako_review", "org:1", json.dumps({"user": uid, "on": True}))
    logic.log_action(con, None, "ako_review", "org:1", json.dumps({"user": uid + 1, "on": True}))
    con.commit()
    chores.purge(cfg, con)
    assert [r[0] for r in con.execute("SELECT tg_username FROM dmp_list")] == ["someone_else"]
    assert " dmp " in (Path(cfg.db_path).parent / "deletions.log").read_text()
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"suggest_at:{uid}",)).fetchone()
    assert [r[0] for r in con.execute("SELECT json_extract(data, '$.user') FROM audit_log WHERE action = 'ako_review' ORDER BY id")] == [None, uid + 1]


def test_cdn_purge_is_on_before_the_startup_replay_drains_files(env, monkeypatch):
    """A crash between a deletion's commit and its unlink leaves del-file keys; the startup replay drains them, so the
    CDN purge must already be configured then."""
    import dataclasses
    _, cfg = env
    seen = []
    monkeypatch.setattr(media, "PURGE", media.PURGE)  # restored after the test: no other test purges
    monkeypatch.setattr(logic, "replay_deletions", lambda con: seen.append(media.PURGE))
    app.create(dataclasses.replace(cfg, cf_zone_id="zone", cf_purge_token="token", domain="app.example"))
    assert seen and seen[0][1:] == ("https://app.example/media/", "zone", "token")


def test_forum_photo_keys_stay_until_their_files_are_unlinked(env, con, monkeypatch):
    _, cfg = env
    root = Path(cfg.db_path).parent / "media"
    (root / "ff").mkdir(parents=True, exist_ok=True)
    (root / "ff/pic.webp").write_bytes(b"synthetic image")
    con.execute("INSERT INTO meta (key, value) VALUES ('fchpic:ff/pic', '1')")
    con.commit()

    def crash(*a):
        raise KeyboardInterrupt  # the process stopped mid-round
    monkeypatch.setattr(media, "drop", crash)
    with pytest.raises(KeyboardInterrupt):
        logic.fchannel.pics_gone(con, root)
    assert con.execute("SELECT 1 FROM meta WHERE key = 'fchpic:ff/pic'").fetchone()  # the next round tries again
    monkeypatch.undo()
    logic.fchannel.pics_gone(con, root)
    assert not con.execute("SELECT 1 FROM meta WHERE key = 'fchpic:ff/pic'").fetchone()
    assert not (root / "ff/pic.webp").exists()
    con.execute("INSERT INTO meta (key, value) VALUES ('fchpic:ff/stuck', '1')")
    con.commit()
    monkeypatch.setattr(media, "drop", lambda *a: (_ for _ in ()).throw(PermissionError("denied")))
    logic.fchannel.pics_gone(con, root)  # one file it can't remove never blocks the round
    assert not con.execute("SELECT 1 FROM meta WHERE key = 'fchpic:ff/stuck'").fetchone()


@pytest.mark.parametrize("ban", [None, "app", "club"])
def test_deletion_lets_go_of_the_telegram_id(env, con, ban):
    """The privacy policy, section 11: what is linked to the account goes, settings and the Telegram ID with it, and
    signing in again makes a new record; a ban alone (a protection record) keeps the ID, never the settings."""
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.execute("UPDATE users SET can_dm = 1, theme = 'dark', lang = 'kk', n_remind = 0, show_going = 0, notify_via = 'telegram' WHERE id = ?", (uid,))
    if ban == "app":
        con.execute("UPDATE users SET banned_at = 5, ban_reason = 'spam' WHERE id = ?", (uid,))
    if ban == "club":
        con.execute("INSERT INTO org_bans (org_id, user_id, created_at) VALUES (1, ?, 0)", (uid,))
    con.execute("UPDATE users SET delete_at = 0 WHERE id = ?", (uid,))
    logic.delete_due(con)
    u = con.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    assert (u["theme"], u["lang"], u["n_remind"], u["show_going"], u["notify_via"], u["seen_at"], u["can_dm"]) == (None, "ru", 1, 1, "app", 0, 0)
    assert (u["tg_id"] == 21) is bool(ban) and (u["created_at"] == 0) is (not ban)
    assert (u["banned_at"], u["ban_reason"]) == ((5, "spam") if ban == "app" else (None, None))
    assert bool(con.execute("SELECT 1 FROM org_bans WHERE user_id = ?", (uid,)).fetchone()) is (ban == "club")
    if ban == "app":  # opening the app while banned is refused and writes nothing back onto the emptied row
        assert c.get("/api/me", headers=tma(21, "Ali")).json()["message"] == "banned"
        assert tuple(con.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()) == tuple(u)
        assert not con.execute("SELECT 1 FROM visits WHERE user_id = ?", (uid,)).fetchone()
    if ban:  # the bot unblocked with no return to the app: still no broadcasts to a deleted account
        asyncio.run(bot_groups._member(cfg, None, con, {"chat": {"id": 21, "type": "private"}, "new_chat_member": {"status": "member"}}))
        assert con.execute("SELECT can_dm FROM users WHERE id = ?", (uid,)).fetchone()[0] == 0
    con.execute("UPDATE users SET banned_at = NULL")
    con.execute("DELETE FROM org_bans")
    logic.account.deletion.let_go(con)  # the night after the ban was lifted
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (uid,)).fetchone()[0] < 0
    if not ban:
        assert c.get("/api/me", headers=tma(21)).json()["id"] != uid


def test_deletion_leaves_no_id_in_others_audit_lines(env, con):
    """The other end of an account the operator moved, and the moderator who placed a take-down someone lifted: their
    numbers leave the lines; the lift's Undo still works, by nobody."""
    c, cfg = env
    ann, bob, mod = (login(c, i, n)["id"] for i, n in ((21, "ann"), (22, "bob"), (23, "mod")))
    hold = {"user_id": ann, "subject": "s", "title": "S", "by_id": mod, "why": "spam", "at": 1, "until": logic.now() + 9999}
    logic.log_action(con, None, "account_move", f"user:{ann}", json.dumps({"other": bob}))
    logic.log_action(con, ann, "subject_lift", "subject_hold:7", json.dumps(hold))
    for uid in (bob, mod):
        logic.account.delete_me(con, logic.Viewer(uid, "user", True))
    assert con.execute("SELECT data FROM audit_log WHERE action = 'account_move'").fetchone()[0] == "{}"
    kept = json.loads(con.execute("SELECT data FROM audit_log WHERE action = 'subject_lift'").fetchone()[0])
    assert kept == {**hold, "by_id": None}
    logic.subjects.unlift(con, logic.Viewer(ann, "moderator", True), "subject_hold:7", kept)
    assert con.execute("SELECT by_id FROM subject_holds WHERE user_id = ?", (ann,)).fetchone()[0] is None
