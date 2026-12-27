"""A copy of the database put back: nothing deleted, taken back or already sent comes back with it, and what a copy
needs is off the server in time (restore.py, logic/account/replay.py, chores.backup_day and offsite_round)."""
from __future__ import annotations

import asyncio
import dataclasses
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from kbtu import app as server, chores, db, logic, outbox_chores, restore
from kbtu.logic.account import signin
from kbtu.logic.account.journal import gone_log, payer_id
from helpers import delete_now, env, ev_row, login, tma  # noqa: F401  (env: the fixture)
from test_account_move import accounts, claim, move, tok
from test_apple import WRITE, apple_in, phone, proof, widget  # noqa: F401  (phone: the fixture)
from test_bot_duplicates import _queue, _round
from test_core import BOT


def _snapshot(cfg, name: str) -> str:
    out = str(Path(cfg.db_path).with_name(name))
    with closing(db.connect(cfg.db_path)) as con:
        con.execute("VACUUM INTO ?", (out,))
    return out


def test_a_removed_apple_sign_in_stays_removed(phone):  # noqa: F811
    c, cfg = phone
    assert c.post("/api/web/login", headers=WRITE, json=widget(715)).status_code == 204
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.715")).status_code == 204
    with closing(db.connect(cfg.db_path)) as con:
        con.execute("UPDATE users SET cal_token = 'copied'")
    before = _snapshot(cfg, "linked.db")
    assert c.delete("/api/me/logins/apple", headers=WRITE).status_code == 204
    assert "sub.715" not in Path(cfg.db_path).with_name("deletions.log").read_text()
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert not old.execute("SELECT 1 FROM identities").fetchone()
        assert not old.execute("SELECT 1 FROM web_sessions").fetchone()
        assert old.execute("SELECT cal_token FROM users").fetchone()[0] is None  # the calendar link copied there
    # linked again: a copy that has the new link keeps it
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.715")).status_code == 204
    with closing(db.connect(_snapshot(cfg, "again.db"))) as again:
        logic.replay_deletions(again)
        assert again.execute("SELECT COUNT(*) FROM identities").fetchone()[0] == 1


def test_a_removed_apple_id_goes_even_as_the_only_way_in(phone):  # noqa: F811
    c, cfg = phone
    assert apple_in(c).status_code == 204
    before = _snapshot(cfg, "apple-only.db")
    assert c.post("/api/me/logins/telegram", headers=WRITE, json=widget(815)).status_code == 204
    assert c.delete("/api/me/logins/apple", headers=WRITE).status_code == 204
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert not old.execute("SELECT 1 FROM identities").fetchone()
        assert old.execute("SELECT tg_id FROM users").fetchone()[0] < 0  # shut, not lost: ms_move or the support opens it


def test_a_moved_account_does_not_open_from_its_old_telegram(env, con):  # noqa: F811
    c, cfg = env
    old_id, new_id, who = accounts(c, con)
    con.execute("UPDATE users SET cal_token = 'copied' WHERE id = ?", (old_id,))
    before = _snapshot(cfg, "before-move.db")
    claim(c, con, new_id, who)
    assert move(c, con).status_code == 204
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert old.execute("SELECT tg_id < 0, cal_token FROM users WHERE id = ?", (old_id,)).fetchone()[:] == (1, None)
        assert old.execute("SELECT 1 FROM students WHERE user_id = ?", (old_id,)).fetchone()
        signin.ms_apply(old, new_id, who, True)  # its owner confirms KBTU on the new Telegram again
        signin.ms_move(old, logic.Viewer(new_id, "user", False), tok(old, new_id))
        assert old.execute("SELECT tg_id FROM users WHERE id = ?", (old_id,)).fetchone()[0] == 31
    with closing(db.connect(_snapshot(cfg, "after-move.db"))) as after:
        logic.replay_deletions(after)
        assert after.execute("SELECT tg_id FROM users WHERE id = ?", (old_id,)).fetchone()[0] == 31


def test_a_move_taken_back_leaves_the_account_where_it_was(env, con):  # noqa: F811
    c, cfg = env
    a = login(c, 21, "ali")["id"]
    b = c.get("/api/me", headers=tma(23, "Guest")).json()["id"]
    before = _snapshot(cfg, "before-both.db")
    for _ in range(2):
        with db.tx(con):
            logic.account.move.move(con, *(con.execute("SELECT * FROM users WHERE id = ?", (x,)).fetchone() for x in (a, b)))
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert old.execute("SELECT tg_id FROM users WHERE id = ?", (a,)).fetchone()[0] == 21


def test_a_deletion_waiting_in_the_copy_gets_its_week_again(env, con):  # noqa: F811
    """Calling it off may be what the lost server took with it: nobody is erased by the first round."""
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    c.post("/api/me/delete", headers=tma(21))
    con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (int(time.time()) - 60, uid))
    con.execute("DELETE FROM bot_outbox")  # the first notice: made this very second, it would have the new one's name
    copy = str(Path(cfg.db_path).with_name("copy.db"))
    db.copy(con, copy)
    server.create(dataclasses.replace(cfg, db_path=copy))
    with closing(db.connect(copy)) as new:
        at = new.execute("SELECT delete_at FROM users WHERE id = ?", (uid,)).fetchone()[0]
        assert at > time.time() + 6 * 86400
        assert new.execute("SELECT 1 FROM bot_outbox WHERE kind = 'delete_soon' AND ref = ? AND error IS NULL", (f"del:{at}",)).fetchone()


def test_a_called_off_deletion_stays_called_off(env, con):  # noqa: F811
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    asked = "SELECT delete_at FROM users WHERE id = ?"
    assert c.post("/api/me/delete", headers=tma(21), json={"photos": True}).status_code == 200
    before = _snapshot(cfg, "asked.db")
    assert c.post("/api/me/keep", headers=tma(21)).status_code == 200
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert old.execute(asked, (uid,)).fetchone()[0] is None
        assert not old.execute("SELECT 1 FROM meta WHERE key = ?", (f"delphotos:{uid}",)).fetchone()
        assert old.execute("SELECT 1 FROM students WHERE user_id = ?", (uid,)).fetchone()
    assert c.post("/api/me/delete", headers=tma(21)).status_code == 200  # and asked for again: that one stands
    with closing(db.connect(_snapshot(cfg, "asked-again.db"))) as again:
        logic.replay_deletions(again)
        assert again.execute(asked, (uid,)).fetchone()[0] is not None


def test_a_deletion_asked_for_after_the_copy_still_comes(env, con):  # noqa: F811
    c, cfg = env
    ali, zhan = login(c, 21, "ali")["id"], login(c, 22, "zhan")["id"]
    before = _snapshot(cfg, "before-asking.db")
    at = c.post("/api/me/delete", headers=tma(21), json={"photos": True}).json()["deleteAt"]
    c.post("/api/me/delete", headers=tma(22))
    c.post("/api/me/keep", headers=tma(22))
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        got = dict(old.execute("SELECT id, delete_at FROM users").fetchall())
        assert at <= got[ali] <= at + 86400 and got[zhan] is None  # never earlier than the bot said
        [said] = old.execute("SELECT user_id, ref, send_after FROM bot_outbox WHERE kind = 'delete_soon'").fetchall()
        assert (said["user_id"], said["ref"]) == (ali, f"del:{got[ali]}") and said["send_after"] > time.time()  # not held as due
        assert [r[0] for r in old.execute("SELECT key FROM meta WHERE key GLOB 'delphotos:*'")] == [f"delphotos:{ali}"]


def test_a_deleted_students_imported_rows_stay_deleted(env, con):  # noqa: F811
    """The copy is from before they ever opened the app: the lists' rows and no account."""
    c, cfg = env
    con.execute("INSERT INTO prefill (email, student_id) VALUES ('a_ali@kbtu.kz', '24B1'), ('b_other@kbtu.kz', '24B2')")
    con.execute("INSERT INTO prefill_rest (student_id) VALUES ('24Bali'), ('24B2')")
    before = _snapshot(cfg, "imported.db")
    uid = login(c, 21, "ali")["id"]
    con.execute("UPDATE students SET email = 'A_Ali@kbtu.kz' WHERE user_id = ?", (uid,))
    con.execute("DELETE FROM prefill WHERE email = 'a_ali@kbtu.kz'")  # used at the sign-in
    con.execute("DELETE FROM prefill_rest WHERE student_id = '24Bali'")
    delete_now(c, cfg, tma(21))
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert [r[0] for r in old.execute("SELECT email FROM prefill")] == ["b_other@kbtu.kz"]
        assert [r[0] for r in old.execute("SELECT student_id FROM prefill_rest")] == ["24B2"]


def _picture(root: Path, rel: str, age: int) -> Path:
    f = root / f"{rel}.webp"
    f.parent.mkdir(parents=True, exist_ok=True)
    for x in (f, root / f"{rel}.t.webp"):
        x.write_bytes(b"x")
        os.utime(x, (time.time() - age,) * 2)
    return f


def test_a_restored_copy_settles_before_it_serves(env, con):  # noqa: F811
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    root = Path(cfg.db_path).parent / "media"
    kept, page, gone, gone_page, fresh = (f"{d}{x * 2}/{x * 64}" for d, x in (("", "a"), ("doc/", "b"), ("", "c"), ("doc/", "d"), ("", "e")))
    files = {rel: _picture(root, rel, 0 if rel == fresh else 2 * 86400) for rel in (kept, page, gone, gone_page, fresh)}
    con.execute("INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at) VALUES ('a', 'event_photo', 'image/webp', 1, ?, ?, 0)", (kept, uid))
    con.execute("UPDATE users SET bio = ? WHERE id = ?", (gone, uid))  # a person's text naming a picture doesn't keep it
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"cdnpurge:{gone}",))  # waiting to go is no use of it
    con.execute("INSERT INTO web_sessions VALUES (X'01', ?, 0, 0)", (uid,))
    con.execute("DELETE FROM bot_outbox")
    con.executemany("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'friend_new', ?, ?)",
                    ((uid, "due", 0), (uid, "later", int(time.time()) + 9999)))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")
    ev_row(con)
    con.execute("INSERT INTO event_docs (event_id, pages, created_at) SELECT id, ?, 0 FROM events", (f'[{{"path": "{page}"}}]',))
    con.execute("INSERT INTO fchan_posts (user_id, body, status, created_at) VALUES (?, 'Hello', 'live', 0)", (uid,))
    assert logic.channel_due(con) and logic.fchannel.to_send(con)
    copy = str(Path(cfg.db_path).with_name("copy.db"))
    db.copy(con, copy)
    assert not restore.copied(con)  # the live one is no copy
    restored = dataclasses.replace(cfg, db_path=copy, events_channel="@events")
    server.create(restored)
    assert {rel for rel, f in files.items() if f.exists()} == {kept, page, fresh}
    assert not (root / f"{gone}.t.webp").exists()
    with closing(db.connect(copy)) as new:
        assert not logic.channel_due(new, cfg.bot_username) and not logic.fchannel.to_send(new)  # both may be out already
        assert not new.execute("SELECT 1 FROM web_sessions").fetchone()
        new.execute("INSERT INTO web_sessions VALUES (X'02', ?, 0, 0)", (uid,))
        server.create(restored)  # its next start is an ordinary one
        assert new.execute("SELECT 1 FROM web_sessions").fetchone()
        assert dict(new.execute("SELECT ref, error FROM bot_outbox WHERE kind = 'friend_new'").fetchall()) == {"due": "restored", "later": None}


def test_every_column_that_names_a_picture_is_known(con):
    """A new one goes into restore._shown when its files live in media/, or a restore removes them; then here."""
    named = {f"{t}.{c[1]}" for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
             for c in con.execute(f'PRAGMA table_info("{t}")') if c[2] == "TEXT" and re.search(r"path$|^photos?$|^pages$", c[1])}
    assert named == {"files.path", "videos.path", "chats.photo", "users.tg_photo_path", "fchan_photos.path", "event_docs.pages",
                     "fchan_edits.photos",  # ids of fchan_photos
                     "ako_files.path", "fchan_comment_photos.path", "yt_channels.path"}  # other folders; a channel's address


def test_a_copy_an_older_image_served_since_is_the_live_one(env, con):  # noqa: F811
    c, cfg = env
    uid = login(c, 21, "ali")["id"]
    con.execute("INSERT INTO web_sessions VALUES (X'01', ?, 0, 0)", (uid,))
    con.execute("INSERT INTO meta (key, value) VALUES ('copied', '5')")
    server.create(cfg)
    assert con.execute("SELECT 1 FROM web_sessions").fetchone() and not con.execute("SELECT 1 FROM meta WHERE key = 'copied'").fetchone()


def test_the_first_round_after_a_restore_sends_nothing_again(env, monkeypatch):  # noqa: F811
    """What waited in the copy, and what the round's chores queue again of today's; what a person is sent since the app is back goes."""
    c, cfg = env
    con = _queue(c, cfg, 10, 11, 12)
    late = [con.execute("SELECT user_id FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE u.tg_id = ?", (tg,)).fetchone()[0] for tg in (11, 12)]
    con.execute("DELETE FROM bot_outbox WHERE user_id IN (?, ?)", late)
    copy = str(Path(cfg.db_path).with_name("copy.db"))
    db.copy(con, copy)
    restored = dataclasses.replace(cfg, db_path=copy)
    server.create(restored)

    def busy(_, con_):
        logic.notify(con_, late[0], "seat_free", "event:20003")
        with closing(db.connect(copy)) as new:  # someone's own, while the first round's chores run
            logic.notify(new, late[1], "seat_free", "event:20003")
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    sent: list = []
    with monkeypatch.context() as cut:  # killed after the chores, before the hold: the next process still knows what they added
        cut.setattr(restore, "hold", lambda *_: None)
        cut.setattr(outbox_chores, "_chores", busy)
        _round(restored, sent)
        assert sent == []
    with monkeypatch.context() as full:  # a full disk doesn't use the hold up
        full.setattr(db, "room", lambda _: False)
        _round(restored, sent)
        assert sent == []
    _round(restored, sent)
    _round(restored, sent)
    assert sent == [12]


def test_payments_since_the_copy_come_from_telegrams_list(env, con):  # noqa: F811
    c, cfg = env
    uid = c.get("/api/me", headers=tma(7, "Ann")).json()["id"]
    now = int(time.time())
    con.execute("INSERT INTO meta (key, value) VALUES ('stars_since', ?)", (str(now - 5 * 86400),))
    con.execute("INSERT INTO star_gifts (charge_id, amount, created_at) VALUES ('had', 50, 0)")
    pay = lambda id, date=now - 9000, who=7: {"id": id, "amount": 50, "date": date, "source": {  # noqa: E731
        "type": "user", "user": {"id": who}, "invoice_payload": logic.stars._payload(BOT, who, 50)}}
    listed = [pay("old", 900)] * 100 + [pay("had"), pay("new"), pay("back"), {"id": "back", "amount": 50, "date": now, "receiver": {"type": "user", "user": {"id": 7}}},
                                        pay("newcomer", who=8), pay("left", who=9)]
    with db.tx(con):
        gone_log(con, [payer_id(9)])  # deleted their account since, and is back with a new one
    c.get("/api/me", headers=tma(9, "Back"))
    down = [True]

    def telegram(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/getStarTransactions")
        if down:
            down.pop()
            return httpx.Response(502, text="<html>")
        at = int(request.url.params["offset"])
        return httpx.Response(200, json={"ok": True, "result": {"transactions": listed[at:at + 100]}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await logic.stars.again(dataclasses.replace(cfg, bot_token=BOT), http, con)
    asyncio.run(go())
    assert logic.stars.due(con)  # asked again
    asyncio.run(go())
    assert not logic.stars.due(con)  # till tomorrow
    assert {r[0] for r in con.execute("SELECT charge_id FROM star_gifts")} == {"had", "new", "left"}
    given = "SELECT user_id, charge_id, created_at FROM donations ORDER BY id"
    assert [tuple(r) for r in con.execute(given)] == [(uid, "new", now - 9000)]
    late = c.get("/api/me", headers=tma(8, "Zhan")).json()["id"]  # first came after the copy was made: theirs once they are back
    asyncio.run(go())
    assert [tuple(r) for r in con.execute(given)] == [(uid, "new", now - 9000), (late, "newcomer", now - 9000)]


def test_receipts_uploaded_after_the_copy_outlive_the_sweep(env, con):  # noqa: F811
    _, cfg = env
    folder, now = Path(cfg.db_path).parent / "receipts" / "ab", int(time.time())
    folder.mkdir(parents=True)
    for name, days in (("before", 9), ("since", 5)):
        (folder / f"{name}.webp").write_bytes(b"x")
        os.utime(folder / f"{name}.webp", (now - days * 86400,) * 2)
    con.execute("INSERT INTO meta (key, value) VALUES ('receipts_since', ?)", (f"{now - 7 * 86400} {now - 3 * 86400}",))
    logic.receipts.sweep_orphans(con)
    assert [f.name for f in folder.iterdir()] == ["since.webp"]
    con.execute("UPDATE meta SET value = ? WHERE key = 'receipts_since'", (f"{now - 40 * 86400} {now - 31 * 86400}",))
    logic.receipts.sweep_orphans(con)
    assert not list(folder.iterdir())


def test_a_copy_gets_its_name_only_when_clean(env, con, monkeypatch):  # noqa: F811
    _, cfg = env
    home = Path(cfg.db_path).parent

    def killed(_):
        raise sqlite3.OperationalError("database or disk is full")
    with monkeypatch.context() as m:
        m.setattr(db, "connect", killed)
        with pytest.raises(sqlite3.OperationalError):
            db.copy(con, str(home / "half.db"))
    assert not list(home.glob("half.db*"))
    monkeypatch.setattr(chores.time, "time", lambda: 20000 * 86400)
    monkeypatch.setattr(chores, "_backup_retry", 0.0)
    (home / "backups").mkdir()
    names = ("backups/kbtu-2024-01-01.tmp", "backups/kbtu-2024-01-01.db.tmp-journal", "t.db.v5.bak.tmp")
    for name, age in [*((n, 7200) for n in names), ("t.db.v6.bak.tmp", 60)]:
        (home / name).write_bytes(b"x")
        os.utime(home / name, (20000 * 86400 - age,) * 2)
    chores.backup_day(cfg, con)
    assert not any((home / n).exists() for n in names) and (home / "t.db.v6.bak.tmp").exists()  # that one may be under way
    assert (home / "backups" / "kbtu-2024-10-04.db").exists()


@pytest.fixture
def bucket(env, con, monkeypatch):  # noqa: F811
    """offsite_round run to its end; what each upload held, by the object's folder."""
    _, cfg = env
    sent: list[tuple[str, list[str]]] = []

    def upload(paths, name, work):
        sent.append((name.split("/")[0], sorted(f.name for p in paths for f in ([p] if p.is_file() else p.rglob("*.webp")))))
        return 1
    monkeypatch.setattr(chores.offsite, "ready", lambda: True)
    monkeypatch.setattr(chores.offsite, "upload", upload)
    monkeypatch.setattr(chores, "_offsite", None)
    monkeypatch.setattr(chores, "_backup_retry", 0.0)

    def go(hour: int) -> list:
        monkeypatch.setattr(chores.time, "time", lambda: (20000 * 24 - 5 + hour) * 3600)  # a Friday, Almaty
        monkeypatch.setattr(chores, "_journal_at", 0.0)

        async def run():
            chores.offsite_round(cfg, con)
            if chores._offsite:
                await chores._offsite
            chores._offsite = None
        sent.clear()
        asyncio.run(run())
        return list(sent)
    return go


def test_the_journal_leaves_the_server_by_itself(bucket, con):
    assert bucket(1) == []
    for name in ("x", "y"):
        with db.tx(con):
            gone_log(con, [name])
        assert bucket(1) == [("journal", ["deletions.log", "deletions.salt"])]  # before the night's copy, after each change
        assert bucket(1) == []


def test_the_upload_has_the_receipts_its_copy_names(env, bucket, con):  # noqa: F811
    _, cfg = env
    home = Path(cfg.db_path).parent
    folder = home / "receipts" / "ab"
    folder.mkdir(parents=True)
    (folder / "one.webp").write_bytes(b"1")
    bucket(5)  # sets the clock; no copy yet, nothing goes
    chores.backup_day(cfg, con)
    (folder / "one.webp").unlink()  # replaced before the upload
    (folder / "two.webp").write_bytes(b"2")
    assert bucket(5) == [("db", ["kbtu-2024-10-04.db", "one.webp"])]
    assert not (home / "backups" / "receipts").exists() and (folder / "two.webp").exists()


def test_returned_stars_reverse_existing_recognition_without_replay(env, con):
    c, cfg = env
    uid = c.get("/api/me", headers=tma(7, "Ann")).json()["id"]
    now = logic.core.now()
    payment = {"currency": "XTR", "total_amount": 500, "telegram_payment_charge_id": "returned",
               "invoice_payload": logic.stars._payload(BOT, 7, 500)}
    assert logic.stars.paid(con, payment, 7, BOT) == 1
    assert logic.donations.total(con, uid) == 5000
    con.execute("INSERT INTO meta (key, value) VALUES ('stars_since', ?)", (str(now - 86400),))
    listed = [{"id": "returned", "amount": 500, "date": now, "receiver": {"type": "user", "user": {"id": 7}}}]
    async def reconcile():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200,
                json={"ok": True, "result": {"transactions": listed}}))) as http:
            await logic.stars.again(dataclasses.replace(cfg, bot_token=BOT), http, con)
    asyncio.run(reconcile())
    asyncio.run(reconcile())
    assert logic.donations.total(con, uid) == 0
    assert not con.execute("SELECT 1 FROM achievement_levels WHERE user_id = ? AND code = 'sponsor'", (uid,)).fetchone()
    assert tuple(con.execute("SELECT status, amount, revision FROM donations WHERE charge_id = 'returned'").fetchone()) == ("rejected", 5000, 1)
    assert con.execute("SELECT 1 FROM star_gifts WHERE charge_id = 'returned'").fetchone()
    assert logic.stars.paid(con, payment, 7, BOT) == 0
    assert logic.donations.total(con, uid) == 0
