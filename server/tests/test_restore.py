"""A copy of the database put back: nothing deleted, taken back or already sent comes back with it, and what a copy
needs is off the server in time (restore.py, logic/account/replay.py, chores.backup_day and offsite_round)."""
from __future__ import annotations

import asyncio
import dataclasses
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from kbtu import app as server, chores, db, logic, outbox_chores, restore
from kbtu.logic.account.journal import gone_log
from helpers import delete_now, env, ev_row, login, tma  # noqa: F401  (env: the fixture)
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
    before = _snapshot(cfg, "linked.db")
    assert c.delete("/api/me/logins/apple", headers=WRITE).status_code == 204
    assert "sub.715" not in Path(cfg.db_path).with_name("deletions.log").read_text()
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert not old.execute("SELECT 1 FROM identities").fetchone()
        assert not old.execute("SELECT 1 FROM web_sessions").fetchone()
    # linked again: a copy that has the new link keeps it
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.715")).status_code == 204
    with closing(db.connect(_snapshot(cfg, "again.db"))) as again:
        logic.replay_deletions(again)
        assert again.execute("SELECT COUNT(*) FROM identities").fetchone()[0] == 1


def test_an_apple_id_that_is_the_only_way_in_stays(phone):  # noqa: F811
    c, cfg = phone
    assert apple_in(c).status_code == 204
    before = _snapshot(cfg, "apple-only.db")
    assert c.post("/api/me/logins/telegram", headers=WRITE, json=widget(815)).status_code == 204
    assert c.delete("/api/me/logins/apple", headers=WRITE).status_code == 204
    with closing(db.connect(before)) as old:
        logic.replay_deletions(old)
        assert old.execute("SELECT COUNT(*) FROM identities").fetchone()[0] == 1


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
    con.execute("INSERT INTO audit_log (action, target, data, at) VALUES ('x', 'x', ?, 0)", (f'[{{"path": "{page}"}}]',))
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"cdnpurge:{gone}",))  # waiting to go is no use of it
    con.execute("INSERT INTO web_sessions VALUES (X'01', ?, 0, 0)", (uid,))
    con.execute("DELETE FROM bot_outbox")
    con.executemany("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'friend_new', ?, ?)",
                    ((uid, "due", 0), (uid, "later", int(time.time()) + 9999)))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")
    ev_row(con)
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
    with closing(db.connect(copy)) as new:  # someone's own, since the app is back
        logic.notify(new, late[1], "seat_free", "event:20003")
    todo = late[:1]
    monkeypatch.setattr(outbox_chores, "_chores", lambda _, con_: [logic.notify(con_, todo.pop(), "seat_free", "event:20003") for _ in todo[:]])
    sent: list = []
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
    con.execute("INSERT INTO meta (key, value) VALUES ('stars_since', '1000')")
    con.execute("INSERT INTO star_gifts (charge_id, amount, created_at) VALUES ('had', 50, 0)")
    user = {"type": "user", "user": {"id": 7}, "invoice_payload": logic.stars._payload(BOT, 7, 50)}
    pay = lambda id, date=2000: {"id": id, "amount": 50, "date": date, "source": user}  # noqa: E731
    listed = [pay("old", 900)] * 100 + [pay("had"), pay("new"), pay("back"), {"id": "back", "amount": 50, "date": 2001, "receiver": {"type": "user", "user": {"id": 7}}}]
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
    since = "SELECT 1 FROM meta WHERE key = 'stars_since'"
    asyncio.run(go())
    assert con.execute(since).fetchone()  # asked again
    asyncio.run(go())
    assert not con.execute(since).fetchone()
    assert {r[0] for r in con.execute("SELECT charge_id FROM star_gifts")} == {"had", "new"}
    assert [tuple(r) for r in con.execute("SELECT user_id, charge_id, created_at FROM donations")] == [(uid, "new", 2000)]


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
