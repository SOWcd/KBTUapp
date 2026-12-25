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

import pytest

from kbtu import app as server, chores, db, logic, restore
from kbtu.logic.account.journal import gone_log
from helpers import delete_now, env, login, tma  # noqa: F401  (env: the fixture)
from test_apple import WEB, WRITE, apple_in, phone, proof, widget  # noqa: F401  (phone: the fixture)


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
    copy = str(Path(cfg.db_path).with_name("copy.db"))
    db.copy(con, copy)
    assert not restore.copied(con)  # the live one is no copy
    restored = dataclasses.replace(cfg, db_path=copy)
    server.create(restored)
    assert {rel for rel, f in files.items() if f.exists()} == {kept, page, fresh}
    assert not (root / f"{gone}.t.webp").exists()
    with closing(db.connect(copy)) as new:
        assert not new.execute("SELECT 1 FROM web_sessions").fetchone()
        new.execute("INSERT INTO web_sessions VALUES (X'02', ?, 0, 0)", (uid,))
        server.create(restored)  # its next start is an ordinary one
        assert new.execute("SELECT 1 FROM web_sessions").fetchone()
        restore.hold(new)
        assert dict(new.execute("SELECT ref, error FROM bot_outbox WHERE kind = 'friend_new'").fetchall()) == {"due": "restored", "later": None}
        new.execute("UPDATE bot_outbox SET error = NULL")
        restore.hold(new)  # once
        assert not new.execute("SELECT 1 FROM bot_outbox WHERE error IS NOT NULL").fetchone()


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
