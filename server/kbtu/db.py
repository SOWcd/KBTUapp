"""SQLite: one file, WAL, foreign keys on. Each request takes a connection of its own from a Pool (threads
and worker processes stay apart); a write that checks and then inserts (the last seat) runs inside `tx`, which takes
the write lock up front (BEGIN IMMEDIATE), so two requests can't both see a free seat."""
from __future__ import annotations

import contextlib
import fcntl
import queue
import shutil
import sqlite3
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from .migrations import BASE, MIGRATIONS

SCHEMA = (Path(__file__).with_name("schema.sql")).read_text(encoding="utf-8")


BUSY_MS = 15000  # a write's wait for the lock (maybe() waits less)


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=5)
    from .roster import expected_name
    con.create_function("expected_name", 6, expected_name, deterministic=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute(f"PRAGMA busy_timeout = {BUSY_MS}")  # Give concurrent writes time to acquire the lock.
    con.execute("PRAGMA secure_delete = ON")  # deleted rows' text doesn't linger in free pages (H2)
    con.execute("PRAGMA synchronous = NORMAL")  # with WAL: no corruption on a crash, fsync only at checkpoints
    # reads straight from the OS page cache, shared by every worker and pooled connection, instead of each copying
    # pages into its own small cache (writes still go through the WAL)
    con.execute("PRAGMA mmap_size = 268435456")
    return con


class Pool:
    """Open connections kept for the next request. A new connection reads the whole schema before its first query
    (~4 ms on a laptop core, more than most requests take; load test); a kept one starts at once. A request
    has its connection to itself until it gives it back. At most `keep` stay open between requests: a burst's extra
    ones close when it ends, instead of holding their files and caches for the worker's life."""

    def __init__(self, path: str, keep: int = 64) -> None:
        self.path, self.idle, self.keep = path, queue.SimpleQueue(), keep

    @contextlib.contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        try:
            con = self.idle.get_nowait()
        except queue.Empty:
            con = connect(self.path)
        try:
            yield con
        finally:
            if con.in_transaction:  # a request that died mid-write leaves nothing open for the next one
                con.execute("ROLLBACK")
            if self.idle.qsize() < self.keep:  # shortcut: a burst still opens one per request at its peak; cap that with a limiter if fds run out
                self.idle.put(con)
            else:
                con.close()


def init(path: str, after: Callable[[sqlite3.Connection], None] | None = None) -> None:
    """Creates the database or brings it up to date. Each step is one transaction (DDL is transactional in
    SQLite), so a failure leaves the file as it was. Worker processes start together: one migrates while the
    rest wait on the lock file, then find nothing left to do. `after` runs under the same lock (the data's own
    catch-up, e.g. achievement levels)."""
    with open(f"{path}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _init(path)
        if after:
            con = connect(path)
            try:
                after(con)
            finally:
                con.close()


UNCOPIED = "slot_soon"  # bot_outbox rows of this kind (bookings.py's reminders) are in no copy of the database


def copy(con: sqlite3.Connection, out: str) -> None:
    """The whole database into a file (the nightly copy, the one before a migration), without UNCOPIED. It gets its name
    only once whole and cleaned: what a kill leaves is a .tmp (chores.backup_day clears those). Marked as a copy
    (restore.py): started on it, the app knows it was restored."""
    tmp = Path(f"{out}.tmp")
    for left in tmp.parent.glob(f"{tmp.name}*"):  # VACUUM INTO won't overwrite; a rollback journal of an earlier try too
        left.unlink(missing_ok=True)
    try:
        con.execute("VACUUM INTO ?", (str(tmp),))
        with contextlib.closing(connect(str(tmp))) as new:
            new.execute("DELETE FROM bot_outbox WHERE kind = ?", (UNCOPIED,))
            if new.execute("SELECT 1 FROM sqlite_master WHERE name = 'gpaquest_codes'").fetchone():
                new.execute("DELETE FROM gpaquest_codes")
            if new.execute("SELECT 1 FROM sqlite_master WHERE name = 'signin_codes'").fetchone():
                new.execute("DELETE FROM signin_codes")
            new.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('copied', ?)", (str(int(time.time())),))
        tmp.replace(out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


ROOM = 64 << 20  # under this much left on the database's disk nothing is sent: a message out with no room for its mark goes again


def room(path: str) -> bool:
    return shutil.disk_usage(Path(path).resolve().parent).free > ROOM


def _init(path: str) -> None:
    con = connect(path)
    try:
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if 0 < version < BASE:
            raise RuntimeError(f"Database schema version {version} is older than baseline {BASE}. "
                               f"Restore it with an older image and upgrade it to version {BASE} before using this image.")
        con.execute("PRAGMA journal_mode = WAL")
        steps = ([(BASE, SCHEMA)] if version == 0 else []) + [m for m in MIGRATIONS if m[0] > version]
        if version and steps:  # a live file about to change: a full copy next to it first (the way back, by hand)
            out = Path(f"{path}.v{version}.bak")  # one name per version: a crash-looping retry replaces it, never piles up copies
            out.unlink(missing_ok=True)  # first: there may be no room for both, and the live file is still at this version
            copy(con, str(out))
        for target, sql in steps:
            try:
                con.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {target};\nCOMMIT;")
            except BaseException:
                if con.in_transaction:
                    con.execute("ROLLBACK")
                raise
    finally:
        con.close()


@contextlib.contextmanager
def tx(con: sqlite3.Connection, *, write: bool = True) -> Iterator[sqlite3.Connection]:
    """A transaction with an upfront write lock by default, or a read snapshot with write=False. Inside another
    transaction it joins that one."""
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        # Authentication can precede a recovery while this request waits for the write lock or an external service.
        # Nested transactions keep the outer check: a move itself swaps the Telegrams before it finishes writing.
        from .logic.core import ApiError, CALLER
        account = (CALLER.get() or {}).get("account")
        if account and not con.execute("SELECT 1 FROM users WHERE id = ? AND tg_id = ?", account).fetchone():
            raise ApiError("forbidden", "web_login")
        yield con
    except BaseException:
        if con.in_transaction:  # SQLite may have rolled back itself (disk full, interrupt): a ROLLBACK then would hide the error
            con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def maybe(con: sqlite3.Connection, fn: Callable, *args, ms: int = 200):
    """A best-effort write on a read (seen_at, a roster match on /api/me): fn(*args) in one transaction that waits for
    the write lock `ms` at most and is skipped (rolled back, None) while a burst holds it; the next call tries again.
    A GET never waits connect()'s 15 s behind someone else's writes."""
    con.execute(f"PRAGMA busy_timeout = {int(ms)}")
    try:
        with tx(con):
            return fn(*args)
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc) and "busy" not in str(exc):
            raise
        return None
    finally:
        con.execute(f"PRAGMA busy_timeout = {BUSY_MS}")
