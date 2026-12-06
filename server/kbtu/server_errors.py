"""Persistent HTTP error locations for the admin's error sweep."""
from __future__ import annotations

import json
import logging
import sqlite3
from collections import deque
from pathlib import Path
from time import time
from traceback import walk_tb

from . import db

DAYS = 30
ROWS = 5000
_DAY = 86400
_PACKAGE = Path(__file__).resolve().parent
log = logging.getLogger(__name__)


def sweep(con: sqlite3.Connection) -> None:
    con.execute("DELETE FROM server_errors WHERE at < ?", (int(time()) - DAYS * _DAY,))


def record(pool: db.Pool, route: str, exc: Exception) -> None:
    at = int(time())
    # Only code locations closest to the error. A traceback can hold request data in its locals and message.
    frames: deque[str] = deque(maxlen=3)
    for frame, line in walk_tb(exc.__traceback__):
        path = Path(frame.f_code.co_filename)
        if path.is_absolute() and (path := path.resolve()).is_relative_to(_PACKAGE):
            frames.append(f"kbtu/{path.relative_to(_PACKAGE)}:{line}")
    stack = json.dumps(list(reversed(frames)), separators=(",", ":"))

    def insert(con: sqlite3.Connection) -> bool:
        con.execute("INSERT INTO server_errors (at, route, exception, frames) VALUES (?, ?, ?, ?)",
                    (at, route, type(exc).__name__, stack))
        sweep(con)
        con.execute("""DELETE FROM server_errors WHERE id <=
            (SELECT id FROM server_errors ORDER BY id DESC LIMIT 1 OFFSET ?)""", (ROWS,))
        return True

    with pool.conn() as con:
        if db.maybe(con, insert, con) is None:
            log.warning("Could not save a server error record because the database was busy")


def groups(con: sqlite3.Connection, days: int) -> list[sqlite3.Row]:
    return con.execute("""SELECT route, COALESCE(json_extract(frames, '$[0]'), '(no app frame)') AS frame, COUNT(*) AS n
        FROM server_errors WHERE at >= ?
        GROUP BY route, frame ORDER BY n DESC, route, frame""", (int(time()) - days * _DAY,)).fetchall()
